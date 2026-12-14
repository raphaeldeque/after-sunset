"""ANEEL open data: SIGA plant registry (utility solar locations and capacity) and the
distributed-generation registry (rooftop and small-scale, "MMGD").

Reviewed and rewritten from the June 2026 prototype. The old number parser stripped every
"." before swapping "," for ".", which corrupts values written with a "." decimal point
(e.g. "-9.123456"). `parse_number` below handles both conventions and is unit-tested.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

import pandas as pd

from .. import config as C
from ..manifest import fetch, get_json

log = logging.getLogger("after_sunset.aneel")
DIR = C.RAW / "aneel"
SIGA_PKG = "siga-sistema-de-informacoes-de-geracao-da-aneel"
GD_PKG = "relacao-de-empreendimentos-de-geracao-distribuida"

_BR_THOUSANDS = re.compile(r"^-?\d{1,3}(\.\d{3})+(,\d+)?$")


def parse_number(s) -> float:
    """Parse Brazilian or international numerals.

    '1.234,56' -> 1234.56 ; '1234,56' -> 1234.56 ; '-9.123456' -> -9.123456 ;
    '-9,123456' -> -9.123456 ; '1.234.567' -> 1234567 ; '' -> nan
    """
    if s is None:
        return float("nan")
    t = str(s).strip().replace(" ", "")
    if not t:
        return float("nan")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")  # comma is the decimal mark
    elif _BR_THOUSANDS.match(t) and t.count(".") >= 2:
        t = t.replace(".", "")  # only thousands separators, e.g. 1.234.567
    try:
        return float(t)
    except ValueError:
        return float("nan")


def _resource_url(pkg: str, name_contains: str) -> str:
    res = get_json(C.ANEEL_CKAN.format(pkg=pkg))["result"]["resources"]
    for r in res:
        if name_contains in (r.get("name") or "") or name_contains in (r.get("url") or ""):
            return r["url"]
    raise LookupError(f"no resource containing {name_contains!r} in {pkg}")


def download_siga() -> Path:
    url = _resource_url(SIGA_PKG, "siga-empreendimentos-geracao.csv")
    return fetch(url, DIR / "siga-empreendimentos-geracao.csv", min_bytes=100_000)


def download_gd() -> Path:
    url = _resource_url(GD_PKG, "empreendimento-geracao-distribuida.parquet")
    return fetch(url, DIR / "empreendimento-geracao-distribuida.parquet", min_bytes=1_000_000, timeout=900)


def operating_plants(types: tuple[str, ...], path: Path | None = None) -> pd.DataFrame:
    """Plants of the given SIGA types (UFV solar, EOL wind, UHE, PCH and CGH hydro, ...) in
    operation, with type, coordinates, capacity (MW) and start date."""
    path = path or DIR / "siga-empreendimentos-geracao.csv"
    # ANEEL serves this file as UTF-8. Reading it as Latin-1 garbled every accented name
    # ("NazarÃ©"); numbers and codes were unaffected. Fall back only if UTF-8 fails.
    try:
        df = pd.read_csv(path, sep=";", encoding="utf-8-sig", dtype=str).fillna("")
    except UnicodeDecodeError:
        log.warning("SIGA file is not UTF-8; reading as Latin-1")
        df = pd.read_csv(path, sep=";", encoding="latin-1", dtype=str).fillna("")
    cols = {c.lower(): c for c in df.columns}

    def col(*names):
        for n in names:
            if n.lower() in cols:
                return cols[n.lower()]
        raise KeyError(f"none of {names} in SIGA columns {list(df.columns)[:12]}...")

    tipo, fase = col("SigTipoGeracao"), col("DscFaseUsina")
    pv = df[df[tipo].isin(types) & df[fase].str.contains("Opera", case=False)].copy()
    pv["type"] = pv[tipo]
    kw_f = pv[col("MdaPotenciaFiscalizadaKw")].map(parse_number)
    kw_o = pv[col("MdaPotenciaOutorgadaKw")].map(parse_number)
    pv["mw"] = kw_f.where(kw_f > 0, kw_o) / 1000.0
    pv["lat"] = pv[col("NumCoordNEmpreendimento")].map(parse_number)
    pv["lon"] = pv[col("NumCoordEEmpreendimento")].map(parse_number)
    try:
        pv["start"] = pd.to_datetime(pv[col("DatEntradaOperacao")], errors="coerce", dayfirst=False)
    except KeyError:
        pv["start"] = pd.NaT
    pv["uf"] = pv[col("SigUFPrincipal")]
    pv["name"] = pv[col("NomEmpreendimento")]
    out = pv[["name", "uf", "type", "mw", "lat", "lon", "start"]]
    ok = out["lat"].between(-34.5, 5.5) & out["lon"].between(-74.5, -28.5) & (out["mw"] > 0)
    dropped = int((~ok).sum())
    if dropped:
        log.warning(
            "SIGA: dropped %d %s rows with missing/out-of-Brazil coordinates or no capacity",
            dropped,
            "/".join(types),
        )
    res = out[ok].reset_index(drop=True)
    res.attrs.update(dropped=dropped, dropped_mw=round(float(out.loc[~ok, "mw"].sum(skipna=True)), 1))
    return res


def solar_plants(path: Path | None = None) -> pd.DataFrame:
    """Utility PV plants (UFV) in operation with coordinates, capacity (MW) and start date."""
    return operating_plants(("UFV",), path).drop(columns="type")


# The distributed-generation register also holds owners' names and tax IDs (CPF/CNPJ).
# We never read those columns: only source, capacity and place.
GD_SAFE_COLS = ["SigTipoGeracao", "MdaPotenciaInstaladaKW", "CodMunicipioIbge", "SigUF"]


def distributed_solar_by_municipality(path: Path | None = None) -> pd.DataFrame:
    """Rooftop and other small-scale solar (micro and mini generation) by municipality.

    Returns code (IBGE, 7 digits), uf, mw. This is the current register (no connection dates),
    so it gives today's geography, not the fleet's history.
    """
    import pyarrow.parquet as pq

    path = path or DIR / "empreendimento-geracao-distribuida.parquet"
    t = pq.read_table(path, columns=GD_SAFE_COLS).to_pandas()
    t = t[t["SigTipoGeracao"] == "UFV"]
    t["code"] = pd.to_numeric(t["CodMunicipioIbge"], errors="coerce")
    g = (
        t.dropna(subset=["code"])
        .groupby(["code", "SigUF"], as_index=False)["MdaPotenciaInstaladaKW"]
        .sum()
        .rename(columns={"SigUF": "uf"})
    )
    g["code"] = g["code"].astype("int64")
    g["mw"] = g.pop("MdaPotenciaInstaladaKW") / 1000.0
    log.info("ANEEL GD: %.1f GW of solar in %d municipalities", g["mw"].sum() / 1e3, g["code"].nunique())
    return g
