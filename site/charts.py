"""Charts for the After Sunset site.

One colour per energy source on every page, in one stacking order (validated for colour-blind
separation). Countries are never coloured: they get their own panel or a direct label.
Every chart ships with a data table and a CSV, so no value depends on hover or on colour.
"""

from __future__ import annotations

import html
import itertools
import json
import math
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
from IPython.display import HTML, display

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
PROC = ROOT / "data" / "processed"
DOWNLOADS = SITE / "downloads"

INK, INK2, GRID, AXIS, SURFACE = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#ffffff"
FONT = '"Inter", system-ui, -apple-system, "Segoe UI", sans-serif'

# Bottom-to-top stacking order and colours (validated: worst adjacent CVD delta E 11.8).
SOURCES = [
    ("nuclear", "Nuclear", "#6a4ce2"),
    ("coal", "Coal", "#ec4647"),
    ("hydro", "Hydro", "#257de0"),
    ("gas", "Gas", "#f47230"),
    ("thermal_mixed", "Thermal (all fuels)", "#f47230"),
    ("wind", "Wind", "#00b894"),
    ("solar", "Solar", "#f2a600"),
    ("battery", "Batteries", "#ee7fac"),
    ("pumped_storage", "Pumped storage", "#ee7fac"),
    ("imports_net", "Net imports", "#008a17"),
    ("other", "Other", "#a0a0a0"),
]
COLOR = {k: c for k, _, c in SOURCES}
LABEL = {k: lab for k, lab, _ in SOURCES}
FOLD = ("oil", "bio_other", "other")  # folded into one grey "Other"
OTHER_LABEL = {"DE": "Biomass and other", "CA": "Geothermal and other", "BR": "Other"}
LABEL_BY_GRID = {"IN": {"coal": "Coal and lignite"}}

GRIDS = {"BR": "Brazil", "CA": "California", "DE": "Germany", "IN": "India"}
WINDOWS = {
    "h1_2023": "Jan-Jun 2023",
    "h1_2024": "Jan-Jun 2024",
    "h1_2025": "Jan-Jun 2025",
    "h1_2026": "Jan-Jun 2026",
    "last12": "Dec 2025-Nov 2026",
}
SOURCE_NOTE = {
    "BR": "Data: ONS (CC BY), national grid (SIN).",
    "CA": "Data: U.S. EIA-930, California ISO balancing area.",
    "DE": "Data: energy-charts.info (Fraunhofer ISE), CC BY 4.0. Public net generation.",
    "IN": (
        "Data: NLDC SCADA readings (Grid-India), deposited by Mukherjee, Kalita and Kumar (2025), "
        "Mendeley Data, CC BY 4.0. Coal includes lignite."
    ),
}
REGION_ORDER = ("SE", "S", "NE", "N")
HOURS = [f"{h:02d}:00" for h in range(24)]
HOUR_TICKS = dict(tickvals=HOURS[::6], ticktext=["midnight", "6am", "noon", "6pm"], tickangle=0)


# ------------------------------------------------------------------ data
def summary() -> dict:
    return json.loads((PROC / "summary.json").read_text())


def typical(grid: str, window: str = "h1_2026") -> pd.DataFrame:
    """Typical day (mean of each local hour), GW, with the small sources folded into Other."""
    t = pd.read_parquet(PROC / "metrics" / f"typical_{grid}_{window}.parquet")
    t = t.drop(columns=["n_days"], errors="ignore") / 1000.0
    fold = [c for c in FOLD if c in t]
    if fold:
        t["other"] = t[fold].sum(axis=1, min_count=1)
        t = t.drop(columns=[c for c in fold if c != "other"])
    return t


def supply_cols(t: pd.DataFrame) -> list[str]:
    return [k for k, _, _ in SOURCES if k in t and t[k].abs().max() >= 0.05]


def label(key: str, grid: str | None = None) -> str:
    if key == "other" and grid:
        return OTHER_LABEL.get(grid, "Other")
    if grid and key in LABEL_BY_GRID.get(grid, {}):
        return LABEL_BY_GRID[grid][key]
    return LABEL.get(key, key)


# ------------------------------------------------------------------ output
def _layout(fig: go.Figure, height: int = 420, ytitle: str = "GW") -> go.Figure:
    fig.update_layout(
        template="none",
        height=height,
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        font=dict(family=FONT, color=INK, size=13),
        margin=dict(l=52, r=12, t=12, b=40),
        hoverlabel=dict(bgcolor=SURFACE, bordercolor=AXIS, font=dict(family=FONT, color=INK, size=12)),
        legend=dict(orientation="h", x=0, y=-0.14, yanchor="top", font=dict(color=INK2, size=12)),
        bargap=0.18,
        barcornerradius=3,
        # No drag-to-zoom or pan: on a phone a swipe over a chart must scroll the page.
        # A tap still shows the values. after-sunset.js enforces the same on every chart.
        dragmode=False,
    )
    fig.update_xaxes(
        showgrid=False,
        linecolor=AXIS,
        ticks="outside",
        tickcolor=AXIS,
        tickfont=dict(color=INK2),
        fixedrange=True,
    )
    fig.update_yaxes(
        gridcolor=GRID,
        zeroline=True,
        zerolinecolor=AXIS,
        zerolinewidth=1,
        tickfont=dict(color=INK2),
        title=dict(text=ytitle, font=dict(color=INK2, size=12)),
        fixedrange=True,
    )
    return fig


def key_html(items: list[tuple[str, str, str]]) -> str:
    """The chart's key, in HTML above the plot: (mark, colour, label).
    Marks: "sw" (a swatch, for bars), "ln" (a line; "ln dot" and "ln dash" for those styles),
    "dia" (a diamond marker). It wraps like text, so on a phone it stays next to the plot;
    a Plotly legend there stacks one entry per row under the axis."""
    out = []
    for mark, color, lab in items:
        style = f"border-top-color:{color}" if mark.startswith("ln") else f"background:{color}"
        out.append(f'<span class="k"><i class="{mark}" style="{style}"></i>{html.escape(lab)}</span>')
    return f'<div class="chart-key">{"".join(out)}</div>'


def narrow(fig: go.Figure, layout: dict | None = None, annotations: list | None = None) -> go.Figure:
    """A phone layout, applied by after-sunset.js when the chart is under 560 px wide.
    `layout` maps Plotly attribute paths ("margin.l", "yaxis.title.text") to values;
    `annotations`, if given, replaces the chart's annotations."""
    meta = dict(fig.layout.meta or {})
    n = dict(meta.get("narrow") or {})
    n.setdefault("below", 560)
    if layout:
        n["layout"] = {**n.get("layout", {}), **layout}
    if annotations is not None:
        n["annotations"] = [a if isinstance(a, dict) else a.to_plotly_json() for a in annotations]
    meta["narrow"] = n
    fig.update_layout(meta=meta)
    return fig


def unit_label(text: str, margin_l: int) -> dict:
    """On phones the rotated axis title goes; the unit sits above the axis, at the left edge."""
    return dict(
        text=text,
        xref="paper",
        yref="paper",
        x=0,
        y=1,
        xanchor="left",
        yanchor="bottom",
        xshift=-margin_l + 1,
        yshift=3,
        showarrow=False,
        font=dict(color=INK2, size=11),
    )


def labels_above(cats: list[str], texts: list[str], band: int, gap: float) -> list[dict]:
    """Phones: horizontal bars get their names above the bar, so the bars can use the full width.
    `band` is the height in px of one category on the narrow chart and `gap` its bargap."""
    lift = band * (1 - gap) / 2 + 1
    return [
        dict(
            text=t,
            xref="paper",
            x=0,
            xanchor="left",
            xshift=3,
            yref="y",
            y=c,
            yanchor="bottom",
            yshift=lift,
            showarrow=False,
            font=dict(color=INK, size=12.5),
            bgcolor=SURFACE,  # the zero line passes behind the name, not through it
            borderpad=1,
        )
        for c, t in zip(cats, texts, strict=True)
    ]


def ribbon_narrow(fig: go.Figure) -> list[dict]:
    """The sky ribbon's annotations for a phone: the sunset label moves to the left of its
    marker, since sunset always falls late in the day, near the narrow chart's right edge."""
    out = []
    for a in fig.layout.annotations:
        a = a.to_plotly_json()
        if str(a.get("text", "")).startswith("sunset"):
            a.update(xanchor="right", xshift=-8)
        out.append(a)
    return out


def table_html(df: pd.DataFrame, name: str, caption: str) -> str:
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    df.to_csv(DOWNLOADS / f"{name}.csv", index=False)
    body = df.to_html(
        index=False, classes="data-table", border=0, na_rep="", float_format=lambda x: f"{x:,.1f}"
    )
    return (
        f'<details class="table-view"><summary>Data table</summary>'
        f'<div class="table-scroll">{body}</div>'
        f'<p class="table-note">{html.escape(caption)} '
        f'<a href="downloads/{name}.csv" download>Download CSV</a></p></details>'
    )


