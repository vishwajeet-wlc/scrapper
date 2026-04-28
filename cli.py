import argparse
from pathlib import Path

from stock_scraper.batch import scrape_all_companies
from stock_scraper.exporter import export_bundle
from stock_scraper.scrapers import ScrapeRequest, scrape_sources


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export one snapshot CSV with selected company fields.")
    parser.add_argument("--sources", default="screener", help="Comma-separated sources. Default: screener")
    parser.add_argument("--mode", choices=["one", "all"], default="one")
    parser.add_argument("--company-name", default=None)
    parser.add_argument("--nse-symbol", default=None)
    parser.add_argument("--bse-code", default=None)
    parser.add_argument("--years", type=int, default=None, help="Limit annual snapshot to the latest N years.")
    parser.add_argument("--max-companies", type=int, default=None, help="Batch mode cap for test runs.")
    parser.add_argument("--delay-seconds", type=float, default=1.0, help="Delay between companies in batch mode.")
    parser.add_argument("--output-dir", default="exports")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    sources = [source.strip().lower() for source in args.sources.split(",")]
    if sources == ["all"]:
        sources = ["screener"]

    request = ScrapeRequest(
        sources=sources,
        company_name=args.company_name,
        nse_symbol=args.nse_symbol.upper() if args.nse_symbol else None,
        bse_code=args.bse_code,
        years=args.years,
    )
    if args.mode == "all":
        result = scrape_all_companies(
            request,
            Path(args.output_dir),
            max_companies=args.max_companies,
            delay_seconds=args.delay_seconds,
            progress=lambda index, total, target, bundle: print(f"{index}/{total}: {target.label}"),
        )
        print(f"Batch exported to {result.root}")
        print(f"Single CSV: {result.root / 'all_companies_snapshot.csv'}")
        print(f"Completed {result.completed}/{result.total}; companies with errors: {result.failed}")
    else:
        bundle = scrape_sources(request)
        export_path = export_bundle(bundle, Path(args.output_dir))
        print(f"Single CSV exported to {export_path / 'company_snapshot.csv'}")
        if bundle.errors:
            print("Errors:")
            for error in bundle.errors:
                print(f"- {error['source']}/{error['dataset']}: {error['error']}")


if __name__ == "__main__":
    main()
