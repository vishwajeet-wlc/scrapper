# Stock Snapshot Scraper

Scrapes Screener company pages and exports:

- `company_snapshot.csv` - consolidated annual profit and loss, balance sheet, cash flow, and current ratio snapshot
- `screener_tables.csv` - raw rows from Screener sections, including peers, quarterly results, annual statements, ratios, insights, and shareholding
- `screener_ratios.csv` - top ratio cards from the Screener company page

Batch mode writes `all_companies_snapshot.csv`, `all_companies_screener_tables.csv`, and `all_companies_screener_ratios.csv`.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run CLI

### One company (single CSV)

```bash
python cli.py --mode one --nse-symbol RELIANCE --years 5
```

Output:

- `exports/<company>/<timestamp>/company_snapshot.csv`
- `exports/<company>/<timestamp>/screener_tables.csv`
- `exports/<company>/<timestamp>/screener_ratios.csv`

### All companies (single CSV)

```bash
python cli.py --mode all --sources screener --max-companies 50 --delay-seconds 1 --years 5
```

Output:

- `exports/all-companies/<timestamp>/all_companies_snapshot.csv`
- `exports/all-companies/<timestamp>/all_companies_screener_tables.csv`
- `exports/all-companies/<timestamp>/all_companies_screener_ratios.csv`
