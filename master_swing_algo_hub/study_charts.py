"""HD interactive vector study charts (Altair) for the Beginner's Swing Trading Chart Study Guide."""

from __future__ import annotations

import altair as alt
import numpy as np
import pandas as pd


def render_case_study_hd_chart(chart_data: dict) -> alt.LayerChart:
    """Render a crisp, interactive HD vector Altair chart for a real NSE case-study stock."""
    ser = chart_data["series"]
    lvl = chart_data["summary"]["levels"]

    df_chart = pd.DataFrame({
        "Date": pd.to_datetime(ser["dates"]),
        "Close": ser["close"],
        "20 EMA": ser["ema20"],
        "50 EMA": ser["ema50"],
        "200 SMA": ser["sma200"],
        "Entry": [lvl["entry"]] * len(ser["dates"]),
        "SL": [lvl["stop_loss"]] * len(ser["dates"]),
        "Target": [lvl["target"]] * len(ser["dates"]),
    })

    series_order = ["Close", "20 EMA", "50 EMA", "200 SMA", "Entry", "SL", "Target"]
    series_colors = ["#0f172a", "#0d9488", "#d97706", "#7c3aed", "#0284c7", "#e11d48", "#059669"]

    melted = df_chart.melt(
        id_vars=["Date"], value_vars=series_order, var_name="Series", value_name="Price"
    ).dropna()
    melted["Style"] = melted["Series"].apply(lambda x: "Level" if x in ("Entry", "SL", "Target") else "Price")

    legend_sel = alt.selection_point(fields=["Series"], bind="legend", toggle="true")
    hover = alt.selection_point(fields=["Date"], nearest=True, on="pointerover", empty=False)

    color_enc = alt.Color(
        "Series:N",
        sort=series_order,
        scale=alt.Scale(domain=series_order, range=series_colors),
        legend=alt.Legend(title="Series (click to highlight)", orient="right"),
    )

    lines = alt.Chart(melted).mark_line(strokeWidth=2.2).encode(
        x=alt.X("Date:T", title=None),
        y=alt.Y("Price:Q", scale=alt.Scale(zero=False), title="Price (₹)"),
        color=color_enc,
        strokeDash=alt.StrokeDash(
            "Style:N",
            scale=alt.Scale(domain=["Price", "Level"], range=[[1, 0], [6, 4]]),
            legend=None,
        ),
        opacity=alt.condition(legend_sel, alt.value(1.0), alt.value(0.15)),
    ).add_params(legend_sel)

    points = lines.mark_point(filled=True, size=55).encode(
        opacity=alt.condition(hover, alt.value(1.0), alt.value(0.0)),
    )

    tooltip_fields = [alt.Tooltip("Date:T", title="Date", format="%d %b %Y")] + [
        alt.Tooltip(f"{col}:Q", title=col, format=",.2f") for col in series_order
    ]
    crosshair = alt.Chart(df_chart).mark_rule(color="#94a3b8", strokeDash=[3, 3], strokeWidth=1).encode(
        x="Date:T",
        opacity=alt.condition(hover, alt.value(0.85), alt.value(0.0)),
        tooltip=tooltip_fields,
    ).add_params(hover)

    return alt.layer(lines, points, crosshair).properties(height=340).interactive()


