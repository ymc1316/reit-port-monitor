from __future__ import annotations

from math import asin, cos, radians, sin, sqrt

import pandas as pd


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance in miles."""
    radius_miles = 3958.8
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 2 * radius_miles * asin(sqrt(a))


def distance_band(distance: float) -> str | None:
    """Return the configured distance band label for a distance in miles."""
    if distance <= 5:
        return "band_0_5"
    if distance <= 10:
        return "band_5_10"
    if distance <= 25:
        return "band_10_25"
    if distance <= 50:
        return "band_25_50"
    if distance <= 100:
        return "band_50_100"
    return None


def property_port_distances(properties: pd.DataFrame, ports: pd.DataFrame) -> pd.DataFrame:
    """Create property-to-port distance records within 100 miles."""
    records = []
    for _, prop in properties.dropna(subset=["latitude", "longitude"]).iterrows():
        for _, port in ports.dropna(subset=["latitude", "longitude"]).iterrows():
            miles = haversine_miles(prop.latitude, prop.longitude, port.latitude, port.longitude)
            band = distance_band(miles)
            if band:
                records.append(
                    {
                        "property_id": prop.property_id,
                        "reit": prop.reit,
                        "property_name": prop.property_name,
                        "market": prop.market,
                        "submarket": prop.submarket,
                        "square_feet": prop.square_feet,
                        "clear_height": prop.clear_height,
                        "year_built": prop.year_built,
                        "latitude": prop.latitude,
                        "longitude": prop.longitude,
                        "port_id": port.port_id,
                        "port_name": port.port_name,
                        "distance_miles": miles,
                        "distance_band": band,
                    }
                )
    return pd.DataFrame(records)


def exposure_by_reit_port(distances: pd.DataFrame, properties: pd.DataFrame, weights: dict[str, float]) -> pd.DataFrame:
    """Aggregate square footage exposure by REIT and port."""
    if distances.empty:
        return pd.DataFrame()
    portfolio_sqft = properties.groupby("reit", dropna=False)["square_feet"].sum().rename("reit_total_sqft")
    pivot = distances.pivot_table(
        index=["reit", "port_id", "port_name"],
        columns="distance_band",
        values="square_feet",
        aggfunc="sum",
        fill_value=0,
    ).reset_index()
    for band in ["band_0_5", "band_5_10", "band_10_25", "band_25_50", "band_50_100"]:
        if band not in pivot.columns:
            pivot[band] = 0
    pivot["total_exposed_sqft"] = pivot[[c for c in pivot.columns if c.startswith("band_")]].sum(axis=1)
    pivot["weighted_exposure_sqft"] = sum(pivot[band] * weight for band, weight in weights.items())
    pivot = pivot.merge(portfolio_sqft, on="reit", how="left")
    pivot["percent_of_reit_portfolio"] = pivot["total_exposed_sqft"] / pivot["reit_total_sqft"]
    pivot["port_exposure_score"] = pivot["weighted_exposure_sqft"] / pivot["reit_total_sqft"]
    rename = {
        "band_0_5": "sqft_0_5",
        "band_5_10": "sqft_5_10",
        "band_10_25": "sqft_10_25",
        "band_25_50": "sqft_25_50",
        "band_50_100": "sqft_50_100",
    }
    return pivot.rename(columns=rename).sort_values(["port_exposure_score", "total_exposed_sqft"], ascending=False)


def port_momentum(monthly: pd.DataFrame, projects: pd.DataFrame, ports: pd.DataFrame, weights: dict[str, float]) -> pd.DataFrame:
    """Calculate latest port momentum metrics and weighted score."""
    history = port_momentum_history(monthly, projects, ports, weights)
    if history.empty:
        return history
    latest_idx = history.sort_values("month").groupby("port_id")["month"].idxmax()
    return history.loc[latest_idx].sort_values("port_momentum_score", ascending=False).reset_index(drop=True)


def port_momentum_history(monthly: pd.DataFrame, projects: pd.DataFrame, ports: pd.DataFrame, weights: dict[str, float]) -> pd.DataFrame:
    """Calculate monthly port momentum metrics and weighted scores."""
    frames = []
    for port_id, group in monthly.sort_values("month").groupby("port_id"):
        g = group.copy()
        g["ma3"] = g["total_teu"].rolling(3).mean()
        g["ma6"] = g["total_teu"].rolling(6).mean()
        g["yoy_loaded_import_growth"] = g["loaded_import_teu"].pct_change(12)
        g["three_month_momentum"] = g["ma3"].pct_change(3)
        g["empty_container_ratio"] = g["empty_teu"] / g["total_teu"]
        first_imports = g["loaded_import_teu"].iloc[0]
        fallback_growth = g["loaded_import_teu"] / first_imports - 1 if first_imports else 0
        g["yoy_loaded_import_growth"] = g["yoy_loaded_import_growth"].fillna(fallback_growth)
        g["volume_percentile_12m"] = g["total_teu"].rolling(12, min_periods=1).apply(lambda values: pd.Series(values).rank(pct=True).iloc[-1])
        frames.append(g)
    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames, ignore_index=True)

    project_scores = projects.groupby("port_id").agg(
        active_projects=("project_id", "count"),
        capacity_added_teu=("capacity_added_teu", "sum"),
        rail_projects=("rail_related_boolean", "sum"),
        inland_projects=("inland_port_related_boolean", "sum"),
    ).reset_index()
    out = out.merge(project_scores, on="port_id", how="left").fillna(
        {"active_projects": 0, "capacity_added_teu": 0, "rail_projects": 0, "inland_projects": 0}
    )
    out["project_score"] = (out["active_projects"].clip(upper=5) / 5 + out["capacity_added_teu"].clip(upper=2_000_000) / 2_000_000) / 2
    out["rail_connectivity_score"] = ((out["rail_projects"] + out["inland_projects"]).clip(upper=3) / 3)

    for col in ["yoy_loaded_import_growth", "three_month_momentum"]:
        out[col] = out[col].fillna(0)
        out[f"{col}_norm"] = ((out[col].clip(-0.2, 0.3) + 0.2) / 0.5).clip(0, 1)

    out["port_momentum_score"] = (
        weights["yoy_loaded_import_growth"] * out["yoy_loaded_import_growth_norm"]
        + weights["three_month_momentum"] * out["three_month_momentum_norm"]
        + weights["volume_percentile_12m"] * out["volume_percentile_12m"].fillna(0)
        + weights["project_score"] * out["project_score"]
        + weights["rail_connectivity_score"] * out["rail_connectivity_score"]
    )
    keep = [
        "port_id",
        "month",
        "total_teu",
        "loaded_import_teu",
        "loaded_export_teu",
        "empty_teu",
        "ma3",
        "ma6",
        "yoy_loaded_import_growth",
        "three_month_momentum",
        "empty_container_ratio",
        "volume_percentile_12m",
        "active_projects",
        "capacity_added_teu",
        "rail_connectivity_score",
        "project_score",
        "port_momentum_score",
    ]
    return out[keep].merge(ports[["port_id", "port_name", "city", "state"]], on="port_id", how="left")


def beneficiary_scores(exposure: pd.DataFrame, momentum: pd.DataFrame) -> pd.DataFrame:
    """Combine REIT exposure and port momentum scores."""
    if exposure.empty or momentum.empty:
        return pd.DataFrame()
    out = exposure.merge(momentum[["port_id", "port_momentum_score"]], on="port_id", how="left")
    out["port_momentum_score"] = out["port_momentum_score"].fillna(0)
    out["beneficiary_score"] = out["port_exposure_score"] * out["port_momentum_score"]
    return out.sort_values("beneficiary_score", ascending=False)


def reit_port_activity_summary(
    distances: pd.DataFrame,
    properties: pd.DataFrame,
    exposure: pd.DataFrame,
    momentum: pd.DataFrame,
    weights: dict[str, float],
) -> pd.DataFrame:
    """Summarize each REIT's port dependence and exposure-weighted port activity.

    Portfolio dependence uses unique REIT-market/property exposure within 100
    miles of at least one tracked port, so markets near multiple ports are not
    double-counted. Port activity metrics are weighted by REIT-port exposure
    scores to show which REITs are most levered to current port momentum.
    """
    columns = [
        "reit",
        "reit_total_sqft",
        "port_dependent_sqft",
        "port_dependent_pct",
        "weighted_port_exposure_score",
        "weighted_loaded_import_yoy_growth",
        "weighted_empty_container_ratio",
        "weighted_port_momentum_score",
        "weighted_three_month_momentum",
        "beneficiary_score",
        "top_exposed_ports",
    ]
    if properties.empty:
        return pd.DataFrame(columns=columns)

    totals = properties.groupby("reit", dropna=False)["square_feet"].sum().rename("reit_total_sqft").reset_index()
    if distances.empty:
        out = totals.copy()
        out["port_dependent_sqft"] = 0.0
        out["port_dependent_pct"] = 0.0
        out["weighted_port_exposure_score"] = 0.0
        out["weighted_loaded_import_yoy_growth"] = 0.0
        out["weighted_empty_container_ratio"] = 0.0
        out["weighted_port_momentum_score"] = 0.0
        out["weighted_three_month_momentum"] = 0.0
        out["beneficiary_score"] = 0.0
        out["top_exposed_ports"] = ""
        return out[columns]

    unique_exposed = distances.drop_duplicates(["reit", "property_id"])
    dependent = unique_exposed.groupby("reit", dropna=False)["square_feet"].sum().rename("port_dependent_sqft").reset_index()

    distance_weights = distances.copy()
    distance_weights["distance_weight"] = distance_weights["distance_band"].map(weights).fillna(0)
    max_property_weight = distance_weights.groupby(["reit", "property_id"], dropna=False).agg(
        square_feet=("square_feet", "first"),
        distance_weight=("distance_weight", "max"),
    )
    max_property_weight["weighted_property_sqft"] = max_property_weight["square_feet"] * max_property_weight["distance_weight"]
    weighted = max_property_weight.groupby("reit", dropna=False)["weighted_property_sqft"].sum().rename("weighted_property_sqft").reset_index()

    out = totals.merge(dependent, on="reit", how="left").merge(weighted, on="reit", how="left")
    out[["port_dependent_sqft", "weighted_property_sqft"]] = out[["port_dependent_sqft", "weighted_property_sqft"]].fillna(0)
    out["port_dependent_pct"] = out["port_dependent_sqft"] / out["reit_total_sqft"].replace(0, pd.NA)
    out["weighted_port_exposure_score"] = out["weighted_property_sqft"] / out["reit_total_sqft"].replace(0, pd.NA)

    if not exposure.empty and not momentum.empty:
        joined = exposure.merge(
            momentum[
                [
                    "port_id",
                    "yoy_loaded_import_growth",
                    "empty_container_ratio",
                    "port_momentum_score",
                    "three_month_momentum",
                ]
            ],
            on="port_id",
            how="left",
        )
        joined["metric_weight"] = joined["port_exposure_score"].fillna(0)
        joined["beneficiary_score"] = joined["metric_weight"] * joined["port_momentum_score"].fillna(0)

        metric_records = []
        for reit, group in joined.groupby("reit", dropna=False):
            weight_sum = group["metric_weight"].sum()
            if weight_sum:
                record = {
                    "reit": reit,
                    "weighted_loaded_import_yoy_growth": (group["yoy_loaded_import_growth"].fillna(0) * group["metric_weight"]).sum() / weight_sum,
                    "weighted_empty_container_ratio": (group["empty_container_ratio"].fillna(0) * group["metric_weight"]).sum() / weight_sum,
                    "weighted_port_momentum_score": (group["port_momentum_score"].fillna(0) * group["metric_weight"]).sum() / weight_sum,
                    "weighted_three_month_momentum": (group["three_month_momentum"].fillna(0) * group["metric_weight"]).sum() / weight_sum,
                    "beneficiary_score": group["beneficiary_score"].sum(),
                }
            else:
                record = {
                    "reit": reit,
                    "weighted_loaded_import_yoy_growth": 0.0,
                    "weighted_empty_container_ratio": 0.0,
                    "weighted_port_momentum_score": 0.0,
                    "weighted_three_month_momentum": 0.0,
                    "beneficiary_score": 0.0,
                }
            top_ports = group.sort_values("port_exposure_score", ascending=False).head(3)
            record["top_exposed_ports"] = ", ".join(top_ports["port_name"].astype(str).tolist())
            metric_records.append(record)

        metrics = pd.DataFrame(metric_records)
        out = out.merge(metrics, on="reit", how="left")
    else:
        out["weighted_loaded_import_yoy_growth"] = 0.0
        out["weighted_empty_container_ratio"] = 0.0
        out["weighted_port_momentum_score"] = 0.0
        out["weighted_three_month_momentum"] = 0.0
        out["beneficiary_score"] = 0.0
        out["top_exposed_ports"] = ""

    fill_cols = [
        "port_dependent_pct",
        "weighted_port_exposure_score",
        "weighted_loaded_import_yoy_growth",
        "weighted_empty_container_ratio",
        "weighted_port_momentum_score",
        "weighted_three_month_momentum",
        "beneficiary_score",
    ]
    out[fill_cols] = out[fill_cols].fillna(0)
    out["top_exposed_ports"] = out["top_exposed_ports"].fillna("")
    return out[columns].sort_values(["beneficiary_score", "port_dependent_pct"], ascending=False)


def reit_port_activity_history(exposure: pd.DataFrame, momentum_history: pd.DataFrame) -> pd.DataFrame:
    """Roll monthly port metrics up to each REIT using REIT-port exposure weights."""
    columns = [
        "month",
        "reit",
        "weighted_loaded_import_yoy_growth",
        "weighted_empty_container_ratio",
        "weighted_port_momentum_score",
        "weighted_three_month_momentum",
        "beneficiary_score",
    ]
    if exposure.empty or momentum_history.empty:
        return pd.DataFrame(columns=columns)

    joined = exposure[["reit", "port_id", "port_exposure_score"]].merge(
        momentum_history[
            [
                "month",
                "port_id",
                "yoy_loaded_import_growth",
                "empty_container_ratio",
                "port_momentum_score",
                "three_month_momentum",
            ]
        ],
        on="port_id",
        how="inner",
    )
    joined["metric_weight"] = joined["port_exposure_score"].fillna(0)
    joined["beneficiary_contribution"] = joined["metric_weight"] * joined["port_momentum_score"].fillna(0)

    records = []
    for (month, reit), group in joined.groupby(["month", "reit"], dropna=False):
        weight_sum = group["metric_weight"].sum()
        if weight_sum:
            records.append(
                {
                    "month": month,
                    "reit": reit,
                    "weighted_loaded_import_yoy_growth": (group["yoy_loaded_import_growth"].fillna(0) * group["metric_weight"]).sum() / weight_sum,
                    "weighted_empty_container_ratio": (group["empty_container_ratio"].fillna(0) * group["metric_weight"]).sum() / weight_sum,
                    "weighted_port_momentum_score": (group["port_momentum_score"].fillna(0) * group["metric_weight"]).sum() / weight_sum,
                    "weighted_three_month_momentum": (group["three_month_momentum"].fillna(0) * group["metric_weight"]).sum() / weight_sum,
                    "beneficiary_score": group["beneficiary_contribution"].sum(),
                }
            )

    return pd.DataFrame(records, columns=columns).sort_values(["reit", "month"])
