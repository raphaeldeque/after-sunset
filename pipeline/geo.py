"""Brazil's four grid regions: which states belong to each, who lives there, and what is built where.

ONS runs Brazil's grid as four regions (subsystems). The regional analysis needs a map for
readers who do not know Brazil. Sources:

- ONS load interruptions (CC BY 4.0): every record names a state and its region, as ONS
  assigns them. This is the official pairing; each state must have exactly one region.
- ONS verified load by geoelectric area (CC BY 4.0). The ONS data dictionary lists the areas
  (one per state, with Bahia and Tocantins split in two) but not the region each belongs to.
  We test the pairing on the load data: each region's load must equal the sum of its areas and
  its losses, half-hour by half-hour, in May 2023 and May 2026. An area that breaks the sum is
  reported. The same test dates the half-hour when Roraima's load joined the North's total.
- IBGE, 2022 census: resident population by state (aggregate 4709, variable 93), and IBGE's
  list of states for the codes. The states must add up to IBGE's figure for Brazil.
- ONS installed capacity of the plants it dispatches (CC BY 4.0), by region and type.
- ANEEL SIGA generation register (ODbL): hydro, wind and solar plants in operation, summed in
  0.5 degree squares and drawn at the capacity-weighted centre of each square's plants. Squares
  under config.MIN_SQUARE_MW are not drawn or saved (the satellite images use the same rule).
- Natural Earth 1:50m states and provinces (public domain): outlines.
"""

from __future__ import annotations

import itertools
import json
import logging
from collections import Counter
from datetime import date

import numpy as np
import pandas as pd
from matplotlib.path import Path as MplPath

from . import config as C
from .manifest import fetch
from .sources import aneel, ons

log = logging.getLogger("after_sunset.geo")

# Region -> ONS load areas (codes from the ONS data dictionary for "Carga Verificada").
REGION_AREAS = {
    "N": ["PA", "MA", "AM", "TON", "AP", "RR"],
    "NE": ["BASE", "BAOE", "ALPE", "PBRN", "CE", "PI"],
    "SE": ["SP", "MG", "RJ", "ES", "GO", "DF", "MT", "MS", "RO", "AC"],
    "S": ["PR", "SC", "RS"],
}
LOSSES = {"N": "PEN", "NE": "PENE", "SE": "PESE", "S": "PES"}
REGION_CODE = {"N": "N", "NE": "NE", "SE": "SECO", "S": "S"}  # the API calls the Southeast "SECO"
EXTRA_AREAS = ["TOCO"]  # in the dictionary ("Tocantins"); tested for load, assigned to no region
# Which states each area covers, from the area names in the ONS dictionary.
AREA_STATES = {
    "BASE": ["BA", "SE"],  # Bahia/Sergipe
    "BAOE": ["BA"],  # Bahia Oeste
    "ALPE": ["AL", "PE"],  # Alagoas/Pernambuco
    "PBRN": ["PB", "RN"],  # Paraíba/Rio Grande do Norte
    "TON": ["TO"],  # Tocantins Norte
    "TOCO": ["TO"],  # Tocantins
}
CHECK_MONTHS = ((2023, 5), (2026, 5))
TOLERANCE = 0.01  # largest half-hour residual, as a share of the region's mean load
# Roraima, the last state connected to the national grid. EPE, ONS and CCEE date the
# connection to September 2025 (load-forecast note for the 2026-2030 operation plan).
JOIN_CHECK = ("N", "RR", (2025, 9))
INTERRUPTIONS_URL = (
    "https://ons-aws-prod-opendata.s3.amazonaws.com/dataset/interrupcao_carga/INTERRUPCAO_CARGA.parquet"
)

NAMES = {"N": "North", "NE": "Northeast", "SE": "Southeast and Centre-West", "S": "South"}
POP_URL = (
    "https://servicodados.ibge.gov.br/api/v3/agregados/4709/periodos/2022/variaveis/93"
    "?localidades=N1%5Ball%5D%7CN3%5Ball%5D"
)
UF_URL = "https://servicodados.ibge.gov.br/api/v1/localidades/estados"
CAP_URL = (
    "https://ons-aws-prod-opendata.s3.amazonaws.com/dataset/capacidade-geracao/CAPACIDADE_GERACAO.parquet"
)
NE_URL = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/"
    "ne_50m_admin_1_states_provinces.geojson"
)
NE_PLACES_URL = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/"
    "ne_50m_populated_places_simple.geojson"
)
# Cities drawn for orientation (positions from Natural Earth).
CITIES = [
    "Manaus",
    "Belém",
    "Fortaleza",
    "Recife",
    "Salvador",
    "Brasília",
    "Rio de Janeiro",
    "São Paulo",
    "Porto Alegre",
]
CAP_TYPES = {
    "HIDROELÉTRICA": "hydro",
    "EOLIELÉTRICA": "wind",
    "FOTOVOLTAICA": "solar",
    "TÉRMICA": "thermal",
    "NUCLEAR": "nuclear",
}
SIGA_KINDS = {"UHE": "hydro", "PCH": "hydro", "CGH": "hydro", "EOL": "wind", "UFV": "solar"}
CELL_DEG = 0.5
COAST_TOLERANCE_DEG = 0.25  # plants this close to the 1:50m outline count as inside (coastal farms)

