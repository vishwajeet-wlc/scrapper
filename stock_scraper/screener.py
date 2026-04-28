from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from bs4 import BeautifulSoup, Tag

from stock_scraper.http import HttpClient


SCREENER_BASE_URL = "https://www.screener.in"

SECTION_IDS = [
    "peers",
    "quarters",
    "profit-loss",
    "balance-sheet",
    "cash-flow",
    "ratios",
    "insights",
    "shareholding",
]

SECTION_NAMES = {
    "peers": "Peer comparison",
    "quarters": "Quarterly Results",
    "profit-loss": "Profit & Loss",
    "balance-sheet": "Balance Sheet",
    "cash-flow": "Cash Flow",
    "ratios": "Ratios",
    "insights": "Insights",
    "shareholding": "Shareholding Pattern",
}

ANNUAL_COLUMN_MAP = {
    ("profit-loss", "Sales"): "Profit & Loss | Sales +",
    ("profit-loss", "Expenses"): "Profit & Loss | Expenses +",
    ("profit-loss", "Operating Profit"): "Profit & Loss | Operating Profit",
    ("profit-loss", "OPM %"): "Profit & Loss | OPM %",
    ("profit-loss", "Other Income"): "Profit & Loss | Other Income +",
    ("profit-loss", "Interest"): "Profit & Loss | Interest",
    ("profit-loss", "Depreciation"): "Profit & Loss | Depreciation",
    ("profit-loss", "Profit before tax"): "Profit & Loss | Profit before tax",
    ("profit-loss", "Tax %"): "Profit & Loss | Tax %",
    ("profit-loss", "Net Profit"): "Profit & Loss | Net Profit +",
    ("profit-loss", "EPS in Rs"): "Profit & Loss | EPS in Rs",
    ("profit-loss", "Dividend Payout %"): "Profit & Loss | Dividend Payout %",
    ("balance-sheet", "Equity Capital"): "Balance Sheet | Equity Capital",
    ("balance-sheet", "Reserves"): "Balance Sheet | Reserves",
    ("balance-sheet", "Borrowings"): "Balance Sheet | Borrowings +",
    ("balance-sheet", "Trade Payables"): "Balance Sheet | Trade Payables",
    ("balance-sheet", "Other Liabilities"): "Balance Sheet | Other Liabilities +",
    ("balance-sheet", "Total Liabilities"): "Balance Sheet | Total Liabilities",
    ("balance-sheet", "Fixed Assets"): "Balance Sheet | Fixed Assets +",
    ("balance-sheet", "CWIP"): "Balance Sheet | CWIP",
    ("balance-sheet", "Investments"): "Balance Sheet | Investments",
    ("balance-sheet", "Other Assets"): "Balance Sheet | Other Assets +",
    ("balance-sheet", "Inventories"): "Balance Sheet | Inventories",
    ("balance-sheet", "Trade receivables"): "Balance Sheet | Trade Receivables",
    ("balance-sheet", "Cash Equivalents"): "Balance Sheet | Cash Equivalents",
    ("balance-sheet", "Loans n Advances"): "Balance Sheet | Loans N Advances",
    ("balance-sheet", "Total Assets"): "Balance Sheet | Total Assets",
    ("cash-flow", "Cash from Operating Activity"): "Cash Flow | Cash from Operating Activity +",
    ("cash-flow", "Cash from Investing Activity"): "Cash Flow | Cash from Investing Activity +",
    ("cash-flow", "Cash from Financing Activity"): "Cash Flow | Cash from Financing Activity +",
    ("cash-flow", "Net Cash Flow"): "Cash Flow | Net Cash Flow",
}


@dataclass
class ScreenerData:
    snapshot: dict[str, Any]
    annual_metrics: dict[str, dict[str, str]] = field(default_factory=dict)
    table_rows: list[dict[str, str]] = field(default_factory=list)
    ratio_rows: list[dict[str, str]] = field(default_factory=list)


def scrape_screener_company(client: HttpClient, symbol: str) -> ScreenerData:
    company_id = symbol.strip().upper()
    url = f"{SCREENER_BASE_URL}/company/{quote(company_id)}/"
    html = client.get_text(url, headers={"Referer": SCREENER_BASE_URL})
    peers_html = ""
    warehouse_id = parse_warehouse_id(html)
    if warehouse_id:
        try:
            peers_html = client.get_text(
                f"{SCREENER_BASE_URL}/api/company/{warehouse_id}/peers/",
                headers={"Referer": url},
                retries=1,
            )
        except Exception:
            peers_html = ""
    return parse_screener_html(html, symbol=company_id, url=url, peers_html=peers_html)


