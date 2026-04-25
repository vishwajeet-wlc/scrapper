from __future__ import annotations

import csv
import ast
import re
from pathlib import Path
from typing import Any

from stock_scraper.consolidate import build_context, document_url_from_row, first_existing_value
from stock_scraper.exporter import ExportBundle


TABLE_FIELDS = {
    "companies.csv": [
        "company_name",
        "nse_symbol",
        "bse_code",
        "isin",
        "listing_date",
        "sector",
        "industry",
        "basic_industry",
        "current_price",
        "market_cap",
        "stock_pe",
        "sector_pe",
        "face_value",
        "issued_shares",
        "year",
        "source",
    ],
    "announcements.csv": [
        "company_name",
        "nse_symbol",
        "bse_code",
        "isin",
        "year",
        "date",
        "category",
        "title",
        "document_url",
        "source",
    ],
    "documents.csv": [
        "company_name",
        "nse_symbol",
        "bse_code",
        "isin",
        "year",
        "period",
        "document_type",
        "title",
        "document_url",
        "source",
    ],
    "peer_companies.csv": [
        "company_name",
        "nse_symbol",
        "bse_code",
        "isin",
        "sector",
        "industry",
        "year",
        "cmp",
        "stock_pe",
        "market_cap",
        "dividend_yield",
        "roce",
        "roe",
        "source",
    ],
    "financial_statements.csv": [
        "company_name",
        "nse_symbol",
        "bse_code",
        "isin",
        "year",
        "period",
        "statement_type",
        "line_item",
        "value",
        "unit",
        "source",
    ],
    "profit_loss.csv": [
        "company_name",
        "nse_symbol",
        "bse_code",
        "isin",
        "year",
        "period",
        "revenue",
        "net_profit",
        "eps",
        "cash_eps",
        "opm_percent",
        "npm_percent",
        "unit",
        "source",
    ],
    "shareholding_pattern.csv": [
        "company_name",
        "nse_symbol",
        "bse_code",
        "isin",
        "year",
        "period",
        "public_percent",
        "promoter_percent",
        "employee_trusts",
        "xbrl_url",
        "source",
    ],
    "data_coverage.csv": [
        "company_name",
        "nse_symbol",
        "bse_code",
        "isin",
        "listing_date",
        "table_name",
        "row_count",
        "earliest_year",
        "latest_year",
        "coverage_type",
        "source",
        "notes",
    ],
}


def write_relational_tables(bundle: ExportBundle, folder: Path, append: bool = False) -> None:
    rows_by_table = relational_rows(bundle)
    for filename, rows in rows_by_table.items():
        write_table(folder / filename, TABLE_FIELDS[filename], rows, append=append)


def relational_rows(bundle: ExportBundle) -> dict[str, list[dict[str, Any]]]:
    context = build_context(bundle)
    return {
        "companies.csv": company_rows(bundle, context),
        "announcements.csv": announcement_rows(bundle, context),
        "documents.csv": document_rows(bundle, context),
        "peer_companies.csv": peer_rows(bundle, context),
        "financial_statements.csv": financial_statement_rows(bundle, context),
        "profit_loss.csv": profit_loss_rows(bundle, context),
        "shareholding_pattern.csv": shareholding_rows(bundle, context),
        "data_coverage.csv": coverage_rows(bundle, context),
    }


def company_rows(bundle: ExportBundle, context: dict[str, Any]) -> list[dict[str, Any]]:
    quote = first_row(bundle.datasets.get("nse_quote", []))
    trade = first_row(bundle.datasets.get("nse_trade_info", []))
    bse_header = first_row(bundle.datasets.get("bse_security_header", []))
    year = extract_year(first_existing_value(quote, "metadata.lastUpdateTime"))
    return [
        with_context(
            context,
            {
                "listing_date": first_existing_value(quote, "info.listingDate", "metadata.listingDate"),
                "basic_industry": first_existing_value(quote, "industryInfo.basicIndustry"),
                "current_price": number(first_existing_value(quote, "priceInfo.lastPrice"))
                or number(first_existing_value(bse_header, "Header.LTP", "CurrRate.LTP")),
                "market_cap": number(first_existing_value(trade, "marketDeptOrderBook.tradeInfo.totalMarketCap")),
                "stock_pe": number(first_existing_value(quote, "metadata.pdSymbolPe")),
                "sector_pe": number(first_existing_value(quote, "metadata.pdSectorPe")),
                "face_value": number(first_existing_value(quote, "securityInfo.faceValue")),
                "issued_shares": number(first_existing_value(quote, "securityInfo.issuedSize")),
                "year": year,
                "source": "nse_quote,nse_trade_info",
            },
        )
    ]


