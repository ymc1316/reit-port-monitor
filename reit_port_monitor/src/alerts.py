from __future__ import annotations

import pandas as pd


def generate_alerts(
    exposure: pd.DataFrame,
    momentum: pd.DataFrame,
    projects: pd.DataFrame,
    thresholds: dict[str, float],
) -> pd.DataFrame:
    """Generate rule-based alerts for port momentum and REIT exposure changes."""
    alerts = []
    if momentum.empty:
        return pd.DataFrame(columns=["severity", "alert_type", "port_id", "port_name", "reit", "reason", "source"])
    port_names = momentum.set_index("port_id")["port_name"].to_dict()

    growth_cutoff = thresholds.get("loaded_import_yoy_growth", 0.10)
    for _, row in momentum.iterrows():
        if row.get("yoy_loaded_import_growth", 0) > growth_cutoff:
            alerts.append(
                {
                    "severity": "High",
                    "alert_type": "Port volume acceleration",
                    "port_id": row.port_id,
                    "port_name": row.port_name,
                    "reit": "All exposed",
                    "reason": f"Loaded import TEUs are up {row.yoy_loaded_import_growth:.1%} YoY.",
                    "source": "monthly_teu",
                }
            )
        if row.get("three_month_momentum", 0) > 0 and row.get("port_momentum_score", 0) > 0.65:
            alerts.append(
                {
                    "severity": "Medium",
                    "alert_type": "Momentum inflection",
                    "port_id": row.port_id,
                    "port_name": row.port_name,
                    "reit": "All exposed",
                    "reason": f"Three-month TEU momentum is positive at {row.three_month_momentum:.1%}.",
                    "source": "monthly_teu",
                }
            )

    if not exposure.empty:
        near_cutoff = thresholds.get("reit_near_accelerating_port_pct", 0.10)
        joined = exposure.merge(momentum[["port_id", "port_name", "port_momentum_score"]], on=["port_id", "port_name"], how="left")
        hot = joined[(joined["percent_of_reit_portfolio"] > near_cutoff) & (joined["port_momentum_score"] > 0.60)]
        for _, row in hot.iterrows():
            alerts.append(
                {
                    "severity": "High",
                    "alert_type": "REIT concentration near hot port",
                    "port_id": row.port_id,
                    "port_name": row.port_name,
                    "reit": row.reit,
                    "reason": f"{row.reit} has {row.percent_of_reit_portfolio:.1%} of square footage within 100 miles of {row.port_name}.",
                    "source": "exposure_engine",
                }
            )

        mean = joined.groupby("port_id")["port_exposure_score"].transform("mean")
        std = joined.groupby("port_id")["port_exposure_score"].transform("std").replace(0, pd.NA)
        z = (joined["port_exposure_score"] - mean) / std
        unusual = joined[(z > thresholds.get("high_exposure_z_score", 1.5)) & (joined["port_momentum_score"] > 0.55)]
        for _, row in unusual.iterrows():
            alerts.append(
                {
                    "severity": "Medium",
                    "alert_type": "Unusual relative exposure",
                    "port_id": row.port_id,
                    "port_name": row.port_name,
                    "reit": row.reit,
                    "reason": f"{row.reit} screens as an outlier exposure to a port with improving volume momentum.",
                    "source": "exposure_engine",
                }
            )

    if not projects.empty and not exposure.empty:
        project_ports = projects[projects["status"].astype(str).str.lower().isin(["active", "planned", "under construction"])]
        exposed_ports = set(exposure.loc[exposure["sqft_25_50"] + exposure["sqft_10_25"] + exposure["sqft_5_10"] + exposure["sqft_0_5"] > 0, "port_id"])
        for _, project in project_ports[project_ports["port_id"].isin(exposed_ports)].iterrows():
            affected = ", ".join(sorted(exposure.loc[exposure["port_id"] == project.port_id, "reit"].dropna().unique())[:6])
            alerts.append(
                {
                    "severity": "Medium",
                    "alert_type": "Project near owned assets",
                    "port_id": project.port_id,
                    "port_name": port_names.get(project.port_id, project.port_id),
                    "reit": affected or "N/A",
                    "reason": f"{project.project_name} is tagged {project.project_type} with expected completion {project.expected_completion_date.date() if pd.notna(project.expected_completion_date) else 'TBD'}.",
                    "source": project.source_url,
                }
            )

    return pd.DataFrame(alerts).drop_duplicates() if alerts else pd.DataFrame(columns=["severity", "alert_type", "port_id", "port_name", "reit", "reason", "source"])
