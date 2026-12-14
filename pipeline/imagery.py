"""Sunset over Brazil seen by GOES-19 (INPE STAC): visible imagery for two case days.

Frames run 16:00-19:00 Brasilia time (19:00-22:00 UTC) every 30 minutes, the hours when the
sun sets over the solar fleet. Band 2 (red, 0.64 um), resampled by INPE to 1 km ("B02_1km",
ABI fixed grid, 10848 x 10848). We read only the rows and columns over Brazil, map them to
a regular 0.05 degree grid (nearest neighbour), and draw state borders and both solar fleets:
large plants as filled dots, rooftop and other small systems (by municipality) as rings.

Case days: the weather stage gives each day a clear-sky index (CSI) for each solar fleet: large
plants, and rooftop and other small systems. The two often see different weather, so a day only
counts as clear if both fleets were sunny, and as cloudy if both were cloudy (see choose_pair).
Imagery must be complete (every frame within 10 minutes of the target time); the catalogue has
gaps on some days, so the best day on paper is not always usable.
"""

from __future__ import annotations

import io
import json
import logging
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C
from .manifest import fetch
from .resources import guard
from .sources.inpe_stac import CMI_DIR, list_items, sha256_from_multihash

log = logging.getLogger("after_sunset.imagery")
FRAMES_UTC = ["1900", "1930", "2000", "2030", "2100", "2130", "2200"]
TOL_MIN = 10
BAND = "B02_1km"
# Cropped to the solar fleets: west of 66W and north of 2N lie 0.6% of rooftop and small-scale
# capacity and under 0.1% of large-plant capacity (ANEEL, Oct 2026).
LAT = (-34.0, 2.0)
LON = (-66.0, -34.0)
RES = 0.05
SITE_IMG = C.ROOT / "site" / "assets" / "imagery"
UF_URL = (
    "https://servicodados.ibge.gov.br/api/v3/malhas/paises/BR"
    "?formato=application/vnd.geo%2Bjson&qualidade=minima&intrarregiao=UF"
)
UF_PATH = C.RAW / "ibge" / "ufs_malha_minima.geojson"
SOLAR = "#f2a600"  # site palette: solar (large plants)
ROOF = "#36c9ff"  # rooftop and small systems: a cool hue, so the two fleets never share a colour


def _minutes(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[2:])


def frames_for(day: date) -> dict[str, dict | None]:
    """Target HHMM (UTC) -> nearest catalogue item within TOL_MIN minutes, or None."""
    items = list_items(C.CMI_COLLECTION, f"{day}T00:00:00Z", f"{day}T23:59:59Z", limit=200)
    have = {it["id"][-4:]: it for it in items if BAND in it["assets"]}
    out = {}
    for t in FRAMES_UTC:
        best = min(have, key=lambda h: abs(_minutes(h) - _minutes(t)), default=None)
        ok = best is not None and abs(_minutes(best) - _minutes(t)) <= TOL_MIN
        out[t] = have[best] if ok else None
    return out


RULE = (
    "Weekdays from May 2025, holidays excluded. A day counts as clear only if both solar fleets were "
    "sunny (we take the lower of their two clear-sky indices) and as cloudy only if both were cloudy "
    "(the higher of the two). In each month we take the clearest and the cloudiest such day with "
    "complete imagery; the month with the widest gap between them wins."
)


