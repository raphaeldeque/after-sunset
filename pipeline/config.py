"""Paths, analysis windows, grid definitions and source URLs. One place to change them."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RAW = DATA / "raw"
MANUAL = DATA / "manual"
PROCESSED = DATA / "processed"
MANIFEST = DATA / "manifest.csv"
LOGS = ROOT / "logs"

for _p in (RAW, MANUAL, PROCESSED, LOGS):
    _p.mkdir(parents=True, exist_ok=True)

USER_AGENT = "after-sunset/0.1 (open-data project; https://github.com)"


@dataclass(frozen=True)
class Window:
    key: str
    label: str
    start: date  # inclusive
    end: date  # inclusive


# H1 windows match Ember's Aug 2026 report; LAST12 is the latest 12 complete months.
H1_2023 = Window("h1_2023", "Jan-Jun 2023", date(2023, 1, 1), date(2023, 6, 30))
H1_2024 = Window("h1_2024", "Jan-Jun 2024", date(2024, 1, 1), date(2024, 6, 30))
H1_2025 = Window("h1_2025", "Jan-Jun 2025", date(2025, 1, 1), date(2025, 6, 30))
H1_2026 = Window("h1_2026", "Jan-Jun 2026", date(2026, 1, 1), date(2026, 6, 30))
LAST12 = Window("last12", "Dec 2025-Nov 2026", date(2025, 12, 1), date(2026, 11, 30))
# Longer window for the Brazil weather analysis (more days, both seasons twice).
WEATHER = Window("weather", "Jan 2025-Nov 2026", date(2025, 1, 1), date(2026, 11, 30))
# 2024 and 2025 are only used to show year-by-year change (the same six months each year).
WINDOWS = {w.key: w for w in (H1_2023, H1_2024, H1_2025, H1_2026, LAST12)}

# Plant dots on both maps (the region map and the satellite images): a square is drawn only if its
# plants add up to at least this. Smaller squares hold under 1% of each kind's capacity but, for solar,
# three quarters of the squares: ANEEL's register lists about 16,000 systems of about 1 kW.
MIN_SQUARE_MW = 5.0

# Local-date ranges (inclusive) dropped for one grid at the harmonise step, and why.
# California: EIA-930's CISO series run about one hour late against the sun from at least
# January 2024 (the first month we hold after June 2023) to 2 Dec 2025, and count a midday
# block as natural gas up to 15 Dec 2025 (DATA_ISSUES.md, issue 18).
EXCLUDED = {
    "CA": ((date(2024, 1, 1), date(2025, 12, 15), "DATA_ISSUES.md issue 18"),),
}


@dataclass(frozen=True)
class Grid:
    key: str
    name: str
    tz: str
    # Solar-fleet-weighted reference point (lat, lon) used for sunset times.
    # Set from the location of utility solar capacity; see METHODS.md.
    sun_lat: float
    sun_lon: float


GRIDS = {
    # Brazil: bulk of utility PV is in northern Minas Gerais, Bahia, Piaui, Ceara, RN.
    # Replaced at run time by the ANEEL-capacity-weighted centroid when available.
    "BR": Grid("BR", "Brazil (national grid, SIN)", "America/Sao_Paulo", -12.5, -42.5),
    # California ISO: most utility PV in the Central Valley and Mojave.
    "CA": Grid("CA", "California (CAISO)", "America/Los_Angeles", 35.3, -118.6),
    # Germany: PV spread nationally, weighted to the south.
    "DE": Grid("DE", "Germany", "Europe/Berlin", 50.3, 10.4),
    # India: utility PV concentrated in Rajasthan, Gujarat, Karnataka, Andhra Pradesh.
    "IN": Grid("IN", "India", "Asia/Kolkata", 22.0, 75.5),
}

# Common supply categories used across grids (storage and imports are net, + = supply).
CATEGORIES = [
    "nuclear",
    "coal",
    "gas",
    "oil",
    "thermal_mixed",
    "bio_other",
    "hydro",
    "wind",
    "solar",
    "pumped_storage",
    "battery",
    "imports_net",
    "other",
]

# --- Source URLs -------------------------------------------------------------------------
ONS_S3 = "https://ons-aws-prod-opendata.s3.amazonaws.com/dataset"
ONS_BALANCO = ONS_S3 + "/balanco_energia_subsistema_ho/BALANCO_ENERGIA_SUBSISTEMA_{year}.parquet"
ONS_CARGA_API = "https://apicarga.ons.org.br/prd/cargaverificada"
ONS_EAR = ONS_S3 + "/ear_subsistema_di/EAR_DIARIO_SUBSISTEMA_{year}.parquet"  # stored energy, daily
ONS_CARGA_AREAS = ["N", "NE", "SECO", "S"]  # "SIN" carries no MMGD estimate; sum subsystems
# Curtailment ("constrained-off") of the wind and solar plants ONS dispatches, half-hourly, CC-BY.
ONS_COFF = {
    "solar": ONS_S3 + "/restricao_coff_fotovoltaica_tm/RESTRICAO_COFF_FOTOVOLTAICA_{y}_{m:02d}.parquet",
    "wind": ONS_S3 + "/restricao_coff_eolica_tm/RESTRICAO_COFF_EOLICA_{y}_{m:02d}.parquet",
}
COFF_START = date(2024, 4, 1)  # first month of the solar files (wind files start in Oct 2021)
# Plant-level solar detail: one month, to check where the reference output comes from.
ONS_COFF_DETAIL = (
    ONS_S3 + "/restricao_coff_fotovoltaica_detail_tm/RESTRICAO_COFF_FOTOVOLTAICA_DETAIL_{y}_{m:02d}.parquet"
)
COFF_DETAIL_MONTH = date(2026, 6, 1)

CAISO_HISTORY = "https://www.caiso.com/outlook/history/{ymd}/{kind}.csv"
EIA930_BULK = "https://www.eia.gov/electricity/gridmonitor/sixMonthFiles/EIA930_BALANCE_{y}_{half}.csv"

ENERGY_CHARTS = "https://api.energy-charts.info/{endpoint}"
SMARD = "https://www.smard.de/app/chart_data/{fid}/{region}/{fid}_{region}_{res}_{ts}.json"
SMARD_INDEX = "https://www.smard.de/app/chart_data/{fid}/{region}/index_{res}.json"

EMBER_MONTHLY = (
    "https://files.ember-energy.org/public-downloads/generation/outputs/release_generation_monthly_global.csv"
)

INPE_STAC = "https://data.inpe.br/bdc/stac/v1"
GL_COLLECTION = "GOES-GL-DSWRF-Daily-1"
CMI_COLLECTION = "GOES19-L2-CMI-1"

ANEEL_CKAN = "https://dadosabertos.aneel.gov.br/api/3/action/package_show?id={pkg}"

# Ember Aug 2026 report numbers we try to reproduce (see validate.py and METHODS.md).
EMBER_TARGETS = {
    "ca_solar_batt_share_7_9pm_h1_2026": {"value": 0.25, "op": ">", "text": "more than a quarter"},
    "ca_solar_batt_share_7_9pm_h1_2023": {"value": 0.068, "op": "~", "text": "6.8%"},
    "de_solar_share_noon_h1_2026": {"value": 0.55, "op": "~", "text": "55% at noon"},
    "in_fossil_1pm_h1_2026_gw": {"value": 125, "op": "~", "text": "125 GW at 1pm"},
    "in_fossil_7pm_h1_2026_gw": {"value": 174, "op": "~", "text": "174 GW at 7pm"},
    "in_fossil_5pm_7am_h1_2026_gw": {"value": 168, "op": "~", "text": "168 GW mean, 5pm-7am"},
}
EMBER_REPORT_URL = "https://ember-energy.org/latest-insights/batteries-have-unlocked-the-era-of-anytime-solar"
