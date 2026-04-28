from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

from stock_scraper.exporter import ExportBundle
from stock_scraper.http import HttpClient
from stock_scraper.nse_tunnel import fetch_nse_facts_rows, fetch_nse_tunnel_rows
from stock_scraper.screener import scrape_screener_company

NSE_TUNNEL_TO_MAIN_COLUMN = {
    "Sales +": "Profit & Loss | Sales +",
    "Expenses +": "Profit & Loss | Expenses +",
    "Operating Profit": "Profit & Loss | Operating Profit",
    "Profit before tax": "Profit & Loss | Profit before tax",
    "Net Profit +": "Profit & Loss | Net Profit +",
    "EPS in Rs": "Profit & Loss | EPS in Rs",
    "Equity Capital": "Balance Sheet | Equity Capital",
    "Reserves": "Balance Sheet | Reserves",
    "Borrowings": "Balance Sheet | Borrowings +",
    "Trade Payables": "Balance Sheet | Trade Payables",
    "Total Liabilities": "Balance Sheet | Total Liabilities",
    "Fixed Assets": "Balance Sheet | Fixed Assets +",
    "Investments": "Balance Sheet | Investments",
    "Inventories": "Balance Sheet | Inventories",
    "Trade receivables": "Balance Sheet | Trade Receivables",
    "Cash Equivalents": "Balance Sheet | Cash Equivalents",
    "Loans n Advances": "Balance Sheet | Loans N Advances",
    "Total Assets": "Balance Sheet | Total Assets",
    "Cash from Operating Activity": "Cash Flow | Cash from Operating Activity +",
    "Cash from Investing Activity": "Cash Flow | Cash from Investing Activity +",
    "Cash from Financing Activity": "Cash Flow | Cash from Financing Activity +",
    "Free Cash Flow": "Cash Flow | Free Cash Flow",
    "Interest": "Profit & Loss | Interest",
    "Depreciation": "Profit & Loss | Depreciation",
    "Book Value": "Book Value",
    "ROE": "ROE",
    "ROCE": "ROCE",
}


@dataclass(frozen=True)
class ScrapeRequest:
    sources: list[str]
    company_name: str | None = None
    nse_symbol: str | None = None
    bse_code: str | None = None
    sebi_query: str | None = None
    years: int | None = None
    limit: int | None = None


def scrape_sources(request: ScrapeRequest) -> ExportBundle:
    client = HttpClient()
    label = request.company_name or request.nse_symbol or request.bse_code or "company"
    bundle = ExportBundle(label=label)

    screener_symbol = request.nse_symbol or request.bse_code or request.company_name
    if not screener_symbol:
        bundle.errors.append(
            {
                "source": "screener",
                "dataset": "company",
                "error": "Provide an NSE symbol or BSE code for Screener.",
            }
        )
        bundle.datasets["company_snapshot"] = []
        return bundle

    try:
        screener_data = scrape_screener_company(client, screener_symbol)
    except Exception as exc:
        bundle.errors.append({"source": "screener", "dataset": "company", "error": str(exc)})
        bundle.datasets["company_snapshot"] = []
        return bundle

    rows = build_yearwise_rows(screener_data.snapshot, screener_data.year_metrics, set())
    bundle.datasets["company_snapshot"] = [as_export_row(row) for row in rows]
    bundle.datasets["screener_financials"] = screener_data.raw_rows
    return bundle


