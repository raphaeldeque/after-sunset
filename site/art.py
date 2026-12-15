"""Data art for After Sunset: skies, ridges and ducks drawn from the pipeline's outputs.

The rules. Every ridge is a real average day of net load. The sun sits at the real average
sunset time. Sky colours follow the sun's real average height at each hour (pvlib). Decoration
(stars, house lights, the duck's eye and beak) never encodes data, and each caption says so.

The page is one long story. Each chapter opens with a full-width panel (`panel_*`), and the
story's script (assets/js/after-sunset.js) builds the chapter bar from those panels.
"""

from __future__ import annotations

import html
import json
import random
import re
import sys
from functools import cache

import charts as ch
import numpy as np
import pandas as pd
from IPython.display import HTML, display
from PIL import Image

# Site chrome. These colours are atmosphere, never data.
NIGHT, CREAM, GOLD, AMBER, CORAL = "#11142a", "#f7efe0", "#fbd48a", "#f5b04c", "#ec7455"
RIDGE_TOP, RIDGE_BOTTOM, WATER, LIGHT = "#1d1f45", "#0d1027", "#0b0e22", "#ffd98a"

# Sky colour by solar elevation (degrees): night, twilight, golden hour, day.
SKY = [
    (-18, "#0d1024"),
    (-12, "#151935"),
    (-7, "#262451"),
    (-3, "#4f3672"),
    (0, "#a04c78"),
    (3, "#e2705a"),
    (7, "#f2a35a"),
    (13, "#f7c983"),
    (25, "#fae3b8"),
    (50, "#fdf2dc"),
    (90, "#fef8ec"),
]
WINDOW_YEARS = {"h1_2023": "2023", "h1_2024": "2024", "h1_2025": "2025", "h1_2026": "2026"}
SOURCE = {"BR": "ONS", "CA": "EIA-930", "DE": "Energy-Charts", "IN": "NLDC SCADA via Mendeley Data"}
# Why a grid has no ridge for a year (the pipeline drops those dates: config.EXCLUDED).
GAP_NOTE = {
    "CA": (
        "No reliable data for California in {year}. EIA-930's figures for January 2024 to mid-December 2025 "
        "run about an hour late and count a midday block as gas, so we leave them out (How we know, issue 18)."
    ),
    "IN": "No data for India in {year}: the measured series we found ends on 24 June 2025 (How we know, issue 20).",
}


# ------------------------------------------------------------------ sun and sky


@cache
def _cfg():
    """The pipeline's config (grids, windows): one source of truth for places and periods."""
    if str(ch.ROOT) not in sys.path:
        sys.path.insert(0, str(ch.ROOT))
    from pipeline import config

    return config


def _rgb(c: str) -> np.ndarray:
    return np.array([int(c[i : i + 2], 16) for i in (1, 3, 5)], dtype=float)


def sky_color(elevation: float) -> str:
    """Sky colour for a solar elevation in degrees (linear blend between the stops)."""
    els = [e for e, _ in SKY]
    e = float(np.clip(elevation, els[0], els[-1]))
    i = max(0, min(len(SKY) - 2, int(np.searchsorted(els, e)) - 1))
    (e0, c0), (e1, c1) = SKY[i], SKY[i + 1]
    f = (e - e0) / (e1 - e0)
    r, g, b = (_rgb(c0) * (1 - f) + _rgb(c1) * f).round().astype(int)
    return f"#{r:02x}{g:02x}{b:02x}"


@cache
def sun_elevation(grid: str, window: str = "h1_2026") -> tuple[float, ...]:
    """Mean solar elevation (degrees) for each local clock hour, sampled at half past the hour,
    over the window's days, at the grid's solar reference point (pipeline config)."""
    import pvlib

    g, w = _cfg().GRIDS[grid], _cfg().WINDOWS[window]
    days = pd.date_range(w.start, w.end, freq="D")
    stamps = pd.DatetimeIndex([d + pd.Timedelta(minutes=30 + 60 * h) for d in days for h in range(24)])
    idx = stamps.tz_localize(g.tz, ambiguous="NaT", nonexistent="NaT")
    idx = idx[~idx.isna()]
    el = pvlib.solarposition.get_solarposition(idx, g.sun_lat, g.sun_lon)["apparent_elevation"]
    return tuple(el.groupby(el.index.hour).mean().reindex(range(24)).interpolate().to_numpy())


@cache
def sunset_hour(grid: str, window: str = "h1_2026") -> float:
    """Mean local sunset (decimal hours). Grids with hourly data use the value the pipeline
    stored; India has none, so it is computed the same way (pvlib SPA) at its reference point."""
    s = ch.summary().get(grid, {}).get(window)
    if s:
        return float(s["after_sunset_mix_3h"]["_mean_sunset_local"])
    g, w = _cfg().GRIDS[grid], _cfg().WINDOWS[window]  # also puts the pipeline on the path
    from pipeline.metrics import sunset_hours

    dates = pd.date_range(w.start, w.end, freq="D").date
    return float(sunset_hours(dates, g.sun_lat, g.sun_lon, g.tz).mean())


def clock(hour: float) -> str:
    total = round(hour * 60)
    return f"{total // 60:02d}:{total % 60:02d}"


def ampm(hour: int) -> str:
    return {0: "midnight", 12: "noon"}.get(hour, f"{hour % 12}{'am' if hour < 12 else 'pm'}")


