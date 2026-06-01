from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st
import yaml

from src.alerts import generate_alerts
from src.database import export_workbook, save_tables
from src.geocode import fill_missing_coordinates
from src.ingest.ports import load_monthly_teu, load_ports, load_projects
from src.ingest.properties import load_properties, validate_properties
from src.scoring import (
    beneficiary_scores,
    exposure_by_reit_port,
    port_momentum,
    port_momentum_history,
    property_port_distances,
    reit_port_activity_history,
    reit_port_activity_summary,
)
from src.visualization import (
    all_port_teu_trends,
    beneficiary_bar,
    national_map,
    port_metric_comparison,
    reit_metric_history,
    reit_momentum_bar,
    teu_trend,
)

APP_DIR = Path(__file__).resolve().parent


@st.cache_data
def load_config() -> dict:
    with (APP_DIR / "config.yaml").open() as f:
        return yaml.safe_load(f)


def resolve_path(relative_path: str) -> Path:
    return APP_DIR / relative_path


@st.cache_data
def load_base_data(config: dict) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    ports = load_ports(resolve_path(config["paths"]["ports"]))
    projects = load_projects(resolve_path(config["paths"]["projects"]))
    monthly = load_monthly_teu(resolve_path(config["paths"]["monthly_teu"]))
    properties = load_properties(resolve_path(config["paths"]["properties"]))
    return properties, ports, projects, monthly


def prepare_model(properties: pd.DataFrame, ports: pd.DataFrame, projects: pd.DataFrame, monthly: pd.DataFrame, config: dict) -> dict[str, pd.DataFrame]:
    properties = properties.copy()
    properties["square_feet"] = pd.to_numeric(properties["square_feet"], errors="coerce").fillna(0)
    properties["clear_height"] = pd.to_numeric(properties["clear_height"], errors="coerce")
    properties["year_built"] = pd.to_numeric(properties["year_built"], errors="coerce")
    properties = fill_missing_coordinates(properties, resolve_path("data/processed/geocode_cache.json"))

    distances = property_port_distances(properties, ports)
    exposure = exposure_by_reit_port(distances, properties, config["exposure_weights"])
    momentum_history = port_momentum_history(monthly, projects, ports, config["momentum_weights"])
    momentum = port_momentum(monthly, projects, ports, config["momentum_weights"])
    beneficiaries = beneficiary_scores(exposure, momentum)
    reit_activity = reit_port_activity_summary(distances, properties, exposure, momentum, config["exposure_weights"])
    reit_activity_history = reit_port_activity_history(exposure, momentum_history)
    alerts = generate_alerts(exposure, momentum, projects, config["alert_thresholds"])

    save_tables(
        resolve_path("data/processed/port_exposure.duckdb"),
        {
            "properties": properties,
            "ports": ports,
            "projects": projects,
            "monthly_teu": monthly,
            "distances": distances,
            "exposure": exposure,
            "momentum": momentum,
            "momentum_history": momentum_history,
            "beneficiaries": beneficiaries,
            "reit_activity": reit_activity,
            "reit_activity_history": reit_activity_history,
            "alerts": alerts,
        },
    )
    return {
        "properties": properties,
        "ports": ports,
        "projects": projects,
        "monthly": monthly,
        "distances": distances,
        "exposure": exposure,
        "momentum": momentum,
        "momentum_history": momentum_history,
        "beneficiaries": beneficiaries,
        "reit_activity": reit_activity,
        "reit_activity_history": reit_activity_history,
        "alerts": alerts,
    }


def csv_download(label: str, frame: pd.DataFrame, filename: str) -> None:
    st.download_button(label, frame.to_csv(index=False).encode("utf-8"), filename, "text/csv")


