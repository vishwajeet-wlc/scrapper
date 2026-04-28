from __future__ import annotations

from dataclasses import dataclass
import html as html_lib
import re
from typing import Any

from stock_scraper.exporter import ExportBundle
from stock_scraper.http import HttpClient


SNAPSHOT_FIELDS = [
    "Market Cap",
    "Stock P/E",
    "ROCE",
    "Current Price",
    "Book Value",
    "ROE",
    "High / Low",
    "Dividend Yield",
    "Face Value",
    "NSE symbol",
    "BSE symbol",
    "website if any",
    "ISIN Number",
]

PROFIT_LOSS_METRICS = [
    "Sales +",
    "Expenses +",
    "Operating Profit",
    "OPM %",
    "Other Income +",
    "Interest",
    "Depreciation",
    "Profit before tax",
    "Tax %",
    "Net Profit +",
    "EPS in Rs",
    "Dividend Payout %",
]

BALANCE_SHEET_METRICS = [
    "Equity Capital",
    "Reserves",
    "Borrowings +",
    "Other Liabilities +",
    "Total Liabilities",
    "Fixed Assets +",
    "CWIP",
    "Investments",
    "Other Assets +",
    "Total Assets",
]

CASH_FLOW_METRICS = [
    "Cash from Operating Activity +",
    "Cash from Investing Activity +",
    "Cash from Financing Activity +",
    "Net Cash Flow",
    "Free Cash Flow",
    "CFO/OP",
]

RATIO_METRICS = [
    "Debtor Days",
    "Inventory Days",
    "Days Payable",
    "Cash Conversion Cycle",
    "Working Capital Days",
    "ROCE %",
]

STATEMENT_SECTIONS = {
    "profit-loss": PROFIT_LOSS_METRICS,
    "balance-sheet": BALANCE_SHEET_METRICS,
    "cash-flow": CASH_FLOW_METRICS,
    "ratios": RATIO_METRICS,
}

ALL_STATEMENT_METRICS = [
    *PROFIT_LOSS_METRICS,
    *BALANCE_SHEET_METRICS,
    *CASH_FLOW_METRICS,
    *RATIO_METRICS,
]

EXPORT_FIELDS = [
    "year",
    "company_name",
    "NSE symbol",
    "BSE symbol",
    "ISIN Number",
    "website if any",
    "listing_year",
    "Market Cap",
    "Stock P/E",
    "ROCE",
    "Current Price",
    "Book Value",
    "ROE",
    "High / Low",
    "Dividend Yield",
    "Face Value",
    "Sales +",
    "Expenses +",
    "Operating Profit",
    "OPM %",
    "Other Income +",
    "Interest",
    "Depreciation",
    "Profit before tax",
    "Tax %",
    "Net Profit +",
    "EPS in Rs",
    "Dividend Payout %",
    "Equity Capital",
    "Reserves",
    "Borrowings +",
    "Other Liabilities +",
    "Total Liabilities",
    "Fixed Assets +",
    "CWIP",
    "Investments",
    "Other Assets +",
    "Total Assets",
    "Cash from Operating Activity +",
    "Cash from Investing Activity +",
    "Cash from Financing Activity +",
    "Net Cash Flow",
    "Free Cash Flow",
    "CFO/OP",
    "Debtor Days",
    "Inventory Days",
    "Days Payable",
    "Cash Conversion Cycle",
    "Working Capital Days",
    "ROCE %",
    "source",
]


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

    nse_quote: dict[str, Any] = {}
    nse_trade: dict[str, Any] = {}
    bse_header: dict[str, Any] = {}

    if request.nse_symbol:
        try:
            client.get_text("https://www.nseindia.com", headers={"Referer": "https://www.nseindia.com/"}, retries=1)
        except Exception:
            # NSE cookie bootstrap can fail intermittently; try API calls anyway.
            pass
        try:
            nse_quote = client.get_json(
                "https://www.nseindia.com/api/quote-equity",
                params={"symbol": request.nse_symbol},
                headers={"Referer": f"https://www.nseindia.com/get-quotes/equity?symbol={request.nse_symbol}"},
            )
        except Exception as exc:
            bundle.errors.append({"source": "nse", "dataset": "quote", "error": str(exc)})
        try:
            nse_trade = client.get_json(
                "https://www.nseindia.com/api/quote-equity",
                params={"symbol": request.nse_symbol, "section": "trade_info"},
                headers={"Referer": f"https://www.nseindia.com/get-quotes/equity?symbol={request.nse_symbol}"},
            )
        except Exception as exc:
            bundle.errors.append({"source": "nse", "dataset": "trade_info", "error": str(exc)})

    if request.bse_code:
        try:
            bse_header = client.get_json(
                "https://api.bseindia.com/BseIndiaAPI/api/getScripHeaderData/w",
                params={"Debtflag": "", "scripcode": request.bse_code, "seriesid": ""},
                headers={"Referer": "https://www.bseindia.com/", "Origin": "https://www.bseindia.com"},
            )
        except Exception as exc:
            bundle.errors.append({"source": "bse", "dataset": "security_header", "error": str(exc)})

    snapshot_row = build_snapshot_row(request, nse_quote, nse_trade, bse_header)
    statement_rows = fetch_statement_rows(request, client)
    rows = build_yearwise_rows(snapshot_row, statement_rows)
    bundle.datasets["company_snapshot"] = [as_export_row(row) for row in rows]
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
        "source": "nse,bse,screener",
    }
    return row