def show(
    fig: go.Figure,
    title: str,
    subtitle: str,
    note: str,
    table: pd.DataFrame,
    name: str,
    key: list[tuple[str, str, str]] | None = None,
    more: str | None = None,
) -> None:
    """Title, key and notes in HTML (they wrap on phones), the chart, then its table view.
    The figure travels as JSON; after-sunset.js draws it when it nears the screen, so a long
    page stays fast. Without scripts, the table view still holds every value. `more` holds
    detail that would bury the chart on a phone: it opens on request."""
    spec = fig.to_json().replace("</", "<\\/")
    height = fig.layout.height or 420
    extra = (
        f'<details class="chart-more"><summary>More about this data</summary><p>{html.escape(more)}</p></details>'
        if more
        else ""
    )
    display(
        HTML(
            f'<figure class="chart" aria-label="{html.escape(title)}">'
            f'<div class="chart-title">{html.escape(title)}</div>'
            f'<div class="chart-sub">{html.escape(subtitle)}</div>'
            + (key_html(key) if key else "")
            + f'<div class="plotly-lazy" id="chart-{name}" style="min-height:{height}px"></div>'
            f'<script type="application/json" class="plotly-spec">{spec}</script>'
            f'<figcaption class="chart-note">{html.escape(note)}</figcaption>{extra}</figure>'
            + table_html(table, name, title)
        )
    )


def sky_ribbon(fig: go.Figure, grid: str, window: str, bars: bool = True) -> go.Figure:
    """A thin band above an hourly chart: the sky's colour at the sun's average height each hour
    (pvlib, via art.py), with the average sunset marked. Hour h sits at category position h."""
    import art

    el = art.sun_elevation(grid, window)
    lo, hi = (-0.5, 23.5) if bars else (0.0, 23.0)
    for h in range(24):
        fig.add_shape(
            type="rect",
            xref="x",
            yref="paper",
            x0=max(lo, h - 0.5),
            x1=min(hi, h + 0.5),
            y0=1.035,
            y1=1.075,
            fillcolor=art.sky_color(el[h]),
            line=dict(width=0),
            layer="above",
        )
    ss = art.sunset_hour(grid, window)
    fig.add_annotation(
        x=ss,
        y=1.055,
        xref="x",
        yref="paper",
        text="●",
        showarrow=False,
        font=dict(color=art.AMBER, size=15),
    )
    fig.add_annotation(
        x=ss,
        y=1.09,
        xref="x",
        yref="paper",
        text=f"sunset {art.clock(ss)}",
        showarrow=False,
        xanchor="left",
        yanchor="bottom",
        xshift=6,
        font=dict(color=INK2, size=11),
    )
    fig.update_layout(margin=dict(t=50))
    return fig


def tiles(items: list[tuple[str, str, str]]) -> None:
    """Stat tiles: (label, value, note)."""
    cells = "".join(
        f'<div class="tile"><div class="tile-label">{html.escape(a)}</div>'
        f'<div class="tile-value">{html.escape(b)}</div><div class="tile-note">{html.escape(c)}</div></div>'
        for a, b, c in items
    )
    display(HTML(f'<div class="tiles">{cells}</div>'))


# ------------------------------------------------------------------ charts
def typical_day(grid: str, window: str = "h1_2026", net_load: bool = True, height: int = 410) -> None:
    """Stacked hourly supply by source (negatives below zero), demand and net load as lines."""
    t = typical(grid, window)
    cols = supply_cols(t)
    fig = go.Figure()
    for c in cols:
        fig.add_bar(
            x=HOURS,
            y=t[c].round(2),
            name=label(c, grid),
            marker=dict(color=COLOR[c], line=dict(color=SURFACE, width=1)),
            hovertemplate="%{y:.1f} GW",
        )
    fig.add_scatter(
        x=HOURS,
        y=t["demand"].round(2),
        name="Demand",
        mode="lines",
        line=dict(color=INK, width=2),
        hovertemplate="%{y:.1f} GW",
    )
    if net_load:
        fig.add_scatter(
            x=HOURS,
            y=t["net_load"].round(2),
            name="Net load",
            mode="lines",
            line=dict(color=INK, width=2, dash="dot"),
            hovertemplate="%{y:.1f} GW",
        )
    _layout(fig, height=height)
    fig.update_layout(barmode="relative", hovermode="x unified", showlegend=False)
    # A set range: left to autorange, Plotly widens the axis to fit the sunset label.
    fig.update_xaxes(**HOUR_TICKS, range=[-0.5, 23.5])
    sky_ribbon(fig, grid, window, bars=True)
    narrow(
        fig,
        {"height": height - 50, "margin.l": 34, "margin.r": 8, "yaxis.title.text": ""},
        [*ribbon_narrow(fig), unit_label("GW", 34)],
    )
    s = summary()[grid][window]
    title = f"{GRIDS[grid]}: an average day, {WINDOWS[window]}"
    sub = (
        "Supply by source and demand, GW, for each hour of the day in local time. "
        "Below zero: exports, battery charging or pumping. Top band: the sky over the day."
    )
    key = [("sw", COLOR[c], label(c, grid)) for c in cols] + [("ln", INK, "Demand")]
    if net_load:
        key.append(("ln dot", INK, "Net load: demand minus wind and solar"))
    note = f"{SOURCE_NOTE[grid]} Mean of {s['n_days']} complete days."
    tab = t[[*cols, "demand"] + (["net_load"] if net_load else [])].copy()
    tab.insert(0, "hour", HOURS)
    tab.columns = ["Hour"] + [label(c, grid) for c in cols] + ["Demand"] + (["Net load"] if net_load else [])
    show(fig, title, sub, note, tab.round(2), f"typical_{grid}_{window}", key=key)


def ramp_split(grid: str, window: str = "h1_2026") -> None:
    """Change in each source from the midday low to the evening peak of net load (GW)."""
    s = summary()[grid][window]
    rs = {k: v / 1000 for k, v in s["ramp_split_mw"].items() if k not in ("demand", "residual")}
    fold = sum(rs.pop(k, 0.0) for k in ("oil", "bio_other")) + rs.pop("other", 0.0)
    if abs(fold) >= 0.05:
        rs["other"] = fold
    rs = {k: v for k, v in rs.items() if abs(v) >= 0.05}
    order = sorted(rs, key=lambda k: rs[k])
    vals = [rs[k] for k in order]
    # Positive bars: value outside the tip. Negative bars: value inside (outside would hit the
    # category labels), in white, or near-black on yellow, per the palette's label rule.
    pos = ["outside" if v >= 0 else "inside" for v in vals]
    inside_ink = ["#0b0b0b" if COLOR[k] in ("#f2a600",) else "#ffffff" for k in order]
    fig = go.Figure(
        go.Bar(
            y=[label(k, grid) for k in order],
            x=[round(v, 2) for v in vals],
            orientation="h",
            marker=dict(color=[COLOR[k] for k in order], line=dict(color=SURFACE, width=1)),
            text=[f"{v:+.1f}" for v in vals],
            textposition=pos,
            insidetextanchor="middle",
            insidetextfont=dict(color=inside_ink, size=12),
            outsidetextfont=dict(color=INK, size=12),
            cliponaxis=False,
            hovertemplate="%{y}: %{x:+.1f} GW<extra></extra>",
        )
    )
    lo, hi = min(0.0, min(vals)), max(0.0, max(vals))
    span = hi - lo
    _layout(fig, height=60 + 38 * len(order), ytitle="")
    fig.update_xaxes(
        title=dict(text="GW", font=dict(color=INK2, size=12)),
        zeroline=True,
        zerolinecolor=INK2,
        range=[lo - 0.04 * span, hi + 0.22 * span],
    )
    fig.update_yaxes(gridcolor=SURFACE, zeroline=False)
    fig.update_layout(margin=dict(l=128, r=12, t=8, b=40), showlegend=False)
    names = [label(k, grid) for k in order]
    band, gap = 56, 0.6
    narrow(
        fig,
        {
            "height": 14 + 40 + band * len(order),
            "bargap": gap,
            "margin.l": 6,
            "margin.r": 6,
            "margin.t": 14,
            "yaxis.showticklabels": False,
        },
        labels_above(names, names, band, gap),
    )
    d = s["ramp_split_mw"]
    title = f"{GRIDS[grid]}: what changes between the midday low and the evening peak, {WINDOWS[window]}"
    sub = (
        f"Change in output by source, GW, averaged over days. Over the same hours demand "
        f"{'rises' if d['demand'] >= 0 else 'falls'} {abs(d['demand']) / 1000:.1f} GW and net load rises "
        f"{s['duck_depth_mw'] / 1000:.1f} GW."
    )
    note = (
        f"{SOURCE_NOTE[grid]} This is accounting, not cause: it shows which sources met the change, "
        f"not why. Closure residual {d.get('residual', 0) / 1000:+.2f} GW."
    )
    tab = pd.DataFrame(
        {"Source": [label(k, grid) for k in order[::-1]], "Change (GW)": [rs[k] for k in order[::-1]]}
    )
    show(fig, title, sub, note, tab.round(2), f"ramp_split_{grid}_{window}")


