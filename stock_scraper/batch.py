from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from stock_scraper.exporter import ExportBundle, SCREENER_RATIO_FIELDS, SCREENER_TABLE_FIELDS, write_csv
from stock_scraper.master import CompanyTarget, fetch_company_universe
from stock_scraper.scrapers import ScrapeRequest, scrape_sources


ProgressCallback = Callable[[int, int, CompanyTarget, ExportBundle | None], None]


@dataclass
class BatchResult:
    root: Path
    total: int
    completed: int = 0
    failed: int = 0
    errors: list[dict[str, str]] = field(default_factory=list)


def scrape_all_companies(
    request: ScrapeRequest,
    output_dir: Path,
    max_companies: int | None = None,
    delay_seconds: float = 1.0,
    export_company_folders: bool = False,
    progress: ProgressCallback | None = None,
) -> BatchResult:
    targets = fetch_company_universe(request.sources, cache_dir=output_dir / "_cache")
    if max_companies is not None:
        targets = targets[:max_companies]

    batch_root = output_dir / "all-companies" / time.strftime("%Y%m%d_%H%M%S")
    batch_root.mkdir(parents=True, exist_ok=True)
    result = BatchResult(root=batch_root, total=len(targets))
    snapshot_path = batch_root / "all_companies_snapshot.csv"
    screener_tables_path = batch_root / "all_companies_screener_tables.csv"
    screener_ratios_path = batch_root / "all_companies_screener_ratios.csv"
    all_rows: list[dict[str, object]] = []
    all_screener_table_rows: list[dict[str, object]] = []
    all_screener_ratio_rows: list[dict[str, object]] = []

    for index, target in enumerate(targets, start=1):
        company_request = ScrapeRequest(
            sources=request.sources,
            company_name=target.name,
            nse_symbol=target.nse_symbol,
            bse_code=target.bse_code,
            years=request.years,
            limit=request.limit,
        )
        bundle: ExportBundle | None = None
        try:
            bundle = scrape_sources(company_request)
            all_rows.extend(bundle.datasets.get("company_snapshot", []))
            all_screener_table_rows.extend(bundle.datasets.get("screener_tables", []))
            all_screener_ratio_rows.extend(bundle.datasets.get("screener_ratios", []))
            if export_company_folders:
                from stock_scraper.exporter import export_bundle_into, slugify

                export_bundle_into(bundle, batch_root / "companies" / slugify(target.label))
            result.completed += 1
            if bundle.errors:
                result.failed += 1
                result.errors.extend(bundle.errors)
        except Exception as exc:
            result.failed += 1
            result.errors.append({"source": "batch", "dataset": target.label, "error": str(exc)})
        if progress:
            progress(index, len(targets), target, bundle)
        if delay_seconds > 0 and index < len(targets):
            time.sleep(delay_seconds)

    write_csv(snapshot_path, all_rows)
    if all_screener_table_rows:
        write_csv(screener_tables_path, all_screener_table_rows, fixed_fields=SCREENER_TABLE_FIELDS)
    if all_screener_ratio_rows:
        write_csv(screener_ratios_path, all_screener_ratio_rows, fixed_fields=SCREENER_RATIO_FIELDS)
    return result