OUT_JSON = C.PROCESSED / "br_geo.json"
OUT_STATES = C.PROCESSED / "br_states.geojson"
OUT_PLANTS = C.PROCESSED / "br_plants_cells.csv"
OUT_CITIES = C.PROCESSED / "br_map_cities.json"


# ------------------------------------------------------------------ which state is in which region
def all_area_codes() -> list[str]:
    regions = list(REGION_CODE.values())
    areas = [a for v in REGION_AREAS.values() for a in v]
    return regions + areas + EXTRA_AREAS + list(LOSSES.values())


def area_load(year: int, month: int, codes: list[str] | None = None) -> pd.DataFrame:
    """Half-hourly verified load (MW), one column per area code, for one month. The index is
    the end of each half-hour (UTC), as ONS publishes it."""
    codes = codes or all_area_codes()
    start = date(year, month, 1)
    end = (pd.Timestamp(start) + pd.offsets.MonthEnd(0)).date()
    ons.download_carga(start, end, areas=codes)
    d = ons.load_carga(areas=codes)
    t = d["ts_utc"].dt.tz_convert("America/Sao_Paulo")
    d = d[(t.dt.year == year) & (t.dt.month == month)]
    return d.pivot_table(index="ts_utc", columns="cod_areacarga", values="val_cargaglobal", aggfunc="first")


def check_month(w: pd.DataFrame, tol: float = TOLERANCE) -> dict:
    """For each region: residual = region load - (its areas + its losses), per half-hour.
    If the largest residual exceeds `tol` of the region's mean load, try leaving each area out
    and report the areas whose removal closes the sum ("outside")."""
    out = {}
    for reg, areas in REGION_AREAS.items():
        code = REGION_CODE[reg]
        parts = [a for a in [*areas, LOSSES[reg]] if a in w]
        missing = [a for a in [*areas, LOSSES[reg]] if a not in w]
        mean = float(w[code].mean())
        res = w[code] - w[parts].sum(axis=1, min_count=len(parts))
        worst = float(res.abs().max())
        rec = {
            "region_mean_mw": round(mean, 1),
            "residual_mean_mw": round(float(res.mean()), 1),
            "residual_max_abs_mw": round(worst, 1),
            "residual_max_pct": round(100 * worst / mean, 3),
            "half_hours": int(res.notna().sum()),
            "missing_areas": missing,
            "ok": bool(worst <= tol * mean and not missing),
            "outside": [],
        }
        if not rec["ok"]:
            for a in areas:
                if a in w and float((res + w[a]).abs().max()) <= tol * mean:
                    rec["outside"].append(a)
        out[reg] = rec
    zero = [a for a in EXTRA_AREAS if a in w and float(w[a].abs().max()) == 0.0]
    return {"regions": out, "zero_load_areas": zero}


def join_time(w: pd.DataFrame, region: str, area: str) -> pd.Timestamp | None:
    """First half-hour from which `area` counts in `region`'s load and keeps counting to the
    end of the frame. An area counts when adding it brings the region's residual closer to
    zero. None if it does not count at the end, or counts throughout (no join in the frame)."""
    others = [a for a in [*REGION_AREAS[region], LOSSES[region]] if a != area]
    res = (w[REGION_CODE[region]] - w[others].sum(axis=1, min_count=len(others))).dropna()
    a = w.loc[res.index, area]
    counts = (res - a).abs() < res.abs()
    if counts.empty or not counts.iloc[-1] or counts.all():
        return None
    return counts.index[counts.index > counts[~counts].index[-1]][0]