def holidays_br(years) -> set[date]:
    """National holidays, plus Carnival (Monday and Tuesday), Good Friday and Corpus Christi, which
    most of the country observes. Fixed dates are federal holidays; the movable ones follow Easter."""
    from dateutil.easter import easter

    out: set[date] = set()
    for y in years:
        fixed = ((1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (12, 25))
        out |= {date(y, m, d) for m, d in fixed}
        if y >= 2024:
            out.add(date(y, 11, 20))  # Black Consciousness Day, a national holiday from 2024
        e = easter(y)
        out |= {e - timedelta(days=48), e - timedelta(days=47), e - timedelta(days=2), e + timedelta(days=60)}
    return out


def choose_pair(
    cand: pd.DataFrame, complete: Callable[[date], dict | None], max_tries: int = 6
) -> dict | None:
    """The clear and cloudy days, from candidate rows (date, month, csi_utility, csi_rooftop).

    A day is only as clear as its cloudier fleet (lo = the lower index) and only as cloudy as its
    sunnier fleet (hi = the higher index). Per month: the highest-lo and the lowest-hi day for which
    complete(date) returns frames. The month with the widest gap (lo of the clear day minus hi of
    the cloudy day) wins. Months are tried best case first; the search stops once no month left can
    beat the best pair found, so imagery is only checked where it can matter."""
    c = cand.dropna(subset=["csi_utility", "csi_rooftop"])
    c = c.assign(
        lo=c[["csi_utility", "csi_rooftop"]].min(axis=1), hi=c[["csi_utility", "csi_rooftop"]].max(axis=1)
    )
    bound = (c.groupby("month")["lo"].max() - c.groupby("month")["hi"].min()).sort_values(ascending=False)

    def first(rows: pd.DataFrame):
        for _, r in rows.head(max_tries).iterrows():
            fr = complete(r["date"])
            if fr:
                return r, fr
        return None

    best = None
    for month, best_case in bound.items():
        if best is not None and best_case <= best["gap"]:
            break
        mm = c[c["month"] == month]
        clear, cloudy = first(mm.sort_values("lo", ascending=False)), first(mm.sort_values("hi"))
        if clear is None or cloudy is None:
            continue
        gap = float(clear[0]["lo"] - cloudy[0]["hi"])
        if best is None or gap > best["gap"]:
            best = {"gap": gap, "month": month, "clear": clear, "cloudy": cloudy}
    return best


def pick_case_days(max_tries: int = 6) -> dict:
    wd = pd.read_parquet(C.PROCESSED / "weather_daily.parquet")
    wd["date"] = pd.to_datetime(wd["date"]).dt.date
    hol = holidays_br(range(2025, 2028))
    cand = wd[(pd.to_datetime(wd["date"]) >= "2025-05-01") & (wd["weekday"] < 5) & ~wd["date"].isin(hol)]
    checked: dict[date, dict | None] = {}

    def complete(d: date) -> dict | None:
        if d not in checked:
            fr = frames_for(d)
            checked[d] = fr if all(fr.values()) else None
            if checked[d] is None:
                n = sum(v is not None for v in fr.values())
                log.info("case day %s skipped: %d of %d frames", d, n, len(FRAMES_UTC))
        return checked[d]

    best = choose_pair(cand, complete, max_tries)
    if best is None:
        raise RuntimeError("no month with complete imagery for both case days")

    def entry(r, fr) -> dict:
        return {
            "date": str(r["date"]),
            "csi": round(float(r["csi"]), 3),
            # The site says which fleet the clouds were over, so keep both parts.
            "csi_utility": round(float(r["csi_utility"]), 3),
            "csi_rooftop": round(float(r["csi_rooftop"]), 3),
            "frames": {t: it["id"] for t, it in fr.items()},
        }

    return {
        "clear": entry(*best["clear"]),
        "cloudy": entry(*best["cloudy"]),
        "month": best["month"],
        "agreed_gap": round(best["gap"], 3),
        "rule": RULE,
    }


def download(day: str, frames: dict[str, str], workers: int = 4) -> dict[str, Path]:
    """Fetch a day's frames, a few at a time (fetch is thread-safe; each file is checked against
    INPE's published checksum). Four connections keep the load on INPE's server modest."""
    from concurrent.futures import ThreadPoolExecutor

    items = {
        it["id"]: it for it in list_items(C.CMI_COLLECTION, f"{day}T00:00:00Z", f"{day}T23:59:59Z", limit=200)
    }
    jobs = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for t, item_id in frames.items():
            a = items[item_id]["assets"][BAND]
            jobs[t] = ex.submit(
                fetch,
                a["href"],
                CMI_DIR / day / BAND / Path(a["href"]).name,
                min_bytes=1_000_000,
                timeout=900,
                expect_sha256=sha256_from_multihash(a.get("checksum:multihash")),
            )
        return {t: f.result() for t, f in jobs.items()}


def target_grid() -> tuple[np.ndarray, np.ndarray]:
    lats = np.arange(LAT[1] - RES / 2, LAT[0], -RES)  # north to south (image rows)
    lons = np.arange(LON[0] + RES / 2, LON[1], RES)
    return np.meshgrid(lats, lons, indexing="ij")


def regrid(path: Path) -> np.ndarray:
    """Reflectance factor (0..~1.2) on the regular grid; NaN off the disk or missing."""
    import xarray as xr
    from pyproj import Proj

    with xr.open_dataset(path, mask_and_scale=False) as ds:
        pr = ds["goes_imager_projection"].attrs
        h = float(pr["perspective_point_height"])
        proj = Proj(
            proj="geos",
            h=h,
            lon_0=float(pr["longitude_of_projection_origin"]),
            sweep=pr["sweep_angle_axis"],
            a=float(pr["semi_major_axis"]),
            b=float(pr["semi_minor_axis"]),
        )
        xs, xo = float(ds["x"].attrs["scale_factor"]), float(ds["x"].attrs["add_offset"])
        ys, yo = float(ds["y"].attrs["scale_factor"]), float(ds["y"].attrs["add_offset"])
        lat, lon = target_grid()
        X, Y = proj(lon, lat)
        X, Y = np.asarray(X), np.asarray(Y)
        on_disk = np.isfinite(X) & np.isfinite(Y) & (np.abs(X) < 1e30)
        col = np.full(lat.shape, -1, dtype=np.int64)
        row = np.full(lat.shape, -1, dtype=np.int64)
        col[on_disk] = np.rint((X[on_disk] / h - xo) / xs).astype(np.int64)
        row[on_disk] = np.rint((Y[on_disk] / h - yo) / ys).astype(np.int64)
        n_r, n_c = ds["CMI"].shape
        ok = on_disk & (row >= 0) & (row < n_r) & (col >= 0) & (col < n_c)
        r0, r1, c0, c1 = row[ok].min(), row[ok].max() + 1, col[ok].min(), col[ok].max() + 1
        cmi = ds["CMI"]
        sub = cmi.isel(y=slice(int(r0), int(r1)), x=slice(int(c0), int(c1))).values
        sf, ao = float(cmi.attrs.get("scale_factor", 1.0)), float(cmi.attrs.get("add_offset", 0.0))
        fill = cmi.attrs.get("_FillValue")
    out = np.full(lat.shape, np.nan, dtype="float32")
    v = sub[row[ok] - r0, col[ok] - c0]
    good = v != fill if fill is not None else np.ones_like(v, dtype=bool)
    vals = np.where(good, v * sf + ao, np.nan)
    out[ok] = vals
    return out


def states() -> list[np.ndarray]:
    fetch(UF_URL, UF_PATH, min_bytes=20_000, timeout=180)
    rings = []
    for f in json.loads(UF_PATH.read_text())["features"]:
        g = f["geometry"]
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        rings += [np.asarray(p[0]) for p in polys]
    return rings


def grid_cells(p: pd.DataFrame, cell: float, min_mw: float) -> pd.DataFrame:
    """Capacity (column mw) summed on square cells of `cell` degrees; cells below min_mw dropped."""
    p = p.assign(clat=(p["lat"] // cell) * cell + cell / 2, clon=(p["lon"] // cell) * cell + cell / 2)
    g = p.groupby(["clat", "clon"], as_index=False)["mw"].sum()
    return g[g["mw"] >= min_mw].reset_index(drop=True)


def utility_plants(asof: str) -> pd.DataFrame:
    """Large solar plants (ANEEL SIGA) in operation on `asof`; no start date counts as operating."""
    p = pd.read_parquet(C.PROCESSED / "br_pv_utility.parquet")
    return p[p["start"].isna() | (p["start"] <= pd.Timestamp(asof))]


def fleet_cells(asof: str, cell: float = 0.25) -> pd.DataFrame:
    """Utility solar capacity summed on a coarse grid, for legible dots."""
    # SIGA also lists about 16,000 systems of about 1 kW, most in Para. They add about 17 MW in total
    # but would draw a lattice of dots; the region map uses the same rule (config.MIN_SQUARE_MW).
    return grid_cells(utility_plants(asof), cell, C.MIN_SQUARE_MW)


def rooftop_cells(cell: float = 0.5) -> pd.DataFrame:
    """Rooftop and other small-scale solar (ANEEL GD register, by municipality centroid) on 0.5 degree
    cells. Cells of 30 MW or more hold about 81% of the capacity; the rest would only add clutter."""
    return grid_cells(pd.read_parquet(C.PROCESSED / "br_pv_rooftop.parquet"), cell, 30)


# Cloud over each fleet, measured in the frames themselves: the day's clear-sky index is a daily
# mean, the loops show only late afternoon. Band 2 CMI is a reflectance factor, Lambertian-
# equivalent albedo times cos(solar zenith) (the files' own standard_name), so albedo = CMI /
# cos(zenith). Bright cloud: albedo above 0.4. Clear land in red light stays lower (median over
# both fleets at 16:00 on the clear case day, 3 Nov 2026: 0.13 to 0.15). 0.3 and 0.5 are kept as
# a sensitivity check.
CLOUD_ALBEDO = (0.3, 0.4, 0.5)
MAX_ZENITH = 75.0  # lower sun: path radiance and long shadows make the albedo unreliable


def cos_zenith(lat: np.ndarray, lon: np.ndarray, ts: pd.Timestamp) -> np.ndarray:
    """Cosine of the solar zenith angle from NOAA's general solar position formulae (within 0.2
    degree of pvlib in our tests); ts in UTC, lon east positive. Vectorised over the image grid."""
    hour = ts.hour + ts.minute / 60 + ts.second / 3600
    g = 2 * np.pi / 365 * (ts.day_of_year - 1 + (hour - 12) / 24)
    eqt = 229.18 * (
        0.000075
        + 0.001868 * np.cos(g)
        - 0.032077 * np.sin(g)
        - 0.014615 * np.cos(2 * g)
        - 0.040849 * np.sin(2 * g)
    )
    dec = (
        0.006918
        - 0.399912 * np.cos(g)
        + 0.070257 * np.sin(g)
        - 0.006758 * np.cos(2 * g)
        + 0.000907 * np.sin(2 * g)
        - 0.002697 * np.cos(3 * g)
        + 0.00148 * np.sin(3 * g)
    )
    hour_angle = np.radians((hour * 60 + eqt + 4 * lon) / 4 - 180)
    phi = np.radians(lat)
    return np.sin(phi) * np.sin(dec) + np.cos(phi) * np.cos(dec) * np.cos(hour_angle)


def capacity_grid(p: pd.DataFrame, lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    """Capacity (column mw) summed on the image grid (`lat`, `lon` from target_grid); points
    outside the crop are dropped."""
    row = np.floor((lat[0, 0] + RES / 2 - p["lat"].to_numpy()) / RES).astype(int)
    col = np.floor((p["lon"].to_numpy() - (lon[0, 0] - RES / 2)) / RES).astype(int)
    ok = (row >= 0) & (row < lat.shape[0]) & (col >= 0) & (col < lat.shape[1])
    out = np.zeros(lat.shape)
    np.add.at(out, (row[ok], col[ok]), p["mw"].to_numpy()[ok])
    return out


def fleet_cloud(refl: np.ndarray, mu: np.ndarray, cap: np.ndarray) -> dict:
    """For one frame and one fleet: the share of capacity with the sun high enough to judge
    (`sunlit`), and the share of that sunlit capacity under bright cloud, per albedo threshold
    (None when under half of the fleet is sunlit)."""
    sunlit = np.isfinite(refl) & (mu > np.cos(np.radians(MAX_ZENITH))) & (cap > 0)
    share = float(cap[sunlit].sum() / cap.sum())
    out: dict = {"sunlit": round(share, 3)}
    albedo = refl[sunlit] / mu[sunlit]
    for thr in CLOUD_ALBEDO:
        out[f"cloud_{thr}"] = (
            round(float(cap[sunlit][albedo > thr].sum() / cap[sunlit].sum()), 3) if share >= 0.5 else None
        )
    return out


def render(
    refl: np.ndarray, label: str, rings, cells: pd.DataFrame, roof: pd.DataFrame, px: int = 720
) -> bytes:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    img = np.sqrt(np.clip(refl, 0, 1))  # gamma for display; night is dark
    hm = px / 100 * (LAT[1] - LAT[0]) / (LON[1] - LON[0])  # map height (inches), equal degrees
    fig = plt.figure(figsize=(px / 100, hm + 0.36), dpi=100)
    ax = fig.add_axes((0, 0.36 / (hm + 0.36), 1, hm / (hm + 0.36)))
    ax.imshow(
        np.nan_to_num(img, nan=0.0),
        cmap="gray",
        vmin=0,
        vmax=1,
        extent=(LON[0], LON[1], LAT[0], LAT[1]),
        interpolation="nearest",
    )
    for r in rings:
        ax.plot(r[:, 0], r[:, 1], color="#c2c2c2", lw=0.5, alpha=0.7)
    # Blue rings: rooftop and small systems. Open, so the clouds under them stay visible; a dark
    # halo keeps them visible on white cloud as well as on dark ground.
    s_roof = np.clip(roof["mw"] / 5, 5, 90)
    ax.scatter(
        roof["clon"],
        roof["clat"],
        s=s_roof,
        facecolors="none",
        edgecolors="#101010",
        linewidths=1.9,
        alpha=0.45,
        zorder=3,
    )
    ax.scatter(
        roof["clon"], roof["clat"], s=s_roof, facecolors="none", edgecolors=ROOF, linewidths=1.0, zorder=3
    )
    # Amber dots: large plants, drawn on top.
    ax.scatter(
        cells["clon"],
        cells["clat"],
        s=np.clip(cells["mw"] / 15, 4, 110),
        c=SOLAR,
        edgecolors="#101010",
        linewidths=0.8,
        zorder=4,
    )
    ax.set_xlim(*LON)
    ax.set_ylim(*LAT)
    ax.axis("off")
    fig.text(0.02, 0.012, label, color="#191919", fontsize=11, family="sans-serif")
    fig.text(
        0.98,
        0.012,
        "GOES-19 band 2 (INPE) · ANEEL",
        color="#666666",
        fontsize=8,
        ha="right",
        family="sans-serif",
    )
    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor="#ffffff")
    plt.close(fig)
    return buf.getvalue()


def build() -> dict:
    from PIL import Image

    guard("imagery", need_disk_gb=3)
    case = pick_case_days()
    SITE_IMG.mkdir(parents=True, exist_ok=True)
    asof = max(case["clear"]["date"], case["cloudy"]["date"])
    rings, cells, roof = states(), fleet_cells(asof), rooftop_cells()
    lat, lon = target_grid()
    roof_cap = capacity_grid(pd.read_parquet(C.PROCESSED / "br_pv_rooftop.parquet"), lat, lon)
    index = {"case_days": case, "cloud_albedo": list(CLOUD_ALBEDO), "frames": {}}
    for kind in ("clear", "cloudy"):
        day = case[kind]["date"]
        paths = download(day, case[kind]["frames"])
        caps = {"utility": capacity_grid(utility_plants(day), lat, lon), "rooftop": roof_cap}
        frames = []
        for t in FRAMES_UTC:
            # Label with the actual scan time: a missing scan is replaced by the nearest one
            # within TOL_MIN minutes, so it can differ from the target time t.
            scan = case[kind]["frames"][t][-4:]
            hhmm_brt = f"{int(scan[:2]) - 3:02d}:{scan[2:]}"
            refl = regrid(paths[t])
            ts = pd.Timestamp(day, tz="UTC") + pd.Timedelta(hours=int(scan[:2]), minutes=int(scan[2:]))
            mu = cos_zenith(lat, lon, ts)
            cloud = {k: fleet_cloud(refl, mu, g) for k, g in caps.items()}
            label = f"{pd.Timestamp(day):%d %b %Y}, {hhmm_brt} Brasília time ({kind} day)"
            png = render(refl, label, rings, cells, roof)
            im = Image.open(io.BytesIO(png)).convert("RGB")
            out = SITE_IMG / f"{day}_{t}.webp"
            im.save(out, "WEBP", quality=72, method=6)
            frames.append(im)
            index["frames"].setdefault(kind, []).append(
                {
                    "utc": scan,
                    "target_utc": t,
                    "brt": hhmm_brt,
                    "file": out.name,
                    "night_share": float(np.mean(np.nan_to_num(refl[~np.isnan(refl)]) < 0.02)),
                    "cloud": cloud,
                }
            )
            log.info("frame %s %s: %s, cloud %s", day, t, out.name, cloud)
        anim = SITE_IMG / f"{day}_sunset.webp"
        frames[0].save(
            anim, "WEBP", save_all=True, append_images=frames[1:], duration=900, loop=0, quality=65, method=6
        )
        index["frames"][f"{kind}_animation"] = anim.name
    (SITE_IMG / "index.json").write_text(json.dumps(index, indent=2))
    # Frames of earlier case days must not stay on the site. Removed only now, after the new
    # frames are written, so a failed download never leaves the site without images.
    keep = {f["file"] for k in ("clear", "cloudy") for f in index["frames"][k]}
    keep |= {index["frames"][f"{k}_animation"] for k in ("clear", "cloudy")}
    for f in SITE_IMG.glob("*.webp"):
        if f.name not in keep:
            f.unlink()
    (C.PROCESSED / "case_days.json").write_text(json.dumps(case, indent=2))
    return index
