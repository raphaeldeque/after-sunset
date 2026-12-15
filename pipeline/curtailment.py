"""Curtailment of Brazil's large wind and solar plants, from ONS's constrained-off data.

For each plant or plant group that ONS dispatches (Tipo I, II-B and II-C) and each half-hour,
ONS publishes the verified output, a reference output (what the plant could have produced
without limits, estimated under ONS's operating rule RO-AO.BR.13; for solar, almost all of it
from the irradiance each plant reports, DATA_ISSUES 21) and, when ONS limited the plant, the
reason:

* ENE: energy, more power than the grid can use at that moment (surplus);
* REL: external unavailability, such as transmission outages;
* CNF: the grid's reliability requirements;
* PAR: limits written into the plant's grid-access terms.

Cut = reference minus verified, floored at zero, in half-hours with a limit. That is ONS's own
"geração não realizada apurada" (GNRa); `checks` confirms the two agree wherever ONS publishes
it. Potential = verified + cut. Stamps mark the START of each half-hour: read that way, the
plants' output lines up with the hourly balance (`timing`, DATA_ISSUES 21).

Not covered: rooftop systems and small plants outside ONS's dispatch. Solar files start in
April 2024.
"""

from __future__ import annotations

import json
import logging
from datetime import date

import numpy as np
import pandas as pd

from . import config as C
from .resources import guard

log = logging.getLogger("after_sunset.curtailment")
KINDS = ("solar", "wind")
REASONS = ("ENE", "REL", "CNF", "PAR")
SUBS = ("N", "NE", "SE", "S")
CUT_COLS = ["cut", *[f"cut_{r}" for r in REASONS]]
VALS = ["verified", *CUT_COLS]
MIDDAY = range(9, 16)  # 09:00-15:59, as in regions.py
WINDOWS = {
    "h1_2025": C.H1_2025,
    "h1_2026": C.H1_2026,
    "last12": C.LAST12,
}


def add_cut(d: pd.DataFrame) -> pd.DataFrame:
    """Cut per row: reference minus verified, floored at zero, where ONS set a limit; split by reason."""
    limited = d["reason"].notna()
    d["cut"] = (d["reference"] - d["verified"]).clip(lower=0).where(limited, 0.0).fillna(0.0)
    for r in REASONS:
        d[f"cut_{r}"] = d["cut"].where(d["reason"] == r, 0.0)
    return d


def checks(d: pd.DataFrame) -> dict:
    """What the raw half-hours look like: ONS's GNRa against our cut, gaps, reason codes."""
    limited = d["reason"].notna()
    g = d["gnra"].notna()
    both = d[g]
    return {
        "rows": len(d),
        "plants_or_groups": int(d["id_ons"].nunique()),
        "share_rows_limited": round(float(limited.mean()), 4),
        "gnra_rows": int(g.sum()),
        "gnra_rows_not_limited": int((g & ~limited).sum()),
        "limited_rows_without_gnra": int((~g & limited).sum()),
        "gnra_minus_cut_max_abs_mw": round(float((both["gnra"] - both["cut"]).abs().max()), 6)
        if len(both)
        else None,
        # The same, where ONS also gives a reason: the rows the published cut comes from.
        "gnra_minus_cut_max_abs_mw_where_limited": round(
            float((both["gnra"] - both["cut"])[both["reason"].notna()].abs().max()), 6
        )
        if both["reason"].notna().any()
        else None,
        "limited_rows_missing_reference_or_verified": int(
            (limited & (d["reference"].isna() | d["verified"].isna())).sum()
        ),
        "reason_counts": {str(k): int(v) for k, v in d["reason"].value_counts(dropna=True).items()},
        "first": str(d["ts_local"].min()),
        "last": str(d["ts_local"].max()),
    }


