from __future__ import annotations

import re
from io import StringIO
from typing import Any

import pandas as pd

from stock_scraper.exporter import ExportBundle
from stock_scraper.http import HttpClient


MAX_DOCUMENTS_TO_PARSE = 60


def enrich_with_parsed_statements(bundle: ExportBundle, client: HttpClient, limit: int | None) -> None:
    urls = statement_document_urls(bundle)
    if not urls:
        return
    if limit is not None:
        urls = urls[:limit]
    else:
        urls = urls[:MAX_DOCUMENTS_TO_PARSE]

    rows: list[dict[str, Any]] = []
    for url in urls:
        rows.extend(parse_statement_document(client, url))
    if rows:
        bundle.datasets["parsed_financial_statements"] = rows


def statement_document_urls(bundle: ExportBundle) -> list[str]:
    urls: list[str] = []
    for row in bundle.datasets.get("nse_financial_results", []):
        url = row.get("resultDetailedDataLink")
        if isinstance(url, str) and url.startswith("http"):
            urls.append(url)
    return dedupe(urls)


def parse_statement_document(client: HttpClient, url: str) -> list[dict[str, Any]]:
    try:
        html = client.get_text(url, headers={"Referer": "https://www.nseindia.com/"}, retries=1)
    except Exception:
        return []

    try:
        tables = pd.read_html(StringIO(html))
    except Exception:
        return []

    rows: list[dict[str, Any]] = []
    for index, table in enumerate(tables, start=1):
        rows.extend(rows_from_table(table, source_document=url, table_index=index))
    return rows


def rows_from_table(table: pd.DataFrame, source_document: str, table_index: int) -> list[dict[str, Any]]:
    if table.empty or len(table.columns) < 2:
        return []

    # Flatten possible multi-index headers and normalize column names.
    flattened = table.copy()
    flattened.columns = [" ".join(str(level) for level in col).strip() if isinstance(col, tuple) else str(col) for col in flattened.columns]
    columns = [clean_text(col) for col in flattened.columns]
    flattened.columns = columns

    metric_col = columns[0]
    period_cols = [col for col in columns[1:] if col and col.lower() not in {"nan", "none"}]
    if not period_cols:
        return []

    rows: list[dict[str, Any]] = []
    statement_type = infer_statement_type(columns, flattened)
    for _, record in flattened.iterrows():
        metric = clean_text(record.get(metric_col))
        if not metric or metric.lower() in {"nan", "none", "particulars"}:
            continue
        for period in period_cols:
            value = number(record.get(period))
            if value is None:
                continue
            rows.append(
                {
                    "statement_type": statement_type,
                    "period": period,
                    "line_item": metric,
                    "value": value,
                    "unit": "reported",
                    "source": "nse_financial_result_document",
                    "source_document": source_document,
                    "table_index": table_index,
                }
            )
    return rows


def infer_statement_type(columns: list[str], table: pd.DataFrame) -> str:
    joined = " ".join(columns).lower()
    if "balance" in joined:
        return "balance_sheet"
    if "cash" in joined and "flow" in joined:
        return "cash_flow"
    if "profit" in joined or "loss" in joined or "income" in joined:
        return "profit_and_loss"
    first_values = " ".join(clean_text(v) for v in table.iloc[:, 0].head(10).tolist()).lower()
    if "asset" in first_values or "liabilities" in first_values:
        return "balance_sheet"
    if "revenue" in first_values or "profit" in first_values:
        return "profit_and_loss"
    return "financial_results"


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).replace("\n", " ").strip()
    return re.sub(r"\s+", " ", text)


def number(value: Any) -> float | None:
    if value in (None, "", "-", "--"):
        return None
    text = str(value).strip()
    text = text.replace(",", "")
    text = text.replace("%", "")
    text = text.replace("\u20b9", "")
    text = text.replace("Rs.", "")
    text = text.replace("Rs", "")
    text = text.replace("(", "-").replace(")", "")
    text = text.strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        ordered.append(value)
    return ordered
