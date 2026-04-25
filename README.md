# Stock Snapshot Scraper

Exports only one snapshot CSV with these columns:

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
python cli.py --mode one --nse-symbol RELIANCE --bse-code 500325
```

Output:

- `exports/<company>/<timestamp>/company_snapshot.csv`

### All companies (single CSV)

```bash
python cli.py --mode all --sources nse,bse --max-companies 50 --delay-seconds 1
```

Output:

- `exports/all-companies/<timestamp>/all_companies_snapshot.csv`
