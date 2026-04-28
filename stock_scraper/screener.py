from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from bs4 import BeautifulSoup

from stock_scraper.http import HttpClient


SCREENER_BASE_URL = "https://www.screener.in"

PROFIT_LOSS_ROWS = {
    "Sales": "Profit & Loss | Sales +",
    "Expenses": "Profit & Loss | Expenses +",
    "Operating Profit": "Profit & Loss | Operating Profit",
    "OPM %": "Profit & Loss | OPM %",
    "Other Income": "Profit & Loss | Other Income +",
    "Interest": "Profit & Loss | Interest",
    "Depreciation": "Profit & Loss | Depreciation",
    "Profit before tax": "Profit & Loss | Profit before tax",
    "Tax %": "Profit & Loss | Tax %",
    "Net Profit": "Profit & Loss | Net Profit +",
    "EPS in Rs": "Profit & Loss | EPS in Rs",
}

BALANCE_SHEET_ROWS = {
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
}

CASH_FLOW_ROWS = {
    "Cash from Operating Activity": "Cash Flow | Cash from Operating Activity +",
    "Cash from Investing Activity": "Cash Flow | Cash from Investing Activity +",
    "Cash from Financing Activity": "Cash Flow | Cash from Financing Activity +",
    "Net Cash Flow": "Cash Flow | Net Cash Flow",
}


@dataclass
class ScreenerData:
    snapshot: dict[str, Any]
    year_metrics: dict[str, dict[str, str]] = field(default_factory=dict)
    raw_rows: list[dict[str, str]] = field(default_factory=list)


def scrape_screener_company(client: HttpClient, symbol: str) -> ScreenerData:
    url = f"{SCREENER_BASE_URL}/company/{quote(symbol.strip().upper())}/"
    html = client.get_text(url, headers={"Referer": SCREENER_BASE_URL})
    return parse_screener_html(html, symbol=symbol, url=url)


def parse_screener_html(html: str, symbol: str, url: str = "") -> ScreenerData:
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

    year_metrics: dict[str, dict[str, str]] = {}
    raw_rows: list[dict[str, str]] = []
    parse_statement_table(soup, "profit-loss", PROFIT_LOSS_ROWS, year_metrics, raw_rows)
    parse_statement_table(soup, "balance-sheet", BALANCE_SHEET_ROWS, year_metrics, raw_rows)
    parse_statement_table(soup, "cash-flow", CASH_FLOW_ROWS, year_metrics, raw_rows)
    return ScreenerData(snapshot=snapshot, year_metrics=year_metrics, raw_rows=raw_rows)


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


def parse_statement_table(
    soup: BeautifulSoup,
    section_id: str,
    row_map: dict[str, str],
    year_metrics: dict[str, dict[str, str]],
    raw_rows: list[dict[str, str]],
) -> None:
    section = soup.select_one(f"section#{section_id}") or soup.select_one(f"#{section_id}")
    table = section.select_one("table") if section else None
    if table is None:
        return
    headers = [normalize_space(cell.get_text(" ", strip=True)) for cell in table.select("thead th")]
    years = [extract_year(header) for header in headers[1:]]
    for row in table.select("tbody tr"):
        cells = [normalize_space(cell.get_text(" ", strip=True)) for cell in row.select("td, th")]
        if len(cells) < 2:
            continue
        screener_metric = normalize_metric(cells[0])
        mapped_metric = row_map.get(screener_metric)
        for index, value in enumerate(cells[1:]):
            year = years[index] if index < len(years) else ""
            if not year or value in ("", "-"):
                continue
            raw_rows.append(
                {
                    "year": year,
                    "screener_section": section_id,
                    "metric": screener_metric,
                    "value": value,
                    "source": "screener",
                }
            )
            if mapped_metric:
                year_metrics.setdefault(year, {})[mapped_metric] = value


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
    value = normalize_space(value).rstrip("+")
    return normalize_space(value)


def regex_group(pattern: str, text: str) -> str:
    match = re.search(pattern, text)
    return match.group(1).strip() if match else ""


def normalize_space(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()