# ------------------------------------------------------------------ geometry
def tangents(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Slopes for a monotone cubic through the points (the method of d3.curveMonotoneX).
    It never overshoots: no peak or dip appears that is not in the data."""
    n = len(x)
    h, s = np.diff(x), np.diff(y) / np.diff(x)
    t = np.zeros(n)
    for i in range(1, n - 1):
        p = (s[i - 1] * h[i] + s[i] * h[i - 1]) / (h[i - 1] + h[i])
        t[i] = (np.sign(s[i - 1]) + np.sign(s[i])) * min(abs(s[i - 1]), abs(s[i]), 0.5 * abs(p))
    t[0] = (3 * s[0] - t[1]) / 2 if n > 2 else s[0]
    t[-1] = (3 * s[-1] - t[-2]) / 2 if n > 2 else s[-1]
    return t


def segments(x: np.ndarray, y: np.ndarray) -> list[tuple[float, ...]]:
    """Cubic segments (x0, y0, c1x, c1y, c2x, c2y, x1, y1) of the monotone curve."""
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    t = tangents(x, y)
    out = []
    for i in range(len(x) - 1):
        d = (x[i + 1] - x[i]) / 3
        out.append(
            (x[i], y[i], x[i] + d, y[i] + d * t[i], x[i + 1] - d, y[i + 1] - d * t[i + 1], x[i + 1], y[i + 1])
        )
    return out


def smooth_path(x: np.ndarray, y: np.ndarray, *, reverse: bool = False, move: bool = True) -> str:
    """SVG path data of the monotone curve; reversed runs from the last point to the first."""
    seg = segments(x, y)
    if reverse:
        seg = [(s[6], s[7], s[4], s[5], s[2], s[3], s[0], s[1]) for s in seg[::-1]]
    head = f"M{seg[0][0]:.1f},{seg[0][1]:.1f}" if move else f"L{seg[0][0]:.1f},{seg[0][1]:.1f}"
    return head + "".join(
        f"C{a:.1f},{b:.1f} {c:.1f},{d:.1f} {e:.1f},{f:.1f}" for _, _, a, b, c, d, e, f in seg
    )


def _rng(seed: str) -> random.Random:
    return random.Random(seed)  # decoration only: fixed seeds keep the pages reproducible


def _defs(uid: str, k: float) -> str:
    return (
        "<defs>"
        f'<linearGradient id="rf-{uid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{RIDGE_TOP}"/>'
        f'<stop offset="1" stop-color="{RIDGE_BOTTOM}"/></linearGradient>'
        f'<linearGradient id="wf-{uid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{WATER}" stop-opacity="0.1"/>'
        f'<stop offset="0.6" stop-color="{WATER}" stop-opacity="0.85"/><stop offset="1" stop-color="{WATER}"/></linearGradient>'
        f'<radialGradient id="sd-{uid}"><stop offset="0" stop-color="#fff7da"/><stop offset="0.55" stop-color="{GOLD}"/>'
        f'<stop offset="1" stop-color="{CORAL}"/></radialGradient>'
        f'<radialGradient id="sh-{uid}"><stop offset="0" stop-color="{AMBER}" stop-opacity="0.8"/>'
        f'<stop offset="0.35" stop-color="{CORAL}" stop-opacity="0.35"/><stop offset="1" stop-color="{CORAL}" stop-opacity="0"/></radialGradient>'
        f'<filter id="gl-{uid}" x="-5%" y="-40%" width="110%" height="180%"><feGaussianBlur stdDeviation="{3.2 * k + 1:.1f}" result="b"/>'
        '<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
        f'<filter id="rp-{uid}" x="-5%" y="-5%" width="110%" height="110%"><feTurbulence type="fractalNoise" '
        f'baseFrequency="{0.006 / k:.4f} {0.12 / k:.4f}" numOctaves="2" seed="7"/>'
        f'<feDisplacementMap in="SourceGraphic" scale="{14 * k + 4:.1f}" xChannelSelector="R" yChannelSelector="G"/></filter>'
        "</defs>"
    )


def _water(uid: str, sil: str, w: int, h: float, yw: float, k: float, sun_x: float | None) -> str:
    out = [
        f'<clipPath id="wc-{uid}"><rect x="0" y="{yw:.1f}" width="{w}" height="{h - yw:.1f}"/></clipPath>',
        f'<rect x="0" y="{yw:.1f}" width="{w}" height="{h - yw:.1f}" fill="{WATER}"/>',
    ]
    if sil:
        out.append(
            f'<g clip-path="url(#wc-{uid})"><g filter="url(#rp-{uid})" opacity="0.55">'
            f'<path d="{sil}" fill="#3a2f63" transform="translate(0,{2 * yw:.1f}) scale(1,-1)"/></g></g>'
        )
    out += [
        f'<rect x="0" y="{yw:.1f}" width="{w}" height="{h - yw:.1f}" fill="url(#wf-{uid})"/>',
        f'<line x1="0" y1="{yw:.1f}" x2="{w}" y2="{yw:.1f}" stroke="{GOLD}" stroke-opacity="0.35" '
        f'stroke-width="{max(1.0, 1.2 * k):.1f}"/>',
    ]
    if sun_x is not None:  # the sun's glitter path on the water
        rnd = _rng(uid + "g")
        lines = []
        for j in range(9):
            y = yw + (j + 0.7) * (h - yw) / 10
            half = (0.9 - j * 0.07) * 40 * max(k, 0.5) * rnd.uniform(0.6, 1.2)
            lines.append(
                f'<line x1="{sun_x - half:.1f}" y1="{y:.1f}" x2="{sun_x + half:.1f}" y2="{y:.1f}" stroke="{GOLD}" '
                f'stroke-opacity="{0.75 - j * 0.07:.2f}" stroke-width="{max(1.0, 2 * k):.1f}" stroke-linecap="round"/>'
            )
        out.append(f'<g class="glitter">{"".join(lines)}</g>')
    return "".join(out)


def _sun(uid: str, x: float, y: float, k: float) -> str:
    r = max(10.0, 46 * k)
    return (
        f'<g class="sun-group"><g class="sun-sink"><circle class="sun-halo" cx="{x:.1f}" cy="{y:.1f}" r="{r * 4.2:.1f}" '
        f'fill="url(#sh-{uid})"/><circle class="sun" cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="url(#sd-{uid})"/></g></g>'
    )


def face(
    xp: float,
    yp: float,
    hw: float,
    rh: float,
    k: float,
    *,
    eye: str = CREAM,
    pupil: str = NIGHT,
    ring: str = "",
) -> str:
    """The duck's eye and beak at the evening peak (decoration)."""
    er = max(2.4, 7.5 * k)
    return (
        '<g class="duck-face">'
        f'<polygon points="{xp + 0.05 * hw:.1f},{yp + 0.06 * rh:.1f} {xp + 0.95 * hw:.1f},{yp + 0.105 * rh:.1f} '
        f'{xp + 0.05 * hw:.1f},{yp + 0.15 * rh:.1f}" fill="{AMBER}"/>'
        f'<circle cx="{xp - 0.3 * hw:.1f}" cy="{yp + 0.085 * rh:.1f}" r="{er:.1f}" fill="{eye}"'
        + (f' stroke="{ring}" stroke-width="1.5"' if ring else "")
        + "/>"
        f'<circle cx="{xp - 0.3 * hw + er * 0.35:.1f}" cy="{yp + 0.085 * rh:.1f}" r="{er * 0.45:.1f}" fill="{pupil}"/>'
        "</g>"
    )


# ------------------------------------------------------------------ scenes
def scene(
    values: np.ndarray,
    ymax: float,
    w: int,
    h: int,
    *,
    uid: str,
    label: str,
    sun: float | None = None,
    elevation: tuple[float, ...] | None = None,
    ghost: np.ndarray | None = None,
    ghost_label: str = "",
    with_face: bool = True,
    water: float = 0.2,
) -> str:
    """A landscape whose ridge is the 24 hourly values (index 0 = midnight) on a zero baseline at
    the waterline. Optional ghost: an earlier ridge, drawn as a faint outline behind."""
    yw, ytop = h * (1 - water), h * 0.06
    xs = np.linspace(0, w, 24)
    ys = yw - (np.asarray(values, dtype=float) / ymax) * (yw - ytop)
    top = smooth_path(xs, ys)
    sil = f"{top}L{w},{yw:.1f}L0,{yw:.1f}Z"
    k, hw, rh = w / 1600, w / 23, yw - ytop
    parts = [
        f'<svg class="as-scene" viewBox="0 0 {w} {h}" role="img" aria-label="{html.escape(label)}" '
        'preserveAspectRatio="xMidYMax meet" xmlns="http://www.w3.org/2000/svg">',
        _defs(uid, k),
    ]
    if sun is not None:
        parts.append(_sun(uid, sun / 23 * w, float(np.interp(sun, np.arange(24), ys)), k))
    if ghost is not None:
        gy = yw - (np.asarray(ghost, dtype=float) / ymax) * (yw - ytop)
        gp = smooth_path(xs, gy)
        parts.append(
            f'<path d="{gp}L{w},{yw:.1f}L0,{yw:.1f}Z" fill="#2c2856" opacity="0.55"/>'
            f'<path d="{gp}" fill="none" stroke="{CREAM}" stroke-opacity="0.55" stroke-width="{1.6 * k + 0.6:.1f}" '
            f'stroke-dasharray="{8 * k + 3:.1f} {7 * k + 3:.1f}"/>'
        )
        gap = np.asarray(ghost, dtype=float) - np.asarray(values, dtype=float)
        if ghost_label and gap.max() > 0:
            i = int(np.argmax(gap))  # where the earlier ridge shows most clearly above today's
            parts.append(
                f'<text x="{xs[i]:.1f}" y="{gy[i] - 12 * k - 4:.1f}" text-anchor="middle" class="ghost-label" '
                f'font-size="{22 * k + 7:.1f}">{html.escape(ghost_label)}</text>'
            )
    parts.append(f'<path class="ridge" d="{sil}" fill="url(#rf-{uid})"/>')
    if elevation is not None:  # house lights at the foot of the ridge, when the sun is well down
        rnd, dots = _rng(uid), []
        for hr in range(24):
            if elevation[hr] > -2:
                continue
            for _ in range(3):
                x = float(np.clip((hr + rnd.uniform(-0.5, 0.5)) * hw, 4, w - 4))
                y = yw - rnd.uniform(0.015, 0.11) * rh
                cls = ' class="flicker"' if rnd.random() < 0.25 else ""
                dots.append(
                    f'<circle{cls} cx="{x:.1f}" cy="{y:.1f}" r="{rnd.uniform(1.3, 2.4) * max(k, 0.6):.1f}" '
                    f'fill="{LIGHT}" opacity="{rnd.uniform(0.5, 0.95):.2f}"/>'
                )
        parts.append(f'<g class="lights">{"".join(dots)}</g>')
    parts.append(
        f'<path class="rim" d="{top}" pathLength="1" fill="none" stroke="{GOLD}" '
        f'stroke-width="{2.6 * k + 0.8:.1f}" stroke-linecap="round" filter="url(#gl-{uid})"/>'
    )
    if with_face:
        i = 16 + int(np.argmax(np.asarray(values)[16:24]))
        parts.append(face(xs[i], ys[i], hw, rh, k))
    if water > 0:
        parts.append(_water(uid, sil, w, h, yw, k, sun / 23 * w if sun is not None else None))
    parts.append("</svg>")
    return "".join(parts)


def stars(n: int = 130, seed: str = "stars") -> str:
    """A field of stars for the upper sky (decoration). Some twinkle."""
    rnd, dots = _rng(seed), []
    for _ in range(n):
        x, y = rnd.uniform(0, 1000), 520 * rnd.random() ** 1.6
        r = rnd.choice([0.6, 0.8, 0.8, 1.0, 1.3, 1.7])
        tw = rnd.random() < 0.3
        cls = ' class="tw"' if tw else ""
        delay = f' style="animation-delay:{rnd.uniform(0, 6):.1f}s"' if tw else ""
        dots.append(
            f'<circle{cls}{delay} cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="#fff8e8" opacity="{rnd.uniform(0.35, 0.9):.2f}"/>'
        )
    return (
        '<svg class="as-stars" viewBox="0 0 1000 600" preserveAspectRatio="xMidYMid slice" aria-hidden="true" '
        f'xmlns="http://www.w3.org/2000/svg">{"".join(dots)}</svg>'
    )


# ------------------------------------------------------------------ chapter panels
def _panel(
    art_wide: str,
    art_narrow: str,
    *,
    ratios: tuple[float, float],
    sun_pct: float,
    anchor: str,
    nav: str,
    kicker: str,
    title: str,
    sub: str,
    caption: str,
    home: bool = False,
    day: str | None = None,
    key: str = "",
) -> None:
    """A full-bleed chapter opener. Night (the default): twilight sky and stars. Day: a pale tint
    from DAY, ink text, and an optional key (HTML) under the subtitle."""
    tag = "h1" if home else "h2"
    cue = '<a class="scroll-cue" href="#start" aria-label="Start the story">Scroll</a>' if home else ""
    cap = f'<p class="panel-caption">{html.escape(caption)}</p>' if caption else ""
    cls = "panel" + (" home" if home else "") + (" day" if day else "")
    style = f"--sun-x:{sun_pct:.1f}%;--ratio-wide:{ratios[0]:.4f};--ratio-narrow:{ratios[1]:.4f}"
    if day:
        style += f";--tint:{DAY[day][0]};--accent:{DAY[day][1]}"
    display(
        HTML(
            f'<section class="{cls}" id="{anchor}" data-nav="{html.escape(nav)}" style="{style}">'
            f"{'' if day else stars(seed=anchor)}"
            f'<div class="panel-text"><div class="as-kicker">{html.escape(kicker)}</div>'
            f'<{tag} class="panel-title">{html.escape(title)}</{tag}><p class="panel-sub">{html.escape(sub)}</p>'
            f"{key}{cue}</div>"
            f'<div class="as-wide">{art_wide}</div><div class="as-narrow">{art_narrow}</div></section>{cap}'
        )
    )


def panel_ridge(
    grid: str,
    *,
    anchor: str,
    nav: str,
    kicker: str,
    title: str,
    sub: str,
    window: str = "h1_2026",
    ghost_window: str | None = None,
    home: bool = False,
) -> None:
    """Chapter opener: the grid's average-day net load as a ridge at sunset, optionally with an
    earlier period's ridge behind it."""
    t = ch.typical(grid, window)
    vals = t["net_load"].to_numpy()
    ghost = ch.typical(grid, ghost_window)["net_load"].to_numpy() if ghost_window else None
    sun, el = sunset_hour(grid, window), sun_elevation(grid, window)
    ymax = float(max(vals.max(), ghost.max() if ghost is not None else 0)) * 1.1
    hw, hn = (500, 520) if home else (400, 440)
    name = ch.GRIDS[grid]
    lab = (
        f"Illustration from data: {name}'s net load on an average day, {ch.WINDOWS[window]}, drawn as a ridge "
        f"from midnight to midnight. It dips to {vals[9:16].min():.0f} GW at midday and rises to "
        f"{vals[16:].max():.0f} GW in the evening. The sun sets behind it at {clock(sun)}."
    )
    glab = f"{ch.WINDOWS[ghost_window]}" if ghost_window else ""
    if ghost is not None:
        lab += f" A dashed ridge behind shows {glab}, when it peaked at {ghost[16:].max():.0f} GW."
    kw = dict(sun=sun, elevation=el, ghost=ghost, ghost_label=glab)
    wide = scene(vals, ymax, 1600, hw, uid=f"{anchor}w", label=lab, **kw)
    narrow = scene(vals, ymax, 800, hn, uid=f"{anchor}n", label=lab, **kw)
    caption = (
        f"The ridge is {name}'s net load on an average day, {ch.WINDOWS[window]}, midnight to midnight "
        f"({SOURCE[grid]})."
        + (f" Dashed: {glab}, same scale." if ghost is not None else "")
        + f" The sun sits at the average sunset time, {clock(sun)}, and sinks as you scroll. Eye, beak, stars "
        "and lights are decoration."
    )
    _panel(
        wide,
        narrow,
        ratios=(hw / 1600, hn / 800),
        sun_pct=sun / 23 * 100,
        anchor=anchor,
        nav=nav,
        kicker=kicker,
        title=title,
        sub=sub,
        caption=caption,
        home=home,
    )


# ------------------------------------------------------------------ day openers
# One twilight scene opens the page. The chapters open in daylight instead: a pale tint per chapter,
# net load as an ink line, and the sources that answer the evening in their usual colours.
INK_D, INK2_D = "#1c1a24", "#5f5a6b"
DAY = {  # tint (background) and accent (kicker text) per opener
    "sun": ("#fdf3e1", "#8a5300"),
    "BR": ("#e9f1fb", "#1b5fae"),
    "CA": ("#fbeef4", "#a3365f"),
    "DE": ("#eaf4ec", "#0f6a28"),
    "IN": ("#fbecea", "#ad2d2b"),
    "all": ("#f4efe6", "#a8401f"),
    "plain": ("#f1ede6", "#5f5a6b"),
}
# The sources each country chapter is about: (column, words above zero, words below zero).
FOCAL = {
    "BR": (("hydro", "Hydro", ""),),
    "CA": (("battery", "Batteries", "charging, below the line"),),
    "DE": (
        ("imports_net", "Net imports", "exports below the line"),
        ("pumped_storage", "Pumped storage", "pumping below"),
    ),
    "IN": (("coal", "Coal and lignite", ""), ("hydro", "Hydro", "")),
}
DAY_FILL = {
    "BR": "#cfe0f5",
    "CA": "#f6d3e2",
    "DE": "#d3e9d8",
    "IN": "#f6d6d4",
}  # ridge fills in the comparison
WASH = 0.08  # ink opacity of the pale wash under the net-load line (the other sources)


def _key(items: list[tuple[str, str]], cls: str = "panel-key") -> str:
    """HTML key under an opener's subtitle: (kind, label); kind is a colour, or "line" for net load."""
    out = []
    for kind, lab in items:
        mark = '<i class="ln"></i>' if kind == "line" else f'<i class="sw" style="background:{kind}"></i>'
        out.append(f'<span class="k">{mark}{html.escape(lab)}</span>')
    return f'<div class="{cls}">{"".join(out)}</div>'


def _hour_labels(w: float, y: float, fs: float, sun: float | None, hours=(6, 12)) -> str:
    """6am and noon along the bottom, and the average sunset as a small sun on the baseline."""
    out = [
        f'<text x="{hr / 23 * w:.1f}" y="{y:.1f}" text-anchor="middle" fill="{INK2_D}" font-size="{fs:.0f}" '
        f'font-family="Inter, sans-serif">{ampm(hr)}</text>'
        for hr in hours
    ]
    if sun is not None:
        lab = f"sunset {clock(sun)}"
        # A generous half-width, so a late sunset's label stays inside a small picture.
        half = 0.31 * fs * len(lab)
        x = float(np.clip(sun / 23 * w, half + 2, w - half - 2))
        out.append(
            f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="middle" fill="{INK_D}" font-size="{fs:.0f}" '
            f'font-weight="600" font-family="Inter, sans-serif">{lab}</text>'
        )
    return "".join(out)


def _day_ridge(grid: str, window: str, w: int, h: int, fs: float, k: float | None = None) -> str:
    """Net load (ink line over a pale wash) and the chapter's sources as signed, stacked areas:
    output above the zero line, charging, pumping or exports below it. k scales line widths and
    marks (default w / 1600); small pictures pass a larger k so their lines stay visible."""
    t = ch.typical(grid, window)
    net = t["net_load"].to_numpy(dtype=float)
    up, down, layers = np.zeros(24), np.zeros(24), []
    for col, _, _ in FOCAL[grid]:
        v = t[col].to_numpy(dtype=float) if col in t else np.zeros(24)
        p, n = np.clip(v, 0, None), np.clip(v, None, 0)
        layers.append((col, up.copy(), up + p, down + n, down.copy()))
        up, down = up + p, down + n
    vmax = max(net.max(), up.max()) * 1.06
    vmin = min(0.0, down.min()) * 1.2
    ytop, ybot = h * 0.05, h - fs * 2.4

    def Y(v):
        return ytop + (vmax - np.asarray(v, dtype=float)) / (vmax - vmin) * (ybot - ytop)

    xs, k = np.linspace(0, w, 24), (w / 1600 if k is None else k)
    y0, yn = float(Y(0)), Y(net)
    sun = sunset_hour(grid, window)
    line = smooth_path(xs, yn)
    out = [f'<path d="{line}L{w},{y0:.1f}L0,{y0:.1f}Z" fill="{INK_D}" fill-opacity="{WASH}"/>']
    for col, a0, a1, b0, b1 in layers:  # b0 below b1 (negative side)
        for lo, hi in ((a0, a1), (b0, b1)):
            if (hi - lo).max() > 0.05:
                out.append(
                    f'<path d="{smooth_path(xs, Y(hi))}{smooth_path(xs, Y(lo), reverse=True, move=False)}Z" '
                    f'fill="{ch.COLOR[col]}" fill-opacity="0.9"/>'
                )
    sx = sun / 23 * w
    out += [
        f'<line x1="{sx:.1f}" y1="{ytop:.1f}" x2="{sx:.1f}" y2="{y0:.1f}" stroke="{INK2_D}" stroke-opacity="0.45" '
        f'stroke-width="{1.4 * k + 0.6:.1f}" stroke-dasharray="{6 * k + 3:.1f} {6 * k + 3:.1f}"/>',
        f'<line x1="0" y1="{y0:.1f}" x2="{w}" y2="{y0:.1f}" stroke="{INK_D}" stroke-opacity="0.35" '
        f'stroke-width="{1.2 * k + 0.6:.1f}"/>',
        f'<path class="rim" d="{line}" pathLength="1" fill="none" stroke="{INK_D}" '
        f'stroke-width="{3.4 * k + 1.6:.1f}" stroke-linecap="round" stroke-linejoin="round"/>',
        f'<circle cx="{sx:.1f}" cy="{y0:.1f}" r="{9 * k + 5:.1f}" fill="{ch.COLOR["solar"]}" stroke="{INK_D}" '
        f'stroke-width="{1.2 * k + 0.6:.1f}"/>',
    ]
    i = 16 + int(np.argmax(net[16:24]))
    out.append(face(xs[i], float(yn[i]), w / 23, ybot - ytop, k, eye="#ffffff", pupil=INK_D, ring=INK_D))
    out.append(_hour_labels(w, h - fs * 0.6, fs, sun))
    return "".join(out)


def _day_desc(grid: str, window: str) -> str:
    """The text alternative for a daylight picture: what it shows, in numbers."""
    t = ch.typical(grid, window)
    net = t["net_load"].to_numpy(dtype=float)
    parts = []
    for col, pos, neg in FOCAL[grid]:
        v = t[col].to_numpy(dtype=float) if col in t else np.zeros(24)
        d = f"{pos.lower()} peak at {v.max():.0f} GW"
        if v.min() < -0.5:
            d += f" and go to {v.min():.0f} GW at midday ({neg.split(',')[0].split(' below')[0]})"
        parts.append(d)
    return (
        f"Illustration from data: {ch.GRIDS[grid]}'s net load on an average day, {ch.WINDOWS[window]}, as a line "
        f"from midnight to midnight. It dips to {net[9:16].min():.0f} GW at midday and rises to "
        f"{net[16:].max():.0f} GW in the evening. Coloured areas: {'; '.join(parts)}. "
        f"Average sunset: {clock(sunset_hour(grid, window))}."
    )


def _day_svg(grid: str, window: str, w: int, h: int, fs: float, k: float | None = None) -> str:
    """A chapter's daylight picture as one SVG: the opener and its overview card both draw it here."""
    return (
        f'<svg class="as-scene" viewBox="0 0 {w} {h}" preserveAspectRatio="xMidYMax meet" role="img" '
        f'aria-label="{html.escape(_day_desc(grid, window))}" xmlns="http://www.w3.org/2000/svg">'
        f"{_day_ridge(grid, window, w, h, fs, k)}</svg>"
    )


def panel_day(
    grid: str, *, anchor: str, nav: str, kicker: str, title: str, sub: str, window: str = "h1_2026"
) -> None:
    """A country chapter's daylight opener: its average day, with the sources that meet the evening."""
    t = ch.typical(grid, window)
    sun = sunset_hour(grid, window)
    name = ch.GRIDS[grid]

    def one(w: int, h: int, fs: float) -> str:
        return _day_svg(grid, window, w, h, fs)

    items = [("line", "Net load: demand minus wind and solar")]
    for col, pos, neg in FOCAL[grid]:
        items.append((ch.COLOR[col], pos + (f" ({neg})" if neg else "")))
    items.append((f"rgba(28, 26, 36, {WASH})", "Everything else"))
    below = any(t[col].min() < -0.05 for col, _, _ in FOCAL[grid] if col in t)
    caption = (
        f"{name}'s average day, {ch.WINDOWS[window]}, midnight to midnight ({SOURCE[grid]}). The line is net load. "
        "The coloured areas are the sources this chapter is about, on the same scale"
        + ("; below the zero line they take power in" if below else "")
        + f". The small sun marks the average sunset, {clock(sun)}. Eye and beak are decoration."
    )
    _panel(
        one(1600, 430, 24),
        one(800, 520, 30),
        ratios=(430 / 1600, 520 / 800),
        sun_pct=sun / 23 * 100,
        anchor=anchor,
        nav=nav,
        kicker=kicker,
        title=title,
        sub=sub,
        caption=caption,
        day=grid,
        key=_key(items),
    )


def panel_layers(
    *, anchor: str, nav: str, kicker: str, title: str, sub: str, window: str = "h1_2026"
) -> None:
    """Three average days stacked as a ridgeline, back to front, each on its own baseline: net load
    as a share of its grid's average demand, so the shapes compare."""
    order = ("DE", "BR", "CA")  # back to front
    ymax = 1.04 * max(float(_norm(g, window).max()) for g in order)  # the tallest ridge sets the scale

    def one(w: int, h: int, fs: float) -> str:
        ybase, ytop, k = h - fs * 1.2, h * 0.05, w / 1600
        step = (ybase - ytop) * 0.25  # vertical gap between neighbouring baselines
        amp = (ybase - ytop) - step * (len(order) - 1)
        xs = np.linspace(0, w, 24)
        out = [
            f'<svg class="as-scene" viewBox="0 0 {w} {h}" preserveAspectRatio="xMidYMax meet" role="img" '
            'aria-label="Illustration from data: net load on an average day in Germany, Brazil and California, '
            f"{ch.WINDOWS[window]}, each as a share of its average demand, drawn as three stacked ridges, "
            f'Germany at the back and California in front." xmlns="http://www.w3.org/2000/svg">'
        ]
        want = []
        for j, g in enumerate(order):
            base = ybase - step * (len(order) - 1 - j)
            ys = base - _norm(g, window) / ymax * amp
            top = smooth_path(xs, ys)
            out.append(
                f'<path d="{top}L{w},{h}L0,{h}Z" fill="{DAY_FILL[g]}"/>'
                f'<path class="rim" d="{top}" pathLength="1" fill="none" stroke="{INK_D}" '
                f'stroke-width="{3 * k + 1.4:.1f}" stroke-linecap="round"/>'
            )
            i = 16 + int(np.argmax(_norm(g, window)[16:24]))
            out.append(face(xs[i], ys[i], w / 23, amp, k * 0.8, eye="#ffffff", pupil=INK_D, ring=INK_D))
            want.append([float(ys[:3].min()) - fs * 0.45, g])
        # Names at the left, each just above its own ridge, pushed apart if they would touch.
        want.sort()
        for a in range(1, len(want)):
            want[a][0] = max(want[a][0], want[a - 1][0] + fs * 1.15)
        for y, g in want:
            out.append(
                f'<text x="{w * 0.012:.1f}" y="{y:.1f}" fill="{INK_D}" font-size="{fs:.0f}" font-weight="600" '
                f'font-family="Inter, sans-serif" paint-order="stroke" stroke="#ffffff" stroke-opacity="0.65" '
                f'stroke-width="{fs * 0.22:.1f}">{ch.GRIDS[g]}</text>'
            )
        out.append("</svg>")
        return "".join(out)

    caption = (
        f"Each ridge is net load on an average day, {ch.WINDOWS[window]}, midnight to midnight, as a share of that "
        "grid's average demand, so the shapes compare. The ridges are stacked, each on its own baseline: Germany "
        "at the back, then Brazil, then California. Data: ONS, EIA-930, Energy-Charts. India is not drawn: its "
        "measured data end in June 2025. Eyes and beaks are decoration."
    )
    _panel(
        one(1600, 520, 26),
        one(800, 600, 32),
        ratios=(520 / 1600, 600 / 800),
        sun_pct=50,
        anchor=anchor,
        nav=nav,
        kicker=kicker,
        title=title,
        sub=sub,
        caption=caption,
        day="all",
    )


def panel_sun(
    grid: str, *, anchor: str, nav: str, kicker: str, title: str, sub: str, window: str = "h1_2026"
) -> None:
    """The sun's path through an average day (pvlib): a dotted arc in daylight that sets at the real time."""
    el, sun = np.array(sun_elevation(grid, window)), sunset_hour(grid, window)

    def one(w: int, h: int, fs: float) -> str:
        yw, k = h - fs * 2.4, w / 1600
        top = max(el.max(), 1.0)
        xs = np.linspace(0, w, 24)
        dots = []
        for x, e in zip(xs, el, strict=True):
            if e > -1:
                y = yw - e / top * (yw - h * 0.1)
                r = (3.2 + 4.5 * max(e, 0) / top) * k + 2
                dots.append(
                    f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{ch.COLOR["solar"]}" stroke="{INK_D}" '
                    f'stroke-opacity="0.5" stroke-width="{0.8 * k + 0.5:.1f}"/>'
                )
        sx = sun / 23 * w
        return (
            f'<svg class="as-scene" viewBox="0 0 {w} {h}" preserveAspectRatio="xMidYMax meet" role="img" '
            f"aria-label=\"The sun's average height over {ch.GRIDS[grid]}'s solar plants each hour, "
            f'{ch.WINDOWS[window]}, as dots. It sets at {clock(sun)}." xmlns="http://www.w3.org/2000/svg">'
            f'<line x1="0" y1="{yw:.1f}" x2="{w}" y2="{yw:.1f}" stroke="{INK_D}" stroke-opacity="0.4" '
            f'stroke-width="{1.4 * k + 0.6:.1f}"/>{"".join(dots)}'
            f'<circle cx="{sx:.1f}" cy="{yw:.1f}" r="{16 * k + 7:.1f}" fill="{ch.COLOR["solar"]}" stroke="{INK_D}" '
            f'stroke-width="{1.4 * k + 0.6:.1f}"/>{_hour_labels(w, h - fs * 0.6, fs, sun)}</svg>'
        )

    caption = (
        f"Dots: the sun's average height each hour over {ch.GRIDS[grid]}'s solar plants, {ch.WINDOWS[window]} "
        f"(pvlib). It sets at {clock(sun)} on average."
    )
    _panel(
        one(1600, 300, 24),
        one(800, 380, 30),
        ratios=(300 / 1600, 380 / 800),
        sun_pct=sun / 23 * 100,
        anchor=anchor,
        nav=nav,
        kicker=kicker,
        title=title,
        sub=sub,
        caption=caption,
        day="sun",
    )


def panel_plain(*, anchor: str, nav: str, kicker: str, title: str, sub: str) -> None:
    """A plain daylight header for the method chapter."""
    _panel(
        "",
        "",
        ratios=(0.03, 0.06),
        sun_pct=80,
        anchor=anchor,
        nav=nav,
        kicker=kicker,
        title=title,
        sub=sub,
        caption="",
        day="plain",
    )


# ------------------------------------------------------------------ overview cards (link to chapters)
def _count(val: str) -> str:
    """Attributes that let the number count up on screen; the text itself is the final value."""
    m = re.match(r"^([+-]?)(\d+(?:\.\d+)?)(.*)$", val)
    if not m:
        return ""
    dec = len(m.group(2).split(".")[1]) if "." in m.group(2) else 0
    return (
        f' data-count="{m.group(2)}" data-decimals="{dec}" data-prefix="{html.escape(m.group(1))}" '
        f'data-suffix="{html.escape(m.group(3))}"'
    )


def _norm(grid: str, window: str) -> np.ndarray:
    t = ch.typical(grid, window)
    return (t["net_load"] / t["demand"].mean() * 100).to_numpy()


def gallery() -> None:
    """Four cards that jump to the chapters. Each card shows its chapter's opening picture, drawn by
    the same code at card size (each on its own scale), with a one-line key under it."""
    s, n = ch.summary(), ch.numbers()
    spec = (  # grid, link, picture window, title, stat, stat note
        (
            "BR",
            "#brazil",
            "h1_2026",
            "The water battery changes gear",
            f"+{n['br_2026_split_hydro'].lstrip('+')} GW",
            "of hydro between midday and evening",
        ),
        (
            "CA",
            "#california",
            "h1_2026",
            "Batteries take the evening",
            f"{n['ca_2026_eve_battery']}%",
            "of 7-9pm demand met by batteries",
        ),
        (
            "DE",
            "#germany",
            "h1_2026",
            "Neighbours, pumped storage and coal",
            f"+{n['de_2026_split_imports_net'].lstrip('+')} GW",
            "of net imports between midday and evening",
        ),
        # India: output by source exists only for Jan-Jun 2023, so its picture and stat use 2023, as
        # in its chapter. Its evening climb uses Jan-Jun 2025, the latest measured half-year.
        (
            "IN",
            "#india",
            "h1_2023",
            "Coal bends, then climbs",
            f"+{n['in_2023_split_coal'].lstrip('+')} GW",
            "of coal between midday and evening, Jan-Jun 2023",
        ),
    )
    cards = []
    for g, href, window, title, stat, stat_note in spec:
        climb = s[g]["h1_2025" if g == "IN" else "h1_2026"]["duck_depth_pct"]
        meta = f"Evening climb{', Jan-Jun 2025' if g == 'IN' else ''}: {climb:.0f}% of average demand"
        svg = _day_svg(g, window, 640, 360, 30, k=0.9)
        items = [("line", "Net load")] + [(ch.COLOR[col], pos) for col, pos, _ in FOCAL[g]]
        key = _key(items, "duck-card-key")
        cards.append(
            f'<a class="duck-card reveal" href="{href}" style="--tint:{DAY[g][0]}">'
            f'<div class="duck-card-art">{svg}</div>{key}<div class="duck-card-body">'
            f'<div class="duck-card-kicker">{ch.GRIDS[g]}</div><div class="duck-card-title">{html.escape(title)}</div>'
            f'<div class="duck-card-stat"{_count(stat)}>{html.escape(stat)}</div>'
            f'<div class="duck-card-note">{html.escape(stat_note)}</div>'
            f'<div class="duck-card-meta">{html.escape(meta)}</div></div></a>'
        )
    note = (
        "Each card shows its chapter's opening picture: an average day, midnight to midnight, Jan-Jun 2026 "
        "(ONS, EIA-930, Energy-Charts). The faint area under the line is everything else; below the zero line, "
        "sources take power in. Each picture has its own scale, so compare grids by their evening climb. India: "
        "Jan-Jun 2023, its only half-year with output by source (NLDC SCADA via Mendeley Data). Click a card to "
        "jump to its chapter."
    )
    display(
        HTML(
            f'<div class="duck-gallery">{"".join(cards)}</div><p class="gallery-note">{html.escape(note)}</p>'
        )
    )


# ------------------------------------------------------------------ the duck lab
def duck_lab() -> None:
    """Interactive: each grid's duck by year, morphing between states (after-sunset.js draws it)."""
    s = ch.summary()
    data: dict = {"years": list(WINDOW_YEARS.values()), "grids": {}}
    rows = []
    for g in ("BR", "CA", "DE", "IN"):
        states, gaps = [], {}
        for win, year in WINDOW_YEARS.items():
            if win not in s[g]:
                gaps[year] = GAP_NOTE.get(g, "No data for {name} in {year}.").format(
                    name=ch.GRIDS[g], year=year
                )
                rows.append({"Grid": ch.GRIDS[g], "Months": _cfg().WINDOWS[win].label})
                continue
            x = s[g][win]
            st = {
                "year": year,
                "label": _cfg().WINDOWS[win].label,
                "v": [round(float(a), 2) for a in _norm(g, win)],
                "gw": round(x["duck_depth_mw"] / 1000, 1),
                "pct": round(x["duck_depth_pct"]),
                "sun": round(sunset_hour(g, win), 3),
            }
            states.append(st)
            rows.append(
                {
                    "Grid": ch.GRIDS[g],
                    "Months": st["label"],
                    "Evening climb (GW)": st["gw"],
                    "Evening climb (% of average demand)": st["pct"],
                }
            )
        data["grids"][g] = {"name": ch.GRIDS[g], "states": states, "gaps": gaps}
    table = ch.table_html(
        pd.DataFrame(rows).astype({"Evening climb (% of average demand)": "Int64"}),
        "duck_lab_climbs",
        "Average daily evening climb of net load, January to June of each year. Data: ONS, EIA-930, Energy-Charts, "
        "NLDC SCADA via Mendeley Data (India, 2025 to 24 June). Blank: no reliable data (California 2024 and 2025, "
        "How we know, issue 18) or none found (India 2026, issue 20).",
    )
    buttons = "".join(
        f'<button type="button" data-grid="{g}" aria-pressed="{str(g == "BR").lower()}">{gd["name"]}</button>'
        for g, gd in data["grids"].items()
    )
    last = len(data["years"]) - 1
    payload = json.dumps(data, separators=(",", ":"))
    display(
        HTML(
            '<section class="duck-lab" aria-label="Duck lab"><div class="lab-inner">'
            '<div class="as-kicker">Duck lab</div><div class="lab-title">Watch the duck grow</div>'
            '<p class="lab-intro">Pick a grid and a year, or press play. The ridge is net load on an average January-to-June '
            "day, as a share of that grid's average demand, so shapes compare across grids and years. "
            "The dashed line is 2023.</p>"
            f'<div class="lab-controls"><div class="lab-grids" role="group" aria-label="Grid">{buttons}</div>'
            '<div class="lab-years"><button type="button" class="lab-play">Play</button>'
            f'<input type="range" min="0" max="{last}" step="1" value="{last}" aria-label="Year">'
            f'<output class="lab-year">{data["years"][last]}</output></div></div>'
            '<div class="lab-stage"><svg class="lab-svg" viewBox="0 0 1000 440" role="img" '
            'aria-label="Duck lab: net load ridge for the selected grid and year" xmlns="http://www.w3.org/2000/svg"></svg>'
            '<div class="lab-readout"><div class="lab-num" aria-hidden="true"></div><div class="lab-sub" aria-live="polite"></div></div></div>'
            '<p class="lab-note">Evening climb: the average of each day\'s rise from the midday low (9am-3pm) to the '
            "evening peak (4pm-midnight). Data: ONS, EIA-930, Energy-Charts, NLDC SCADA via Mendeley Data. "
            "Eye and beak are decoration.</p>"
            f'{table}<script type="application/json" class="duck-lab-data">{payload}</script></div></section>'
        )
    )


# ------------------------------------------------------------------ satellite band
def _fleet_split() -> dict:
    """How often the two solar fleets see different weather (weekdays from May 2025, the imagery
    period): the share of days whose clear-sky indices differ by more than 0.2, and the widest gap."""
    w = pd.read_parquet(ch.PROC / "weather_daily.parquet")
    w["date"] = pd.to_datetime(w["date"])
    c = w[(w["date"] >= "2025-05-01") & (w["weekday"] < 5)].dropna(subset=["csi_utility", "csi_rooftop"])
    gap = c["csi_utility"] - c["csi_rooftop"]
    top = c.loc[gap.abs().idxmax()]
    return {"share": float((gap.abs() > 0.2).mean()), "n": len(c), "top": top}


def satellite_band() -> None:
    """The GOES-19 sunset loops on a dark band (images from the pipeline's imagery stage). Large
    plants are amber dots and rooftop systems blue rings. Each day shows both fleets' clear-sky
    index and the share of each fleet under bright cloud in the first frame, so the reader can
    check the clouds against the right fleet."""
    idx_path = ch.SITE / "assets" / "imagery" / "index.json"
    if not idx_path.exists():
        return
    idx = json.loads(idx_path.read_text())
    case = idx["case_days"]
    ws = json.loads((ch.PROC / "weather_summary.json").read_text())
    cap = {k: v / 1000 for k, v in ws["capacity_mw_dec2026"].items()}
    weight = ws["combined_weights"]["rooftop"]
    sp = _fleet_split()
    # Cloud measured in the frames themselves (imagery stage), at the first frame of each loop.
    # The captions call one day clear and the other cloudy, so the images must agree for both
    # fleets at every albedo threshold, or the page is not built.
    first = {k: idx["frames"][k][0] for k in ("clear", "cloudy")}
    for fleet in ("utility", "rooftop"):
        for t in idx["cloud_albedo"]:
            a, b = (first[k]["cloud"][fleet][f"cloud_{t}"] for k in ("clear", "cloudy"))
            if a is None or b is None or not b > a:
                raise ValueError(
                    f"satellite band: cloudy day not cloudier over {fleet} at albedo {t}: {a} vs {b}"
                )
    under = {
        k: (first[k]["cloud"]["utility"]["cloud_0.4"], first[k]["cloud"]["rooftop"]["cloud_0.4"])
        for k in first
    }
    t0 = first["clear"]["brt"] if first["clear"]["brt"] == first["cloudy"]["brt"] else "the first frame"
    figs = []
    for kind, word in (("clear", "Clear day"), ("cloudy", "Cloudy day")):
        c = case[kind]
        day = pd.Timestamp(c["date"])
        u_sh, r_sh = under[kind]
        brt = first[kind]["brt"]
        alt = (
            f"Animated satellite image of Brazil on {day:%d %B %Y}, {brt} to {idx['frames'][kind][-1]['brt']} "
            "Brasília time, about every "
            "30 minutes. Amber dots mark large solar plants, blue rings rooftop and small systems. "
            # "per cent" in words: Quarto reads alt text as a URI and warns on a bare "%".
            f"At {brt}, bright cloud lies over {u_sh * 100:.0f} per cent of large-plant capacity and "
            f"{r_sh * 100:.0f} per cent of rooftop capacity. Night moves west across the country."
        )
        anim = idx["frames"][f"{kind}_animation"]
        with Image.open(idx_path.parent / anim) as im:
            w_px, h_px = im.size
        figs.append(
            f'<figure><img src="assets/imagery/{anim}" alt="{html.escape(alt)}" '
            f'loading="lazy" width="{w_px}" height="{h_px}"><figcaption><b>{word}</b>, {day:%a %-d %b %Y}.<br>'
            "Clear-sky index for the day: "
            f'<span class="k-dot" aria-hidden="true"></span> large plants {c["csi_utility"]:.2f}, '
            f'<span class="k-ring" aria-hidden="true"></span> rooftops {c["csi_rooftop"]:.2f}.<br>'
            f"Under bright cloud at {brt}: "
            f'<span class="k-dot" aria-hidden="true"></span> {u_sh:.0%}, '
            f'<span class="k-ring" aria-hidden="true"></span> {r_sh:.0%} of capacity.</figcaption></figure>'
        )
    top = sp["top"]
    hi_f, lo_f = (
        ("large plants", "rooftops")
        if top["csi_utility"] > top["csi_rooftop"]
        else ("rooftops", "large plants")
    )
    hi_v, lo_v = max(top["csi_utility"], top["csi_rooftop"]), min(top["csi_utility"], top["csi_rooftop"])
    display(
        HTML(
            '<section class="sat-band" id="from-space"><div class="lab-inner">'
            '<div class="as-kicker">Seen from space</div>'
            '<div class="lab-title">Night sweeps across Brazil\'s two solar fleets</div>'
            '<p class="lab-intro">GOES-19 visible images (band 2, red light) from 16:00 to 19:00 Brasília time, '
            "about every 30 minutes, on a clear and a cloudy weekday in the same month. Under each, two checks. "
            "First, each fleet's clear-sky index for the day: the sunlight that reached the ground (INPE's "
            "GL1.2 estimate), as a share of what a cloudless sky would give. 1.00 means cloudless. Second, the "
            f"share of each fleet's capacity under bright cloud in the first image, at {t0}.</p>"
            '<ul class="sat-key">'
            f'<li><span class="k-dot" aria-hidden="true"></span><span><b>Large solar plants</b>, {cap["utility"]:.1f} GW, '
            "mostly in the Northeast and northern Minas Gerais.</span></li>"
            f'<li><span class="k-ring" aria-hidden="true"></span><span><b>Rooftop and other small systems</b>, '
            f"{cap['rooftop']:.1f} GW, spread across the country. Most are in the South and Southeast.</span></li></ul>"
            f'<div class="sat-grid">{"".join(figs)}</div>'
            '<p class="lab-intro sat-after">The two fleets often see different weather. Comparing days within the '
            f"same month, their daily sunlight correlates at only {ws['fleets_csi_within_month_corr']:.2f} "
            f"({ws['fleets_csi_days']} days). On {sp['share']:.0%} of weekdays their indices differ by more than "
            f"0.2. The widest gap came on {pd.Timestamp(top['date']):%-d %B %Y}: {hi_f} {hi_v:.2f}, {lo_f} "
            f"{lo_v:.2f}. That is why the two days above had to be clear, or cloudy, for both fleets.</p>"
            f'<p class="lab-note">How the days were picked: {html.escape(case.get("rule", ""))} The index used in '
            f"the analysis weights the fleets by capacity, so rooftop and small systems count for {weight:.0%}. "
            "It is a daily mean; the loops show only the last hours of daylight, and dark areas late in a loop "
            "are night, not clear sky. So we also measured cloud in the images themselves. "
            f"At {t0}, bright cloud (albedo above 0.4: band 2 reflectance divided by the cosine of the sun's "
            f"zenith angle) lay over {under['clear'][0]:.0%} of large-plant and {under['clear'][1]:.0%} of "
            f"rooftop capacity on the clear day, and over {under['cloudy'][0]:.0%} and "
            f"{under['cloudy'][1]:.0%} on the cloudy day. The contrast holds at thresholds of 0.3 and 0.5. "
            "Markers: capacity summed in grid cells and sized by it (plants: 0.25° "
            "cells of 5 MW or more; rooftops: 0.5° cells of 30 MW or more, by municipality). Imagery: NOAA "
            "GOES-19 via INPE (public domain). Solar capacity: ANEEL generation and distributed-generation "
            "registers (ODbL). Clear-sky index: INPE GL1.2 (CC BY 4.0) and pvlib.</p></div></section>"
        )
    )


# ------------------------------------------------------------------ the explainer (scrollytelling)
def scrolly(grid: str = "BR", window: str = "h1_2026") -> None:
    """Build the duck step by step as the reader scrolls: demand, wind and solar, net load, the
    climb, then who fills it. Layers carry data-from/data-to steps; after-sunset.js switches them."""
    t = ch.typical(grid, window)
    dem, net = t["demand"].to_numpy(), t["net_load"].to_numpy()
    hyd = np.minimum(t["hydro"].to_numpy(), net) if "hydro" in t else np.zeros(24)
    el, sun = sun_elevation(grid, window), sunset_hour(grid, window)
    s = ch.summary()[grid][window]
    lo = 9 + int(np.argmin(net[9:16]))
    hi = 16 + int(np.argmax(net[16:]))
    diff = net[hi] - net[lo]
    other_lab = "Thermal, imports and other" if grid == "BR" else "Other sources"
    lab = (
        f"{ch.GRIDS[grid]}, average day, {ch.WINDOWS[window]}: demand peaks at {dem.max():.0f} GW; net load falls to "
        f"{net[lo]:.0f} GW at {ampm(lo)} and climbs to {net[hi]:.0f} GW at {ampm(hi)}. Hydro supplies most of it."
    )
    # Two drawings of the same layers: wide for desktops, narrow (larger text) for phones.
    geo = {
        "wide": dict(
            w=900, h=560, L=56, R=104, T=70, B=44, rb=24, rbh=16, rbl=16, scy=32, sl=52, gwy=46, xl=22, k=0.75
        ),
        "narrow": dict(
            w=640,
            h=620,
            L=62,
            R=128,
            T=104,
            B=52,
            rb=34,
            rbh=18,
            rbl=24,
            scy=43,
            sl=80,
            gwy=82,
            xl=28,
            k=0.62,
        ),
    }

    def draw(v: str) -> str:
        c = geo[v]
        w, h, L, R, T, B, k = c["w"], c["h"], c["L"], c["R"], c["T"], c["B"], c["k"]
        ymax = float(np.ceil(dem.max() * 1.08 / 20) * 20)

        def X(hr):
            return L + np.asarray(hr, dtype=float) / 23 * (w - L - R)

        def Y(val):
            return h - B - np.asarray(val, dtype=float) / ymax * (h - T - B)

        xs = X(np.arange(24))
        yd, yn, yh, y0 = Y(dem), Y(net), Y(hyd), Y(np.zeros(24))
        g = []
        # Sky ribbon: the sky's colour above the grid at each hour (sun height, pvlib).
        ribbon = "".join(
            f'<rect x="{X(hr - 0.5) if hr else X(0):.1f}" y="{c["rb"]}" '
            f'width="{(X(hr + 0.5) if hr < 23 else X(23)) - (X(hr - 0.5) if hr else X(0)):.1f}" '
            f'height="{c["rbh"]}" fill="{sky_color(el[hr])}"/>'
            for hr in range(24)
        )
        g.append(
            f'<clipPath id="rb-clip-{v}"><rect x="{X(0):.1f}" y="{c["rb"]}" width="{X(23) - X(0):.1f}" '
            f'height="{c["rbh"]}" rx="{c["rbh"] / 2:.0f}"/></clipPath>'
            f'<g clip-path="url(#rb-clip-{v})">{ribbon}</g>'
            f'<text x="{X(0):.1f}" y="{c["rbl"]}" class="sc-axis">The sky over an average day</text>'
        )
        for val in range(0, int(ymax) + 1, 20):
            g.append(
                f'<line x1="{L}" x2="{w - R}" y1="{Y(val):.1f}" y2="{Y(val):.1f}" class="sc-grid"/>'
                f'<text x="{L - 8}" y="{Y(val) + 5:.1f}" text-anchor="end" class="sc-axis">{val}</text>'
            )
        g.append(f'<text x="{L - 8}" y="{c["gwy"]}" text-anchor="end" class="sc-axis">GW</text>')
        for hr in (0, 6, 12, 18):
            g.append(
                f'<text x="{X(hr):.1f}" y="{h - B + c["xl"]}" text-anchor="middle" class="sc-axis">{ampm(hr)}</text>'
            )
        # Layer: the sunset line (from step 2).
        sx = X(sun)
        g.append(
            f'<g class="ly" data-from="2"><line x1="{sx:.1f}" x2="{sx:.1f}" y1="{c["scy"] + 9}" y2="{h - B}" class="sc-sunset"/>'
            f'<circle cx="{sx:.1f}" cy="{c["scy"]}" r="9" fill="{GOLD}" stroke="{CORAL}" stroke-width="2"/>'
            f'<text x="{sx + 14:.1f}" y="{c["sl"]}" class="sc-label">sunset {clock(sun)}</text></g>'
        )
        # Layer: who fills it (step 5), under the lines. The label for the orange band sits in the
        # empty space above the midday low, with a leader line down into the band.
        fill_h = f"{smooth_path(xs, yh)}{smooth_path(xs, y0, reverse=True, move=False)}Z"
        fill_o = f"{smooth_path(xs, yn)}{smooth_path(xs, yh, reverse=True, move=False)}Z"
        ly_txt = float(Y((net[lo] + dem[lo]) / 2))
        if v == "narrow":  # two short lines, so the label clears the climbing net-load line
            words = other_lab.rsplit(" and ", 1) if grid != "BR" else ["Thermal", "and other"]
            if len(words) == 2 and grid != "BR":
                words[1] = "and " + words[1]
            other_txt = (
                f'<tspan x="{xs[lo]:.1f}" dy="-1.1em">{words[0]}</tspan><tspan x="{xs[lo]:.1f}" dy="1.1em">{words[1]}</tspan>'
                if len(words) == 2
                else other_lab
            )
        else:
            other_txt = other_lab
        ly_dot = float(Y((net[lo] + hyd[lo]) / 2))
        g.append(
            f'<g class="ly" data-from="5"><path d="{fill_h}" fill="{ch.COLOR["hydro"]}" opacity="0.88"/>'
            f'<path d="{fill_o}" fill="{ch.COLOR["thermal_mixed"]}" opacity="0.8"/>'
            f'<text x="{X(4):.1f}" y="{(Y(hyd[4]) + Y(0)) / 2 + 6:.1f}" class="sc-inlabel" text-anchor="middle">Hydro</text>'
            f'<line x1="{xs[lo]:.1f}" x2="{xs[lo]:.1f}" y1="{ly_txt + 8:.1f}" y2="{ly_dot:.1f}" class="sc-leader"/>'
            f'<circle cx="{xs[lo]:.1f}" cy="{ly_dot:.1f}" r="4" fill="{ch.INK}"/>'
            f'<text x="{xs[lo]:.1f}" y="{ly_txt:.1f}" class="sc-label" text-anchor="middle">{other_txt}</text></g>'
        )
        # Layer: wind and solar band between demand and net load (steps 2-4).
        band = f"{smooth_path(xs, yd)}{smooth_path(xs, yn, reverse=True, move=False)}Z"
        g.append(
            f'<g class="ly" data-from="2" data-to="4"><path d="{band}" fill="{ch.COLOR["solar"]}" opacity="0.38"/>'
            f'<text x="{X(12):.1f}" y="{(Y(dem[12]) + Y(net[12])) / 2 + 5:.1f}" class="sc-label" text-anchor="middle">Wind and solar</text></g>'
        )
        # Layer: demand (all steps; faded once net load appears).
        g.append(
            f'<g class="ly" data-from="1" data-dim="3"><path class="drawn" pathLength="1" d="{smooth_path(xs, yd)}" '
            f'fill="none" stroke="{ch.INK}" stroke-width="2.6"/>'
            f'<text x="{X(23) + 8:.1f}" y="{Y(dem[23]) + 4:.1f}" class="sc-label">Demand</text></g>'
        )
        # Layer: net load, the duck (from step 3).
        g.append(
            f'<g class="ly" data-from="3"><path class="drawn" pathLength="1" d="{smooth_path(xs, yn)}" fill="none" '
            f'stroke="{ch.INK}" stroke-width="3.6" stroke-linecap="round"/>'
            f'<text x="{X(23) + 8:.1f}" y="{Y(net[23]) + 4:.1f}" class="sc-label sc-strong">Net load</text>'
            f"{face(xs[hi], yn[hi], (w - L - R) / 23, 110, k, eye='#ffffff', pupil=ch.INK, ring=ch.INK)}</g>"
        )
        # Layer: the climb (step 4).
        g.append(
            f'<g class="ly" data-from="4" data-to="4">'
            f'<line x1="{xs[lo]:.1f}" x2="{xs[hi] + 34:.1f}" y1="{yn[lo]:.1f}" y2="{yn[lo]:.1f}" class="sc-guide"/>'
            f'<line x1="{xs[hi] + 34:.1f}" x2="{xs[hi] + 34:.1f}" y1="{yn[lo]:.1f}" y2="{yn[hi]:.1f}" class="sc-arrow" '
            f'marker-end="url(#sc-head-{v})"/>'
            f'<circle cx="{xs[lo]:.1f}" cy="{yn[lo]:.1f}" r="5" fill="{ch.INK}"/><circle cx="{xs[hi]:.1f}" cy="{yn[hi]:.1f}" r="5" fill="{ch.INK}"/>'
            f'<text x="{xs[lo]:.1f}" y="{yn[lo] + 30:.1f}" text-anchor="middle" class="sc-label">{net[lo]:.0f} GW at {ampm(lo)}</text>'
            f'<text x="{xs[hi] + 44:.1f}" y="{(yn[lo] + yn[hi]) / 2 + 6:.1f}" class="sc-big">+{diff:.0f} GW</text></g>'
        )
        defs = (
            f'<defs><marker id="sc-head-{v}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" '
            f'orient="auto-start-reverse"><path d="M0,0L10,5L0,10z" fill="{CORAL}"/></marker></defs>'
        )
        return (  # only one of the two is displayed, so only one reaches a screen reader
            f'<svg class="scrolly-svg {v}" viewBox="0 0 {w} {h}" role="img" aria-label="{html.escape(lab)}" '
            f'xmlns="http://www.w3.org/2000/svg">{defs}{"".join(g)}</svg>'
        )

    svg = draw("wide") + draw("narrow")
    hrs = hi - lo
    steps = [
        (
            "This is demand",
            f"Electricity use in {ch.GRIDS[grid]} on an average day, January to June 2026, hour by hour. "
            f"It peaks in the early evening, at about {dem.max():.0f} GW.",
        ),
        (
            "Wind and solar take a share",
            "The yellow band is what wind and solar supply. Solar swells around noon. "
            f"It fades in the afternoon and is gone soon after sunset, at {clock(sun)} on average.",
        ),
        (
            "What is left is net load",
            "Demand minus wind and solar: the part that other plants must supply. "
            "Drawn over a day, it dips at noon and rises at dusk. California's grid operator made the nickname famous: "
            "the duck curve.",
        ),
        (
            "The evening climb",
            f"On this average-day curve, net load climbs from {net[lo]:.0f} GW at {ampm(lo)} to "
            f"{net[hi]:.0f} GW at {ampm(hi)}: {diff:.0f} GW in {hrs} hours. Measured day by day, the climb averages "
            f"{s['duck_depth_mw'] / 1000:.1f} GW, because the low and the peak shift from day to day.",
        ),
        (
            "Who fills it",
            "In Brazil, mostly hydropower. Reservoirs hold water back at noon and release it after "
            "sunset: the blue area. Thermal plants, imports and other sources supply the rest.",
        ),
    ]
    step_html = "".join(
        f'<div class="scrolly-step" data-step="{i}"><div class="step-card"><div class="step-n">{i} of {len(steps)}</div>'
        f'<h3 class="step-title">{html.escape(a)}</h3><p>{html.escape(b)}</p></div></div>'
        for i, (a, b) in enumerate(steps, start=1)
    )
    tab = pd.DataFrame(
        {
            "Hour": ch.HOURS,
            "Demand (GW)": dem,
            "Wind and solar (GW)": dem - net,
            "Net load (GW)": net,
            "Hydro, up to net load (GW)": hyd,
            f"{other_lab} (GW)": net - hyd,
        }
    ).round(2)
    note = (
        f"{html.escape(ch.SOURCE_NOTE[grid])} Mean of {s['n_days']} complete days, local time. "
        "Sky band: the sky's colour at the sun's average height each hour (pvlib). Eye and beak are decoration."
    )
    # On phones the picture sticks to the top of the screen, so its note moves below the last step
    # (the stylesheet shows one copy or the other), leaving more room for the text cards.
    display(
        HTML(
            f'<section class="scrolly" data-step="{len(steps)}" aria-label="How the duck forms">'
            f'<div class="scrolly-graphic"><figure class="scrolly-fig">{svg}'
            f'<figcaption class="chart-note scrolly-note">{note}</figcaption>'
            f'</figure></div><div class="scrolly-steps">{step_html}'
            f'<p class="chart-note scrolly-note-narrow">{note}</p></div></section>'
            + ch.table_html(tab, f"explainer_{grid}_{window}", "The average day drawn above.")
        )
    )
