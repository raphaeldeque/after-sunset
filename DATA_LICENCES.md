# Data sources and licences

The code is MIT (see `LICENSE`). The data we publish (`data/processed/` and the site's downloads) is derived from the sources below. Each keeps its own terms, and every derived file names its source. Licences were checked on 10 Dec 2026 in the publishers' own metadata where possible.

| Source | What we use | Licence (as published) | Where we checked | Redistributed here? |
|---|---|---|---|---|
| ONS, Brazil: hourly energy balance by subsystem | Brazil demand and supply by source | Creative Commons Attribution (`cc-by`) | Open data catalogue metadata, dataset `balanco-energia-subsistema` (dados.ons.org.br) | Yes, hourly, with attribution |
| ONS, Brazil: verified load API | Estimate of rooftop and small-scale solar (MMGD); load by area (May 2023 and May 2026, and the North in September 2025) to check which states belong to which region | Creative Commons Attribution (`cc-by`) | Catalogue metadata, dataset `carga-energia-verificada` | Yes, hourly, with attribution |
| ONS, Brazil: load interruptions (`interrupcao_carga`) | The region ONS gives each state (state and region on every record) | Creative Commons Attribution (`cc-by`) | Catalogue metadata, dataset `interrupcao_carga` (14 Dec 2026) | No: only the 27 state-region pairs |
| ONS, Brazil: daily stored energy by subsystem (`ear-diario-por-subsistema`) | Energy stored in reservoirs, whole grid, by month | Creative Commons Attribution (`cc-by`) | Catalogue metadata, dataset `ear-diario-por-subsistema` (14 Dec 2026) | Yes: monthly percentages in `br_monthly.csv` |
| ONS, Brazil: installed generation capacity (`capacidade-geracao`) | Capacity in commercial operation by region and type, for the region map | Creative Commons Attribution (`cc-by`) | Catalogue metadata, dataset `capacidade-geracao` (14 Dec 2026) | Yes, totals by region and type |
| ONS, Brazil: curtailment of wind and solar plants (`restricao_coff_fotovoltaica`, `restricao_coff_eolica_usi`; one month of `restricao_coff_fotovoltaica_detail`) | What the large wind and solar plants produced, what they could have produced, and why ONS limited them, half-hourly; the detail file for one check of June 2026 | Creative Commons Attribution (`cc-by`) | Catalogue metadata, the three datasets (14 Dec 2026) | Yes: hourly totals by region and source in `br_curtailment_hourly.parquet`; no plant-level rows |
| ANEEL, Brazil: SIGA generation register | Utility solar plants: location and capacity; hydro, wind and solar plants summed in half-degree squares for the region map | Open Data Commons Open Database License (ODbL) | Catalogue metadata, dataset `siga-sistema-de-informacoes-de-geracao-da-aneel` (dadosabertos.aneel.gov.br) | Yes: `br_pv_utility.parquet` (place, state, capacity and start date; no plant names) and `br_plants_cells.csv` (squares of 5 MW or more), under ODbL |
| ANEEL, Brazil: distributed generation register | Rooftop solar capacity by municipality | ODbL | Catalogue metadata, dataset `relacao-de-empreendimentos-de-geracao-distribuida` | Yes, aggregated by municipality, under ODbL. The register holds personal data (owner names, CPF/CNPJ, postcodes); we never read those columns |
| IBGE, Brazil: municipal and state boundaries | Municipality centroids; state outlines on maps | See note 1 | IBGE | No (outlines drawn on images only) |
| IBGE, Brazil: 2022 census population by state (aggregate 4709, variable 93) and list of states | Share of Brazil's people in each grid region | See note 1 | IBGE statistics API (servicodados.ibge.gov.br) | Totals by region and state, credited (figures, not files) |
| Natural Earth: 1:50m states and provinces; populated places | State outlines and nine city positions on the region map | Public domain ("No permission is needed to use Natural Earth") | naturalearthdata.com terms of use (14 Dec 2026) | Yes: `br_states.geojson`, Brazil's states, simplified |
| INPE: GL1.2 daily surface solar irradiance (`GOES-GL-DSWRF-Daily-1`) | Daily sunlight over Brazil's solar fleet | CC BY 4.0 | STAC collection metadata (data.inpe.br/bdc/stac/v1) | Daily fleet averages only |
| INPE: GOES-19 ABI cloud and moisture imagery (`GOES19-L2-CMI-1`) | Visible images of two sunsets | Public domain (link to NOAA NESDIS policy) | STAC collection metadata | Yes, as rendered images |
| EIA-930, United States | California ISO area (CISO), hourly | US government work, public domain | EIA "Copyrights and Reuse" | Yes, hourly |
| CAISO, California | Five-minute "Today's Outlook" files, used to cross-check EIA-930 | Website terms of use restrict copying and republishing | caiso.com legal page (full text would not load for us) | **No.** Only summary statistics of the cross-check appear (correlations, one record value) |
| Energy-Charts (Fraunhofer ISE), Germany | `public_power` and `total_power`, 15-minute | CC BY 4.0, attribution "energy-charts.info" | API documentation (api.energy-charts.info) | Yes, hourly, with attribution |
| SMARD (Bundesnetzagentur), Germany | Cross-check of Energy-Charts | CC BY 4.0, attribution "Bundesnetzagentur \| SMARD.de" | smard.de data use page | No (cross-check only) |
| Mendeley Data deposit of Grid-India's control-room (NLDC SCADA) readings: Mukherjee, Kalita and Kumar (2025), doi:10.17632/y58jknpgs8.2 | India demand and generation by source, Jan-Jun 2023; demand, wind and solar to 24 Jun 2025 | CC BY 4.0 (the deposit's licence; Mendeley notes that third-party content may need further permission) | Mendeley Data public API, dataset metadata (14 Dec 2026) | Yes, hourly, with attribution |
| Ember: monthly electricity data | Monthly generation and emissions | CC BY 4.0 | Ember Electricity Data Explorer page | Emission factors derived from it |
| Ember: report "Batteries have unlocked the era of anytime solar" (12 Aug 2026) | Published figures we check against and quote | CC BY-SA 4.0 | The report PDF's licence page | No: figures quoted and credited, nothing adapted |

Notes

1. IBGE boundaries are used only to draw outlines on the satellite images and compute centroids; no IBGE file is redistributed. IBGE's terms page refused our request (HTTP 403) and its readme PDF timed out on 14 Dec 2026, so the terms are still unconfirmed. For that reason the region map draws Natural Earth's public-domain outlines, not IBGE's. The census figures are cited with their source.
2. The ONS catalogue says "Creative Commons Attribution" without a version number. We credit ONS and link the dataset.
3. ODbL is share-alike for databases: the two ANEEL-derived files are offered under ODbL, and charts made from them credit ANEEL.
4. Energy-Charts asks for at most 2 API requests per minute per endpoint. The pipeline waits 31 seconds between requests.

## How to credit

- Brazil: "Data: ONS (CC BY); ANEEL (ODbL); INPE (CC BY 4.0)."
- California: "Data: U.S. Energy Information Administration, EIA-930."
- Germany: "Data: energy-charts.info (Fraunhofer ISE), CC BY 4.0."
- India: "Data: Grid-India control-room readings, deposited by Mukherjee, Kalita and Kumar (2025), Mendeley Data, doi:10.17632/y58jknpgs8.2, CC BY 4.0."
- Emission factors: "Ember (CC BY 4.0)." Figures quoted from Ember's August 2026 report: "Ember, CC BY-SA 4.0."
- This project's derived data: CC BY 4.0, except the ANEEL-derived files (ODbL).
