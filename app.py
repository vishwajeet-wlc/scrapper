from pathlib import Path

import pandas as pd
import streamlit as st

from stock_scraper.batch import scrape_all_companies
from stock_scraper.exporter import export_bundle
from stock_scraper.scrapers import ScrapeRequest, scrape_sources


st.set_page_config(page_title="NSE / BSE / SEBI Scraper", layout="wide")

st.title("Indian Company Financial Data Scraper")

with st.sidebar:
    mode = st.radio("Scrape mode", options=["All companies", "One company"], horizontal=False)
    selected_sources = st.multiselect(
        "Sources",
        options=["nse", "bse", "sebi"],
        default=["nse", "bse", "sebi"],
        format_func=lambda value: value.upper(),
    )
    all_history = st.checkbox("All available history", value=True)
    years = None if all_history else st.slider("History in years", min_value=1, max_value=20, value=10)
    no_limit = st.checkbox("No row limit", value=True)
    limit = None if no_limit else st.number_input("Rows per dataset", min_value=1, value=100, step=10)
    output_dir = st.text_input("Output folder", value="exports")

    if mode == "One company":
        company_name = st.text_input("Company name", value="")
        nse_symbol = st.text_input("NSE symbol", value="")
        bse_code = st.text_input("BSE scrip code", value="")
        sebi_query = st.text_input("SEBI search query", value="")
        max_companies = None
        delay_seconds = 0.0
    else:
        company_name = ""
        nse_symbol = ""
        bse_code = ""
        sebi_query = ""
        test_run = st.checkbox("Test run with first N companies", value=True)
        max_companies = (
            int(st.number_input("Company cap", min_value=1, value=25, step=25)) if test_run else None
        )
        delay_seconds = float(st.number_input("Delay between companies", min_value=0.0, value=1.0, step=0.5))
        export_company_folders = st.checkbox("Create per-company folders", value=False)

run = st.button("Scrape Official Data and Export CSV", type="primary")

st.caption(
    "Coverage: official NSE/BSE company metadata, quote/trade info, corporate announcements, "
    "financial-result filings, board meetings, corporate actions, shareholding, annual-report links, "
    "and SEBI search/listing records. Fully normalized Screener-style statements require parsing "
    "company filings/PDF/XBRL or a licensed fundamentals provider."
)

if run:
    if not selected_sources:
        st.error("Select at least one source.")
        st.stop()

    request = ScrapeRequest(
        sources=selected_sources,
        company_name=company_name.strip() or None,
        nse_symbol=nse_symbol.strip().upper() or None,
        bse_code=bse_code.strip() or None,
        sebi_query=sebi_query.strip() or company_name.strip() or None,
        years=None if years is None else int(years),
        limit=None if no_limit else int(limit),
    )

    if mode == "All companies":
        progress = st.progress(0)
        status = st.empty()

        def on_progress(index, total, target, bundle):
            progress.progress(index / total if total else 1.0)
            status.write(f"{index}/{total}: {target.label}")

        with st.spinner("Fetching company universe and scraping all selected sources..."):
            result = scrape_all_companies(
                request,
                Path(output_dir),
                max_companies=max_companies,
                delay_seconds=delay_seconds,
                export_company_folders=export_company_folders,
                progress=on_progress,
            )

        st.success(f"Batch exported to {result.root}")
        st.write(
            {
                "companies_found": result.total,
                "companies_completed": result.completed,
                "companies_with_errors": result.failed,
            }
        )
        if result.errors:
            st.warning("Some company datasets had errors.")
            st.dataframe(pd.DataFrame(result.errors), use_container_width=True)
    else:
        export_company_folders = False
        with st.spinner("Scraping selected sources..."):
            bundle = scrape_sources(request)
            export_path = export_bundle(bundle, Path(output_dir))

        st.success(f"Exported CSV files to {export_path}")

        if bundle.errors:
            st.warning("Some datasets could not be fetched.")
            st.dataframe(pd.DataFrame(bundle.errors), use_container_width=True)

        for dataset_name, rows in bundle.datasets.items():
            st.subheader(dataset_name)
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True)
            else:
                st.info("No rows returned.")
