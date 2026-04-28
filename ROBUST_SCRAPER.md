# Robust NSE/BSE Financial Scraper

This pipeline builds a clean one-row-per-company CSV using NSE and BSE sources with retries, concurrency, and failure logging.

## Files

- `run_financial_scraper.py` - runner script
- `robust_scraper/session.py` - requests session + retry handling
- `robust_scraper/nse_scraper.py` - NSE quote/trade/shareholding scrapers
- `robust_scraper/bse_scraper.py` - BSE quote and results scrapers
- `robust_scraper/processor.py` - normalization, derived metrics, row assembly

## Output Schema

`symbol, company_name, sector, current_price, market_cap, pe, pb, revenue, ebit, net_profit, eps, total_assets, total_liabilities, equity, debt, cash, operating_cash_flow, free_cash_flow, revenue_growth_1y, revenue_growth_3y, profit_growth_1y, profit_growth_3y, operating_margin, net_margin, roe, roce, debt_to_equity, interest_coverage, promoter_holding, 52w_high, 52w_low`

## Run

```bash
python run_financial_scraper.py --max-companies 100 --workers 10 --output exports/financial_dataset.csv --failed-log exports/failed_symbols.csv
```

Optional targeted run:

```bash
python run_financial_scraper.py --symbols TCS,RELIANCE --output exports/sample_financial_dataset.csv --failed-log exports/sample_failed_symbols.csv
```

## Notes

- Numeric values are normalized as floats (no commas/percent symbols).
- Growth and ratio metrics are derived in `processor.py`.
- Missing data is left blank (`None` -> empty CSV cell).
- Failures are recorded in `failed_symbols.csv`.
- The scraper uses concurrent workers and retry-backed sessions to reduce transient request failures.