def percent_display(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Return a display copy with selected decimal-ratio columns shown as percentages."""
    out = frame.copy()
    for col in columns:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce").map(lambda value: "" if pd.isna(value) else f"{value:.1%}")
    return out


st.set_page_config(page_title="Port Exposure Monitor", layout="wide")
st.title("Port Exposure Monitor")

config = load_config()
default_properties, ports, projects, monthly = load_base_data(config)

with st.sidebar:
    st.header("Data")
    uploaded = st.file_uploader("Upload REIT exposure or property file", type=["csv", "xlsx", "xls", "json"])
    if uploaded:
        try:
            properties = load_properties(uploaded)
        except Exception as exc:
            st.error(f"Could not load uploaded property file: {exc}")
            properties = default_properties
    else:
        properties = default_properties
        st.caption(f"Default source: {config['paths']['properties']}")

    warnings = validate_properties(properties)
    for warning in warnings:
        st.warning(warning)

    selected_reits = st.multiselect("REIT filter", sorted(properties["reit"].dropna().unique()))
    selected_port = st.selectbox("Port focus", ports["port_name"].sort_values())

model = prepare_model(properties, ports, projects, monthly, config)
props = model["properties"]
if selected_reits:
    props_for_map = props[props["reit"].isin(selected_reits)]
else:
    props_for_map = props

tabs = st.tabs(["National map", "REIT dependency", "REIT trends", "REIT exposure", "Port momentum", "Alerts", "Export"])

with tabs[0]:
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Properties", f"{len(props):,}")
    k2.metric("Portfolio square feet", f"{props['square_feet'].sum():,.0f}")
    k3.metric("Ports tracked", f"{len(ports):,}")
    k4.metric("Active projects", f"{len(projects):,}")
    st.plotly_chart(national_map(props_for_map, ports, selected_reits), use_container_width=True)
    st.plotly_chart(beneficiary_bar(model["beneficiaries"]), use_container_width=True)

with tabs[1]:
    summary_cols = [
        "reit",
        "port_dependent_pct",
        "weighted_port_exposure_score",
        "weighted_loaded_import_yoy_growth",
        "weighted_empty_container_ratio",
        "weighted_port_momentum_score",
        "weighted_three_month_momentum",
        "beneficiary_score",
        "top_exposed_ports",
    ]
    summary = model["reit_activity"][summary_cols].copy()
    if selected_reits:
        summary = summary[summary["reit"].isin(selected_reits)]

    c1, c2, c3 = st.columns(3)
    if not summary.empty:
        most_dependent = summary.sort_values("port_dependent_pct", ascending=False).iloc[0]
        strongest_beneficiary = summary.sort_values("beneficiary_score", ascending=False).iloc[0]
        strongest_momentum = summary.sort_values("weighted_port_momentum_score", ascending=False).iloc[0]
        c1.metric("Most port-dependent REIT", most_dependent.reit, f"{most_dependent.port_dependent_pct:.1%}")
        c2.metric("Highest beneficiary score", strongest_beneficiary.reit, f"{strongest_beneficiary.beneficiary_score:.3f}")
        c3.metric("Best weighted momentum", strongest_momentum.reit, f"{strongest_momentum.weighted_port_momentum_score:.3f}")

    st.plotly_chart(reit_momentum_bar(summary), use_container_width=True)

    summary_display = percent_display(
        summary,
        [
            "port_dependent_pct",
            "weighted_port_exposure_score",
            "weighted_loaded_import_yoy_growth",
            "weighted_empty_container_ratio",
            "weighted_three_month_momentum",
        ],
    )

    st.dataframe(
        summary_display,
        width="stretch",
        hide_index=True,
        column_config={
            "port_dependent_pct": st.column_config.TextColumn("Business tied to ports"),
            "weighted_port_exposure_score": st.column_config.TextColumn("Weighted exposure"),
            "weighted_loaded_import_yoy_growth": st.column_config.TextColumn("Loaded import YoY"),
            "weighted_empty_container_ratio": st.column_config.TextColumn("Empty ratio"),
            "weighted_port_momentum_score": st.column_config.NumberColumn("Momentum score", format="%.3f"),
            "weighted_three_month_momentum": st.column_config.TextColumn("3-month momentum"),
            "beneficiary_score": st.column_config.NumberColumn("Beneficiary score", format="%.3f"),
            "top_exposed_ports": st.column_config.TextColumn("Top exposed ports"),
        },
    )
    csv_download("Download REIT dependency CSV", summary, "reit_port_dependency.csv")

with tabs[2]:
    history = model["reit_activity_history"].copy()
    if selected_reits:
        history = history[history["reit"].isin(selected_reits)]

    st.plotly_chart(reit_metric_history(history, "percent"), use_container_width=True)
    st.plotly_chart(reit_metric_history(history, "score"), use_container_width=True)

    history_display = percent_display(
        history,
        [
            "weighted_loaded_import_yoy_growth",
            "weighted_empty_container_ratio",
            "weighted_three_month_momentum",
        ],
    )
    st.dataframe(
        history_display.sort_values(["month", "reit"], ascending=[False, True]),
        width="stretch",
        hide_index=True,
        column_config={
            "month": st.column_config.DateColumn("Month", format="MMM YYYY"),
            "weighted_loaded_import_yoy_growth": st.column_config.TextColumn("Loaded import YoY"),
            "weighted_empty_container_ratio": st.column_config.TextColumn("Empty ratio"),
            "weighted_port_momentum_score": st.column_config.NumberColumn("Momentum score", format="%.3f"),
            "weighted_three_month_momentum": st.column_config.TextColumn("3-month momentum"),
            "beneficiary_score": st.column_config.NumberColumn("Beneficiary score", format="%.3f"),
        },
    )
    csv_download("Download REIT trends CSV", history, "reit_port_activity_history.csv")

with tabs[3]:
    exposure_cols = [
        "reit",
        "port_name",
        "sqft_0_5",
        "sqft_5_10",
        "sqft_10_25",
        "sqft_25_50",
        "sqft_50_100",
        "total_exposed_sqft",
        "percent_of_reit_portfolio",
        "port_momentum_score",
        "beneficiary_score",
    ]
    table = model["beneficiaries"][exposure_cols].copy() if not model["beneficiaries"].empty else pd.DataFrame(columns=exposure_cols)
    table_display = percent_display(table, ["percent_of_reit_portfolio", "port_momentum_score"])
    st.dataframe(
        table_display,
        width="stretch",
        hide_index=True,
        column_config={
            "percent_of_reit_portfolio": st.column_config.TextColumn("Portfolio %"),
            "port_momentum_score": st.column_config.TextColumn("Port momentum"),
            "beneficiary_score": st.column_config.NumberColumn("Beneficiary score", format="%.3f"),
        },
    )
    csv_download("Download exposure CSV", table, "reit_port_exposure.csv")

with tabs[4]:
    port_row = ports.loc[ports["port_name"] == selected_port].iloc[0]
    c1, c2, c3 = st.columns([2, 1, 1])
    with c1:
        st.subheader(selected_port)
        st.plotly_chart(teu_trend(monthly, port_row.port_id), use_container_width=True)
    port_metrics = model["momentum"][model["momentum"]["port_id"] == port_row.port_id]
    if not port_metrics.empty:
        latest = port_metrics.iloc[0]
        c2.metric("Momentum score", f"{latest.port_momentum_score:.3f}")
        c2.metric("Loaded import YoY", f"{latest.yoy_loaded_import_growth:.1%}")
        c3.metric("3-month momentum", f"{latest.three_month_momentum:.1%}")
        c3.metric("Empty ratio", f"{latest.empty_container_ratio:.1%}")

    st.plotly_chart(port_metric_comparison(model["momentum"]), use_container_width=True)
    st.plotly_chart(all_port_teu_trends(monthly, ports), use_container_width=True)

    st.dataframe(
        projects[projects["port_id"] == port_row.port_id],
        width="stretch",
        hide_index=True,
    )
    nearby = model["distances"][model["distances"]["port_id"] == port_row.port_id].sort_values("distance_miles")
    st.dataframe(nearby.head(100), width="stretch", hide_index=True)

with tabs[5]:
    st.dataframe(model["alerts"], width="stretch", hide_index=True)
    csv_download("Download alerts CSV", model["alerts"], "port_exposure_alerts.csv")

with tabs[6]:
    export_dir = resolve_path(config["paths"]["exports"])
    export_dir.mkdir(parents=True, exist_ok=True)
    workbook = export_workbook(
        export_dir / "port_exposure_monitor_export.xlsx",
        {
            "properties": model["properties"],
            "ports": model["ports"],
            "projects": model["projects"],
            "reit_activity": model["reit_activity"],
            "reit_activity_history": model["reit_activity_history"],
            "exposure": model["beneficiaries"],
            "momentum": model["momentum"],
            "momentum_history": model["momentum_history"],
            "alerts": model["alerts"],
        },
    )
    st.success(f"Latest workbook export: {workbook}")
    for name, frame in {
        "properties": model["properties"],
        "ports": model["ports"],
        "projects": model["projects"],
        "reit_activity": model["reit_activity"],
        "reit_activity_history": model["reit_activity_history"],
        "exposure": model["beneficiaries"],
        "momentum": model["momentum"],
        "momentum_history": model["momentum_history"],
        "alerts": model["alerts"],
    }.items():
        csv_download(f"Download {name}.csv", frame, f"{name}.csv")

st.caption("REIT exposure defaults to the industrial REIT market exposure workbook. Port, TEU, and project data are illustrative until replaced with verified source updates.")
