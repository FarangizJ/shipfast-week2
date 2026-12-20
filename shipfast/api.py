"""T7: client for the ShipFast partner API (mock_api/server.py)."""
from __future__ import annotations

import datetime as dt
import time

import requests

RETRY_STATUSES = {429, 500, 502, 503, 504}   # statuses where asking again can work
MAX_DAYS_BACK = 7                            # how far get_rates goes back on a 404


class ApiError(Exception):
    """Raised for API failures. `status` is the HTTP status code, or None for a timeout/connection error."""

    def __init__(self, status, message=""):
        super().__init__(f"API error {status}: {message}")
        self.status = status


class ApiClient:
    def __init__(self, base_url, api_key, timeout=2.0, max_retries=4, backoff=0.5, sleep=time.sleep):
        """Keep every argument. Always wait with self.sleep (never time.sleep directly): tests replace it."""
        self.base_url = base_url
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff = backoff
        self.sleep = sleep
        self.rates_cache = {}                # day -> rates dictionary

    def get_wait_time(self, attempt, response):
        """Seconds to wait before the next try: backoff * 2**attempt, or the Retry-After header."""
        wait = self.backoff * 2 ** attempt
        if response is not None:
            retry_after = response.headers.get("Retry-After")
            if retry_after is not None:
                try:
                    wait = float(retry_after)
                except ValueError:
                    pass                      # not a number: keep the normal wait
        return wait

    def get_json(self, path, params=None):
        """GET base_url + path with retries. Returns the parsed JSON body."""
        url = self.base_url + path
        headers = {"X-API-Key": self.api_key}
        last_status = None

        for attempt in range(self.max_retries + 1):       # max_retries + 1 requests in total
            response = None
            try:
                response = requests.get(url, params=params, headers=headers, timeout=self.timeout)
            except (requests.Timeout, requests.ConnectionError):
                last_status = None                         # no HTTP status: timeout or connection error
            else:
                status = response.status_code
                if status == 200:
                    return response.json()
                if status not in RETRY_STATUSES:
                    raise ApiError(status, f"GET {path}")  # 401, 404, ...: no retry
                last_status = status

            # the try failed: wait, then try again (no waiting after the last try)
            if attempt < self.max_retries:
                self.sleep(self.get_wait_time(attempt, response))

        raise ApiError(last_status, f"GET {path} failed after {self.max_retries} retries")

    def get_rates(self, day: dt.date) -> dict:
        """Rates for `day` (or the closest earlier day that has rates, at most 7 days back). Cached."""
        if isinstance(day, dt.datetime):
            day = day.date()
        if day in self.rates_cache:
            return self.rates_cache[day]                   # cache: no second request

        for days_back in range(MAX_DAYS_BACK + 1):         # 0, 1, ..., 7
            candidate = day - dt.timedelta(days=days_back)
            if candidate in self.rates_cache:
                rates = self.rates_cache[candidate]
                self.rates_cache[day] = rates
                return rates
            try:
                data = self.get_json("/rates", params={"date": candidate.isoformat()})
            except ApiError as error:
                if error.status == 404:
                    continue                               # no rates that day: try the day before
                raise
            rates = data["rates"]
            self.rates_cache[candidate] = rates
            self.rates_cache[day] = rates
            return rates

        raise ApiError(404, f"no rates for {day} or the {MAX_DAYS_BACK} days before")

    def get_rate(self, day: dt.date, currency: str) -> float:
        """Units of `currency` per 1 USD on `day`. USD is always 1.0 (no request)."""
        code = str(currency).strip().upper()
        if code == "USD":
            return 1.0
        rates = self.get_rates(day)
        return float(rates[code])

    def get_all_customers(self) -> list:
        """Every customer, following next_page until it is null."""
        customers = []
        page = 1
        while page is not None:
            data = self.get_json("/customers", params={"page": page})
            customers.extend(data["items"])
            page = data["next_page"]
        return customers