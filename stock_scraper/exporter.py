from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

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

    if bundle.errors:
        (folder / "errors.json").write_text(json.dumps(bundle.errors, indent=2), encoding="utf-8")

    return folder


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fieldnames = EXPORT_FIELDS
    with path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def slugify(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip())
    return value.strip("-").lower() or "export"