def reference_source(det: pd.DataFrame, tm: pd.DataFrame) -> dict:
    """Where the solar reference comes from (DATA_ISSUES 21).

    ONS's plant-level detail gives each plant's estimated output and its origin: irradiance
    through the plant's irradiance-to-power curve ("Irradiância"), past output ("Períodos
    Anteriores") or the plant's certified energy ("Garantia Física"). Check that each group's
    reference equals the sum of its plants' estimates, then weight the origins by energy.
    """
    g = det.groupby(["group", "ts_local"])["estimate"].sum(min_count=1).rename("est").reset_index()
    j = tm[["id_ons", "ts_local", "reference"]].merge(
        g, left_on=["id_ons", "ts_local"], right_on=["group", "ts_local"], how="inner"
    )
    j = j.dropna(subset=["reference", "est"])
    diff = (j["reference"] - j["est"]).abs()
    pos = det[det["estimate"].fillna(0) > 0]
    by = pos.groupby(pos["origin"].fillna("missing"))["estimate"].sum()
    return {
        "matched_rows": len(j),
        "share_of_reference_in_matched_groups": round(float(j["reference"].sum() / tm["reference"].sum()), 4),
        "max_abs_diff_mw": round(float(diff.max()), 3),
        "share_rows_within_1mw": round(float((diff <= 1).mean()), 4),
        "share_of_estimate_by_origin": {str(k): round(float(v / by.sum()), 4) for k, v in by.items()},
    }


def hourly(d: pd.DataFrame, kind: str) -> pd.DataFrame:
    """Hourly means (MW) by subsystem: plants summed in each half-hour, then the hour's two
    half-hours averaged. 12:00 and 12:30 make hour 12 (stamps mark the start)."""
    hh = d.groupby(["subsystem", "ts_local"], observed=True)[VALS].sum().reset_index()
    hh["hour"] = hh["ts_local"].dt.floor("h")
    h = hh.groupby(["subsystem", "hour"], observed=True).agg(
        **{c: (c, "mean") for c in VALS}, n_halfhours=("ts_local", "size")
    )
    h = h.reset_index().rename(columns={"hour": "ts_local"})
    h.insert(0, "kind", kind)
    h["potential"] = h["verified"] + h["cut"]
    return h


def centroid_gap_min(j: pd.DataFrame) -> float:
    """Minutes between the daily centroids of columns "coff" and "bal" on their average day.
    Hour h covers h:00-h:59, so its middle is h + 0.5."""
    p = j.groupby(j.index.hour).mean()
    mid = p.index.to_numpy() + 0.5
    c = {k: float((mid * p[k].to_numpy()).sum() / p[k].sum()) for k in ("coff", "bal")}
    return 60 * (c["coff"] - c["bal"])


def timing(d: pd.DataFrame, bal: pd.DataFrame) -> dict:
    """Do the stamps mark the start or the end of the half-hour?

    Northeast solar reference output (not limited by ONS, so it follows the sun) is put into
    hours both ways and compared with the hourly balance's Northeast solar, whose stamps mark
    the start of the hour (DATA_ISSUES 3). The right reading gives the same daily centroid.
    """
    ne = d[d["subsystem"] == "NE"].groupby("ts_local")["reference"].sum()
    b = bal[bal["subsystem"] == "NE"].set_index("ts_local")["solar"]
    out = {}
    for label, shift in (("start", pd.Timedelta(0)), ("end", pd.Timedelta(minutes=-30))):
        x = ne.copy()
        x.index = x.index + shift
        hrs = x.groupby(x.index.floor("h")).mean()
        j = pd.concat([hrs.rename("coff"), b.rename("bal")], axis=1, join="inner").dropna()
        by_month = {
            str(m): centroid_gap_min(jm)
            for m, jm in j.groupby(j.index.to_period("M"))
            if len(jm) >= 24 * 20  # a shifted half-hour can spill into the next month
        }
        vals = np.array(list(by_month.values()))
        out[label] = {
            "corr_hourly": round(float(j["coff"].corr(j["bal"])), 4),
            "centroid_minus_balance_min": round(centroid_gap_min(j), 1),
            "by_month_min_max": [round(float(vals.min()), 1), round(float(vals.max()), 1)],
            "hours": len(j),
        }
    s, e = out["start"], out["end"]
    out["stamps_mark"] = (
        "start" if abs(s["centroid_minus_balance_min"]) < abs(e["centroid_minus_balance_min"]) else "end"
    )
    return out


def share(a, b) -> float | None:
    """a / b to four places; None when b is zero (a source with no cut in a window)."""
    return round(float(a) / float(b), 4) if b else None


