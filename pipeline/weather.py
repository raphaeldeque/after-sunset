"""Weather and the ramp (Brazil): does a sunnier day make a bigger evening ramp?

1. Sunlight indices from INPE's GL1.2 daily-mean irradiance (STAC), sampled where the panels
   are and weighted by capacity:
   * utility: ANEEL SIGA solar plants in operation that day (coordinates per plant);
   * rooftop: ANEEL distributed solar (micro and mini generation) by municipality, placed at
     IBGE municipal centroids. Today's register: no connection dates, so fixed weights;
   * combined: both, weighted by their capacity in Dec 2026.
2. Clear-sky index (CSI) = index / clear-sky daily mean (pvlib Ineichen) at the same places.
   CSI removes the seasons, so it measures clouds, not the calendar.
3. Check 1 (does the satellite see what the grid reports?), with month fixed effects:
   utility output (ONS balance solar minus ONS rooftop estimate) vs the utility index, and the
   ONS rooftop estimate vs the rooftop index. Since Dec 2026 also the solar plants ONS
   dispatches, measured (curtailment.py): their output, and what they could have produced
   without ONS's limits (output plus curtailment), vs the utility index (DATA_ISSUES 15).
4. Check 2: daily duck depth and evening ramp vs the combined CSI, with month and weekday
   fixed effects and Newey-West (HAC) errors, because neighbouring days are correlated.
5. Case days for the imagery: the clearest and cloudiest weekday of the month with the widest
   CSI spread, inside GOES-19 coverage.

Net load (load minus solar minus wind) does not depend on ONS's rooftop estimate: since
29 Apr 2023 the same estimate is added to both load and solar (DATA_ISSUES.md, issue 1).
"""

from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C
from .resources import checkpoint, guard

log = logging.getLogger("after_sunset.weather")
GL_DIR = C.RAW / "inpe" / "gl_daily"
OUT = C.PROCESSED
LAT0, LON0, STEP, N = -50.0, -100.0, 0.04, 1800  # GL1.2 grid (cell centres)
# From the STAC item (eo:bands): stored value x 0.1 = W/m2; valid stored range 100..5000
# (10..500 W/m2); nodata 65535. The NetCDF itself carries no units or scale attributes.
SCALE, VALID_MIN, VALID_MAX = 0.1, 100, 5000
FLEETS = ("utility", "rooftop")


def grid_index(lat, lon) -> tuple[np.ndarray, np.ndarray]:
    i = np.rint((np.asarray(lat) - LAT0) / STEP).astype(int)
    j = np.rint((np.asarray(lon) - LON0) / STEP).astype(int)
    return np.clip(i, 0, N - 1), np.clip(j, 0, N - 1)


def read_gl(path: Path) -> np.ndarray:
    import xarray as xr

    with xr.open_dataset(path, mask_and_scale=False) as ds:
        raw = ds["Band1"].values.astype("float32")
        lat = ds["lat"].values
    if lat[0] > lat[-1]:  # make row 0 the southernmost, matching grid_index
        raw = raw[::-1]
    return np.where((raw >= VALID_MIN) & (raw <= VALID_MAX), raw * SCALE, np.nan).astype("float32")


def fleets() -> dict[str, pd.DataFrame]:
    from .sources import aneel, ibge

    # No plant names: SIGA lists about 16,000 small systems under their owners' names.
    u = aneel.solar_plants()[["uf", "lat", "lon", "mw", "start"]].copy()
    r = aneel.distributed_solar_by_municipality().merge(ibge.centroids(), on="code", how="left")
    missing = r["lat"].isna()
    if missing.any():
        log.warning(
            "rooftop: %.0f MW in %d municipalities without an IBGE centroid (dropped)",
            r.loc[missing, "mw"].sum(),
            int(missing.sum()),
        )
    r = r[~missing].assign(start=pd.NaT)
    out = {}
    for k, df in (("utility", u), ("rooftop", r)):
        df = df.copy()
        df["i"], df["j"] = grid_index(df["lat"].to_numpy(), df["lon"].to_numpy())
        out[k] = df
    return out