def build_snapshot_row(
    request: ScrapeRequest,
    nse_quote: dict[str, Any],
    nse_trade: dict[str, Any],
    bse_header: dict[str, Any],
) -> dict[str, Any]:
    high = first_existing(
        nse_quote,
        "priceInfo.weekHighLow.max",
        "priceInfo.intraDayHighLow.max",
    )
    low = first_existing(
        nse_quote,
        "priceInfo.weekHighLow.min",
        "priceInfo.intraDayHighLow.min",
    )
    high_low = ""
    if high not in (None, "") or low not in (None, ""):
        high_low = f"{to_text(high)} / {to_text(low)}".strip(" /")

    company_name = first_existing(nse_quote, "info.companyName", "metadata.companyName") or request.company_name or ""
    row = {
        "company_name": company_name,
        "listing_year": extract_year(
            first_existing(
                nse_quote,
                "info.listingDate",
                "metadata.listingDate",
            )
            or first_existing(bse_header, "Header.ListingDate", "listingDate")
        ),
        "Market Cap": first_existing(
            nse_trade,
            "marketDeptOrderBook.tradeInfo.totalMarketCap",
            "securityWiseDP.totalMarketCap",
        ),
        "Stock P/E": first_existing(nse_quote, "metadata.pdSymbolPe", "metadata.pdSectorPe"),
        "ROCE": first_existing(nse_quote, "metadata.roce", "metadata.ROCE"),
        "Current Price": first_existing(
            nse_quote,
            "priceInfo.lastPrice",
            "priceInfo.close",
            "securityInfo.lastPrice",
            "Header.LTP",
        ),
        "Book Value": first_existing(nse_quote, "metadata.bookValue", "securityInfo.bookValue"),
        "ROE": first_existing(nse_quote, "metadata.roe", "metadata.ROE"),
        "High / Low": high_low,
        "Dividend Yield": first_existing(
            nse_quote,
            "securityInfo.dividendYield",
            "metadata.dividendYield",
            "metadata.divYield",
        ),
        "Face Value": first_existing(nse_quote, "securityInfo.faceValue", "metadata.faceValue"),
        "NSE symbol": request.nse_symbol or first_existing(nse_quote, "info.symbol", "metadata.symbol"),
        "BSE symbol": request.bse_code
        or first_existing(
            bse_header,
            "Scrip Code",
            "ScripCode",
            "Header.ScripCode",
            "Cmpname.EquityScrips",
        ),
        "website if any": first_existing(nse_quote, "info.companyWebsite", "metadata.companyWebsite"),
        "ISIN Number": first_existing(
            nse_quote,
            "info.isin",
            "metadata.isin",
            "securityInfo.isin",
        )
        or first_existing(bse_header, "ISIN", "isin"),
        "source": "nse,bse",
    }
    return row


def merge_year_metrics(target: dict[str, dict[str, str]], incoming: dict[str, dict[str, str]]) -> None:
    for year, metrics in incoming.items():
        target.setdefault(year, {}).update(metrics)


def extract_year(label: Any) -> str:
    text = str(label)
    match = re.search(r"(19\d{2}|20\d{2})", text)
    if match:
        return match.group(1)
    short_period = re.search(r"(?:FY|Mar|Jun|Sep|Dec)[\s-]*(\d{2})(?:[\s/-]*(\d{2}))?", text, flags=re.I)
    if short_period:
        yy1 = int(short_period.group(1))
        yy2 = short_period.group(2)
        yy = int(yy2) if yy2 is not None else yy1
        return str(2000 + yy if yy < 80 else 1900 + yy)
    return ""


def fetch_nse_filing_years(client: HttpClient, nse_symbol: str) -> set[int]:
    years: set[int] = set()
    try:
        payload = client.get_json(
            "https://www.nseindia.com/api/corporates-financial-results",
            params={"index": "equities", "symbol": nse_symbol, "from_date": "01-01-1990", "to_date": "31-12-2099"},
            headers={"Referer": f"https://www.nseindia.com/get-quotes/equity?symbol={nse_symbol}"},
        )
    except Exception:
        return years
    rows = payload if isinstance(payload, list) else payload.get("data", [])
    for row in rows:
        if not isinstance(row, dict):
            continue
        for key in ("toDate", "fromDate", "financialYear", "filingDate", "broadCastDate"):
            year = to_int(extract_year(row.get(key)))
            if year:
                years.add(year)
    return years


def build_yearwise_rows(
    snapshot_row: dict[str, Any],
    year_metrics: dict[str, dict[str, str]],
    filing_years: set[int],
) -> list[dict[str, Any]]:
    listing_year = to_int(snapshot_row.get("listing_year"))
    from datetime import date

    current_year = date.today().year
    parsed_years = sorted({to_int(year) for year in year_metrics.keys() if to_int(year)})
    discovered_years = sorted({year for year in parsed_years + sorted(filing_years) if year})
    start_year = listing_year or (discovered_years[0] if discovered_years else current_year)
    if discovered_years:
        start_year = min(start_year, discovered_years[0])
    end_year = max(current_year, discovered_years[-1] if discovered_years else current_year)

    rows: list[dict[str, Any]] = []
    for year in range(start_year, end_year + 1):
        row = {
            "year": str(year),
            "company_name": snapshot_row.get("company_name", ""),
            "NSE symbol": snapshot_row.get("NSE symbol", ""),
            "BSE symbol": snapshot_row.get("BSE symbol", ""),
            "ISIN Number": snapshot_row.get("ISIN Number", ""),
            "website if any": snapshot_row.get("website if any", ""),
            "listing_year": str(listing_year or ""),
            "Market Cap": snapshot_row.get("Market Cap", "") if year == end_year else "",
            "Stock P/E": snapshot_row.get("Stock P/E", "") if year == end_year else "",
            "ROCE": snapshot_row.get("ROCE", "") if year == end_year else "",
            "Current Price": snapshot_row.get("Current Price", "") if year == end_year else "",
            "Book Value": snapshot_row.get("Book Value", "") if year == end_year else "",
            "ROE": snapshot_row.get("ROE", "") if year == end_year else "",
            "High / Low": snapshot_row.get("High / Low", "") if year == end_year else "",
            "Dividend Yield": snapshot_row.get("Dividend Yield", "") if year == end_year else "",
            "Face Value": snapshot_row.get("Face Value", "") if year == end_year else "",
            "NSE Filing Available": "1" if year in filing_years else "",
            "source": snapshot_row.get("source", "screener"),
        }
        tunnel_filled = False
        for column, value in year_metrics.get(str(year), {}).items():
            if row.get(column) not in (None, ""):
                continue
            row[column] = value
            tunnel_filled = True
        if tunnel_filled:
            row["source"] = snapshot_row.get("source", "screener")
        rows.append(row)
    return rows