def render_4layer_confluence_chart() -> alt.VConcatChart:
    """HD Chart 1: 4-Layer Confluence Pullback Entry (20/50 EMA, 200 SMA + RSI 40-50 zone)."""
    rng = np.random.default_rng(42)
    days = np.arange(1, 101)
    trend = 100 + 0.42 * days
    wave = 4.5 * np.sin(days / 7.5)
    # Create a clean pullback around day 58–66 onto the 50 EMA
    pullback = -7.5 * np.exp(-((days - 62) ** 2) / 22.0)
    noise = rng.normal(0, 0.9, size=len(days))
    close = np.round(trend + wave + pullback + noise, 2)

    df = pd.DataFrame({"Day": days, "Close": close})
    df["20 EMA"] = df["Close"].ewm(span=20, adjust=False).mean().round(2)
    df["50 EMA"] = df["Close"].ewm(span=50, adjust=False).mean().round(2)
    df["200 SMA"] = np.round(92 + 0.24 * days, 2)

    delta = df["Close"].diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    df["RSI(14)"] = (100 - 100 / (1 + rs)).fillna(55).round(1)

    entry_day = 64
    entry_px = float(df.loc[df["Day"] == entry_day, "Close"].iloc[0])
    entry_rsi = float(df.loc[df["Day"] == entry_day, "RSI(14)"].iloc[0])

    melted = df.melt(id_vars=["Day"], value_vars=["Close", "20 EMA", "50 EMA", "200 SMA"], var_name="Series", value_name="Price")
    price_lines = alt.Chart(melted).mark_line(strokeWidth=2.2).encode(
        x=alt.X("Day:Q", title=None),
        y=alt.Y("Price:Q", scale=alt.Scale(zero=False), title="Price (₹)"),
        color=alt.Color(
            "Series:N",
            scale=alt.Scale(
                domain=["Close", "20 EMA", "50 EMA", "200 SMA"],
                range=["#0f172a", "#0d9488", "#d97706", "#7c3aed"],
            ),
            legend=alt.Legend(orient="top"),
        ),
        tooltip=["Day:Q", "Series:N", alt.Tooltip("Price:Q", format=",.2f")],
    )

    marker_df = pd.DataFrame([{"Day": entry_day, "Price": entry_px, "Note": "Confluence Entry (50 EMA + RSI 40–50 Dip)"}])
    entry_pt = alt.Chart(marker_df).mark_point(filled=True, size=140, color="#10b981", stroke="#064e3b", strokeWidth=2).encode(
        x="Day:Q", y="Price:Q", tooltip=["Note:N", "Day:Q", "Price:Q"]
    )
    entry_txt = alt.Chart(marker_df).mark_text(dy=-18, fontWeight="bold", color="#047857", fontSize=11).encode(
        x="Day:Q", y="Price:Q", text=alt.value("▲ Confluence Pullback Entry")
    )

    top_chart = (price_lines + entry_pt + entry_txt).properties(height=260, title="4-Layer Confluence: Price + 20/50 EMA + 200 SMA")

    # RSI Panel with 40–50 Bullish Pullback Zone
    rsi_band = alt.Chart(pd.DataFrame([{"y1": 40, "y2": 50}])).mark_rect(opacity=0.18, color="#10b981").encode(
        y="y1:Q", y2="y2:Q"
    )
    rsi_line = alt.Chart(df).mark_line(color="#6366f1", strokeWidth=2).encode(
        x=alt.X("Day:Q", title="Trading Sessions"),
        y=alt.Y("RSI(14):Q", scale=alt.Scale(domain=[20, 85]), title="RSI(14)"),
        tooltip=["Day:Q", "RSI(14):Q"],
    )
    rsi_pt = alt.Chart(pd.DataFrame([{"Day": entry_day, "RSI": entry_rsi}])).mark_point(
        filled=True, size=110, color="#10b981"
    ).encode(x="Day:Q", y="RSI:Q")
    rsi_lbl = alt.Chart(pd.DataFrame([{"Day": 15, "RSI": 45}])).mark_text(
        color="#047857", fontSize=10, fontWeight="bold"
    ).encode(x="Day:Q", y="RSI:Q", text=alt.value("Bullish Pullback Zone (40–50)"))

    bot_chart = (rsi_band + rsi_line + rsi_pt + rsi_lbl).properties(height=130)
    return alt.vconcat(top_chart, bot_chart).resolve_scale(x="shared")