def parse_screener_html(html: str, symbol: str, url: str = "", peers_html: str = "") -> ScreenerData:
    soup = BeautifulSoup(html, "lxml")
    page_text = soup.get_text(" ", strip=True)
    ratios = parse_top_ratios(soup)
    nse_symbol, bse_symbol = parse_exchange_symbols(page_text)
    company_name = parse_company_name(soup) or symbol.upper()

    high, low = split_high_low(ratios.get("High / Low"))
    snapshot = {
        "company_name": company_name,
        "listing_year": "",
        "Market Cap": clean_ratio_value(ratios.get("Market Cap")),
        "Stock P/E": clean_ratio_value(ratios.get("Stock P/E")),
        "ROCE": clean_ratio_value(ratios.get("ROCE")),
        "Current Price": clean_ratio_value(ratios.get("Current Price")),
        "Book Value": clean_ratio_value(ratios.get("Book Value")),
        "ROE": clean_ratio_value(ratios.get("ROE")),
        "High / Low": f"{high} / {low}".strip(" /"),
        "Dividend Yield": clean_ratio_value(ratios.get("Dividend Yield")),
        "Face Value": clean_ratio_value(ratios.get("Face Value")),
        "NSE symbol": nse_symbol or symbol.upper(),
        "BSE symbol": bse_symbol,
        "website if any": parse_website(soup),
        "ISIN Number": parse_isin(page_text),
        "source": "screener",
        "screener_url": url,
    }

    context = {
        "company_name": company_name,
        "nse_symbol": snapshot["NSE symbol"],
        "bse_symbol": snapshot["BSE symbol"],
        "screener_url": url,
    }
    table_rows = parse_all_tables(soup, context, peers_html=peers_html)
    annual_metrics = build_annual_metrics(table_rows)
    ratio_rows = [
        {
            **context,
            "metric": key,
            "value": clean_ratio_value(value),
            "source": "screener",
        }
        for key, value in ratios.items()
    ]
    return ScreenerData(
        snapshot=snapshot,
        annual_metrics=annual_metrics,
        table_rows=table_rows,
        ratio_rows=ratio_rows,
    )


def parse_all_tables(soup: BeautifulSoup, context: dict[str, str], peers_html: str = "") -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    if peers_html:
        peers_soup = BeautifulSoup(peers_html, "lxml")
        for table_index, table in enumerate(peers_soup.select("table"), start=1):
            headers, body_rows = extract_table_headers_and_rows(table)
            if headers and body_rows:
                rows.extend(parse_wide_table("peers", table_index, headers, body_rows, context))
    for section_id in SECTION_IDS:
        section = soup.select_one(f"section#{section_id}")
        if section is None:
            continue
        tables = section.select("table")
        for table_index, table in enumerate(tables, start=1):
            headers, body_rows = extract_table_headers_and_rows(table)
            if not headers or not body_rows:
                continue
            if is_period_table(headers):
                rows.extend(parse_period_table(section_id, table_index, headers, body_rows, context))
            else:
                rows.extend(parse_wide_table(section_id, table_index, headers, body_rows, context))
    return rows


def extract_table_headers_and_rows(table: Tag) -> tuple[list[str], list[Tag]]:
    headers = [normalize_space(cell.get_text(" ", strip=True)) for cell in table.select("thead th")]
    body_rows = table.select("tbody tr")
    if headers:
        return headers, body_rows

    all_rows = table.select("tr")
    if not all_rows:
        return [], []
    first_cells = all_rows[0].select("th, td")
    if any(cell.name == "th" for cell in first_cells):
        headers = [normalize_space(cell.get_text(" ", strip=True)) for cell in first_cells]
        return headers, all_rows[1:]
    return [], body_rows or all_rows