def fleet_sunlight(fl: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Daily capacity-weighted GL1.2 irradiance (W/m2) per fleet, plus monthly mean maps."""
    files = sorted(GL_DIR.glob("*/gl_*.nc"))
    rows, maps = [], {}
    for k, f in enumerate(files):
        checkpoint("weather_gl", k, every=50)
        d = date.fromisoformat(f.stem[3:])
        a = read_gl(f)
        row: dict = {"date": d}
        for name, p in fl.items():
            live = p[p["start"].isna() | (p["start"] <= pd.Timestamp(d))]
            v = a[live["i"].to_numpy(), live["j"].to_numpy()]
            ok = ~np.isnan(v)
            w = live["mw"].to_numpy()
            row[f"gl_{name}"] = float(np.sum(v[ok] * w[ok]) / np.sum(w[ok])) if ok.any() else np.nan
            row[f"coverage_{name}"] = float(np.sum(w[ok]) / np.sum(w)) if len(w) else np.nan
            row[f"cap_{name}_mw"] = float(np.sum(w))
        rows.append(row)
        acc = maps.setdefault(f"{d:%Y-%m}", [np.zeros((N, N), "float32"), np.zeros((N, N), "int16")])
        good = ~np.isnan(a)
        acc[0][good] += a[good]
        acc[1][good] += 1
    out = {}
    for m, (s, n) in maps.items():  # monthly means, coarsened 5x (0.2 degree) for the site
        mean = np.where(n > 0, s / np.maximum(n, 1), np.nan)
        out[m] = np.nanmean(mean.reshape(N // 5, 5, N // 5, 5), axis=(1, 3)).astype("float32")
    np.savez_compressed(OUT / "gl_monthly_maps.npz", **out)
    return pd.DataFrame(rows).sort_values("date").reset_index(drop=True)


def clear_sky_daily(p: pd.DataFrame, dates: list[date]) -> pd.Series:
    """Capacity-weighted clear-sky daily-mean GHI (W/m2) at the fleet's state centroids."""
    import pvlib

    g = p.assign(wlat=p["lat"] * p["mw"], wlon=p["lon"] * p["mw"]).groupby("uf")[["wlat", "wlon", "mw"]].sum()
    g["lat"], g["lon"] = g["wlat"] / g["mw"], g["wlon"] / g["mw"]
    t = pd.date_range(
        pd.Timestamp(min(dates)),
        pd.Timestamp(max(dates)) + pd.Timedelta(days=1),
        freq="10min",
        tz="America/Sao_Paulo",
        inclusive="left",
    )
    acc = None
    for _, r in g.iterrows():
        loc = pvlib.location.Location(r["lat"], r["lon"], tz="America/Sao_Paulo")
        cs = loc.get_clearsky(t, model="ineichen")["ghi"]
        daily = cs.groupby(cs.index.date).mean() * r["mw"]
        acc = daily if acc is None else acc.add(daily, fill_value=0)
    return acc / g["mw"].sum()


def ons_daily() -> pd.DataFrame:
    """Daily means (MW): ONS balance solar, ONS rooftop estimate, and their difference."""
    long = pd.read_parquet(C.PROCESSED / "hourly.parquet", filters=[("grid", "==", "BR")])
    s = long[long["category"] == "solar"].set_index("ts_utc")["mw"].rename("ons_solar")
    roof = pd.read_parquet(C.PROCESSED / "br_rooftop_est.parquet").set_index("ts_utc")["rooftop_est"]
    j = pd.concat([s, roof.rename("ons_rooftop")], axis=1)
    j["date"] = j.index.tz_convert("America/Sao_Paulo").date
    g = j.groupby("date").agg(["mean", "count"])
    out = pd.DataFrame(
        {
            "ons_solar": g[("ons_solar", "mean")].where(g[("ons_solar", "count")] == 24),
            "ons_rooftop": g[("ons_rooftop", "mean")].where(g[("ons_rooftop", "count")] == 24),
        }
    )
    out["ons_utility"] = out["ons_solar"] - out["ons_rooftop"]
    return out.rename_axis("date").reset_index()


def plants_daily() -> pd.DataFrame:
    """Daily mean (MW) of the solar plants ONS dispatches: measured output, and output plus
    curtailment ("potential"), from curtailment.py. Complete days only."""
    p = C.PROCESSED / "br_curtailment_hourly.parquet"
    if not p.exists():
        return pd.DataFrame(columns=["date", "plants_verified", "plants_potential"])
    h = pd.read_parquet(p, filters=[("kind", "==", "solar")])
    nat = h.groupby("ts_local")[["verified", "potential"]].sum()
    nat["date"] = nat.index.date
    g = nat.groupby("date").agg(["mean", "count"])
    out = pd.DataFrame(
        {
            "plants_verified": g[("verified", "mean")].where(g[("verified", "count")] == 24),
            "plants_potential": g[("potential", "mean")].where(g[("potential", "count")] == 24),
        }
    )
    return out.rename_axis("date").reset_index()


def within_month(df: pd.DataFrame, col: str) -> pd.Series:
    return df[col] - df.groupby("month")[col].transform("mean")


def _ols(y: pd.Series, X: pd.DataFrame):
    import statsmodels.api as sm

    return sm.OLS(y, sm.add_constant(X, has_constant="add"), missing="drop").fit(
        cov_type="HAC", cov_kwds={"maxlags": 7}
    )


def _fe(q: pd.DataFrame, weekday: bool = True) -> pd.DataFrame:
    parts = [pd.get_dummies(q["month"], prefix="m", drop_first=True, dtype=float)]
    if weekday:
        parts.append(pd.get_dummies(q["weekday"], prefix="wd", drop_first=True, dtype=float))
    return pd.concat(parts, axis=1)


def build() -> dict:
    guard("weather")
    fl = fleets()
    for k, df in fl.items():
        df.drop(columns=["i", "j"]).to_parquet(OUT / f"br_pv_{k}.parquet", index=False)
    fs = fleet_sunlight(fl)
    dates = list(fs["date"])
    for k in FLEETS:
        fs[f"cs_{k}"] = fs["date"].map(clear_sky_daily(fl[k], dates))
        fs[f"csi_{k}"] = fs[f"gl_{k}"] / fs[f"cs_{k}"]
    cap = {k: float(fl[k]["mw"].sum()) for k in FLEETS}  # Dec 2026 capacity, fixed weights
    wsum = sum(cap.values())
    fs["gl_combined"] = sum(fs[f"gl_{k}"] * cap[k] for k in FLEETS) / wsum
    fs["cs_combined"] = sum(fs[f"cs_{k}"] * cap[k] for k in FLEETS) / wsum
    fs["csi"] = fs["gl_combined"] / fs["cs_combined"]

    df = fs.merge(ons_daily(), on="date", how="left").merge(plants_daily(), on="date", how="left")
    dly = pd.read_parquet(C.PROCESSED / "metrics" / "daily_BR.parquet")
    df = df.merge(dly, on="date", how="left")
    dt = pd.to_datetime(df["date"])
    df["month"], df["weekday"] = dt.dt.strftime("%Y-%m"), dt.dt.dayofweek
    df.to_parquet(OUT / "weather_daily.parquet", index=False)

    res: dict = {
        "n_days": int(df["gl_combined"].notna().sum()),
        "capacity_mw_dec2026": {k: round(v) for k, v in cap.items()},
        "combined_weights": {k: round(v / wsum, 3) for k, v in cap.items()},
    }
    # Check 1: does the satellite see what ONS reports? (month fixed effects)
    for ons_col, k in (
        ("ons_utility", "utility"),
        ("ons_rooftop", "rooftop"),
        ("ons_solar", "combined"),
        ("plants_verified", "utility"),
        ("plants_potential", "utility"),
    ):
        q = df.dropna(subset=[ons_col, f"gl_{k}"])
        if len(q) < 60:
            continue
        fit = _ols(q[ons_col], pd.concat([q[[f"gl_{k}"]], _fe(q, weekday=False)], axis=1))
        res[f"check1_{ons_col}_vs_gl_{k}"] = {
            "within_month_corr": round(float(within_month(q, ons_col).corr(within_month(q, f"gl_{k}"))), 3),
            "mw_per_10_wm2": round(float(fit.params[f"gl_{k}"] * 10), 1),
            "p": float(fit.pvalues[f"gl_{k}"]),
            "n": int(fit.nobs),
        }
    # Which rooftop estimate moved on 20 June 2026 (DATA_ISSUES 22)? Each one per unit of
    # satellite sunshine at rooftop locations, 30 days either side. The balance's estimate is
    # its solar minus the plants ONS dispatches (curtailment.py).
    if df["plants_verified"].notna().any():
        step = pd.Timestamp("2026-06-20")
        dd = pd.to_datetime(df["date"])
        per = {}
        for label, m in (
            ("before", (dd < step) & (dd >= step - pd.Timedelta(days=30))),
            ("after", (dd >= step) & (dd < step + pd.Timedelta(days=30))),
        ):
            q = df[m]
            per[label] = {
                "load_data_mw_per_wm2": round(float((q["ons_rooftop"] / q["gl_rooftop"]).mean()), 1),
                "balance_mw_per_wm2": round(
                    float(((q["ons_solar"] - q["plants_verified"]) / q["gl_rooftop"]).mean()), 1
                ),
                "days": len(q),
            }
        res["rooftop_estimates_per_wm2_around_2026_06_20"] = per
    # Do the two fleets see the same weather? Within-month correlation of their daily clear-sky
    # index (large plants vs rooftop and small systems).
    q = df.dropna(subset=["csi_utility", "csi_rooftop"])
    res["fleets_csi_within_month_corr"] = round(
        float(within_month(q, "csi_utility").corr(within_month(q, "csi_rooftop"))), 3
    )
    res["fleets_csi_days"] = len(q)
    # Check 2: ramp size vs clouds (combined clear-sky index)
    for ycol in ("duck_depth", "evening_ramp_3h"):
        q = df.dropna(subset=["csi", ycol])
        if len(q) < 60:
            continue
        fit = _ols(q[ycol], pd.concat([q[["csi"]], _fe(q)], axis=1))
        lo, hi = fit.conf_int().loc["csi"]
        res[f"check2_{ycol}_vs_csi"] = {
            "mw_per_0.1_csi": round(float(fit.params["csi"] / 10), 1),
            "ci95": [round(float(lo / 10), 1), round(float(hi / 10), 1)],
            "p": float(fit.pvalues["csi"]),
            "n": int(fit.nobs),
            "within_month_corr": round(float(within_month(q, ycol).corr(within_month(q, "csi"))), 3),
        }
        q = q.assign(csi_anom=within_month(q, "csi"))
        bins = pd.qcut(q["csi_anom"], 5, labels=["cloudiest 20%", "2", "3", "4", "sunniest 20%"])
        res[f"{ycol}_by_csi_anomaly_quintile_mw"] = (
            q.groupby(bins, observed=True)[ycol].mean().round(0).to_dict()
        )
        if ycol == "duck_depth":
            # What changes between cloudy and sunny days: midday low -> evening peak, by source.
            # Sunny days are often hot, so demand can rise faster: this split shows it.
            parts = [
                c
                for c in (
                    "d_demand",
                    "d_solar",
                    "d_wind",
                    "d_hydro",
                    "d_thermal_mixed",
                    "d_imports_net",
                    "d_residual",
                )
                if c in q
            ]
            res["duck_split_by_csi_anomaly_quintile_mw"] = {
                str(k): {c[2:]: round(float(v), 0) for c, v in row.items()}
                for k, row in q.groupby(bins, observed=True)[parts].mean().iterrows()
            }

    # Case days for the imagery are picked in imagery.py (it also checks that frames exist).
    (OUT / "weather_summary.json").write_text(json.dumps(res, indent=2, default=str))
    log.info("weather summary: %s", res)
    return res