def br_regions(window: str = "h1_2026") -> None:
    """Brazil's evening climb by subsystem: what each region adds, and what meets it there."""
    r = json.loads((PROC / "br_regions.json").read_text())["windows"][window]
    regs = r["regions"]
    names = {"SE": "Southeast and Centre-West", "S": "South", "NE": "Northeast", "N": "North"}
    order = [k for k in REGION_ORDER if k in regs][::-1]  # Plotly draws the first category at the bottom
    # The rise in each region's net load sits under its name, not beside the diamond, where it
    # would collide with the bar ends.
    cats = [
        f"{names[k]}<br><span style='font-size:11px'>+{regs[k]['d_net_mw'] / 1000:.1f} GW, "
        f"{100 * regs[k]['share_of_climb']:.0f}% of the climb</span>"
        for k in order
    ]
    plain = [names[k] for k in order]
    fig = go.Figure()
    for key, src, lab in (
        ("d_hydro_mw", "hydro", "Hydro"),
        ("d_thermal_mw", "thermal_mixed", "Thermal (all fuels)"),
        ("d_imports_mw", "imports_net", "Power from other regions (minus: sent out)"),
    ):
        vals = [regs[k][key] / 1000 for k in order]
        fig.add_bar(
            y=cats,
            x=[round(v, 2) for v in vals],
            customdata=plain,
            orientation="h",
            name=lab,
            marker=dict(color=COLOR[src], line=dict(color=SURFACE, width=1)),
            hovertemplate="%{customdata}: %{x:+.1f} GW<extra>" + lab + "</extra>",
        )
    fig.add_scatter(
        y=cats,
        x=[regs[k]["d_net_mw"] / 1000 for k in order],
        customdata=plain,
        mode="markers",
        name="Rise in the region's net load",
        marker=dict(symbol="diamond", size=12, color=INK, line=dict(color=SURFACE, width=2)),
        hovertemplate="%{customdata}: net load rises %{x:.1f} GW<extra></extra>",
        cliponaxis=False,
    )
    _layout(fig, height=310, ytitle="")
    fig.update_layout(barmode="relative", margin=dict(l=170, r=16, t=8, b=40), showlegend=False)
    fig.update_xaxes(title=dict(text="GW", font=dict(color=INK2, size=12)), zeroline=True, zerolinecolor=INK2)
    fig.update_yaxes(gridcolor=SURFACE, zeroline=False)
    band, gap = 60, 0.58
    above = [
        f"<b>{names[k]}</b>  +{regs[k]['d_net_mw'] / 1000:.1f} GW ({100 * regs[k]['share_of_climb']:.0f}%)"
        for k in order
    ]
    narrow(
        fig,
        {
            "height": 14 + 40 + band * len(order),
            "bargap": gap,
            "margin.l": 6,
            "margin.r": 10,
            "margin.t": 14,
            "yaxis.showticklabels": False,
        },
        labels_above(cats, above, band, gap),
    )
    lo, hi = r["hour_low"], r["hour_peak"]
    title = f"Brazil's evening climb, region by region, {WINDOWS[window]}"
    sub = (
        f"Change from {lo}:00 to {hi}:00 on an average day, GW: the national low and peak of net load. "
        f"Diamonds, and the figures by each name: how much each region's net load rises, and its share "
        f"of the national {r['climb_mw'] / 1000:.1f} GW. Bars: what met it in that region."
    )
    key = [
        ("sw", COLOR["hydro"], "Hydro"),
        ("sw", COLOR["thermal_mixed"], "Thermal (all fuels)"),
        ("sw", COLOR["imports_net"], "Power from other regions (minus: sent out)"),
        ("dia", INK, "Rise in the region's net load"),
    ]
    note = (
        "Data: ONS hourly balance by subsystem (CC BY). The Southeast includes the Centre-West. A negative green "
        "bar means the region sent more power to the others in the evening. Mean of "
        f"{r['n_days']} complete days; the four regions add up to the national total within "
        f"{abs(r['closure_mw']):.0f} MW."
    )
    tab = pd.DataFrame(
        {
            "Region": [names[k] for k in order[::-1]],
            "Share of national climb (%)": [100 * regs[k]["share_of_climb"] for k in order[::-1]],
            "Rise in net load (GW)": [regs[k]["d_net_mw"] / 1000 for k in order[::-1]],
            "Hydro (GW)": [regs[k]["d_hydro_mw"] / 1000 for k in order[::-1]],
            "Thermal (GW)": [regs[k]["d_thermal_mw"] / 1000 for k in order[::-1]],
            "From other regions (GW)": [regs[k]["d_imports_mw"] / 1000 for k in order[::-1]],
            f"Sent out at {lo}:00 (GW)": [regs[k]["exports_low_mw"] / 1000 for k in order[::-1]],
            f"Sent out at {hi}:00 (GW)": [regs[k]["exports_peak_mw"] / 1000 for k in order[::-1]],
        }
    )
    show(fig, title, sub, note, tab.round(1), f"br_regions_{window}", key=key)


# Region tints for the map: light neutrals, so the plant dots keep the source colours.
REGION_FILL = {"N": "#efe7da", "NE": "#f8f1e3", "SE": "#e7e3ec", "S": "#e2e7ea"}
# Label anchors (lon, lat) where the text sits over sea or empty land, with a leader line to
# the region; None draws the label over the region itself.
# Label (lon, lat) and leader-line target per region. Labels sit over sea or neighbouring
# countries, clear of the plant dots and the city names; the North's sits on empty forest.
REGION_LABEL = {
    "N": ((-64.5, -5.6), None),
    "NE": ((-37.6, 1.9), (-40.0, -6.0)),
    "SE": ((-64.5, -19.8), (-56.0, -17.0)),
    "S": ((-63.5, -31.8), (-53.2, -28.6)),
}
NARROW_NAME = {"N": "North", "NE": "Northeast", "SE": "Southeast and<br>Centre-West", "S": "South"}
MAP_CITIES = {  # Natural Earth populated places: name -> text position
    "Manaus": "top center",
    "Belém": "top center",
    "Fortaleza": "top right",
    "Recife": "middle right",
    "Salvador": "middle right",
    "Brasília": "middle right",
    "Rio de Janeiro": "middle right",
    "São Paulo": "bottom right",
    "Porto Alegre": "middle right",
}
MAP_X, MAP_Y, MAP_LAT0 = (-74.5, -30.0), (-34.5, 5.8), -15.0


def region_demand_shares(window: str = "h1_2026") -> dict:
    regs = json.loads((PROC / "br_regions.json").read_text())["windows"][window]["regions"]
    tot = sum(regs[k]["mean_demand_mw"] for k in REGION_ORDER)
    return {k: regs[k]["mean_demand_mw"] / tot for k in REGION_ORDER}