def parse_period_table(
    section_id: str,
    table_index: int,
    headers: list[str],
    body_rows: list[Tag],
    context: dict[str, str],
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    periods = headers[1:]
    for source_row_index, row in enumerate(body_rows, start=1):
        cells = [normalize_space(cell.get_text(" ", strip=True)) for cell in row.select("td, th")]
        if len(cells) < 2:
            continue
        metric = normalize_metric(cells[0])
        for index, value in enumerate(cells[1:]):
            period = periods[index] if index < len(periods) else ""
            if not period or value == "":
                continue
            rows.append(
                {
                    **context,
                    "section": section_id,
                    "section_name": SECTION_NAMES.get(section_id, section_id),
                    "table_index": str(table_index),
                    "row_index": str(source_row_index),
                    "metric": metric,
                    "period": period,
                    "year": extract_year(period),
                    "value": value,
                    "source": "screener",
                }
            )
    return rows


def parse_wide_table(
    section_id: str,
    table_index: int,
    headers: list[str],
    body_rows: list[Tag],
    context: dict[str, str],
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for source_row_index, row in enumerate(body_rows, start=1):
        cells = [normalize_space(cell.get_text(" ", strip=True)) for cell in row.select("td, th")]
        if not any(cells):
            continue
        output = {
            **context,
            "section": section_id,
            "section_name": SECTION_NAMES.get(section_id, section_id),
            "table_index": str(table_index),
            "row_index": str(source_row_index),
            "source": "screener",
        }
        for index, value in enumerate(cells):
            header = headers[index] if index < len(headers) and headers[index] else f"column_{index + 1}"
            output[normalize_header(header)] = value
        rows.append(output)
    return rows


def build_annual_metrics(table_rows: list[dict[str, str]]) -> dict[str, dict[str, str]]:
    metrics_by_year: dict[str, dict[str, str]] = {}
    for row in table_rows:
        section = row.get("section", "")
        metric = row.get("metric", "")
        year = row.get("year", "")
        value = row.get("value", "")
        mapped_column = ANNUAL_COLUMN_MAP.get((section, metric))
        if section not in {"profit-loss", "balance-sheet", "cash-flow"}:
            continue
        if not mapped_column or not year or value in ("", "-"):
            continue
        metrics_by_year.setdefault(year, {})[mapped_column] = value
    return metrics_by_year


def parse_top_ratios(soup: BeautifulSoup) -> dict[str, str]:
    ratios: dict[str, str] = {}
    top_ratios = soup.select_one("#top-ratios") or soup.select_one(".top-ratios")
    if not top_ratios:
        return ratios
    for item in top_ratios.select("li"):
        spans = [span.get_text(" ", strip=True) for span in item.select("span")]
        spans = [normalize_space(value).strip(":") for value in spans if normalize_space(value)]
        if len(spans) >= 2:
            ratios[spans[0]] = spans[1]
            continue
        text = normalize_space(item.get_text(" ", strip=True))
        match = re.match(r"(.+?)\s+([₹Rs.\d,./% -]+)$", text)
        if match:
            ratios[match.group(1).strip(": ")] = match.group(2).strip()
    return ratios


def parse_warehouse_id(html: str) -> str:
    match = re.search(r'data-warehouse-id="([^"]+)"', html)
    return match.group(1) if match else ""


def is_period_table(headers: list[str]) -> bool:
    return len(headers) > 1 and sum(1 for header in headers[1:] if extract_year(header)) >= 2


def parse_company_name(soup: BeautifulSoup) -> str:
    heading = soup.select_one("h1")
    if not heading:
        return ""
    return normalize_space(heading.get_text(" ", strip=True))


def parse_website(soup: BeautifulSoup) -> str:
    for link in soup.select("a[href]"):
        href = link.get("href", "").strip()
        text = normalize_space(link.get_text(" ", strip=True)).lower()
        if href.startswith("http") and ("website" in text or "http" not in href.lower()):
            if "screener.in" not in href:
                return href
    return ""


def parse_exchange_symbols(text: str) -> tuple[str, str]:
    nse = regex_group(r"\bNSE\s*:\s*([A-Z0-9&.-]+)", text)
    bse = regex_group(r"\bBSE\s*:\s*(\d+)", text)
    return nse, bse


def parse_isin(text: str) -> str:
    return regex_group(r"\bINE[A-Z0-9]{9}\b", text)


def split_high_low(value: str | None) -> tuple[str, str]:
    text = clean_ratio_value(value)
    if not text:
        return "", ""
    parts = re.split(r"\s*/\s*", text, maxsplit=1)
    if len(parts) == 2:
        return parts[0], parts[1]
    return text, ""


def clean_ratio_value(value: str | None) -> str:
    if not value:
        return ""
    text = normalize_space(value)
    text = text.replace("₹", "").replace("Rs.", "").replace("Rs", "")
    return normalize_space(text)


def extract_year(value: str) -> str:
    match = re.search(r"(19\d{2}|20\d{2})", value)
    return match.group(1) if match else ""


def normalize_metric(value: str) -> str:
    return normalize_space(value).rstrip("+").strip()


def normalize_header(value: str) -> str:
    value = normalize_space(value).lower()
    value = re.sub(r"[^a-z0-9]+", "_", value)
    return value.strip("_") or "column"


def regex_group(pattern: str, text: str) -> str:
    match = re.search(pattern, text)
    return match.group(1).strip() if match else ""


def normalize_space(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()
