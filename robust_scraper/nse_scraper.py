from __future__ import annotations

from typing import Any

from robust_scraper.session import RequestClient


class NseScraper:
    base_url = "https://www.nseindia.com"

    def __init__(self, client: RequestClient) -> None:
        self.client = client

    def bootstrap(self, symbol: str | None = None) -> None:
        referer = self.base_url if not symbol else f"{self.base_url}/get-quotes/equity?symbol={symbol}"
        try:
            self.client.get_text(self.base_url, headers={"Referer": referer})
        except Exception:
            # NSE bootstrap can fail intermittently; downstream calls may still work.
            return

    def quote(self, symbol: str) -> dict[str, Any]:
        return self.client.get_json(
            f"{self.base_url}/api/quote-equity",
            params={"symbol": symbol},
            headers={"Referer": f"{self.base_url}/get-quotes/equity?symbol={symbol}"},
        )

    def trade_info(self, symbol: str) -> dict[str, Any]:
        return self.client.get_json(
            f"{self.base_url}/api/quote-equity",
            params={"symbol": symbol, "section": "trade_info"},
            headers={"Referer": f"{self.base_url}/get-quotes/equity?symbol={symbol}"},
        )

    def shareholding(self, symbol: str) -> list[dict[str, Any]]:
        payload = self.client.get_json(
            f"{self.base_url}/api/corporate-share-holdings-master",
            params={"index": "equities", "symbol": symbol, "from_date": "01-01-1990", "to_date": "31-12-2099"},
            headers={"Referer": f"{self.base_url}/get-quotes/equity?symbol={symbol}"},
        )
        if isinstance(payload, list):
            return payload
        return payload.get("data", []) if isinstance(payload, dict) else []

    def financial_results_meta(self, symbol: str) -> list[dict[str, Any]]:
        payload = self.client.get_json(
            f"{self.base_url}/api/corporates-financial-results",
            params={"index": "equities", "symbol": symbol, "from_date": "01-01-1990", "to_date": "31-12-2099"},
            headers={"Referer": f"{self.base_url}/get-quotes/equity?symbol={symbol}"},
        )
        if isinstance(payload, list):
            return payload
        return payload.get("data", []) if isinstance(payload, dict) else []

