# Port Exposure Monitor

A local Streamlit MVP for measuring US industrial REIT exposure to port-driven warehouse demand.

## What It Does

- Loads the supplied industrial REIT market exposure workbook, plus optional property portfolios from CSV, XLSX, or JSON.
- Tracks major US container ports, sample monthly TEU trends, and a manually maintained project database.
- Calculates property-to-port distances in 0-5, 5-10, 10-25, 25-50, and 50-100 mile bands.
- Scores REIT-level port dependence, exposure-weighted import growth, empty ratio, port momentum, 3-month momentum, and beneficiary rankings.
- Generates rule-based alerts for port volume acceleration, unusual REIT concentration, and projects near exposed assets.
- Exports CSVs, Excel workbooks, and a local DuckDB database.

## Quick Start

```bash
cd /Users/yellowmancan/Documents/New\ project/reit_port_monitor
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

The app runs immediately using `data/raw/industrial_reit_market_exposure.xlsx` as the REIT market/submarket exposure source. Port, TEU, and project files in `data/manual/` are illustrative until refreshed with verified source data.

## REIT Exposure Source

The default REIT source is `data/raw/industrial_reit_market_exposure.xlsx`, copied from the supplied attachment. It is a market/submarket exposure matrix where rows are markets and columns are REIT tickers with percentage exposures.

Because this source is market-level rather than asset-level, the app converts each non-zero REIT-market percentage into a proxy property at the market centroid using an indexed portfolio base. Aggregated rows such as Coastal, Total, and International are excluded to avoid double-counting. This preserves relative exposure rankings for screening, but it should be replaced with property-level square footage for investment-grade output.

The REIT dependency tab summarizes:

- Business tied to ports: each REIT's share of market exposure within 100 miles of at least one tracked port, without double-counting markets near multiple ports.
- Weighted exposure: distance-weighted port exposure based on the configured bands.
- Loaded import YoY, empty ratio, momentum score, and 3-month momentum: port metrics weighted by each REIT's port exposure.
- Beneficiary score: aggregate exposure-weighted port momentum.

## Replace With Property Data

Use `data/manual/reit_properties_template.csv` as the required schema:

```text
property_id, reit, property_name, address, city, state, zip, latitude, longitude,
square_feet, property_type, clear_height, year_built, tenant, lease_expiration,
market, submarket
```

You can either replace that file or upload a CSV/XLSX/JSON directly in the Streamlit sidebar.

Latitude and longitude are preferred. If they are missing, the MVP uses a local cache plus market-level fallback coordinates. It does not require paid geocoding APIs.

## Update Port And Momentum Data

- `data/manual/ports.csv`: static port metadata and annual capacity/throughput fields.
- `data/manual/port_monthly_teu.csv`: monthly TEU history by `port_id`.
- `data/manual/port_projects.csv`: terminal, rail, berth, inland port, and route project tracker.
- `config.yaml`: editable exposure weights, momentum weights, and alert thresholds.

For production use, refresh the sample TEU rows with BTS monthly container data, USACE tonnage data, and port authority monthly statistics where available.

## Outputs

The app writes:

- `data/processed/port_exposure.duckdb`
- `outputs/exports/port_exposure_monitor_export.xlsx`
- downloadable CSVs from the Export tab

## Suggested Next Upgrades

1. Add automated BTS and USACE loaders once the exact source files/endpoints are selected.
2. Replace market-level dummy properties with owned-property coordinates from REIT supplements.
3. Add port authority scrapers for Los Angeles, Long Beach, NY/NJ, Savannah, Houston, and Virginia.
4. Add a scheduled refresh job that diffs new project and volume data against prior runs.
5. Add forward-looking scenarios for Panama/Suez route shifts, tariff changes, and inland rail project completions.
