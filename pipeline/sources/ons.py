"""ONS (Brazil's grid operator) open data.

* Hourly energy balance by subsystem (generation by source, load, interchange), CC-BY.
* Half-hourly verified load API, which includes ONS's estimate of distributed (mostly
  rooftop) generation, "MMGD", inside load since 29 Apr 2023.
* Daily stored energy in reservoirs by subsystem ("EAR"), CC-BY.
"""

from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path

import pandas as pd

from .. import config as C
from ..manifest import fetch, get_json, save_json
from ..util import months, pmap, settled

log = logging.getLogger("after_sunset.ons")
DIR = C.RAW / "ons"
TZ = "America/Sao_Paulo"  # Brasilia time; no daylight saving since 2019


def download_balanco(years: list[int]) -> list[Path]:
    out = []
    for y in years:
        dest = DIR / "balanco" / f"BALANCO_ENERGIA_SUBSISTEMA_{y}.parquet"
        out.append(fetch(C.ONS_BALANCO.format(year=y), dest, min_bytes=10_000, refresh=(y >= 2026)))
    return out


def load_balanco(years: list[int]) -> pd.DataFrame:
    """Hourly balance, one row per subsystem and hour (local Brasilia time as published)."""
    frames = []
    for y in years:
        p = DIR / "balanco" / f"BALANCO_ENERGIA_SUBSISTEMA_{y}.parquet"
        df = pd.read_parquet(p)
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    df["ts_local"] = pd.to_datetime(df["din_instante"])
    df = df.rename(
        columns={
            "id_subsistema": "subsystem",
            "val_gerhidraulica": "hydro",
            "val_gertermica": "thermal_mixed",
            "val_gereolica": "wind",
            "val_gersolar": "solar",
            "val_carga": "demand",
            "val_intercambio": "interchange",
        }
    )
    cols = ["subsystem", "ts_local", "hydro", "thermal_mixed", "wind", "solar", "demand", "interchange"]
    return df[cols].sort_values(["subsystem", "ts_local"]).reset_index(drop=True)


def download_ear(years: list[int]) -> list[Path]:
    out = []
    for y in years:
        dest = DIR / "ear" / f"EAR_DIARIO_SUBSISTEMA_{y}.parquet"
        out.append(fetch(C.ONS_EAR.format(year=y), dest, min_bytes=5_000, refresh=(y >= 2026)))
    return out


def load_ear(years: list[int]) -> pd.DataFrame:
    """Stored energy by subsystem and day: MWmonth stored and the maximum (all reservoirs full)."""
    frames = [pd.read_parquet(DIR / "ear" / f"EAR_DIARIO_SUBSISTEMA_{y}.parquet") for y in years]
    d = pd.concat(frames, ignore_index=True)
    d["date"] = pd.to_datetime(d["ear_data"]).dt.date
    d["id_subsistema"] = d["id_subsistema"].str.strip()  # "N " and "S " are padded
    d = d.rename(
        columns={
            "id_subsistema": "subsystem",
            "ear_verif_subsistema_mwmes": "stored_mwmonth",
            "ear_max_subsistema": "max_mwmonth",
        }
    )
    return d[["subsystem", "date", "stored_mwmonth", "max_mwmonth"]]


def download_carga(start: date, end: date, areas: list[str] | None = None) -> list[Path]:
    """Verified load (half-hourly) incl. the MMGD estimate, cached as JSON per area-month."""
    areas = areas or C.ONS_CARGA_AREAS
    jobs = [(a, m0, m1) for a in areas for (m0, m1) in months(start, end)]

    def one(job):
        a, m0, m1 = job
        dest = DIR / "carga" / a / f"carga_{a}_{m0:%Y%m}.json"
        if dest.exists() and settled(m1):
            return dest
        params = {"dat_inicio": f"{m0}", "dat_fim": f"{m1}", "cod_areacarga": a}
        data = get_json(C.ONS_CARGA_API, params=params, timeout=180)
        return save_json(C.ONS_CARGA_API, params, data, dest)

    paths, failed = pmap(one, jobs, "ons_carga_download", max_workers=4)
    if failed:
        log.warning("ONS carga: %d area-months failed: %s", len(failed), failed[:3])
    return paths


def load_carga(areas: list[str] | None = None) -> pd.DataFrame:
    areas = areas or C.ONS_CARGA_AREAS
    rows = []
    for a in areas:
        for p in sorted((DIR / "carga" / a).glob("*.json")):
            rows.extend(json.loads(p.read_text()))
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["ts_utc"] = pd.to_datetime(df["din_referenciautc"], utc=True)
    keep = [
        "cod_areacarga",
        "ts_utc",
        "din_atualizacao",
        "val_cargaglobal",
        "val_cargaglobalsmmgd",
        "val_cargammgd",
        "val_consistencia",
    ]
    return df[keep].sort_values(["cod_areacarga", "ts_utc"]).reset_index(drop=True)