def br_map(window: str = "h1_2026") -> None:
    """Brazil's four grid regions, who lives there, and where its plants are."""
    g = json.loads((PROC / "br_geo.json").read_text())
    states = json.loads((PROC / "br_states.geojson").read_text())["features"]
    cells = pd.read_csv(PROC / "br_plants_cells.csv")
    places = json.loads((PROC / "br_map_cities.json").read_text())
    dem = region_demand_shares(window)
    regs = g["regions"]

    def rings(geom):
        polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
        return [ring for poly in polys for ring in poly]

    def path(ring_list):
        xs, ys = [], []
        for r in ring_list:
            xs += [c[0] for c in r] + [None]
            ys += [c[1] for c in r] + [None]
        return xs, ys

    fig = go.Figure()
    for reg in ("N", "NE", "SE", "S"):
        r = regs[reg]
        ring_list = [
            ring for f in states if f["properties"]["region"] == reg for ring in rings(f["geometry"])
        ]
        xs, ys = path(ring_list)
        hover = (
            f"<b>{r['name']}</b><br>{', '.join(r['state_names'])}<br>"
            f"{r['population'] / 1e6:.1f} million people ({100 * r['population_share']:.0f}% of Brazil)<br>"
            f"{100 * dem[reg]:.0f}% of the national grid's demand, {WINDOWS[window]}"
        )
        fig.add_scatter(
            x=xs,
            y=ys,
            mode="lines",
            fill="toself",
            fillcolor=REGION_FILL[reg],
            line=dict(color=SURFACE, width=0.8),
            hoveron="fills",
            hoverinfo="text",
            text=hover,
            name=r["name"],
            showlegend=False,
        )
    # Region outlines: the state edges that only one state of the region uses.
    for reg in ("N", "NE", "SE", "S"):
        geoms = [f["geometry"] for f in states if f["properties"]["region"] == reg]
        seen: dict = {}
        for geom in geoms:
            for ring in rings(geom):
                for a, b in itertools.pairwise(ring):
                    k = tuple(sorted((tuple(a), tuple(b))))
                    seen[k] = seen.get(k, 0) + 1
        xs, ys = [], []
        for (a, b), n in seen.items():
            if n == 1:
                xs += [a[0], b[0], None]
                ys += [a[1], b[1], None]
        fig.add_scatter(
            x=xs,
            y=ys,
            mode="lines",
            line=dict(color="#8c8577", width=1.3),
            hoverinfo="skip",
            showlegend=False,
        )

    big = cells["mw"].max()
    for kind, lab in (("hydro", "Hydro"), ("wind", "Wind"), ("solar", "Solar plants")):
        c = cells[cells["kind"] == kind]
        fig.add_scatter(
            x=c["lon"],
            y=c["lat"],
            mode="markers",
            name=lab,
            marker=dict(
                size=c["mw"],
                sizemode="area",
                sizeref=2.0 * big / (24**2),
                sizemin=2.5,
                color=COLOR[kind],
                opacity=0.8,
                line=dict(color=SURFACE, width=0.5),
            ),
            customdata=c[["mw", "n", "top", "top_mw"]].values,
            hovertemplate=(
                f"<b>{lab}</b>: %{{customdata[0]:,.0f}} MW in %{{customdata[1]}} plant(s)<br>"
                "Largest: %{customdata[2]} (%{customdata[3]:,.0f} MW)<extra></extra>"
            ),
        )
    fig.add_scatter(
        x=[places[k]["lon"] for k in MAP_CITIES],
        y=[places[k]["lat"] for k in MAP_CITIES],
        mode="markers+text",
        text=list(MAP_CITIES),
        textposition=list(MAP_CITIES.values()),
        textfont=dict(color=INK, size=11),
        marker=dict(size=5, color=INK, line=dict(color=SURFACE, width=1)),
        hoverinfo="text",
        hovertext=list(MAP_CITIES),
        name="City",
        showlegend=False,
        cliponaxis=False,
    )
    wide, narrow_ann = [], []
    for reg in ("N", "NE", "SE", "S"):
        r = regs[reg]
        (lx, ly), target = REGION_LABEL[reg]
        text = (
            f"<b>{r['name']}</b><br><span style='font-size:11px'>{100 * r['population_share']:.0f}% of people, "
            f"{100 * dem[reg]:.0f}% of demand</span>"
        )
        base = dict(
            text=text,
            font=dict(color=INK, size=12.5),
            bgcolor="rgba(255,255,255,0.8)",
            borderpad=3,
            showarrow=False,
        )
        if target is None:
            wide.append({**base, "x": lx, "y": ly})
        else:
            wide.append(
                {
                    **base,
                    "x": target[0],
                    "y": target[1],
                    "ax": lx,
                    "ay": ly,
                    "axref": "x",
                    "ayref": "y",
                    "showarrow": True,
                    "arrowhead": 0,
                    "arrowwidth": 1,
                    "arrowcolor": "#8c8577",
                    "standoff": 2,
                }
            )
        narrow_ann.append(
            {**wide[-1], "text": f"<b>{NARROW_NAME[reg]}</b>", "font": dict(color=INK, size=10)}
        )
    fig.update_layout(annotations=wide)
    _layout(fig, height=640, ytitle="")
    plot_aspect = (MAP_Y[1] - MAP_Y[0]) / ((MAP_X[1] - MAP_X[0]) * math.cos(math.radians(MAP_LAT0)))
    n_plants = 3
    first_plant = len(fig.data) - n_plants - 1
    fig.update_layout(
        margin=dict(l=4, r=4, t=4, b=36),
        legend=dict(orientation="h", x=0, y=-0.01, yanchor="top", font=dict(size=12), itemsizing="constant"),
        hovermode="closest",
        dragmode=False,
        meta=dict(
            aspect=round(plot_aspect, 4),
            extra=40,
            maxHeight=660,
            narrow=dict(
                below=560,
                annotations=narrow_ann,
                restyle=[
                    *[
                        [first_plant + i, {"marker.sizeref": float(2.0 * big / (15**2))}]
                        for i in range(n_plants)
                    ],
                    [len(fig.data) - 1, {"textfont.size": 8.5}],
                ],
            ),
        ),
    )
    fig.update_xaxes(visible=False, range=list(MAP_X), fixedrange=True)
    fig.update_yaxes(
        visible=False,
        range=list(MAP_Y),
        fixedrange=True,
        scaleanchor="x",
        scaleratio=1 / math.cos(math.radians(MAP_LAT0)),
    )
    title = "Brazil's four grid regions, and where its dams, wind farms and solar plants are"
    sub = (
        "Regions as ONS runs the grid. Labels: share of Brazil's people (2022 census) and of the national "
        f"grid's demand ({WINDOWS[window]}). Dots: capacity in operation, summed in half-degree squares "
        f"(about 55 km) and sized by megawatts; squares under {g['plants']['min_square_mw']:.0f} MW are left out."
    )
    to_mw = sum(p["mw"] for p in g["tocantins_plants"] if p["kind"] == "hydro")
    pl = g["plants"]
    sq, u10 = pl["small_squares"], pl["solar_under_10kw"]
    joined = pd.Timestamp(g["joined"]["date_local"])
    note = (
        "Data: ONS (CC BY 4.0), IBGE 2022 census, ANEEL SIGA generation register (ODbL), Natural Earth "
        "(public domain). Rooftop solar is not shown: it has its own register. Table: capacity of the plants "
        "ONS dispatches, by the region ONS assigns them to."
    )
    more = (
        "Regions: ONS load-interruption records, which name each state's region, checked against ONS load data. "
        f"Roraima, the last state connected, has counted in the North since {joined.day} {joined:%B %Y}. "
        f"ONS counts Tocantins's demand in the North, but its three large dams ({to_mw / 1000:.1f} GW) in the "
        f"Southeast and Centre-West. {pl['without_coordinates']['plants']} small plants "
        f"({pl['without_coordinates']['mw']:.0f} MW) have no coordinates in the register and are not drawn. "
        f"Squares under {pl['min_square_mw']:.0f} MW are not drawn either; the satellite images use the same rule, "
        f"on quarter-degree squares. For solar they are {sq['solar']['small_squares']} of "
        f"{sq['solar']['squares']} squares but hold {sq['solar']['small_share']:.1%} of the capacity; "
        f"{sq['solar']['small_only_under_10kw']} of them hold only systems under 10 kW (the register lists "
        f"{u10['plants']:,}, {u10['top_state_plants']:,} of them in {u10['top_state_name']}). For hydro and wind "
        f"they hold {sq['hydro']['small_share']:.1%} and {sq['wind']['small_share']:.1%}."
    )
    rows = []
    for reg in REGION_ORDER:
        r, cap = regs[reg], regs[reg]["capacity_mw"]
        rows.append(
            {
                "Region": r["name"],
                "States": ", ".join(r["state_names"]),
                "People, 2022 (million)": r["population"] / 1e6,
                "Share of people (%)": 100 * r["population_share"],
                f"Share of demand, {WINDOWS[window]} (%)": 100 * dem[reg],
                "Hydro (GW)": cap.get("hydro", 0) / 1000,
                "Wind (GW)": cap.get("wind", 0) / 1000,
                "Solar plants (GW)": cap.get("solar", 0) / 1000,
                "Thermal and nuclear (GW)": (cap.get("thermal", 0) + cap.get("nuclear", 0)) / 1000,
            }
        )
    tab = pd.DataFrame(rows)
    show(fig, title, sub, note, tab.round(1), "br_regions_map", more=more)


def net_load_then_now(grid: str, before: str = "h1_2023", after: str = "h1_2026") -> None:
    """Net load on an average day, two periods, same scale."""
    a, b = typical(grid, before), typical(grid, after)
    fig = go.Figure()
    pairs = ((a, before, INK2), (b, after, INK))
    for t, w, color in pairs:
        fig.add_scatter(
            x=HOURS,
            y=t["net_load"].round(2),
            mode="lines",
            name=WINDOWS[w],
            line=dict(color=color, width=2),
            hovertemplate="%{y:.1f} GW",
            showlegend=False,
        )
    _layout(fig, height=360)
    fig.update_layout(hovermode="x unified", margin=dict(r=110))
    # A set range, so the end labels sit in the margin. Left to autorange, Plotly widens the
    # axis to fit them inside the plot, and on a phone the lines shrank to a third of the width.
    fig.update_xaxes(**HOUR_TICKS, range=[0, 23])
    sky_ribbon(fig, grid, after, bars=False)
    # Phones: no end labels (the key above names the lines), so the plot gets the width.
    narrow(
        fig,
        {"margin.l": 34, "margin.r": 10, "yaxis.title.text": ""},
        [*ribbon_narrow(fig), unit_label("GW", 34)],
    )
    for t, w, color in pairs:
        fig.add_annotation(
            x=HOURS[-1],
            y=t["net_load"].iloc[-1],
            text=WINDOWS[w],
            showarrow=False,
            xanchor="left",
            xshift=4,
            font=dict(color=color, size=12),
        )
    sa, sb = summary()[grid][before], summary()[grid][after]
    title = f"{GRIDS[grid]}: net load on an average day, {WINDOWS[before]} and {WINDOWS[after]}"
    sub = (
        f"Demand minus wind and solar, GW. From the midday low to the evening peak: "
        f"{sa['duck_depth_mw'] / 1000:.1f} GW then, {sb['duck_depth_mw'] / 1000:.1f} GW now (average of daily values)."
    )
    tab = pd.DataFrame(
        {"Hour": HOURS, WINDOWS[before]: a["net_load"].values, WINDOWS[after]: b["net_load"].values}
    )
    key = [("ln", INK2, WINDOWS[before]), ("ln", INK, WINDOWS[after])]
    show(fig, title, sub, SOURCE_NOTE[grid], tab.round(2), f"net_load_{grid}_{before}_{after}", key=key)