def official_state_regions(d: pd.DataFrame) -> dict:
    """State -> region from ONS's load-interruption records, where every record carries both.
    Fails if any state appears in two regions."""
    pairs = d.groupby("id_estado")["id_subsistema"].unique()
    split = {uf: sorted(v) for uf, v in pairs.items() if len(v) > 1}
    if split:
        raise ValueError(f"ONS interruptions: states in two regions: {split}")
    t = pd.to_datetime(d["din_interrupcaocarga"])
    return {
        "state_region": {uf: str(v[0]) for uf, v in pairs.items()},
        "records": len(d),
        "first": str(t.min().date()),
        "last": str(t.max().date()),
    }


def official_regions() -> dict:
    f = fetch(
        INTERRUPTIONS_URL, C.RAW / "ons" / "interrupcao" / "INTERRUPCAO_CARGA.parquet", min_bytes=50_000
    )
    return official_state_regions(
        pd.read_parquet(f, columns=["din_interrupcaocarga", "id_subsistema", "id_estado"])
    )


def state_regions() -> dict[str, str]:
    """State abbreviation -> region, from the area assignment."""
    m = {}
    for reg, areas in REGION_AREAS.items():
        for a in areas:
            for uf in AREA_STATES.get(a, [a]):
                if m.get(uf, reg) != reg:
                    raise ValueError(f"state {uf} has load areas in two regions")
                m[uf] = reg
    return m


# ------------------------------------------------------------------ population
def population() -> dict:
    """2022 census resident population by state abbreviation, checked against Brazil's total."""
    pop_f = fetch(POP_URL, C.RAW / "ibge" / "pop_censo2022_uf.json", min_bytes=1000)
    uf_f = fetch(UF_URL, C.RAW / "ibge" / "estados.json", min_bytes=1000)
    return parse_population(json.loads(pop_f.read_text()), json.loads(uf_f.read_text()))


def parse_population(pop: list, ufs: list) -> dict:
    sigla = {str(u["id"]): u["sigla"] for u in ufs}
    states, brazil = {}, None
    for s in pop[0]["resultados"][0]["series"]:
        loc, val = s["localidade"], int(s["serie"]["2022"])
        if loc["nivel"]["id"] == "N1":
            brazil = val
        else:
            states[sigla[str(loc["id"])]] = val
    if len(states) != 27 or brazil is None or sum(states.values()) != brazil:
        raise ValueError(
            f"IBGE population: {len(states)} states summing to {sum(states.values())}, Brazil {brazil}"
        )
    return {"states": states, "brazil": brazil}


# ------------------------------------------------------------------ installed capacity (ONS)
def capacity() -> tuple[dict, list]:
    """MW in commercial operation by region and type (plants ONS dispatches), and the
    Tocantins plants, whose region differs from the region of Tocantins's load."""
    f = fetch(CAP_URL, C.RAW / "ons" / "capacidade" / "CAPACIDADE_GERACAO.parquet", min_bytes=50_000)
    d = pd.read_parquet(f)
    act = d[d["dat_desativacao"].isna() & d["dat_entradaoperacao"].notna()].copy()
    act["kind"] = act["nom_tipousina"].map(CAP_TYPES)
    if act["kind"].isna().any():
        raise ValueError(
            f"unknown plant types: {sorted(act.loc[act['kind'].isna(), 'nom_tipousina'].unique())}"
        )
    act = act[act["id_subsistema"] != "PY"]  # Paraguay's half of Itaipu
    cap = act.groupby(["id_subsistema", "kind"])["val_potenciaefetiva"].sum().unstack(fill_value=0.0)
    to = (
        act[act["id_estado"] == "TO"]
        .groupby(["nom_usina", "id_subsistema", "kind"])["val_potenciaefetiva"]
        .sum()
        .reset_index()
    )
    plants = [
        {
            "name": r.nom_usina,
            "region": r.id_subsistema,
            "kind": r.kind,
            "mw": round(float(r.val_potenciaefetiva), 1),
        }
        for r in to.itertuples()
    ]
    return {reg: {k: round(float(v), 1) for k, v in row.items()} for reg, row in cap.iterrows()}, plants


# ------------------------------------------------------------------ outlines (Natural Earth)
def states_geojson() -> dict:
    f = fetch(NE_URL, C.RAW / "naturalearth" / "ne_50m_admin_1_states_provinces.geojson", min_bytes=1_000_000)
    d = json.loads(f.read_text())
    feats = [ft for ft in d["features"] if ft["properties"].get("adm0_a3") == "BRA"]
    if len(feats) != 27:
        raise ValueError(f"Natural Earth: {len(feats)} Brazilian states, expected 27")
    return {"type": "FeatureCollection", "features": feats}


