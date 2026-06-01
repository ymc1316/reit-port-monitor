from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots


def national_map(properties: pd.DataFrame, ports: pd.DataFrame, selected_reits: list[str] | None = None) -> go.Figure:
    """Build a national map with REIT assets and port markers."""
    props = properties.copy()
    if selected_reits:
        props = props[props["reit"].isin(selected_reits)]

    fig = go.Figure()
    if not props.empty:
        prop_fig = px.scatter_mapbox(
            props,
            lat="latitude",
            lon="longitude",
            color="reit",
            size="square_feet",
            hover_name="property_name",
            hover_data=["market", "submarket", "square_feet"],
            zoom=3,
            height=650,
        )
        for trace in prop_fig.data:
            trace.name = f"Property: {trace.name}"
            fig.add_trace(trace)

    fig.add_trace(
        go.Scattermapbox(
            lat=ports["latitude"],
            lon=ports["longitude"],
            mode="markers",
            marker={"size": (ports["annual_teu"].fillna(0) / 250000).clip(8, 36), "color": "#d62828", "opacity": 0.70},
            text=ports["port_name"],
            hovertemplate="<b>%{text}</b><br>Annual TEU: %{customdata[0]:,.0f}<extra></extra>",
            customdata=ports[["annual_teu"]],
            name="Ports",
        )
    )
    fig.update_layout(
        mapbox_style="carto-positron",
        margin={"r": 0, "t": 0, "l": 0, "b": 0},
        legend={"orientation": "h", "y": 0.01},
    )
    return fig


def teu_trend(monthly: pd.DataFrame, port_id: str) -> go.Figure:
    """Plot total TEUs and loaded imports for one port."""
    df = monthly[monthly["port_id"] == port_id].sort_values("month")
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=df["month"], y=df["total_teu"], name="Total TEU", mode="lines+markers"))
    fig.add_trace(go.Scatter(x=df["month"], y=df["loaded_import_teu"], name="Loaded imports", mode="lines+markers"))
    fig.update_layout(margin={"r": 10, "t": 25, "l": 10, "b": 10}, yaxis_title="TEUs")
    return fig


def all_port_teu_trends(monthly: pd.DataFrame, ports: pd.DataFrame) -> go.Figure:
    """Plot loaded import TEU trends for every tracked port as small multiples."""
    df = monthly.merge(ports[["port_id", "port_name"]], on="port_id", how="left").sort_values(["port_name", "month"])
    if df.empty:
        return go.Figure()

    fig = px.line(
        df,
        x="month",
        y="loaded_import_teu",
        facet_col="port_name",
        facet_col_wrap=4,
        markers=True,
        height=980,
        labels={"month": "", "loaded_import_teu": "Loaded import TEU"},
    )
    fig.for_each_annotation(lambda a: a.update(text=a.text.split("=")[-1]))
    fig.update_yaxes(matches=None, showticklabels=True)
    fig.update_layout(margin={"r": 10, "t": 30, "l": 10, "b": 10}, showlegend=False)
    return fig


def port_metric_comparison(momentum: pd.DataFrame) -> go.Figure:
    """Compare latest port momentum metrics across all ports."""
    if momentum.empty:
        return go.Figure()
    df = momentum.sort_values("port_momentum_score", ascending=False).copy()
    fig = make_subplots(
        rows=1,
        cols=3,
        subplot_titles=("Loaded Import YoY", "3-Month Momentum", "Empty Ratio"),
        horizontal_spacing=0.08,
    )
    metrics = [
        ("yoy_loaded_import_growth", "Loaded import YoY", "#1f77b4"),
        ("three_month_momentum", "3-month momentum", "#2ca02c"),
        ("empty_container_ratio", "Empty ratio", "#ff7f0e"),
    ]
    for idx, (col, name, color) in enumerate(metrics, start=1):
        fig.add_trace(
            go.Bar(
                x=df[col],
                y=df["port_name"],
                orientation="h",
                marker_color=color,
                text=df[col].map(lambda value: f"{value:.1%}"),
                textposition="auto",
                name=name,
                hovertemplate="<b>%{y}</b><br>" + name + ": %{x:.1%}<extra></extra>",
            ),
            row=1,
            col=idx,
        )
        fig.update_xaxes(tickformat=".0%", row=1, col=idx)
    fig.update_yaxes(categoryorder="array", categoryarray=df["port_name"].tolist()[::-1])
    fig.update_layout(height=650, margin={"r": 10, "t": 50, "l": 10, "b": 10}, showlegend=False)
    return fig