def window(h: pd.DataFrame, start: date, end: date) -> dict:
    """Energy cut over a window, by source, reason and subsystem, and the average day."""
    x = h[(h["ts_local"] >= pd.Timestamp(start)) & (h["ts_local"] < pd.Timestamp(end) + pd.Timedelta(days=1))]
    out: dict = {"start": str(start), "end": str(end), "days": int(x["ts_local"].dt.date.nunique())}
    for kind in (*KINDS, "both"):
        g = x if kind == "both" else x[x["kind"] == kind]
        t = g[[*VALS, "potential"]].sum()  # MWh: hourly means over one hour each
        sub = g.groupby("subsystem")[["cut", "potential"]].sum()
        out[kind] = {
            "verified_twh": round(float(t["verified"]) / 1e6, 2),
            "cut_twh": round(float(t["cut"]) / 1e6, 2),
            "share_cut": share(t["cut"], t["potential"]),
            "cut_by_reason_share": {r: share(t[f"cut_{r}"], t["cut"]) for r in REASONS},
            "share_cut_by_subsystem": {
                s: share(sub.loc[s, "cut"], sub.loc[s, "potential"]) for s in sub.index
            },
            "subsystem_share_of_cut": {s: share(sub.loc[s, "cut"], t["cut"]) for s in sub.index},
        }
    # Average day, national (sum of subsystems per hour, then mean over days).
    nat = x.groupby(["kind", "ts_local"])[[*VALS, "potential"]].sum().reset_index()
    nat["h"] = nat["ts_local"].dt.hour
    prof = nat.groupby(["kind", "h"])[[*VALS, "potential"]].mean()
    day: dict = {}
    for kind in KINDS:
        p = prof.loc[kind].reindex(range(24))
        day[kind] = {c: [round(float(v), 1) for v in p[c]] for c in [*VALS, "potential"]}
    both = prof.groupby(level="h").sum().reindex(range(24))
    day["both"] = {c: [round(float(v), 1) for v in both[c]] for c in [*VALS, "potential"]}
    out["average_day_mw"] = day
    peak = int(np.argmax(day["both"]["cut"]))
    out["both"]["peak_cut_hour"] = peak
    out["both"]["peak_cut_mw"] = day["both"]["cut"][peak]
    out["both"]["noon_cut_mw"] = day["both"]["cut"][12]
    out["both"]["noon_share_cut"] = share(day["both"]["cut"][12], day["both"]["potential"][12])
    ev = [19, 20]
    out["both"]["eve_7_9pm_cut_mw"] = round(float(np.mean([day["both"]["cut"][i] for i in ev])), 1)
    # The Northeast at noon (wind and solar together).
    ne = x[(x["subsystem"] == "NE") & (x["ts_local"].dt.hour == 12)]
    ne_t = ne.groupby("ts_local")[["cut", "potential"]].sum().mean()
    out["ne_noon"] = {
        "cut_mw": round(float(ne_t["cut"]), 1),
        "potential_mw": round(float(ne_t["potential"]), 1),
        "share_cut": share(ne_t["cut"], ne_t["potential"]),
    }
    # Coverage: hours with both half-hours, per source and subsystem.
    out["coverage_share_full_hours"] = {
        f"{k}_{s}": round(float((g["n_halfhours"] == 2).mean()), 4)
        for (k, s), g in x.groupby(["kind", "subsystem"])
    }
    return out


def monthly(h: pd.DataFrame) -> list[dict]:
    m = h.assign(month=h["ts_local"].dt.strftime("%Y-%m"))
    rows = []
    for (month, kind), g in m.groupby(["month", "kind"]):
        t = g[[*VALS, "potential"]].sum()
        rows.append(
            {
                "month": month,
                "kind": kind,
                "verified_gwh": round(float(t["verified"]) / 1e3, 1),
                "cut_gwh": round(float(t["cut"]) / 1e3, 1),
                **{f"cut_{r}_gwh": round(float(t[f"cut_{r}"]) / 1e3, 1) for r in REASONS},
                "share_cut": share(t["cut"], t["potential"]),
            }
        )
    return rows


