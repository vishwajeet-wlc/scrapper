from __future__ import annotations

import csv
import io
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from stock_scraper.http import HttpClient
from stock_scraper.normalize import rows_from_payload


NSE_EQUITY_MASTER_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
BSE_API_BASE = "https://api.bseindia.com/BseIndiaAPI/api"


@dataclass(frozen=True)
class CompanyTarget:
    name: str
    nse_symbol: str | None = None
    bse_code: str | None = None
    isin: str | None = None

    @property
    def label(self) -> str:
        return self.name or self.nse_symbol or self.bse_code or self.isin or "company"


def fetch_company_universe(
    sources: list[str],
    client: HttpClient | None = None,
    cache_dir: Path | None = None,
) -> list[CompanyTarget]:
    client = client or HttpClient()
    source_set = {source.lower() for source in sources}
    seed_from_exchanges = source_set == {"sebi"}
    nse_rows = fetch_nse_master(client, cache_dir) if "nse" in source_set or "screener" in source_set or seed_from_exchanges else []
    bse_rows = fetch_bse_master(client, cache_dir) if "bse" in source_set or seed_from_exchanges else []
    return merge_company_masters(nse_rows, bse_rows)


def fetch_nse_master(client: HttpClient, cache_dir: Path | None = None) -> list[dict[str, Any]]:
    text = cached_text(client, NSE_EQUITY_MASTER_URL, cache_dir, "nse_equity_master.csv")
    reader = csv.DictReader(io.StringIO(text))
    rows = []
    for row in reader:
        rows.append(
            {
                "name": clean(row.get("NAME OF COMPANY")),
                "nse_symbol": clean(row.get("SYMBOL")),
                "isin": clean(row.get("ISIN NUMBER")),
                "series": clean(row.get(" SERIES")),
                "date_of_listing": clean(row.get(" DATE OF LISTING")),
                "paid_up_value": clean(row.get(" PAID UP VALUE")),
                "market_lot": clean(row.get(" MARKET LOT")),
                "face_value": clean(row.get(" FACE VALUE")),
            }
        )
    return rows


def fetch_bse_master(client: HttpClient, cache_dir: Path | None = None) -> list[dict[str, Any]]:
    headers = {"Referer": "https://www.bseindia.com/", "Origin": "https://www.bseindia.com"}
    params = {"Group": "", "Scripcode": "", "industry": "", "segment": "Equity", "status": "Active"}
    cache_name = "bse_equity_master.json"

    cached = read_cache(cache_dir, cache_name)
    if cached is None:
        payload = client.get_json(f"{BSE_API_BASE}/ListofScripData/w", params=params, headers=headers)
        write_cache(cache_dir, cache_name, json.dumps(payload))
    else:
        payload = json.loads(cached)

    rows = []
    for row in rows_from_payload(payload):
        rows.append(
            {
                "name": first_present(row, "Security Name", "Security_Name", "securityname", "scripname", "Scrip_Name"),
                "bse_code": first_present(row, "Scrip Code", "ScripCode", "scrip_cd", "SCRIP_CD", "scripcode"),
                "isin": first_present(row, "ISIN", "isin", "ISIN No", "ISIN_NO"),
                "group": first_present(row, "Group", "GROUP", "series"),
                "industry": first_present(row, "Industry", "industry"),
            }
        )
    return rows


def merge_company_masters(
    nse_rows: list[dict[str, Any]],
    bse_rows: list[dict[str, Any]],
) -> list[CompanyTarget]:
    companies: dict[str, CompanyTarget] = {}
    names: dict[str, str] = {}

    for row in nse_rows:
        key = company_key(row)
        companies[key] = CompanyTarget(
            name=row.get("name") or row.get("nse_symbol") or key,
            nse_symbol=row.get("nse_symbol"),
            isin=row.get("isin"),
        )
        name_key = normalized_name(row.get("name"))
        if name_key:
            names[name_key] = key

    for row in bse_rows:
        key = company_key(row)
        name_key = normalized_name(row.get("name"))
        if not row.get("isin") and name_key in names:
            key = names[name_key]
        existing = companies.get(key)
        if existing:
            companies[key] = CompanyTarget(
                name=existing.name or row.get("name") or key,
                nse_symbol=existing.nse_symbol,
                bse_code=row.get("bse_code") or existing.bse_code,
                isin=existing.isin or row.get("isin"),
            )
        else:
            companies[key] = CompanyTarget(
                name=row.get("name") or row.get("bse_code") or key,
                bse_code=row.get("bse_code"),
                isin=row.get("isin"),
            )

    return sorted(companies.values(), key=lambda company: company.label.lower())


def cached_text(client: HttpClient, url: str, cache_dir: Path | None, cache_name: str) -> str:
    cached = read_cache(cache_dir, cache_name)
    if cached is not None:
        return cached
    text = client.get_text(url, headers={"Referer": "https://www.nseindia.com/"})
    write_cache(cache_dir, cache_name, text)
    return text


def read_cache(cache_dir: Path | None, cache_name: str) -> str | None:
    if cache_dir is None:
        return None
    path = cache_dir / cache_name
    if not path.exists():
        return None
    if time.time() - path.stat().st_mtime > 24 * 60 * 60:
        return None
    return path.read_text(encoding="utf-8")


def write_cache(cache_dir: Path | None, cache_name: str, value: str) -> None:
    if cache_dir is None:
        return
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / cache_name).write_text(value, encoding="utf-8")


def company_key(row: dict[str, Any]) -> str:
    isin = clean(row.get("isin"))
    if isin:
        return f"isin:{isin}"
    name = clean(row.get("name"))
    if name:
        return f"name:{name.lower()}"
    symbol = clean(row.get("nse_symbol") or row.get("bse_code"))
    return f"id:{symbol}"


def first_present(row: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = clean(row.get(key))
        if value:
            return value
    return None


def clean(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def normalized_name(value: Any) -> str | None:
    text = clean(value)
    if not text:
        return None
    text = text.lower()
    text = text.replace("&", "and")
    text = text.replace(" limited", " ltd")
    text = text.replace(" ltd.", " ltd")
    text = text.replace(" ltd", "")
    return "".join(char for char in text if char.isalnum())