def render_cup_and_handle_chart() -> alt.LayerChart:
    """HD Chart 2: Cup & Handle Bullish Breakout Pattern."""
    x_cup = np.linspace(0, 68, 69)
    y_cup = 100 - 15 * np.sin(np.pi * x_cup / 68.0)

    x_handle = np.linspace(69, 86, 18)
    y_handle = 100 - 4.2 * np.sin(np.pi * (x_handle - 68) / 18.0)

    x_break = np.linspace(87, 108, 22)
    y_break = 100.5 + 0.85 * (x_break - 87)

    x = np.concatenate([x_cup, x_handle, x_break])
    y = np.round(np.concatenate([y_cup, y_handle, y_break]), 2)
    phase = (["Cup Base"] * len(x_cup)) + (["Handle Consolidation"] * len(x_handle)) + (["Breakout Expansion"] * len(x_break))
    df = pd.DataFrame({"Day": x, "Price": y, "Phase": phase})

    line = alt.Chart(df).mark_line(strokeWidth=2.6).encode(
        x=alt.X("Day:Q", title="Time Progression (Sessions)"),
        y=alt.Y("Price:Q", scale=alt.Scale(domain=[82, 122]), title="Price (₹)"),
        color=alt.Color(
            "Phase:N",
            scale=alt.Scale(
                domain=["Cup Base", "Handle Consolidation", "Breakout Expansion"],
                range=["#2563eb", "#f59e0b", "#10b981"],
            ),
            legend=alt.Legend(orient="top"),
        ),
        tooltip=["Day:Q", "Price:Q", "Phase:N"],
    )

    neckline = alt.Chart(pd.DataFrame([{"y": 100}])).mark_rule(color="#e11d48", strokeDash=[6, 4], strokeWidth=1.8).encode(y="y:Q")
    target = alt.Chart(pd.DataFrame([{"y": 115}])).mark_rule(color="#059669", strokeDash=[5, 4], strokeWidth=1.5).encode(y="y:Q")

    ann = pd.DataFrame([
        {"Day": 34, "Price": 84, "Text": "Rounding Cup Base (Depth = ₹15)"},
        {"Day": 77, "Price": 93.5, "Text": "Tight Handle"},
        {"Day": 87, "Price": 100.5, "Text": "▲ Breakout Entry (Vol > 2x Avg)"},
        {"Day": 50, "Price": 116.5, "Text": "Projected Target = Neckline + Cup Depth (₹115)"},
    ])
    pts = alt.Chart(ann.iloc[[2]]).mark_point(filled=True, size=140, color="#10b981", stroke="#064e3b", strokeWidth=2).encode(x="Day:Q", y="Price:Q")
    txts = alt.Chart(ann).mark_text(dy=-12, fontSize=11, fontWeight="bold", color="#0f172a").encode(x="Day:Q", y="Price:Q", text="Text:N")

    return (line + neckline + target + pts + txts).properties(height=340, title="Cup & Handle Pattern — Structure, Neckline & Measured Target").interactive()


def render_double_bottom_chart() -> alt.LayerChart:
    """HD Chart 3: Double Bottom ('W') Bullish Reversal."""
    pts_x = [0, 20, 36, 52, 66, 85, 100]
    pts_y = [112, 85, 98, 85.5, 101, 114, 126]
    x = np.linspace(0, 100, 101)
    y = np.round(np.interp(x, pts_x, pts_y), 2)
    df = pd.DataFrame({"Day": x, "Price": y})

    line = alt.Chart(df).mark_line(color="#0d9488", strokeWidth=2.6).encode(
        x=alt.X("Day:Q", title="Time Progression (Sessions)"),
        y=alt.Y("Price:Q", scale=alt.Scale(domain=[80, 132]), title="Price (₹)"),
        tooltip=["Day:Q", "Price:Q"],
    )
    support = alt.Chart(pd.DataFrame([{"y": 85}])).mark_rule(color="#2563eb", strokeDash=[5, 4], strokeWidth=1.6).encode(y="y:Q")
    neckline = alt.Chart(pd.DataFrame([{"y": 98}])).mark_rule(color="#f59e0b", strokeDash=[6, 4], strokeWidth=1.8).encode(y="y:Q")

    ann = pd.DataFrame([
        {"Day": 20, "Price": 85, "Text": "Bottom 1 (Demand Zone ₹85)"},
        {"Day": 52, "Price": 85.5, "Text": "Bottom 2 (Higher/Equal Low)"},
        {"Day": 64, "Price": 98.5, "Text": "▲ Neckline Breakout Trigger (₹98)"},
        {"Day": 85, "Price": 114, "Text": "Target ≈ Neckline + Height (₹111+)"},
    ])
    dots = alt.Chart(ann.iloc[[0, 1, 2]]).mark_point(filled=True, size=130, color="#10b981", stroke="#064e3b", strokeWidth=2).encode(x="Day:Q", y="Price:Q")
    txts = alt.Chart(ann).mark_text(dy=-14, fontSize=11, fontWeight="bold", color="#0f172a").encode(x="Day:Q", y="Price:Q", text="Text:N")

    return (line + support + neckline + dots + txts).properties(height=340, title="Double Bottom ('W') Reversal — Twin Support Lows & Neckline Breakout").interactive()