def reit_momentum_bar(summary: pd.DataFrame) -> go.Figure:
    """Chart exposure-weighted REIT port momentum scores."""
    if summary.empty:
        return go.Figure()
    df = summary.sort_values("weighted_port_momentum_score", ascending=False).copy()
    fig = px.bar(
        df,
        x="weighted_port_momentum_score",
        y="reit",
        orientation="h",
        color="weighted_three_month_momentum",
        color_continuous_scale="RdYlGn",
        text="weighted_port_momentum_score",
        hover_data={
            "weighted_port_momentum_score": ":.3f",
            "weighted_three_month_momentum": ":.1%",
            "weighted_loaded_import_yoy_growth": ":.1%",
            "weighted_empty_container_ratio": ":.1%",
            "port_dependent_pct": ":.1%",
            "reit": False,
        },
        labels={
            "weighted_port_momentum_score": "REIT momentum score",
            "weighted_three_month_momentum": "3-month momentum",
            "reit": "",
        },
        height=430,
    )
    fig.update_traces(texttemplate="%{text:.3f}", textposition="outside")
    fig.update_layout(
        yaxis={"categoryorder": "total ascending"},
        xaxis_title="Exposure-weighted port momentum score",
        coloraxis_colorbar={"title": "3-mo"},
        margin={"r": 10, "t": 20, "l": 10, "b": 10},
    )
    return fig


def reit_metric_history(history: pd.DataFrame, metric_group: str = "percent") -> go.Figure:
    """Chart REIT activity metrics through time."""
    if history.empty:
        return go.Figure()
    if metric_group == "score":
        metrics = {
            "weighted_port_momentum_score": "Momentum score",
            "beneficiary_score": "Beneficiary score",
        }
        tickformat = None
        y_title = "Score"
    else:
        metrics = {
            "weighted_loaded_import_yoy_growth": "Loaded import YoY",
            "weighted_empty_container_ratio": "Empty ratio",
            "weighted_three_month_momentum": "3-month momentum",
        }
        tickformat = ".0%"
        y_title = "Percent"

    available = [col for col in metrics if col in history.columns]
    df = history.melt(
        id_vars=["month", "reit"],
        value_vars=available,
        var_name="metric",
        value_name="value",
    )
    df["metric"] = df["metric"].map(metrics)
    fig = px.line(
        df,
        x="month",
        y="value",
        color="reit",
        facet_col="metric",
        facet_col_wrap=2,
        markers=True,
        height=520 if metric_group == "score" else 700,
        labels={"month": "", "value": y_title, "reit": "REIT"},
    )
    fig.for_each_annotation(lambda a: a.update(text=a.text.split("=")[-1]))
    fig.update_yaxes(matches=None, showticklabels=True, tickformat=tickformat)
    fig.update_layout(margin={"r": 10, "t": 30, "l": 10, "b": 10}, legend={"orientation": "h", "y": -0.12})
    return fig


def beneficiary_bar(scores: pd.DataFrame) -> go.Figure:
    """Chart top REIT-port beneficiary scores."""
    if scores.empty:
        return go.Figure()
    top = scores.head(15).copy()
    top["reit_port"] = top["reit"] + " / " + top["port_name"]
    fig = px.bar(top, x="beneficiary_score", y="reit_port", orientation="h", color="reit", text_auto=".3f")
    fig.update_layout(yaxis={"categoryorder": "total ascending"}, margin={"r": 10, "t": 20, "l": 10, "b": 10})
    return fig