def emissions_by_hour(window: str = "last12") -> None:
    """Carbon intensity of the supply mix by local hour, one ink line per grid with a direct label."""
    s = summary()
    fig = go.Figure()
    rows = {"Hour": HOURS}
    dash = {"DE": "solid", "CA": "dash", "BR": "dot"}
    key: list[tuple[str, str, str]] = []
    for g in ("DE", "CA", "BR"):
        e = s[g][window].get("emissions_g_per_kwh", {})
        if not e:
            continue
        y = [round(e[str(h)], 0) for h in range(24)]
        rows[GRIDS[g]] = y
        fig.add_scatter(
            x=HOURS,
            y=y,
            mode="lines",
            name=GRIDS[g],
            line=dict(color=INK, width=2, dash=dash[g]),
            hovertemplate="%{y:.0f} g/kWh",
            showlegend=False,
        )
        fig.add_annotation(
            x=HOURS[-1],
            y=y[-1],
            text=GRIDS[g],
            showarrow=False,
            xanchor="left",
            xshift=4,
            font=dict(color=INK, size=12),
        )
        key.append(("ln" + {"solid": "", "dash": " dash", "dot": " dot"}[dash[g]], INK, GRIDS[g]))
    _layout(fig, height=380, ytitle="g CO₂e per kWh")
    fig.update_layout(hovermode="x unified", margin=dict(r=90))
    fig.update_xaxes(**HOUR_TICKS, range=[0, 23])  # set, so the end labels sit in the margin
    fig.update_yaxes(rangemode="tozero")
    narrow(
        fig,
        {"margin.l": 36, "margin.r": 10, "margin.t": 26, "yaxis.title.text": ""},
        [unit_label("g CO₂e per kWh", 36)],
    )
    title = f"Carbon intensity of supply by hour, {WINDOWS[window]}"
    sub = "Grams of CO₂-equivalent per kWh supplied, life-cycle factors, local time. Excludes imports and storage."
    note = (
        "Factors: Ember (CC BY 4.0), each grid's latest 12 months; California uses U.S. averages. "
        "Generation: ONS, EIA-930, energy-charts.info."
        + (" California's hours start on 16 Dec 2025 (How we know, issue 18)." if window == "last12" else "")
    )
    show(fig, title, sub, note, pd.DataFrame(rows), f"emissions_by_hour_{window}", key=key)


def ramp_vs_sunshine() -> None:
    """Brazil: evening ramp by sunshine quintile (within-month anomaly of the clear-sky index)."""
    w = json.loads((PROC / "weather_summary.json").read_text())
    q = w["evening_ramp_3h_by_csi_anomaly_quintile_mw"]
    names = ["Cloudiest fifth", "Second", "Middle", "Fourth", "Sunniest fifth"]
    ticks = ["Cloudiest<br>fifth", "Second", "Middle", "Fourth", "Sunniest<br>fifth"]
    vals = [v / 1000 for v in q.values()]
    fig = go.Figure(
        go.Bar(
            x=names,
            y=[round(v, 2) for v in vals],
            marker=dict(color=COLOR["hydro"]),
            text=[f"{v:.1f}" for v in vals],
            textposition="outside",
            cliponaxis=False,
            textfont=dict(color=INK, size=12),
            hovertemplate="%{x}: %{y:.1f} GW<extra></extra>",
        )
    )
    _layout(fig, height=340)
    fig.update_yaxes(rangemode="tozero")
    fig.update_xaxes(tickvals=names, ticktext=ticks, tickangle=0)
    fig.update_layout(showlegend=False, margin=dict(t=24))
    narrow(fig, {"margin.l": 34, "margin.r": 6, "yaxis.title.text": ""}, [unit_label("GW", 34)])
    c2 = w["check2_evening_ramp_3h_vs_csi"]
    title = "Brazil: the evening ramp on cloudy and sunny days, 2025-2026"
    sub = (
        "Largest 3-hour rise in net load each evening, GW. Days fall into five equal groups, from cloudiest "
        "to sunniest, by satellite sunshine over the solar plants compared with other days of the same month."
    )
    note = (
        f"Regression on all {c2['n']} days: +{c2['mw_per_0.1_csi'] / 1000:.1f} GW per 0.1 of clear-sky index "
        f"(95% CI {c2['ci95'][0] / 1000:.1f} to {c2['ci95'][1] / 1000:.1f}). "
        "Sunshine: INPE GL1.2 daily irradiance (CC BY 4.0) at ANEEL-registered solar sites. Ramp: ONS."
    )
    tab = pd.DataFrame({"Group of days": names, "Evening 3-hour ramp (GW)": vals})
    show(fig, title, sub, note, tab.round(2), "br_ramp_by_sunshine")


def br_monthly() -> None:
    """Brazil, every month since January 2023: the evening climb and what met it, wind's rise
    into the evening, and the water stored in the reservoirs. Shaded: the January-June windows
    the rest of the site compares."""
    from plotly.subplots import make_subplots

    m = pd.read_csv(PROC / "br_monthly.csv")
    x = pd.PeriodIndex(m["month"], freq="M").to_timestamp()
    fig = make_subplots(
        rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.1, row_heights=[0.54, 0.21, 0.25]
    )
    per = dict(xperiod="M1", xperiodalignment="middle", xhoverformat="%b %Y")
    for key, col in (("hydro", "hydro"), ("thermal_mixed", "thermal"), ("imports_net", "imports")):
        fig.add_bar(
            x=x,
            y=m[col].round(2),
            name=label(key),
            marker=dict(color=COLOR[key]),
            hovertemplate=f"{label(key)}: %{{y:.1f}} GW<extra></extra>",
            row=1,
            col=1,
            **per,
        )
    fig.add_bar(
        x=x,
        y=m["wind_rise"].round(2),
        name="Wind",
        marker=dict(color=COLOR["wind"]),
        showlegend=False,
        hovertemplate="Wind's rise into the evening: %{y:.1f} GW<extra></extra>",
        row=2,
        col=1,
        **per,
    )
    fig.add_scatter(
        x=x,
        y=m["storage_pct"].round(1),
        mode="lines",
        name="Reservoirs",
        line=dict(color=COLOR["hydro"], width=2),
        showlegend=False,
        hovertemplate="Reservoirs: %{y:.0f}% full<extra></extra>",
        row=3,
        col=1,
        **per,
    )
    years = sorted({t.year for t in x})
    for y in years:
        fig.add_vrect(
            x0=f"{y}-01-01",
            x1=f"{y}-07-01",
            fillcolor="#f0f0f0",
            line_width=0,
            layer="below",
            row="all",
            col=1,
        )
    heads = (
        "Evening climb in net load, and what met it (GW)",
        "Wind: rise from the midday low to the evening peak (GW)",
        "Water in the reservoirs, whole grid (% of full)",
    )
    for r, text in enumerate(heads, start=1):
        fig.add_annotation(
            text=text,
            xref="x domain",
            yref="y domain",
            x=0,
            y=1.02,
            xanchor="left",
            yanchor="bottom",
            showarrow=False,
            font=dict(color=INK, size=12),
            row=r,
            col=1,
        )
    # Phones: the same panel titles, shorter (after-sunset.js swaps them in below 560 px).
    short = (
        "Evening climb and what met it, GW",
        "Wind's rise into the evening, GW",
        "Reservoirs, % of full",
    )
    short_heads = [
        {**a.to_plotly_json(), "text": t, "font": dict(color=INK, size=11)}
        for a, t in zip(fig.layout.annotations, short, strict=True)
    ]
    _layout(fig, height=560, ytitle="")
    fig.update_layout(
        barmode="relative",
        bargap=0.12,
        barcornerradius=2,
        hovermode="x unified",
        hoversubplots="axis",
        margin=dict(l=44, r=12, t=28, b=40),
        showlegend=False,
    )
    narrow(fig, {"margin.l": 40, "margin.r": 6}, short_heads)
    fig.update_xaxes(
        range=[f"{years[0]}-01-01", f"{years[-1]}-12-01"],
        dtick="M12",
        tick0=f"{years[0]}-01-01",
        tickformat="%Y",
        ticklabelmode="period",
    )
    fig.update_yaxes(range=[0, 100], ticksuffix="%", dtick=50, row=3, col=1)
    s = json.loads((PROC / "br_monthly.json").read_text())
    title = "Brazil, month by month: the evening climb, wind and the reservoirs"
    sub = (
        f"{pd.Period(s['first']):%B %Y} to {pd.Period(s['last']):%B %Y}, each month the average of its days. "
        "Shaded: January to June, the months the rest of this site compares."
    )
    note = (
        "Data: ONS (CC BY): hourly balance for the national grid (SIN) and energy stored in reservoirs (EAR). "
        "Wind and solar are inside net load, so the climb leaves them out; wind's rise is shown on its own. "
        "The split closes to within 0.05 GW in every month."
    )
    tab = pd.DataFrame(
        {
            "Month": [f"{t:%b %Y}" for t in x],
            "Evening climb (GW)": m["climb"],
            "Hydro (GW)": m["hydro"],
            "Thermal (GW)": m["thermal"],
            "Net imports (GW)": m["imports"],
            "Hydro share of the climb (%)": 100 * m["hydro_share"],
            "Wind's rise (GW)": m["wind_rise"],
            "Solar's fall (GW)": m["solar_fall"],
            "Reservoirs (% of full)": m["storage_pct"],
        }
    )
    key = [("sw", COLOR[k], label(k)) for k in ("hydro", "thermal_mixed", "imports_net")]
    show(fig, title, sub, note, tab.round(2), "br_monthly", key=key)