def cities() -> dict:
    f = fetch(
        NE_PLACES_URL, C.RAW / "naturalearth" / "ne_50m_populated_places_simple.geojson", min_bytes=100_000
    )
    feats = json.loads(f.read_text())["features"]
    br = {
        ft["properties"]["name"]: ft["properties"] for ft in feats if ft["properties"].get("adm0_a3") == "BRA"
    }
    missing = [c for c in CITIES if c not in br]
    if missing:
        raise ValueError(f"Natural Earth places: missing {missing}")
    return {c: {"lat": round(br[c]["latitude"], 3), "lon": round(br[c]["longitude"], 3)} for c in CITIES}


def rings(geom: dict):
    """(ring, is_outer) for every ring of a Polygon or MultiPolygon."""
    polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
    for poly in polys:
        for k, ring in enumerate(poly):
            yield ring, k == 0


def outline_segments(geoms: list[dict], nd: int = 4) -> list[tuple]:
    """Edges that belong to exactly one of the polygons: the outline of their union. Works
    because Natural Earth's neighbouring states share their border vertices exactly."""
    edges = Counter()
    for g in geoms:
        for ring, _ in rings(g):
            for a, b in itertools.pairwise(ring):
                pa, pb = (round(a[0], nd), round(a[1], nd)), (round(b[0], nd), round(b[1], nd))
                if pa != pb:
                    edges[tuple(sorted((pa, pb)))] += 1
    return [e for e, n in edges.items() if n == 1]


def centroid(geoms: list[dict]) -> tuple[float, float]:
    """Area-weighted centroid (lon, lat) of several polygons (degrees; holes subtract)."""
    tot = sx = sy = 0.0
    for g in geoms:
        for ring, outer in rings(g):
            xy = np.asarray(ring, dtype="float64")
            x, y = xy[:, 0], xy[:, 1]
            x1, y1 = np.roll(x, -1), np.roll(y, -1)
            cross = x * y1 - x1 * y
            a = cross.sum() / 2
            if a == 0:
                continue
            cx, cy = ((x + x1) * cross).sum() / (6 * a), ((y + y1) * cross).sum() / (6 * a)
            w = abs(a) if outer else -abs(a)
            tot, sx, sy = tot + w, sx + w * cx, sy + w * cy
    return sx / tot, sy / tot


def area_km2(geoms: list[dict]) -> float:
    """Approximate area on the sphere: sinusoidal (equal-area) projection, then the shoelace
    formula. Good to about a per cent at 1:50m, enough for shares of Brazil's land."""
    km_per_deg = 111.195  # mean Earth radius 6,371 km
    tot = 0.0
    for g in geoms:
        for ring, outer in rings(g):
            xy = np.asarray(ring, dtype="float64")
            y = xy[:, 1]
            x = xy[:, 0] * np.cos(np.radians(y))
            a = abs((x * np.roll(y, -1) - np.roll(x, -1) * y).sum()) / 2 * km_per_deg**2
            tot += a if outer else -a
    return tot


# ------------------------------------------------------------------ plants (SIGA), in cells
def inside_brazil(lon: np.ndarray, lat: np.ndarray, geoms: list[dict]) -> np.ndarray:
    """True where a point lies inside a state, or within COAST_TOLERANCE_DEG of an outline
    edge (the 1:50m coast is simplified, and many wind farms stand on the beach)."""
    pts = np.column_stack([lon, lat])
    inside = np.zeros(len(pts), dtype=bool)
    starts, ends = [], []
    for g in geoms:
        for ring, outer in rings(g):
            r = np.asarray(ring, dtype="float64")
            starts.append(r[:-1])
            ends.append(r[1:])
            if outer:
                inside |= MplPath(r).contains_points(pts)
    a, b = np.vstack(starts), np.vstack(ends)
    ab = b - a
    len2 = np.where((ab**2).sum(axis=1) > 0, (ab**2).sum(axis=1), 1.0)
    for i in np.flatnonzero(~inside):
        t = np.clip(((pts[i] - a) * ab).sum(axis=1) / len2, 0.0, 1.0)
        d = np.hypot(*(pts[i] - (a + t[:, None] * ab)).T)
        inside[i] = bool(d.min() <= COAST_TOLERANCE_DEG)
    return inside