def render_trade_lifecycle_chart() -> alt.LayerChart:
    """HD Chart 4: Complete 6-Phase Master Swing Trade Lifecycle."""
    days = np.arange(1, 26)
    prices = [
        200, 198.5, 197, 199, 202,
        210, 214, 216, 220, 225,
        222, 228, 240, 248, 258,
        270, 282, 295, 290, 300,
        285, 274, 266, 260, 255,
    ]
    df = pd.DataFrame({"Day": days, "Close": prices})
    df["10 EMA"] = df["Close"].ewm(span=10, adjust=False).mean().round(2)

    price_line = alt.Chart(df).mark_line(color="#0f172a", strokeWidth=2.5).encode(
        x=alt.X("Day:Q", title="Trading Sessions (Days)"),
        y=alt.Y("Close:Q", scale=alt.Scale(domain=[185, 315]), title="Price (₹)"),
        tooltip=["Day:Q", "Close:Q", "10 EMA:Q"],
    )
    ema_line = alt.Chart(df).mark_line(color="#0d9488", strokeDash=[5, 4], strokeWidth=1.8).encode(
        x="Day:Q", y="10 EMA:Q"
    )

    events = pd.DataFrame([
        {"Day": 5, "Close": 202, "Phase": "1st Entry: ₹202 (SL ₹193)", "Color": "#10b981"},
        {"Day": 10, "Close": 225, "Phase": "SL → Breakeven (₹202)", "Color": "#0284c7"},
        {"Day": 12, "Close": 228, "Phase": "2nd Entry Pyramid (₹228)", "Color": "#7c3aed"},
        {"Day": 18, "Close": 295, "Phase": "Sell 75% Into Strength (+46%)", "Color": "#f59e0b"},
        {"Day": 21, "Close": 285, "Phase": "Final 25% Exit (10 EMA Cut)", "Color": "#e11d48"},
    ])
    pts = alt.Chart(events).mark_point(filled=True, size=150, stroke="#ffffff", strokeWidth=1.5).encode(
        x="Day:Q", y="Close:Q", color=alt.Color("Color:N", scale=None), tooltip=["Day:Q", "Close:Q", "Phase:N"]
    )
    txts = alt.Chart(events).mark_text(dy=-16, fontSize=10.5, fontWeight="bold", color="#0f172a").encode(
        x="Day:Q", y="Close:Q", text="Phase:N"
    )

    return (price_line + ema_line + pts + txts).properties(height=360, title="6-Phase Master Trade Lifecycle (Entry → Breakeven → Pyramid → Climax Sell → 10 EMA Trail)").interactive()


def render_sr_setups_chart() -> alt.LayerChart:
    """HD Chart 5: Support & Resistance — Bounce, Breakout & Retest (Role Reversal), and Fakeout."""
    x = np.arange(0, 61)
    y = np.interp(
        x,
        [0, 10, 18, 26, 33, 40, 48, 54, 60],
        [485, 502, 496, 518, 503, 526, 534, 520, 544],
    )
    df = pd.DataFrame({"Day": x, "Price": np.round(y, 2)})

    zone = alt.Chart(pd.DataFrame([{"y1": 496, "y2": 504}])).mark_rect(opacity=0.20, color="#6366f1").encode(
        y="y1:Q", y2="y2:Q"
    )
    line = alt.Chart(df).mark_line(color="#0f172a", strokeWidth=2.5).encode(
        x=alt.X("Day:Q", title="Trading Sessions"),
        y=alt.Y("Price:Q", scale=alt.Scale(domain=[480, 552]), title="Price (₹)"),
        tooltip=["Day:Q", "Price:Q"],
    )
    ann = pd.DataFrame([
        {"Day": 10, "Price": 502, "Text": "1. Old Resistance Zone (₹496–504)"},
        {"Day": 26, "Price": 518, "Text": "2. Confirmed Breakout"},
        {"Day": 33, "Price": 503, "Text": "▲ 3. Low-Vol Retest Entry (Role Reversal)"},
        {"Day": 54, "Price": 520, "Text": "4. Higher Low Continuation"},
    ])
    pts = alt.Chart(ann.iloc[[2]]).mark_point(filled=True, size=150, color="#10b981", stroke="#064e3b", strokeWidth=2).encode(x="Day:Q", y="Price:Q")
    txts = alt.Chart(ann).mark_text(dy=-14, fontSize=11, fontWeight="bold", color="#0f172a").encode(x="Day:Q", y="Price:Q", text="Text:N")

    return (zone + line + pts + txts).properties(height=330, title="Support & Resistance Zones — Breakout & Retest (Role Reversal) Setup").interactive()