def br_curtailment(window: str = "h1_2026") -> None:
    """Brazil: wind and solar output that ONS cut, by hour of the average day, stacked by source.
    The reasons for the cuts go in the note and the table, so colours keep one meaning: source."""
    r = json.loads((PROC / "br_curtailment.json").read_text())
    w = r["windows"][window]
    d = w["average_day_mw"]
    fig = go.Figure()
    for k in ("wind", "solar"):
        fig.add_bar(
            x=HOURS,
            y=[round(v / 1000, 2) for v in d[k]["cut"]],
            name=label(k),
            marker=dict(color=COLOR[k], line=dict(color=SURFACE, width=1)),
            hovertemplate="%{y:.1f} GW",
        )
    height = 360
    _layout(fig, height=height)
    fig.update_layout(barmode="relative", hovermode="x unified", showlegend=False)
    fig.update_xaxes(**HOUR_TICKS, range=[-0.5, 23.5])
    sky_ribbon(fig, "BR", window, bars=True)
    narrow(
        fig,
        {"height": height - 40, "margin.l": 34, "margin.r": 8, "yaxis.title.text": ""},
        [*ribbon_narrow(fig), unit_label("GW", 34)],
    )
    b = w["both"]
    rs = b["cut_by_reason_share"]
    title = f"Brazil: wind and solar output the grid operator cut, {WINDOWS[window]}"
    sub = (
        "Average day, GW, by hour in Brasília time, for the large plants that ONS can limit. "
        f"At noon, {100 * b['noon_share_cut']:.0f}% of what they could have produced was cut."
    )
    note = (
        "Data: ONS curtailment files ('restrição por constrained-off'), CC BY. Cut: ONS's estimate of what "
        "a plant could have produced without the limit, minus what it produced, "
        f"in half-hours when ONS limited it. Reasons over the period: surplus {100 * rs['ENE']:.0f}%, "
        f"reliability {100 * rs['CNF']:.0f}%, grid outages {100 * rs['REL']:.0f}%. Rooftop systems are not covered."
    )
    both = d["both"]
    tab = pd.DataFrame(
        {
            "Hour": HOURS,
            "Wind cut (GW)": [v / 1000 for v in d["wind"]["cut"]],
            "Solar cut (GW)": [v / 1000 for v in d["solar"]["cut"]],
            "Cut for surplus (GW)": [v / 1000 for v in both["cut_ENE"]],
            "Cut for reliability (GW)": [v / 1000 for v in both["cut_CNF"]],
            "Cut for grid outages (GW)": [v / 1000 for v in both["cut_REL"]],
            "Could have produced (GW)": [v / 1000 for v in both["potential"]],
            "Share cut (%)": [
                100 * c / p if p else 0.0 for c, p in zip(both["cut"], both["potential"], strict=True)
            ],
        }
    )
    key = [("sw", COLOR[k], label(k)) for k in ("wind", "solar")]
    show(fig, title, sub, note, tab.round(2), f"br_curtailment_{window}", key=key)


def shares_table(window: str = "h1_2026", which: str = "evening_mix_7_9pm") -> pd.DataFrame:
    s = summary()
    rows = []
    for g in ("BR", "CA", "DE"):
        m = {k: v for k, v in s[g][window][which].items() if not k.startswith("_")}
        fold = sum(m.pop(k, 0.0) for k in ("oil", "bio_other", "other"))
        if fold:
            m["other"] = fold
        for k, v in m.items():
            rows.append({"grid": GRIDS[g], "source": label(k, g), "share_pct": round(100 * v, 1)})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ numbers quoted in the text