def rooftop_vs_plants(
    bal: pd.DataFrame, roof: pd.DataFrame, hs: pd.DataFrame, start: date, end: date
) -> dict:
    """Issue 19 with measured large-plant output.

    The balance's solar includes ONS's own rooftop estimate. Subtracting the solar plants ONS
    dispatches (measured, this dataset) leaves the balance's rooftop estimate plus any small
    plants outside dispatch. Compare that with the load data's rooftop estimate.
    """
    t0, t1 = pd.Timestamp(start), pd.Timestamp(end) + pd.Timedelta(days=1)
    b = bal[(bal["ts_local"] >= t0) & (bal["ts_local"] < t1) & bal["subsystem"].isin(SUBS)][
        ["subsystem", "ts_local", "solar"]
    ]
    p = hs[(hs["ts_local"] >= t0) & (hs["ts_local"] < t1)][
        ["subsystem", "ts_local", "verified", "n_halfhours"]
    ]
    x = b.merge(p, on=["subsystem", "ts_local"], how="left").merge(
        roof[["subsystem", "ts_local", "rooftop"]], on=["subsystem", "ts_local"], how="inner"
    )
    # No dispatched solar plants in a subsystem means zero, not missing.
    has_plants = set(p["subsystem"].unique())
    x.loc[~x["subsystem"].isin(has_plants), "verified"] = 0.0
    x = x.dropna(subset=["verified"])
    x["rest"] = x["solar"] - x["verified"]
    noon = x[x["ts_local"].dt.hour == 12]
    out: dict = {}
    for s, g in noon.groupby("subsystem"):
        out[s] = {
            "noon_balance_solar_mw": round(float(g["solar"].mean()), 1),
            "noon_dispatched_plants_mw": round(float(g["verified"].mean()), 1),
            "noon_rest_mw": round(float(g["rest"].mean()), 1),
            "noon_rooftop_estimate_mw": round(float(g["rooftop"].mean()), 1),
            "rest_over_estimate": round(float(g["rest"].mean() / g["rooftop"].mean()), 3),
            "hours": len(g),
        }
    tot = noon.groupby("ts_local")[["solar", "verified", "rest", "rooftop"]].sum()
    out["SIN_from_subsystems"] = {
        "noon_balance_solar_mw": round(float(tot["solar"].mean()), 1),
        "noon_dispatched_plants_mw": round(float(tot["verified"].mean()), 1),
        "noon_rest_mw": round(float(tot["rest"].mean()), 1),
        "noon_rooftop_estimate_mw": round(float(tot["rooftop"].mean()), 1),
        "rest_over_estimate": round(float(tot["rest"].mean() / tot["rooftop"].mean()), 3),
        "noon_implied_large_plants_old_mw": round(float((tot["solar"] - tot["rooftop"]).mean()), 1),
        "hours": len(tot),
    }
    return out


STEP_2026 = date(2026, 6, 20)  # ONS raised the rooftop estimate inside the balance (DATA_ISSUES 22)


def rooftop_ratio(bal: pd.DataFrame, roof: pd.DataFrame, hs: pd.DataFrame) -> dict:
    """Balance solar minus the dispatched plants, over the load data's rooftop estimate, at
    10:00-14:59, all four subsystems: by month, and 30 days either side of 20 June 2026.
    Also the balance's demand minus the load data's total load, at midday and at night, either
    side of that date: a step in the balance's rooftop estimate shows up at midday only."""
    both = bal[bal["subsystem"].isin(SUBS)].merge(roof, on=["subsystem", "ts_local"], how="inner")
    nat = both.groupby("ts_local")[["demand", "load_global"]].sum()
    gap = {}
    for label, m in (
        (
            "before",
            (nat.index < pd.Timestamp(STEP_2026))
            & (nat.index >= pd.Timestamp(STEP_2026) - pd.Timedelta(days=30)),
        ),
        (
            "after",
            (nat.index >= pd.Timestamp(STEP_2026))
            & (nat.index < pd.Timestamp(STEP_2026) + pd.Timedelta(days=30)),
        ),
    ):
        q = nat[m]
        diff = q["demand"] - q["load_global"]
        gap[label] = {
            "midday_10_14_mw": round(float(diff[q.index.hour.isin(range(10, 15))].mean()), 1),
            "night_0_4_mw": round(float(diff[q.index.hour.isin(range(0, 5))].mean()), 1),
        }
    x = bal[bal["subsystem"].isin(SUBS) & bal["hour"].between(10, 14)][["subsystem", "ts_local", "solar"]]
    x = x.merge(hs[["subsystem", "ts_local", "verified"]], on=["subsystem", "ts_local"], how="left")
    x["verified"] = x["verified"].fillna(0.0)  # no dispatched solar plants in the North and South
    x = x.merge(roof[["subsystem", "ts_local", "rooftop"]], on=["subsystem", "ts_local"], how="inner")
    x = x[x["ts_local"] >= pd.Timestamp(C.COFF_START)]
    x["month"] = x["ts_local"].dt.strftime("%Y-%m")
    x["date"] = x["ts_local"].dt.date

    def ratio(g):
        return round(float((g["solar"].sum() - g["verified"].sum()) / g["rooftop"].sum()), 3)

    by_month = {
        m: {"SIN": ratio(g), **{s: ratio(gs) for s, gs in g.groupby("subsystem")}}
        for m, g in x.groupby("month")
    }
    before = x[(x["date"] < STEP_2026) & (x["date"] >= STEP_2026 - pd.Timedelta(days=30))]
    after = x[(x["date"] >= STEP_2026) & (x["date"] < STEP_2026 + pd.Timedelta(days=30))]
    return {
        "by_month": by_month,
        "step_date": str(STEP_2026),
        "ratio_30d_before": ratio(before),
        "ratio_30d_after": ratio(after),
        "balance_demand_minus_load_data_mw": gap,
    }