def bin_plants(p: pd.DataFrame, cell: float = CELL_DEG) -> pd.DataFrame:
    """Sum capacity by kind and cell; place each cell's dot at the capacity-weighted centre
    of its plants, and name the largest plant (for the hover)."""
    p = p.assign(
        ci=np.floor(p["lat"] / cell).astype(int),
        cj=np.floor(p["lon"] / cell).astype(int),
        wlat=p["lat"] * p["mw"],
        wlon=p["lon"] * p["mw"],
    )
    g = p.groupby(["kind", "ci", "cj"])
    out = g.agg(mw=("mw", "sum"), n=("mw", "size"), wlat=("wlat", "sum"), wlon=("wlon", "sum")).reset_index()
    top = p.loc[g["mw"].idxmax(), ["kind", "ci", "cj", "name", "mw"]].rename(
        columns={"name": "top", "mw": "top_mw"}
    )
    out = out.merge(top, on=["kind", "ci", "cj"])
    out["lat"], out["lon"] = out["wlat"] / out["mw"], out["wlon"] / out["mw"]
    return out[["kind", "lat", "lon", "mw", "n", "top", "top_mw"]].sort_values(
        ["kind", "mw"], ascending=[True, False]
    )


def drawn_squares(cells: pd.DataFrame, min_mw: float = C.MIN_SQUARE_MW) -> tuple[pd.DataFrame, dict]:
    """The squares the map draws (at least min_mw), and per kind what the smaller squares hold.

    Only drawn squares are kept, because the largest plant in a small square can be a 1 kW system
    that the register lists under its owner's name."""
    stats = {}
    for kind, c in cells.groupby("kind"):
        s = c[c["mw"] < min_mw]
        stats[kind] = {
            "squares": len(c),
            "small_squares": len(s),
            "small_only_under_10kw": int((s["top_mw"] < 0.01).sum()),
            "small_mw": round(float(s["mw"].sum()), 1),
            "small_share": round(float(s["mw"].sum() / c["mw"].sum()), 4),
        }
    return cells[cells["mw"] >= min_mw].reset_index(drop=True), stats


def plant_cells(geoms: list[dict]) -> tuple[pd.DataFrame, dict]:
    aneel.download_siga()
    p = aneel.operating_plants(tuple(SIGA_KINDS))
    no_coords = {"plants": int(p.attrs.get("dropped", 0)), "mw": p.attrs.get("dropped_mw", 0.0)}
    p["kind"] = p["type"].map(SIGA_KINDS)
    ok = inside_brazil(p["lon"].to_numpy(), p["lat"].to_numpy(), geoms)
    cells, small = drawn_squares(bin_plants(p[ok]))
    tiny = p.loc[ok & (p["kind"] == "solar") & (p["mw"] < 0.01), "uf"]
    stats = {
        "without_coordinates": no_coords,
        "plants": {k: int(v) for k, v in p.loc[ok, "kind"].value_counts().items()},
        "mw": {k: round(float(v), 1) for k, v in p.loc[ok].groupby("kind")["mw"].sum().items()},
        "dropped_outside_brazil": int((~ok).sum()),
        "dropped_mw": round(float(p.loc[~ok, "mw"].sum()), 1),
        "min_square_mw": C.MIN_SQUARE_MW,
        "small_squares": small,
        "solar_under_10kw": {
            "plants": len(tiny),
            "top_state": tiny.mode().iat[0] if len(tiny) else None,
            "top_state_plants": int(tiny.value_counts().iat[0]) if len(tiny) else 0,
        },
    }
    return cells, stats


