from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

BASE_FIELDS = [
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
    "Profit & Loss | Sales +",
    "Profit & Loss | Expenses +",
    "Profit & Loss | Operating Profit",
    "Profit & Loss | OPM %",
    "Profit & Loss | Other Income +",
    "Profit & Loss | Interest",
    "Profit & Loss | Depreciation",
    "Profit & Loss | Profit before tax",
    "Profit & Loss | Tax %",
    "Profit & Loss | Net Profit +",
    "Profit & Loss | EPS in Rs",
    "Profit & Loss | Cash EPS",
    "Profit & Loss | NPM %",
    "Balance Sheet | Equity Capital",
    "Balance Sheet | Reserves",
    "Balance Sheet | Borrowings +",
    "Balance Sheet | Trade Payables",
    "Balance Sheet | Total Liabilities",
    "Balance Sheet | Fixed Assets +",
    "Balance Sheet | Investments",
    "Balance Sheet | Inventories",
    "Balance Sheet | Trade Receivables",
    "Balance Sheet | Cash Equivalents",
    "Balance Sheet | Loans N Advances",
    "Balance Sheet | Total Assets",
    "source",
    "screener_url",
]

FACT_FIELDS = [
    "nse_symbol",
    "year",
    "tag",
    "value",
    "unit",
    "context_ref",
    "document_url",
    "document_type",
]

SCREENER_TABLE_FIELDS = [
    "company_name",
    "nse_symbol",
    "bse_symbol",
    "section",
    "section_name",
    "table_index",
    "row_index",
    "metric",
    "period",
    "year",
    "value",
    "source",
    "screener_url",
]

SCREENER_RATIO_FIELDS = [
    "company_name",
    "nse_symbol",
    "bse_symbol",
    "metric",
    "value",
    "source",
    "screener_url",
]

@dataclass
class ExportBundle:
    label: str
    datasets: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    errors: list[dict[str, str]] = field(default_factory=list)


def export_bundle(bundle: ExportBundle, root: Path) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    folder = root / slugify(bundle.label or "company") / timestamp
    return export_bundle_into(bundle, folder)


def export_bundle_into(bundle: ExportBundle, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    rows = bundle.datasets.get("company_snapshot", [])
    write_csv(folder / "company_snapshot.csv", rows)
    tunnel_rows = bundle.datasets.get("nse_tunnel", [])
    if tunnel_rows:
        write_csv(folder / "nse_tunnel.csv", tunnel_rows)
    screener_rows = bundle.datasets.get("screener_tables", [])
    if screener_rows:
        write_csv(folder / "screener_tables.csv", screener_rows, fixed_fields=SCREENER_TABLE_FIELDS)
    screener_ratios = bundle.datasets.get("screener_ratios", [])
    if screener_ratios:
        write_csv(folder / "screener_ratios.csv", screener_ratios, fixed_fields=SCREENER_RATIO_FIELDS)
    if "nse_facts" in bundle.datasets:
        facts_rows = bundle.datasets.get("nse_facts", [])
        write_csv(folder / "nse_facts.csv", facts_rows, fixed_fields=FACT_FIELDS)

    if bundle.errors:
        (folder / "errors.json").write_text(json.dumps(bundle.errors, indent=2), encoding="utf-8")

    return folder


def write_csv(path: Path, rows: list[dict[str, Any]], fixed_fields: list[str] | None = None) -> None:
    keys = sorted({key for row in rows for key in row.keys()})
    if fixed_fields is not None and not keys:
        fieldnames = fixed_fields
    elif fixed_fields is not None:
        fieldnames = fixed_fields + [k for k in keys if k not in fixed_fields]
    elif set(BASE_FIELDS).intersection(keys):
        dynamic_fields = [key for key in keys if key not in BASE_FIELDS]
        fieldnames = BASE_FIELDS + dynamic_fields
    elif fixed_fields is None:
        fieldnames = keys
    with path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def slugify(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip())
    return value.strip("-").lower() or "export"