def step_effect(step_mw: float, w: C.Window = C.LAST12) -> dict:
    """Issue 22: what the 20 June 2026 step does to Brazil's noon emission intensity over a
    window. The step (the change in the balance's midday demand against the load data) is
    taken out of noon solar, spread over the window's days. 8pm has no solar, so it is not
    affected."""
    from .metrics import emission_intensity_by_hour

    typ = pd.read_parquet(C.PROCESSED / "metrics" / f"typical_BR_{w.key}.parquet")
    ef = json.loads((C.PROCESSED / "emission_factors.json").read_text())["BR"]
    ef = {k: v for k, v in ef.items() if isinstance(v, (int, float))}
    days = (w.end - w.start).days + 1
    after = max(0, (w.end - STEP_2026).days + 1)
    base = emission_intensity_by_hour(typ, ef)
    adj = typ.copy()
    adj.loc[12, "solar"] -= step_mw * after / days
    alt = emission_intensity_by_hour(adj, ef)
    return {
        "window": w.key,
        "step_mw": round(step_mw, 1),
        "days_after_step": after,
        "days": days,
        "noon_g_per_kwh": round(float(base[12]), 1),
        "noon_g_per_kwh_without_step": round(float(alt[12]), 1),
        "eve_8pm_g_per_kwh": round(float(base[20]), 1),
    }


def build() -> dict:
    from . import regions
    from .sources import ons

    guard("curtailment")
    start, end = C.COFF_START, C.LAST12.end
    bal = regions.balance(list(range(start.year, end.year + 1)))
    roof = regions.rooftop_by_subsystem()
    res: dict = {
        "source": "ONS restricao_coff_fotovoltaica and restricao_coff_eolica_usi (CC-BY)",
        "checks": {},
    }
    hours = []
    for kind in KINDS:
        guard(f"curtailment_{kind}")
        d = add_cut(ons.load_coff(kind, start, end))
        res["checks"][kind] = checks(d)
        if kind == "solar":
            res["timing"] = timing(d, bal)
            m0 = C.COFF_DETAIL_MONTH
            tm = d[(d["ts_local"].dt.year == m0.year) & (d["ts_local"].dt.month == m0.month)]
            res["checks"]["solar_reference_source"] = {
                "month": m0.strftime("%Y-%m"),
                **reference_source(ons.load_coff_detail(m0), tm),
            }
        hours.append(hourly(d, kind))
        del d
    h = pd.concat(hours, ignore_index=True)
    h.to_parquet(C.PROCESSED / "br_curtailment_hourly.parquet", index=False)
    res["windows"] = {k: window(h, w.start, w.end) for k, w in WINDOWS.items()}
    res["monthly"] = monthly(h)
    hs = h[h["kind"] == "solar"]
    res["rooftop_vs_plants"] = {
        k: rooftop_vs_plants(bal, roof, hs, w.start, w.end) for k, w in WINDOWS.items() if k != "h1_2025"
    }
    res["rooftop_ratio"] = rooftop_ratio(bal, roof, hs)
    gap = res["rooftop_ratio"]["balance_demand_minus_load_data_mw"]
    res["rooftop_step_effect"] = step_effect(
        gap["after"]["midday_10_14_mw"] - gap["before"]["midday_10_14_mw"]
    )
    (C.PROCESSED / "br_curtailment.json").write_text(json.dumps(res, indent=2, default=str))
    log.info(
        "curtailment: share cut last12 solar %.3f wind %.3f; stamps mark the %s",
        res["windows"]["last12"]["solar"]["share_cut"],
        res["windows"]["last12"]["wind"]["share_cut"],
        res["timing"]["stamps_mark"],
    )
    return res


if __name__ == "__main__":  # pragma: no cover
    print(json.dumps(build(), indent=1, default=str)[:4000])