# ------------------------------------------------------------------ build
def build() -> dict:
    checks = {}
    for y, m in CHECK_MONTHS:
        checks[f"{y}-{m:02d}"] = check_month(area_load(y, m))
    latest = checks[f"{CHECK_MONTHS[-1][0]}-{CHECK_MONTHS[-1][1]:02d}"]
    bad = {r: v for r, v in latest["regions"].items() if not v["ok"]}
    if bad:
        raise ValueError(f"ONS load areas do not add up to their regions: {bad}")

    st_reg = state_regions()
    official = official_regions()
    if official["state_region"] != st_reg:
        diff = {
            uf: (official["state_region"].get(uf), st_reg.get(uf))
            for uf in set(official["state_region"]) | set(st_reg)
            if official["state_region"].get(uf) != st_reg.get(uf)
        }
        raise ValueError(f"ONS interruptions and load areas disagree (official, areas): {diff}")

    j_reg, j_area, (j_y, j_m) = JOIN_CHECK
    codes = [REGION_CODE[j_reg], *REGION_AREAS[j_reg], LOSSES[j_reg]]
    t = join_time(area_load(j_y, j_m, codes=codes), j_reg, j_area)
    if t is None:
        raise ValueError(f"no half-hour in {j_y}-{j_m:02d} when {j_area} joins {j_reg}'s load")
    local = t.tz_convert("America/Sao_Paulo")
    joined = {
        "region": j_reg,
        "area": j_area,
        "month_checked": f"{j_y}-{j_m:02d}",
        "half_hour_end_utc": t.isoformat(),
        "half_hour_end_local": local.isoformat(),
        "date_local": str(local.date()),
    }

    pop = population()
    if set(st_reg) != set(pop["states"]):
        raise ValueError(f"states without a region: {sorted(set(pop['states']) - set(st_reg))}")
    cap, to_plants = capacity()
    gj = states_geojson()
    by_uf = {ft["properties"]["postal"]: ft for ft in gj["features"]}
    if set(by_uf) != set(st_reg):
        raise ValueError(f"outline states differ: {sorted(set(by_uf) ^ set(st_reg))}")

    regions = {}
    for reg in REGION_AREAS:
        ufs = sorted(u for u, r in st_reg.items() if r == reg)
        geoms = [by_uf[u]["geometry"] for u in ufs]
        p = sum(pop["states"][u] for u in ufs)
        regions[reg] = {
            "name": NAMES[reg],
            "states": ufs,
            "state_names": sorted(by_uf[u]["properties"]["name"] for u in ufs),
            "population": p,
            "population_share": round(p / pop["brazil"], 4),
            "capacity_mw": cap.get(reg, {}),
            "centroid": [round(c, 3) for c in centroid(geoms)],
            "area_km2": round(area_km2(geoms), -3),
        }
    land = sum(r["area_km2"] for r in regions.values())
    for r in regions.values():
        r["area_share"] = round(r["area_km2"] / land, 4)

    states_out = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "uf": u,
                    "name": ft["properties"]["name"],
                    "region": st_reg[u],
                    "population": pop["states"][u],
                },
                "geometry": _round_geom(ft["geometry"]),
            }
            for u, ft in sorted(by_uf.items())
        ],
    }
    cells, pstats = plant_cells([ft["geometry"] for ft in gj["features"]])
    u10 = pstats["solar_under_10kw"]
    u10["top_state_name"] = by_uf[u10["top_state"]]["properties"]["name"] if u10["top_state"] else None

    out = {
        "regions": regions,
        "state_region": st_reg,
        "official_pairing": {k: v for k, v in official.items() if k != "state_region"} | {"matches": True},
        "area_check": checks,
        "joined": joined,
        "tocantins_plants": to_plants,
        "population_brazil": pop["brazil"],
        "plants": {**pstats, "cell_deg": CELL_DEG},
        "sources": {
            "regions": "ONS, Interrupção de Carga (CC BY 4.0): state and region on every record",
            "areas": "ONS, Carga de Energia Verificada (CC BY 4.0), months "
            + ", ".join([*checks, f"{j_y}-{j_m:02d} ({j_area} joins {j_reg})"]),
            "population": "IBGE, Censo Demográfico 2022, aggregate 4709, variable 93",
            "capacity": "ONS, Capacidade Instalada de Geração (CC BY 4.0), units in commercial operation",
            "plants": "ANEEL SIGA (ODbL), plants in operation",
            "outlines": "Natural Earth 1:50m admin-1 and populated places (public domain)",
        },
    }
    OUT_JSON.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    OUT_STATES.write_text(json.dumps(states_out, separators=(",", ":"), ensure_ascii=False))
    cells.round({"lat": 3, "lon": 3, "mw": 1, "top_mw": 1}).to_csv(OUT_PLANTS, index=False)
    OUT_CITIES.write_text(json.dumps(cities(), ensure_ascii=False, indent=1))
    log.info(
        "geo: regions %s; plant cells %d; dropped %d plants outside Brazil",
        {r: v["states"] for r, v in regions.items()},
        len(cells),
        pstats["dropped_outside_brazil"],
    )
    return out


def _round_geom(g: dict, nd: int = 4) -> dict:
    def rr(ring):
        return [[round(x, nd), round(y, nd)] for x, y in ring]

    if g["type"] == "Polygon":
        return {"type": "Polygon", "coordinates": [rr(r) for r in g["coordinates"]]}
    return {"type": "MultiPolygon", "coordinates": [[rr(r) for r in poly] for poly in g["coordinates"]]}