def to_int(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(str(value))
    except ValueError:
        return None


def as_export_row(row: dict[str, Any]) -> dict[str, Any]:
    return row


def build_nse_tunnel_year_metrics(tunnel_rows: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    metrics_by_year: dict[str, dict[str, str]] = {}
    for row in tunnel_rows:
        if str(row.get("parse_status") or "").lower() != "parsed":
            continue
        metric = str(row.get("metric") or "").strip()
        year = str(row.get("year") or "").strip()
        value = str(row.get("value") or "").strip()
        if not year or not value:
            continue
        metrics_by_year.setdefault(year, {})
        metrics_by_year[year].setdefault(f"NSE Tunnel | {metric}", value)
        mapped_column = NSE_TUNNEL_TO_MAIN_COLUMN.get(metric)
        if mapped_column:
            metrics_by_year[year].setdefault(mapped_column, value)
    return metrics_by_year


def parse_bse_tab_year_metrics(payload: dict[str, Any]) -> dict[str, dict[str, str]]:
    if not payload:
        return {}
    year_metrics: dict[str, dict[str, str]] = {}
    col_map = {"v1": payload.get("col2"), "v2": payload.get("col3"), "v3": payload.get("col4")}
    parsed_rows = split_bse_tab_rows(payload.get("resultinCr", ""))
    metric_map = {
        "Revenue": "Profit & Loss | Sales +",
        "Net Profit": "Profit & Loss | Net Profit +",
        "EPS": "Profit & Loss | EPS in Rs",
        "Cash EPS": "Profit & Loss | Cash EPS",
        "OPM %": "Profit & Loss | OPM %",
        "NPM %": "Profit & Loss | NPM %",
    }
    for item in parsed_rows:
        metric_name = str(item.get("title") or "").strip()
        mapped = metric_map.get(metric_name)
        if not mapped:
            continue
        for value_key, period in col_map.items():
            year = extract_year(period)
            value = str(item.get(value_key) or "").strip()
            if not year or not value:
                continue
            year_metrics.setdefault(year, {})
            year_metrics[year].setdefault(mapped, value)
    return year_metrics


def split_bse_tab_rows(value: Any) -> list[dict[str, str]]:
    if isinstance(value, list):
        rows: list[dict[str, str]] = []
        for item in value:
            if isinstance(item, dict):
                rows.append({str(k): str(v) for k, v in item.items()})
        return rows
    if isinstance(value, dict):
        return [{str(k): str(v) for k, v in value.items()}]
    if not isinstance(value, str):
        return []
    rows: list[dict[str, str]] = []
    for chunk in value.split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        parts = [part.strip() for part in chunk.strip("{} ").split(",")]
        row: dict[str, str] = {}
        for part in parts:
            if ": " not in part:
                continue
            key, raw_value = part.split(": ", 1)
            row[key.strip("'")] = raw_value.strip("'")
        if row:
            rows.append(row)
    return rows


def first_existing(data: dict[str, Any], *paths: str) -> Any:
    for path in paths:
        value = get_path(data, path)
        if value not in (None, ""):
            return value
    return None


def get_path(data: dict[str, Any], path: str) -> Any:
    current: Any = data
    for part in path.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
        if current is None:
            return None
    return current


def to_text(value: Any) -> str:
    return "" if value is None else str(value).strip()

