from __future__ import annotations

import csv
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from stock_scraper.exporter import ExportBundle
from stock_scraper.master import CompanyTarget, fetch_company_universe
from stock_scraper.scrapers import EXPORT_FIELDS, ScrapeRequest, scrape_sources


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
    progress: ProgressCallback | None = None,
) -> BatchResult:
    targets = fetch_company_universe(request.sources, cache_dir=output_dir / "_cache")
    if max_companies is not None:
        targets = targets[:max_companies]

    batch_root = output_dir / "all-companies" / time.strftime("%Y%m%d_%H%M%S")
    batch_root.mkdir(parents=True, exist_ok=True)
    result = BatchResult(root=batch_root, total=len(targets))
    snapshot_path = batch_root / "all_companies_snapshot.csv"

    for index, target in enumerate(targets, start=1):
        company_request = ScrapeRequest(
            sources=request.sources,
            company_name=target.name,
            nse_symbol=target.nse_symbol,
            bse_code=target.bse_code,
        )
        bundle: ExportBundle | None = None
        try:
            bundle = scrape_sources(company_request)
            append_snapshot(snapshot_path, bundle.datasets.get("company_snapshot", []))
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

    return result


def append_snapshot(path: Path, rows: list[dict[str, object]]) -> None:
    if not rows:
        return
    exists = path.exists()
    with path.open("a", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=EXPORT_FIELDS, extrasaction="ignore")
        if not exists:
            writer.writeheader()
        writer.writerows(rows)
