from __future__ import annotations

import argparse
import csv
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from robust_scraper.bse_scraper import BseScraper
from robust_scraper.nse_scraper import NseScraper
from robust_scraper.processor import OUTPUT_COLUMNS, build_company_row, safe_float
from robust_scraper.session import RequestClient
from stock_scraper.master import CompanyTarget, fetch_company_universe
from stock_scraper.nse_tunnel import fetch_nse_tunnel_rows


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Robust NSE/BSE scraper exporting one row per company.")
    parser.add_argument("--output", default="exports/financial_dataset.csv")
    parser.add_argument("--failed-log", default="exports/failed_symbols.csv")
    parser.add_argument("--max-companies", type=int, default=50)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--symbols", default="", help="Optional comma separated NSE symbols")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    output_path = Path(args.output)
    failed_path = Path(args.failed_log)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    failed_path.parent.mkdir(parents=True, exist_ok=True)

    targets = load_targets(args.max_companies, args.symbols)
    if not targets:
        print("No targets found.")
        return

    rows: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        futures = {executor.submit(process_company, target): target for target in targets}
        for future in as_completed(futures):
            target = futures[future]
            try:
                row = future.result()
                if row:
                    rows.append(row)
                else:
                    failed.append({"symbol": target.nse_symbol or "", "bse_code": target.bse_code or "", "error": "no_row"})
            except Exception as exc:
                failed.append({"symbol": target.nse_symbol or "", "bse_code": target.bse_code or "", "error": str(exc)})

    write_csv(output_path, OUTPUT_COLUMNS, rows)
    write_csv(failed_path, ["symbol", "bse_code", "error"], failed)
    print(f"Exported {len(rows)} rows to {output_path}")
    print(f"Failed symbols: {len(failed)} (logged at {failed_path})")


def load_targets(max_companies: int, symbols_csv: str) -> list[CompanyTarget]:
    targets = fetch_company_universe(["nse", "bse"])
    if symbols_csv.strip():
        requested = {symbol.strip().upper() for symbol in symbols_csv.split(",") if symbol.strip()}
        targets = [target for target in targets if (target.nse_symbol or "").upper() in requested]
    if max_companies > 0:
        targets = targets[:max_companies]
    return targets


def process_company(target: CompanyTarget) -> dict[str, Any] | None:
    if not target.nse_symbol and not target.bse_code:
        return None

    client = RequestClient()
    nse = NseScraper(client)
    bse = BseScraper(client)

    symbol = (target.nse_symbol or "").upper()
    quote: dict[str, Any] = {}
    trade_info: dict[str, Any] = {}
    shareholding: list[dict[str, Any]] = []
    tab_results: dict[str, Any] = {}

    if symbol:
        nse.bootstrap(symbol)
        quote = safe_call(lambda: nse.quote(symbol), default={})
        trade_info = safe_call(lambda: nse.trade_info(symbol), default={})
        shareholding = safe_call(lambda: nse.shareholding(symbol), default=[])
    if target.bse_code:
        tab_results = safe_call(lambda: bse.tab_results(target.bse_code or ""), default={})

    tunnel_year_metrics = build_tunnel_year_metrics(symbol)
    row = build_company_row(
        symbol=symbol or (target.bse_code or ""),
        company_name=target.name,
        sector=path_get(quote, "industryInfo.sector"),
        quote=quote,
        trade_info=trade_info,
        shareholding_rows=shareholding,
        tab_results=tab_results,
        tunnel_metric_by_year=tunnel_year_metrics,
    )
    return row


def build_tunnel_year_metrics(symbol: str) -> dict[int, dict[str, float]]:
    if not symbol:
        return {}
    client = RequestClient()
    rows, _ = fetch_nse_tunnel_rows(client, symbol)
    metric_map = {
        "Sales +": "revenue",
        "Revenue": "revenue",
        "Operating Profit": "ebit",
        "EBIT": "ebit",
        "Net Profit +": "net_profit",
        "Net Profit": "net_profit",
        "Profit After Tax": "net_profit",
        "EPS in Rs": "eps",
        "Total Assets": "total_assets",
        "Total Liabilities": "total_liabilities",
        "Equity Capital": "equity",
        "Reserves": "reserves",
        "Borrowings": "debt",
        "Debt": "debt",
        "Cash Equivalents": "cash",
        "Cash and Cash Equivalents": "cash",
        "Cash from Operating Activity": "operating_cash_flow",
        "Free Cash Flow": "free_cash_flow",
        "Interest": "interest",
    }
    by_year: dict[int, dict[str, float]] = {}
    for row in rows:
        if str(row.get("parse_status") or "").lower() != "parsed":
            continue
        metric_name = metric_map.get(str(row.get("metric") or "").strip())
        year = to_int(row.get("year"))
        value = safe_float(row.get("value"))
        if not metric_name or year is None or value is None:
            continue
        by_year.setdefault(year, {})
        by_year[year].setdefault(metric_name, value)

    # If we only have reserves and equity capital separately, combine.
    for year, values in by_year.items():
        if "equity" in values and "reserves" in values:
            values["equity"] = values["equity"] + values["reserves"]
    return by_year


def write_csv(path: Path, columns: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def safe_call(fn, default):
    try:
        return fn()
    except Exception:
        return default


def to_int(value: Any) -> int | None:
    try:
        return int(str(value))
    except Exception:
        return None


def path_get(data: dict[str, Any], path: str) -> Any:
    current: Any = data
    for part in path.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
        if current is None:
            return None
    return current


if __name__ == "__main__":
    main()

