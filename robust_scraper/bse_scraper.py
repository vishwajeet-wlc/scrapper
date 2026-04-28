from __future__ import annotations

import json
from typing import Any

from robust_scraper.session import RequestClient


class BseScraper:
    api_base = "https://api.bseindia.com/BseIndiaAPI/api"
    headers = {"Referer": "https://www.bseindia.com/", "Origin": "https://www.bseindia.com"}

    def __init__(self, client: RequestClient) -> None:
        self.client = client

    def security_header(self, scrip_code: str) -> dict[str, Any]:
        payload = self.client.get_json(
            f"{self.api_base}/getScripHeaderData/w",
            params={"Debtflag": "", "scripcode": scrip_code, "seriesid": ""},
            headers=self.headers,
        )
        return payload if isinstance(payload, dict) else {}

    def tab_results(self, scrip_code: str) -> dict[str, Any]:
        payload = self.client.get_json(
            f"{self.api_base}/TabResults/w",
            params={"scripcode": scrip_code, "tabtype": "RESULTS"},
            headers=self.headers,
        )
        if isinstance(payload, str) and payload.strip():
            payload = json.loads(payload)
        return payload if isinstance(payload, dict) else {}

