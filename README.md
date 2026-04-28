# Stock Snapshot Scraper

Scrapes Screener company pages and exports a year-wise snapshot CSV. Per-company exports also include `screener_financials.csv` with the raw Screener statement rows.

- `Market Cap`
- `Stock P/E`
- `ROCE`
- `Current Price`
- `Book Value`
- `ROE`
- `High / Low`
- `Dividend Yield`
- `Face Value`
- `NSE symbol`
- `BSE symbol`
- `website if any`
- `ISIN Number`

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run CLI

### One company (single CSV)

```bash
python cli.py --mode one --nse-symbol RELIANCE
```

Output:

- `exports/<company>/<timestamp>/company_snapshot.csv`

### All companies (single CSV)

```bash
python cli.py --mode all --sources screener --max-companies 50 --delay-seconds 1
```

Output:

- `exports/all-companies/<timestamp>/all_companies_snapshot.csv`