def announcement_rows(bundle: ExportBundle, context: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for source, dataset in (("nse", "nse_announcements"), ("bse", "bse_announcements")):
        for row in bundle.datasets.get(dataset, []):
            date = first_existing_value(row, "sort_date", "an_dt", "NEWS_DT", "date")
            rows.append(
                with_context(
                    context,
                    {
                        "year": extract_year(date),
                        "date": date,
                        "category": first_existing_value(row, "desc", "CATEGORYNAME", "category"),
                        "title": first_existing_value(row, "attchmntText", "HEADLINE", "title"),
                        "document_url": document_url_from_row(row),
                        "source": source,
                    },
                )
            )
    return rows


def document_rows(bundle: ExportBundle, context: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    mappings = [
        ("annual_report", "nse_annual_reports", "fileName", "fromYr", "nse"),
        ("shareholding_xbrl", "nse_shareholding_pattern", "xbrl", "date", "nse"),
        ("announcement", "nse_announcements", "attchmntFile", "sort_date", "nse"),
        ("financial_result_announcement", "bse_financial_result_announcements", "ATTACHMENTNAME", "NEWS_DT", "bse"),
        ("annual_report_announcement", "bse_annual_report_announcements", "ATTACHMENTNAME", "NEWS_DT", "bse"),
    ]
    for document_type, dataset, url_field, period_field, source in mappings:
        for row in bundle.datasets.get(dataset, []):
            url = first_existing_value(row, url_field, url_field.lower())
            if not url:
                continue
            period = first_existing_value(row, period_field, "date", "fromYr", "toYr")
            rows.append(
                with_context(
                    context,
                    {
                        "year": extract_year(period),
                        "period": period,
                        "document_type": document_type,
                        "title": first_existing_value(row, "attchmntText", "HEADLINE", "desc", "fromYr"),
                        "document_url": normalize_document_url(str(url), source),
                        "source": source,
                    },
                )
            )
    return rows


def peer_rows(bundle: ExportBundle, context: dict[str, Any]) -> list[dict[str, Any]]:
    quote = first_row(bundle.datasets.get("nse_quote", []))
    trade = first_row(bundle.datasets.get("nse_trade_info", []))
    bse_header = first_row(bundle.datasets.get("bse_security_header", []))
    return [
        with_context(
            context,
            {
                "year": extract_year(first_existing_value(quote, "metadata.lastUpdateTime")),
                "cmp": number(first_existing_value(quote, "priceInfo.lastPrice"))
                or number(first_existing_value(bse_header, "Header.LTP", "CurrRate.LTP")),
                "stock_pe": number(first_existing_value(quote, "metadata.pdSymbolPe")),
                "market_cap": number(first_existing_value(trade, "marketDeptOrderBook.tradeInfo.totalMarketCap")),
                "dividend_yield": None,
                "roce": None,
                "roe": None,
                "source": "nse_quote,nse_trade_info",
            },
        )
    ]


def financial_statement_rows(bundle: ExportBundle, context: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for row in bundle.datasets.get("parsed_financial_statements", []):
        rows.append(
            with_context(
                context,
                {
                    "year": extract_year(row.get("period")),
                    "period": row.get("period"),
                    "statement_type": row.get("statement_type"),
                    "line_item": row.get("line_item"),
                    "value": number(row.get("value")),
                    "unit": row.get("unit") or "reported",
                    "source": row.get("source") or "parsed_financial_statements",
                },
            )
        )

    tab = first_row(bundle.datasets.get("bse_tab_results", []))
    periods = bse_periods(tab)
    for source_key, unit in (("resultinCr", "Rs Cr"),):
        values = tab.get(source_key)
        if not isinstance(values, str):
            continue
        for item in split_flattened_list(values):
            line_item = item.get("title")
            for value_key, period in periods.items():
                if value_key not in item or not period:
                    continue
                rows.append(
                    with_context(
                        context,
                        {
                            "year": extract_year(period),
                            "period": period,
                            "statement_type": "financial_results",
                            "line_item": line_item,
                            "value": number(item.get(value_key)),
                            "unit": unit_for_line_item(line_item, unit),
                            "source": "bse_tab_results",
                        },
                    )
                )
    return dedupe_statement_rows(rows)


def profit_loss_rows(bundle: ExportBundle, context: dict[str, Any]) -> list[dict[str, Any]]:
    parsed_rows = parsed_profit_loss_rows(bundle, context)
    tab = first_row(bundle.datasets.get("bse_tab_results", []))
    periods = bse_periods(tab)
    items = split_flattened_list(tab.get("resultinCr", "")) if tab else []
    by_title = {str(item.get("title", "")).lower(): item for item in items}
    rows = []
    for value_key, period in periods.items():
        if not period:
            continue
        rows.append(
            with_context(
                context,
                {
                    "year": extract_year(period),
                    "period": period,
                    "revenue": number(item_value(by_title, "revenue", value_key)),
                    "net_profit": number(item_value(by_title, "net profit", value_key)),
                    "eps": number(item_value(by_title, "eps", value_key)),
                    "cash_eps": number(item_value(by_title, "cash eps", value_key)),
                    "opm_percent": number(item_value(by_title, "opm %", value_key)),
                    "npm_percent": number(item_value(by_title, "npm %", value_key)),
                    "unit": "Rs Cr except per-share and percentage fields",
                    "source": "bse_tab_results",
                },
            )
        )
    return dedupe_profit_loss_rows(parsed_rows + rows)


def shareholding_rows(bundle: ExportBundle, context: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for row in bundle.datasets.get("nse_shareholding_pattern", []):
        period = first_existing_value(row, "date", "submissionDate")
        rows.append(
            with_context(
                context,
                {
                    "year": extract_year(period),
                    "period": period,
                    "public_percent": number(first_existing_value(row, "public_val")),
                    "promoter_percent": number(first_existing_value(row, "pr_and_prgrp")),
                    "employee_trusts": number(first_existing_value(row, "employeeTrusts")),
                    "xbrl_url": first_existing_value(row, "xbrl"),
                    "source": "nse_shareholding_pattern",
                },
            )
        )
    return rows


def coverage_rows(bundle: ExportBundle, context: dict[str, Any]) -> list[dict[str, Any]]:
    quote = first_row(bundle.datasets.get("nse_quote", []))
    listing_date = first_existing_value(quote, "info.listingDate", "metadata.listingDate")
    tables = {
        "companies.csv": company_rows(bundle, context),
        "announcements.csv": announcement_rows(bundle, context),
        "documents.csv": document_rows(bundle, context),
        "peer_companies.csv": peer_rows(bundle, context),
        "financial_statements.csv": financial_statement_rows(bundle, context),
        "profit_loss.csv": profit_loss_rows(bundle, context),
        "shareholding_pattern.csv": shareholding_rows(bundle, context),
    }
    notes = {
        "financial_statements.csv": "Numeric rows are from BSE TabResults, which returns current tabular summary periods only. Older years need parsing financial-result/annual-report PDF/XBRL attachments.",
        "profit_loss.csv": "Numeric rows are from BSE TabResults, which returns current quarter/latest FY summary only. Listing date does not imply BSE exposes all historical P&L as normalized API rows.",
        "documents.csv": "Document links can go further back than numeric tables and should be parsed for full historical fundamentals.",
        "announcements.csv": "Rows depend on selected year window and exchange endpoint availability.",
        "shareholding_pattern.csv": "NSE returns shareholding filing/XBRL metadata; detailed holders require parsing linked XBRL.",
    }
    coverage_type = {
        "companies.csv": "current_snapshot",
        "announcements.csv": "filing_metadata",
        "documents.csv": "document_links",
        "peer_companies.csv": "current_snapshot",
        "financial_statements.csv": "latest_numeric_summary",
        "profit_loss.csv": "latest_numeric_summary",
        "shareholding_pattern.csv": "filing_metadata",
    }
    return [
        with_context(
            context,
            {
                "listing_date": listing_date,
                "table_name": table_name,
                "row_count": len(rows),
                "earliest_year": min_year(rows),
                "latest_year": max_year(rows),
                "coverage_type": coverage_type.get(table_name),
                "source": table_source(table_name),
                "notes": notes.get(table_name),
            },
        )
        for table_name, rows in tables.items()
    ]


def with_context(context: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    return {
        "company_name": context.get("company_name"),
        "nse_symbol": context.get("nse_symbol"),
        "bse_code": context.get("bse_code"),
        "isin": context.get("isin"),
        "sector": context.get("sector"),
        "industry": context.get("industry"),
        **row,
    }


def write_table(path: Path, fieldnames: list[str], rows: list[dict[str, Any]], append: bool) -> None:
    if not rows:
        if not append and not path.exists():
            with path.open("w", newline="", encoding="utf-8") as csv_file:
                csv.DictWriter(csv_file, fieldnames=fieldnames).writeheader()
        return
    exists = path.exists()
    with path.open("a" if append else "w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames, extrasaction="ignore")
        if not append or not exists:
            writer.writeheader()
        writer.writerows(rows)


def bse_periods(tab: dict[str, Any]) -> dict[str, Any]:
    return {"v1": tab.get("col2"), "v2": tab.get("col3"), "v3": tab.get("col4")}


def split_flattened_list(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, str):
        return []
    rows = []
    for chunk in value.split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        try:
            parsed = ast.literal_eval(chunk)
            if isinstance(parsed, dict):
                rows.append({str(key): str(val) for key, val in parsed.items()})
                continue
        except (SyntaxError, ValueError):
            pass
        row = {}
        if not row:
            for part in chunk.strip("{} ").split(", "):
                if ": " not in part:
                    continue
                key, raw_value = part.split(": ", 1)
                row[key.strip("'")] = raw_value.strip("'")
        if row:
            rows.append(row)
    return rows


def item_value(items: dict[str, dict[str, str]], title: str, value_key: str) -> Any:
    row = items.get(title)
    return row.get(value_key) if row else None


def unit_for_line_item(line_item: Any, amount_unit: str) -> str:
    name = str(line_item or "").lower()
    if "eps" in name:
        return "Rs"
    if "%" in name or "margin" in name:
        return "%"
    return amount_unit


def first_row(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return rows[0] if rows else {}


def number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    text = str(value).replace(",", "").replace("%", "").strip()
    if text in {"-", "NA", "N.A.", "None"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def extract_year(value: Any) -> int | None:
    if value in (None, ""):
        return None
    matches = re.findall(r"(20\d{2}|19\d{2})", str(value))
    if matches:
        return int(matches[-1])
    short = re.findall(r"\b(\d{2})\b", str(value))
    if short:
        year = int(short[-1])
        return 2000 + year if year < 80 else 1900 + year
    return None


def normalize_document_url(url: str, source: str) -> str:
    if url.startswith("http"):
        return url
    if source == "bse" and url:
        return f"https://www.bseindia.com/xml-data/corpfiling/AttachLive/{url}"
    return url


def min_year(rows: list[dict[str, Any]]) -> int | None:
    years = [row.get("year") for row in rows if isinstance(row.get("year"), int)]
    return min(years) if years else None


def max_year(rows: list[dict[str, Any]]) -> int | None:
    years = [row.get("year") for row in rows if isinstance(row.get("year"), int)]
    return max(years) if years else None


def table_source(table_name: str) -> str:
    sources = {
        "companies.csv": "nse_quote,nse_trade_info,bse_security_header",
        "announcements.csv": "nse_announcements,bse_announcements",
        "documents.csv": "nse_annual_reports,nse_shareholding_pattern,nse_announcements,bse_announcements",
        "peer_companies.csv": "nse_quote,nse_trade_info,bse_security_header",
        "financial_statements.csv": "parsed_financial_statements,bse_tab_results",
        "profit_loss.csv": "parsed_financial_statements,bse_tab_results",
        "shareholding_pattern.csv": "nse_shareholding_pattern",
    }
    return sources.get(table_name, "")


def parsed_profit_loss_rows(bundle: ExportBundle, context: dict[str, Any]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for row in bundle.datasets.get("parsed_financial_statements", []):
        period = str(row.get("period") or "").strip()
        if not period:
            continue
        key = period
        entry = grouped.setdefault(
            key,
            with_context(
                context,
                {
                    "year": extract_year(period),
                    "period": period,
                    "revenue": None,
                    "net_profit": None,
                    "eps": None,
                    "cash_eps": None,
                    "opm_percent": None,
                    "npm_percent": None,
                    "unit": "reported in filing table",
                    "source": "parsed_financial_statements",
                },
            ),
        )
        line_item = str(row.get("line_item") or "").lower()
        value = number(row.get("value"))
        if value is None:
            continue
        if entry["revenue"] is None and any(token in line_item for token in ("revenue", "total income", "sales")):
            entry["revenue"] = value
        elif entry["net_profit"] is None and any(token in line_item for token in ("net profit", "profit after tax", "profit for the period")):
            entry["net_profit"] = value
        elif entry["eps"] is None and "eps" in line_item and "cash" not in line_item:
            entry["eps"] = value
        elif entry["cash_eps"] is None and "cash eps" in line_item:
            entry["cash_eps"] = value
        elif entry["opm_percent"] is None and any(token in line_item for token in ("operating margin", "opm")):
            entry["opm_percent"] = value
        elif entry["npm_percent"] is None and any(token in line_item for token in ("net margin", "npm")):
            entry["npm_percent"] = value
    return [row for row in grouped.values() if any(row.get(k) is not None for k in ("revenue", "net_profit", "eps", "cash_eps", "opm_percent", "npm_percent"))]


def dedupe_statement_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[Any, ...]] = set()
    deduped: list[dict[str, Any]] = []
    for row in rows:
        key = (
            row.get("period"),
            row.get("statement_type"),
            row.get("line_item"),
            row.get("value"),
            row.get("source"),
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(row)
    return deduped


def dedupe_profit_loss_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # Prefer parsed filing values first, then fill any remaining periods from BSE tab summary.
    by_period: dict[str, dict[str, Any]] = {}
    for row in rows:
        period = str(row.get("period") or "")
        if not period:
            continue
        existing = by_period.get(period)
        if existing is None:
            by_period[period] = row
            continue
        if existing.get("source") == "parsed_financial_statements":
            continue
        if row.get("source") == "parsed_financial_statements":
            by_period[period] = row
    return list(by_period.values())