def numbers() -> dict[str, str]:
    """Every number the chapters quote, formatted, straight from the pipeline outputs."""
    s = summary()
    v = json.loads((PROC / "validation.json").read_text())
    w = json.loads((PROC / "weather_summary.json").read_text())

    def gw(x):
        return f"{x / 1000:.1f}"

    def pct(x):
        return f"{100 * x:.0f}"

    n: dict[str, str] = {}
    for g in ("BR", "CA", "DE"):
        for win in ("h1_2023", "h1_2026"):
            x, k = s[g][win], f"{g.lower()}_{win[-4:]}"
            n[f"{k}_duck"] = gw(x["duck_depth_mw"])
            n[f"{k}_duck_pct"] = f"{x['duck_depth_pct']:.0f}"
            n[f"{k}_ramp"] = gw(x["evening_ramp_3h_mw"])
            n[f"{k}_ramp_pct"] = f"{x['evening_ramp_3h_pct']:.0f}"
            n[f"{k}_demand"] = gw(x["mean_demand_mw"])
            for src, val in x["ramp_split_mw"].items():
                n[f"{k}_split_{src}"] = f"{val / 1000:+.1f}"
            for src, val in x["evening_mix_7_9pm"].items():
                if not src.startswith("_"):
                    n[f"{k}_eve_{src}"] = pct(val)
            for src, val in x["midday_mix_11_14"].items():
                if not src.startswith("_"):
                    n[f"{k}_mid_{src}"] = pct(val)
        e = s[g]["last12"]["emissions_g_per_kwh"]
        n[f"{g.lower()}_co2_noon"], n[f"{g.lower()}_co2_20h"] = f"{e['12']:.0f}", f"{e['20']:.0f}"
    de_bio = sum(s["DE"]["h1_2026"]["evening_mix_7_9pm"].get(k, 0) for k in ("bio_other", "oil", "other"))
    n["de_2026_eve_bio_other_all"] = pct(de_bio)
    ca = {(r["window"], r["hours"], r["basis"]): r["ours_pct"] for r in v["ember_california"]}
    excl = "EIA-930: demand excl. charging (net generation - interchange)"
    n["ca_sb_2026"] = f"{ca[('H1 2026', '19:00-20:59', excl)]:.1f}"
    n["ca_sb_2023"] = f"{ca[('H1 2023', '19:00-20:59', excl)]:.1f}"
    n["ca_sb_2026_caiso"] = f"{ca[('H1 2026', '19:00-20:59', 'CAISO files (cross-check): CAISO demand')]:.1f}"
    n["ca_sb_2023_caiso"] = f"{ca[('H1 2023', '19:00-20:59', 'CAISO files (cross-check): CAISO demand')]:.1f}"
    rec = v["caiso_battery_record"]
    n["ca_record_mw"], n["ca_record_at"] = f"{rec['max_battery_mw_5min']:,.0f}", rec["at_local"]
    n["ca_record_share"] = f"{rec['share_of_demand_pct']:.1f}"
    de = {(r["hours"], r["basis"]): r["ours_pct"] for r in v["ember_germany"]}
    n["de_noon_solar"] = f"{de[('12:00-12:59', 'public load')]:.1f}"
    n["de_noon_solar_daily"] = f"{de[('12:00-12:59', 'public load, mean of daily shares')]:.1f}"
    n["two_ways_ok"] = f"{sum(r['match'] for r in v['two_ways'])} of {len(v['two_ways'])}"
    c1r = w["check1_ons_rooftop_vs_gl_rooftop"]
    c1u = w["check1_ons_utility_vs_gl_utility"]
    c2 = w["check2_evening_ramp_3h_vs_csi"]
    q = list(w["evening_ramp_3h_by_csi_anomaly_quintile_mw"].values())
    n.update(
        {
            "w_days": str(w["n_days"]),
            "w_rooftop_r": f"{c1r['within_month_corr']:.2f}",
            "w_utility_r": f"{c1u['within_month_corr']:.2f}",
            "w_slope": gw(c2["mw_per_0.1_csi"]),
            "w_ci_lo": gw(c2["ci95"][0]),
            "w_ci_hi": gw(c2["ci95"][1]),
            "w_q_cloudy": gw(q[0]),
            "w_q_sunny": gw(q[-1]),
            "w_cap_rooftop": f"{w['capacity_mw_dec2026']['rooftop'] / 1000:.1f}",
            "w_cap_utility": f"{w['capacity_mw_dec2026']['utility'] / 1000:.1f}",
        }
    )
    # Large plants measured by ONS (curtailment.py): output, and output plus curtailment.
    n["w_plants_r"] = f"{w['check1_plants_verified_vs_gl_utility']['within_month_corr']:.2f}"
    n["w_potential_r"] = f"{w['check1_plants_potential_vs_gl_utility']['within_month_corr']:.2f}"
    pw = w["rooftop_estimates_per_wm2_around_2026_06_20"]
    n["rs_step_pct"] = (
        f"{100 * (pw['after']['balance_mw_per_wm2'] / pw['before']['balance_mw_per_wm2'] - 1):.0f}"
    )
    n["rs_api_before"], n["rs_api_after"] = (
        f"{pw['before']['load_data_mw_per_wm2']:.1f}",
        f"{pw['after']['load_data_mw_per_wm2']:.1f}",
    )
    n["rs_bal_before"], n["rs_bal_after"] = (
        f"{pw['before']['balance_mw_per_wm2']:.1f}",
        f"{pw['after']['balance_mw_per_wm2']:.1f}",
    )
    sp = w["duck_split_by_csi_anomaly_quintile_mw"]
    lo, hi = sp["cloudiest 20%"], sp["sunniest 20%"]
    for k in ("demand", "solar", "wind", "hydro"):
        n[f"w_split_diff_{k}"] = f"{(hi[k] - lo[k]) / 1000:+.1f}"
    # India, measured (NLDC SCADA): by source in 2023, net load only in 2024 and 2025.
    for win in ("h1_2023", "h1_2024", "h1_2025"):
        x, k = s["IN"][win], f"in_{win[-4:]}"
        n[f"{k}_duck"] = gw(x["duck_depth_mw"])
        n[f"{k}_duck_pct"] = f"{x['duck_depth_pct']:.0f}"
        n[f"{k}_ramp"] = gw(x["evening_ramp_3h_mw"])
        n[f"{k}_days"] = str(x["n_days"])
        n[f"{k}_demand"] = gw(x["mean_demand_mw"])
    x = s["IN"]["h1_2023"]
    for src, val in x["ramp_split_mw"].items():
        n[f"in_2023_split_{src}"] = f"{val / 1000:+.1f}"
    for src, val in x["evening_mix_7_9pm"].items():
        if not src.startswith("_"):
            n[f"in_2023_eve_{src}"] = pct(val)
    e23 = x["emissions_g_per_kwh"]
    n["in_co2_noon_2023"], n["in_co2_20h_2023"] = f"{e23['12']:.0f}", f"{e23['20']:.0f}"
    ei = {r["hours"]: r for r in v["ember_india"]}
    n["in_ember_1pm_ours"], n["in_ember_1pm"] = (
        f"{ei['13:00-13:59']['ours_gw']:.1f}",
        f"{ei['13:00-13:59']['ember_gw']:.0f}",
    )
    n["in_ember_night_ours"], n["in_ember_night"] = (
        f"{ei['17:00-06:59']['ours_gw']:.1f}",
        f"{ei['17:00-06:59']['ember_gw']:.0f}",
    )
    iq = json.loads((PROC / "in_quality.json").read_text())
    n["in_last_day"] = pd.Timestamp(iq["Jan 2024 - Jun 2025"]["last"]).strftime("%-d %B %Y")
    n["in_gap_median"] = gw(iq["supply_minus_demand_mw_2023"]["median"])
    t23 = typical("IN", "h1_2023")
    n["in_2023_h13_fossil"] = f"{t23.loc[13, 'coal'] + t23.loc[13, 'gas']:.0f}"
    n["in_2023_h19_fossil"] = f"{t23.loc[19, 'coal'] + t23.loc[19, 'gas']:.0f}"
    # Brazil by subsystem (average day, so it adds up across regions).
    r = json.loads((PROC / "br_regions.json").read_text())
    for win in ("h1_2023", "h1_2026"):
        wr = r["windows"][win]
        k = f"r_{win[-4:]}"
        n[f"{k}_climb"] = gw(wr["climb_mw"])
        n[f"{k}_low"], n[f"{k}_peak"] = str(wr["hour_low"]), str(wr["hour_peak"])
        for sub, x in wr["regions"].items():
            sk = f"{k}_{sub.lower()}"
            n[f"{sk}_share"] = f"{100 * x['share_of_climb']:.0f}"
            n[f"{sk}_dnet"] = gw(x["d_net_mw"])
            n[f"{sk}_hydro"] = gw(x["d_hydro_mw"])
            n[f"{sk}_imports"] = f"{x['d_imports_mw'] / 1000:+.1f}"
            n[f"{sk}_net_low"] = gw(x["net_low_mw"])
            n[f"{sk}_exp_low"] = gw(x["exports_low_mw"])
            n[f"{sk}_exp_peak"] = gw(x["exports_peak_mw"])
            n[f"{sk}_wind"] = f"{x['d_wind_mw'] / 1000:+.1f}"
    se23, se26 = r["windows"]["h1_2023"]["regions"]["SE"], r["windows"]["h1_2026"]["regions"]["SE"]
    n["r_se_growth"] = gw(se26["d_net_mw"] - se23["d_net_mw"])
    n["r_sin_growth"] = gw(r["windows"]["h1_2026"]["climb_mw"] - r["windows"]["h1_2023"]["climb_mw"])
    rt = r["rooftop"]["h1_2026"]
    for sub in ("N", "S", "NE", "SE"):
        x = rt[sub]
        n[f"rt_{sub.lower()}_solar"] = gw(x["noon_balance_solar_mw"])
        n[f"rt_{sub.lower()}_roof"] = gw(x["noon_rooftop_estimate_mw"])
        n[f"rt_{sub.lower()}_gap"] = (
            f"{100 * (1 - x['noon_balance_solar_mw'] / x['noon_rooftop_estimate_mw']):.0f}"
        )
        n[f"rt_{sub.lower()}_below"] = f"{100 * x['share_midday_hours_below_minus_0_1_gw']:.0f}"
    st = r["rooftop_step_2023"]
    for sub in ("N", "S", "NE", "SE"):
        n[f"step_{sub.lower()}_before"] = f"{st[sub]['solar_before_mw']:.0f}"
        n[f"step_{sub.lower()}_after"] = f"{st[sub]['solar_after_mw']:,.0f}"
        n[f"step_{sub.lower()}_ratio"] = f"{100 * st[sub]['step_over_estimate']:.0f}"
    roof_tot = sum(rt[s]["noon_rooftop_estimate_mw"] for s in ("N", "S", "NE", "SE"))
    n["rt_se_roof_share"] = f"{100 * rt['SE']['noon_rooftop_estimate_mw'] / roof_tot:.0f}"
    # Curtailment of the large wind and solar plants ONS dispatches (curtailment.py).
    cu = json.loads((PROC / "br_curtailment.json").read_text())
    for win in ("h1_2026", "last12"):
        x, k = cu["windows"][win], f"cu_{win}"
        b = x["both"]
        n[f"{k}_share"] = pct(b["share_cut"])
        n[f"{k}_twh"] = f"{b['cut_twh']:.1f}"
        n[f"{k}_wind_twh"] = f"{x['wind']['cut_twh']:.1f}"
        n[f"{k}_solar_share"] = pct(x["solar"]["share_cut"])
        n[f"{k}_wind_share"] = pct(x["wind"]["share_cut"])
        n[f"{k}_peak"] = gw(b["peak_cut_mw"])
        n[f"{k}_peak_h"] = f"{b['peak_cut_hour']}"
        n[f"{k}_noon"] = gw(b["noon_cut_mw"])
        n[f"{k}_noon_share"] = pct(b["noon_share_cut"])
        n[f"{k}_eve"] = gw(b["eve_7_9pm_cut_mw"])
        for rc, rn in (("ENE", "surplus"), ("CNF", "reliability"), ("REL", "outages")):
            n[f"{k}_{rn}"] = pct(b["cut_by_reason_share"][rc])
        n[f"{k}_ne_noon"] = gw(x["ne_noon"]["cut_mw"])
        n[f"{k}_ne_noon_share"] = pct(x["ne_noon"]["share_cut"])
    n["cu_h1_2025_share"] = pct(cu["windows"]["h1_2025"]["both"]["share_cut"])
    ck = [cu["checks"][k] for k in ("solar", "wind")]
    if any((c["gnra_minus_cut_max_abs_mw_where_limited"] or 0) > 0.01 for c in ck):
        raise ValueError("ONS's GNRa no longer matches our cut where ONS set a limit (DATA_ISSUES 21)")
    n["cu_gnra_mismatch"] = f"{sum(c['gnra_rows_not_limited'] + c['limited_rows_without_gnra'] for c in ck)}"
    n["cu_rows_m"] = f"{sum(c['rows'] for c in ck) / 1e6:.1f}"
    n["cu_timing_min"] = f"{abs(cu['timing']['start']['centroid_minus_balance_min']):.1f}"
    rv = cu["rooftop_vs_plants"]["h1_2026"]["SIN_from_subsystems"]
    n["rs_plants_noon"] = gw(rv["noon_dispatched_plants_mw"])
    n["rs_old_implied"] = gw(rv["noon_implied_large_plants_old_mw"])
    n["rs_rest_pct"] = pct(rv["rest_over_estimate"])
    rr = cu["rooftop_ratio"]
    n["rs_ratio_before"], n["rs_ratio_after"] = pct(rr["ratio_30d_before"]), pct(rr["ratio_30d_after"])
    g = rr["balance_demand_minus_load_data_mw"]
    n["rs_demand_step"] = gw(g["after"]["midday_10_14_mw"] - g["before"]["midday_10_14_mw"])
    # The region map: people, demand and plants by region (pipeline/geo.py).
    geo = json.loads((PROC / "br_geo.json").read_text())
    dem = region_demand_shares("h1_2026")
    caps = {k: v["capacity_mw"] for k, v in geo["regions"].items()}
    for sub, v in geo["regions"].items():
        k = sub.lower()
        n[f"geo_{k}_pop"] = f"{100 * v['population_share']:.0f}"
        n[f"geo_{k}_pop_m"] = f"{v['population'] / 1e6:.0f}"
        n[f"geo_{k}_dem"] = f"{100 * dem[sub]:.0f}"
        n[f"geo_{k}_area"] = f"{100 * v['area_share']:.0f}"
        for kind in ("hydro", "wind", "solar"):
            tot = sum(c.get(kind, 0) for c in caps.values())
            n[f"geo_{k}_{kind}_share"] = f"{100 * caps[sub].get(kind, 0) / tot:.0f}"
    n["geo_pop_brazil_m"] = f"{geo['population_brazil'] / 1e6:.0f}"
    n["geo_to_mw"] = gw(sum(p["mw"] for p in geo["tocantins_plants"] if p["kind"] == "hydro"))
    chk = geo["area_check"]
    n["geo_check_worst"] = f"{max(r['residual_max_pct'] for r in chk['2026-05']['regions'].values()):.1f}"
    n["geo_official_records"] = f"{geo['official_pairing']['records']:,}"
    n["geo_official_first"] = geo["official_pairing"]["first"][:4]
    j = pd.Timestamp(geo["joined"]["date_local"])
    n["geo_rr_join"] = f"{j.day} {j:%B %Y}"
    # Why not China (context.py).
    cn = json.loads((PROC / "context.json").read_text())["china"]
    n["cn_solar_share"] = f"{100 * cn['solar_share_world']:.0f}"
    n["cn_lon_span"] = f"{cn['lon_span_deg']:.0f}"
    n["cn_noon_shanghai"] = cn["solar_noon_beijing_time"]["Shanghai"]["solar_noon"]
    n["cn_noon_urumqi"] = cn["solar_noon_beijing_time"]["Ürümqi"]["solar_noon"]
    # Brazil month by month (seasons.py).
    sea = json.loads((PROC / "br_monthly.json").read_text())
    for y, v in sea["by_year"].items():
        for k in ("climb", "wind_rise"):
            for h in ("jan_jun", "jul_nov"):
                n[f"sea_{y}_{k}_{h}"] = f"{v[f'{k}_{h}']:.1f}"
        for h in ("jan_jun", "jul_nov"):
            n[f"sea_{y}_thermal_{h}"] = f"{100 * v[f'thermal_share_{h}']:.1f}"
            n[f"sea_{y}_storage_{h}"] = f"{v[f'storage_{h}']:.0f}"
    n["sea_hydro_min"] = f"{100 * sea['hydro_share_min']['share']:.0f}"
    n["sea_hydro_min_month"] = f"{pd.Period(sea['hydro_share_min']['month']):%B %Y}"
    n["sea_thermal_max"] = f"{100 * sea['thermal_share_max']['share']:.1f}"
    n["sea_thermal_max_month"] = f"{pd.Period(sea['thermal_share_max']['month']):%B %Y}"
    n["sea_storage_min"] = f"{sea['storage_min']['pct']:.0f}"
    n["sea_storage_min_month"] = f"{pd.Period(sea['storage_min']['month']):%B %Y}"
    bm = pd.read_csv(PROC / "br_monthly.csv").set_index("month")
    n["sea_2025_12_storage"] = f"{bm.loc['2025-12', 'storage_pct']:.0f}"
    # Late evening in California: battery output and net imports by local hour (GW, average day).
    t = typical("CA", "h1_2026")
    for hr in (19, 20, 23):
        n[f"ca_2026_h{hr}_battery"] = f"{t.loc[hr, 'battery']:.1f}"
        n[f"ca_2026_h{hr}_imports"] = f"{t.loc[hr, 'imports_net']:.1f}"
    return n