def fetch_statement_rows(request: ScrapeRequest, client: HttpClient) -> list[dict[str, Any]]:
    symbol = request.nse_symbol
    if not symbol:
        return []
    url = f"https://www.screener.in/company/{symbol}/consolidated/"
    try:
        html = client.get_text(url, headers={"Referer": "https://www.screener.in/"}, retries=1)
    except Exception:
        return []
    rows: list[dict[str, Any]] = []
    for section_id, metrics in STATEMENT_SECTIONS.items():
        rows.extend(parse_statement_section(html, section_id, metrics))
    return rows


def parse_statement_section(html: str, section_id: str, metrics: list[str]) -> list[dict[str, Any]]:
    section_match = re.search(rf'<section[^>]*id="{re.escape(section_id)}"[\s\S]*?</section>', html)
    if not section_match:
        return []
    section = section_match.group(0)
    text = re.sub(r"<[^>]+>", "\n", section)
    text = html_lib.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    lines = [line for line in lines if line]
    lines = merge_plus_tokens(lines)

    year_start = next((i for i, line in enumerate(lines) if looks_like_period(line)), -1)
    if year_start == -1:
        return []
    year_end = year_start
    while year_end < len(lines) and looks_like_period(lines[year_end]):
        year_end += 1
    periods = lines[year_start:year_end]
    years = [extract_year(period) for period in periods]
    data_lines = lines[year_end:]

    rows: list[dict[str, Any]] = []
    index = 0
    while index < len(data_lines):
        metric = data_lines[index]
        if metric not in metrics:
            index += 1
            continue
        values = data_lines[index + 1 : index + 1 + len(periods)]
        for year, value in zip(years, values):
            if not year or value in {"", "-"}:
                continue
            rows.append({"metric": metric, "year": year, "value": value})
        index += 1 + len(periods)
    return rows


def looks_like_period(value: str) -> bool:
    return bool(re.match(r"^[A-Za-z]{3}\s+\d{4}$", value))


def merge_plus_tokens(lines: list[str]) -> list[str]:
    merged: list[str] = []
    for line in lines:
        if line == "+" and merged:
            merged[-1] = f"{merged[-1]} +"
        else:
            merged.append(line)
    return merged


def extract_year(label: Any) -> str:
    text = str(label)
    match = re.search(r"(19\d{2}|20\d{2})", text)
    if match:
        return match.group(1)
    return ""


def build_yearwise_rows(snapshot_row: dict[str, Any], statement_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    listing_year = to_int(snapshot_row.get("listing_year"))
    from datetime import date

    current_year = date.today().year
    parsed_years = sorted({to_int(row.get("year")) for row in statement_rows if to_int(row.get("year"))})
    start_year = listing_year or (parsed_years[0] if parsed_years else current_year)
    end_year = max(current_year, parsed_years[-1] if parsed_years else current_year)

    by_year_metric: dict[tuple[int, str], str] = {}
    for row in statement_rows:
        year = to_int(row.get("year"))
        metric = str(row.get("metric") or "").strip()
        value = str(row.get("value") or "").strip()
        if year and metric:
            by_year_metric[(year, metric)] = value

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
            "source": "nse,bse,screener",
        }
        for metric in ALL_STATEMENT_METRICS:
            row[metric] = by_year_metric.get((year, metric), "")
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
    return {field: row.get(field, "") for field in EXPORT_FIELDS}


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