# ------------------------------------------------------------------ comparison
def duck_compare(window: str = "h1_2026") -> None:
    """Evening climb of net load as a share of average demand, one bar per grid (not coloured by country)."""
    s = summary()
    rows = []
    for g in ("BR", "CA", "DE"):
        x = s[g][window]
        rows.append((GRIDS[g], x["duck_depth_pct"], x["duck_depth_mw"] / 1000, x["evening_ramp_3h_pct"]))
    # India's measured data end in June 2025: its latest half-year, labelled as such.
    if window not in s.get("IN", {}) and "h1_2025" in s.get("IN", {}):
        x = s["IN"]["h1_2025"]
        rows.append(
            ("India (2025)", x["duck_depth_pct"], x["duck_depth_mw"] / 1000, x["evening_ramp_3h_pct"])
        )
    rows.sort(key=lambda r: r[1])
    fig = go.Figure(
        go.Bar(
            y=[r[0] for r in rows],
            x=[round(r[1], 1) for r in rows],
            orientation="h",
            marker=dict(color=INK2),
            text=[f"{r[1]:.0f}%  ({r[2]:.1f} GW)" for r in rows],
            textposition="outside",
            cliponaxis=False,
            textfont=dict(color=INK, size=12),
            hovertemplate="%{y}: %{x:.0f}% of average demand<extra></extra>",
        )
    )
    _layout(fig, height=200, ytitle="")
    fig.update_layout(showlegend=False, margin=dict(l=90, r=110, t=8, b=40))
    fig.update_xaxes(
        title=dict(text="% of average demand", font=dict(color=INK2, size=12)), rangemode="tozero"
    )
    fig.update_yaxes(gridcolor=SURFACE, zeroline=False)
    band, gap = 54, 0.56
    names = [r[0] for r in rows]
    narrow(
        fig,
        {
            "height": 14 + 40 + band * len(rows),
            "bargap": gap,
            "margin.l": 6,
            "margin.r": 6,
            "margin.t": 14,
            "yaxis.showticklabels": False,
            # Room past the longest bar for its value label, which sits outside the bar.
            "xaxis.range": [0, 1.5 * max(r[1] for r in rows)],
        },
        labels_above(names, names, band, gap),
    )
    title = f"How far net load climbs each evening, {WINDOWS[window]}"
    sub = "Average daily rise from the midday low (9am-3pm) to the evening peak (4pm-midnight), as a share of the day's average demand."
    note = (
        "Data: ONS (Brazil), EIA-930 (California), energy-charts.info (Germany), NLDC SCADA via Mendeley Data "
        "(India). India's bar is Jan-Jun 2025, to 24 June: its measured data end there."
    )
    tab = pd.DataFrame(
        {
            "Grid": [r[0] for r in rows],
            "Climb (% of demand)": [r[1] for r in rows],
            "Climb (GW)": [r[2] for r in rows],
            "Largest 3-hour rise (% of demand)": [r[3] for r in rows],
        }
    )
    show(fig, title, sub, note, tab.round(1), f"duck_compare_{window}")


def validation_table() -> None:
    v = json.loads((PROC / "validation.json").read_text())
    rows = [
        r for r in v["ember_california"] + v["ember_germany"] if r["hours"] in ("19:00-20:59", "12:00-12:59")
    ]
    df = pd.DataFrame(rows)[["check", "window", "hours", "basis", "ours_pct", "ember_pct"]]
    df.columns = ["Ember figure", "Period", "Hours", "Our definition", "Ours", "Ember"]

    def pct_text(x) -> str:  # Ember gives some figures as words ("more than a quarter")
        return f"{x:.1f}%" if isinstance(x, int | float) else f"{x}%"

    pct_rows = df.assign(Ours=df["Ours"].map(pct_text), Ember=df["Ember"].map(pct_text))
    ind = pd.DataFrame(v.get("ember_india", []))
    if not ind.empty:
        ind = ind[["check", "window", "hours", "basis", "ours_gw", "ember_gw"]]
        ind.columns = df.columns
        ind = ind.assign(Ours=ind["Ours"].map("{:.1f} GW".format), Ember=ind["Ember"].map("{:.0f} GW".format))
    df = pd.concat([pct_rows, ind], ignore_index=True)
    # The comparison first, the long definition last, and the period folded into the figure's name,
    # so a phone shows Ours and Ember without scrolling.
    df["Ember figure"] = df["Ember figure"].str.removeprefix("Ember: ") + " (" + df["Period"] + ")"
    df = df[["Ember figure", "Ours", "Ember", "Hours", "Our definition"]]
    body = table_html(df, "validation_vs_ember", "Our numbers against Ember's published figures.")
    display(
        HTML(
            body.replace("<details", "<details open", 1).replace(
                'class="dataframe data-table"', 'class="dataframe data-table wrap-first"', 1
            )
        )
    )


def markdown_file(path: str, demote: int = 1, drop_title: bool = True) -> None:
    """Print a repository markdown file into the page (use with output: asis)."""
    text = (ROOT / path).read_text()
    lines = text.splitlines()
    if drop_title and lines and lines[0].startswith("# "):
        lines = lines[1:]
    out = [("#" * demote + ln) if ln.startswith("#") else ln for ln in lines]
    print("\n".join(out))
