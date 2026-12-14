# Run report

Written 2026-12-14 15:39 UTC by `python -m pipeline run`. Code version: 1675d8b India measured hourly; Brazil by region, with a map of the four grid regions (plus uncommitted changes).

## Stages

| Stage | Status | Started (UTC) | Seconds | Free RAM at start (GB) | Lowest free RAM (GB) |
|---|---|---|---:|---:|---:|
| harmonise | ok | 2026-12-14T13:37:12+00:00 | 4.1 | 13.21 | 13.21 |
| metrics | ok | 2026-12-14T13:37:16+00:00 | 5.0 | 12.88 | 12.88 |
| validate | ok | 2026-12-14T13:37:22+00:00 | 14.2 | 12.88 | 12.88 |
| report | ok | 2026-12-14T15:39:41+00:00 | 0.0 | 12.7 | 12.7 |
| ingest | ok | 2026-12-14T13:36:40+00:00 | 31.9 | 13.57 | 13.57 |
| imagery | ok | 2026-12-14T01:21:44+00:00 | 17.5 | 13.83 | 13.78 |
| weather | ok | 2026-12-14T00:47:05+00:00 | 84.0 | 14.11 | 14.07 |
| regions | ok | 2026-12-14T13:37:21+00:00 | 1.1 | 13.07 | 13.07 |
| geo | ok | 2026-12-14T15:19:48+00:00 | 7.0 | 12.95 | 12.93 |
| seasons | ok | 2026-12-14T15:26:16+00:00 | 1.3 | 12.76 | 12.74 |
| context | ok | 2026-12-14T15:35:47+00:00 | 0.6 | 12.67 | 12.67 |

## Headline numbers

| Grid | Window | Days | Mean demand (GW) | Evening climb (GW, % of demand) | Steepest 3 h (GW) |
|---|---|---:|---:|---:|---:|
| BR | Jan-Jun 2023 | 181 | 71.4 | 20.8 (30%) | 13.1 |
| BR | Jan-Jun 2026 | 181 | 81.0 | 40.1 (50%) | 27.0 |
| BR | Last 12 months | 365 | 81.5 | 39.1 (48%) | 27.5 |
| CA | Jan-Jun 2023 | 181 | 22.7 | 14.4 (64%) | 11.7 |
| CA | Jan-Jun 2026 | 181 | 21.5 | 24.0 (112%) | 18.2 |
| CA | Last 12 months | 350 | 23.8 | 24.6 (105%) | 18.0 |
| DE | Jan-Jun 2023 | 181 | 52.8 | 17.9 (35%) | 13.6 |
| DE | Jan-Jun 2026 | 181 | 54.4 | 30.2 (59%) | 22.5 |
| DE | Last 12 months | 365 | 53.7 | 28.9 (57%) | 21.6 |
| IN | Jan-Jun 2023 | 181 | 180.4 | 32.6 (18%) | 20.7 |

## Checks against Ember and other sources

| Check | Window | Hours | Basis | Ours (%) | Ember (%) |
|---|---|---|---|---:|---:|
| Ember: California solar + batteries, share of 7-9pm | H1 2023 | 18:00-19:59 | EIA-930: demand excl. charging (net generation - interchange) | 11.3 | 6.8 |
| Ember: California solar + batteries, share of 7-9pm | H1 2023 | 18:00-19:59 | EIA-930: demand as reported (incl. battery charging) | 11.4 | 6.8 |
| Ember: California solar + batteries, share of 7-9pm | H1 2023 | 19:00-20:59 | EIA-930: demand excl. charging (net generation - interchange) | 7.5 | 6.8 |
| Ember: California solar + batteries, share of 7-9pm | H1 2023 | 19:00-20:59 | EIA-930: demand as reported (incl. battery charging) | 7.3 | 6.8 |
| Ember: California solar + batteries, share of 7-9pm | H1 2023 | 20:00-21:59 | EIA-930: demand excl. charging (net generation - interchange) | 5.5 | 6.8 |
| Ember: California solar + batteries, share of 7-9pm | H1 2023 | 20:00-21:59 | EIA-930: demand as reported (incl. battery charging) | 5.3 | 6.8 |
| Ember: California solar + batteries, share of 7-9pm | H1 2026 | 18:00-19:59 | EIA-930: demand excl. charging (net generation - interchange) | 30.7 | > 25 |
| Ember: California solar + batteries, share of 7-9pm | H1 2026 | 18:00-19:59 | EIA-930: demand as reported (incl. battery charging) | 29.1 | > 25 |
| Ember: California solar + batteries, share of 7-9pm | H1 2026 | 19:00-20:59 | EIA-930: demand excl. charging (net generation - interchange) | 27.5 | > 25 |
| Ember: California solar + batteries, share of 7-9pm | H1 2026 | 19:00-20:59 | EIA-930: demand as reported (incl. battery charging) | 26.4 | > 25 |
| Ember: California solar + batteries, share of 7-9pm | H1 2026 | 20:00-21:59 | EIA-930: demand excl. charging (net generation - interchange) | 24.9 | > 25 |
| Ember: California solar + batteries, share of 7-9pm | H1 2026 | 20:00-21:59 | EIA-930: demand as reported (incl. battery charging) | 24.0 | > 25 |
| Ember: California solar + batteries, share of 7-9pm | H1 2023 | 19:00-20:59 | CAISO files (cross-check): CAISO demand | 8.2 | 6.8 |
| Ember: California solar + batteries, share of 7-9pm | H1 2023 | 19:00-20:59 | CAISO files (cross-check): total supply | 7.9 | 6.8 |
| Ember: California solar + batteries, share of 7-9pm | H1 2023 | 19:00-20:59 | CAISO files (cross-check): local generation | 9.4 | 6.8 |
| Ember: California solar + batteries, share of 7-9pm | H1 2026 | 19:00-20:59 | CAISO files (cross-check): CAISO demand | 28.8 | > 25 |
| Ember: California solar + batteries, share of 7-9pm | H1 2026 | 19:00-20:59 | CAISO files (cross-check): total supply | 28.4 | > 25 |
| Ember: California solar + batteries, share of 7-9pm | H1 2026 | 19:00-20:59 | CAISO files (cross-check): local generation | 34.8 | > 25 |
| Ember: Germany solar share at noon | H1 2026 | 12:00-12:59 | public load, mean of daily shares | 56.4 | 55.0 |
| Ember: Germany solar share at noon | H1 2026 | 12:00-12:59 | public load | 52.6 | 55.0 |
| Ember: Germany solar share at noon | H1 2026 | 12:00-12:59 | public generation | 47.3 | 55.0 |
| Ember: Germany solar share at noon | H1 2026 | 12:00-12:59 | total load incl. self-consumption (total solar) | 60.0 | 55.0 |
| Ember: Germany solar share at noon | H1 2026 | 11:00-13:59 | public load, mean of daily shares | 55.3 | 55.0 |
| Ember: Germany solar share at noon | H1 2026 | 11:00-13:59 | public load | 51.5 | 55.0 |
| Ember: Germany solar share at noon | H1 2026 | 11:00-13:59 | public generation | 46.6 | 55.0 |
| Ember: Germany solar share at noon | H1 2026 | 11:00-13:59 | total load incl. self-consumption (total solar) | 58.6 | 55.0 |

Computed two ways (pandas and DuckDB SQL): 7 of 7 match.
California battery record, 2026-07-09: 12,994 MW at 20:20 (reported: 12,990 MW at 8:20pm, 36.3% of demand (SEIA, citing CAISO)).

## Downloads

2348 download records, 7.65 GB in total.
By status: 200 2005, backfill 343.

## Tests

Last saved test run: `78 passed, 6 warnings in 1.13s`

## Output files

| File | Size (kB) | Modified (UTC) |
|---|---:|---|
| br_geo.json | 6 | 2026-12-14 15:19 |
| br_map_cities.json | 0 | 2026-12-14 15:19 |
| br_monthly.csv | 4 | 2026-12-14 15:26 |
| br_monthly.json | 2 | 2026-12-14 15:26 |
| br_plants_cells.csv | 46 | 2026-12-14 15:19 |
| br_pv_rooftop.parquet | 195 | 2026-12-14 00:47 |
| br_pv_utility.parquet | 595 | 2026-12-14 00:47 |
| br_regions.json | 23 | 2026-12-14 13:37 |
| br_rooftop_est.parquet | 1,017 | 2026-12-14 13:37 |
| br_states.geojson | 113 | 2026-12-14 15:19 |
| ca_side.parquet | 328 | 2026-12-14 13:37 |
| case_days.json | 1 | 2026-12-14 01:22 |
| closure.csv | 1 | 2026-12-14 13:37 |
| context.json | 1 | 2026-12-14 15:35 |
| de_side.parquet | 450 | 2026-12-14 13:37 |
| emission_factors.json | 1 | 2026-12-10 19:24 |
| emission_factors_provenance.json | 1 | 2026-12-10 19:24 |
| gl_monthly_maps.npz | 9,954 | 2026-12-14 00:48 |
| harmonise_notes.json | 0 | 2026-12-14 13:37 |
| hourly.parquet | 5,192 | 2026-12-14 13:37 |
| ibge_municipality_centroids.csv | 260 | 2026-12-10 19:56 |
| in_hourly.parquet | 665 | 2026-12-14 13:37 |
| in_quality.json | 5 | 2026-12-14 13:37 |
| india_access_status.json | 0 | 2026-12-14 13:36 |
| summary.json | 43 | 2026-12-14 13:37 |
| validation.json | 17 | 2026-12-14 13:37 |
| validation.md | 9 | 2026-12-14 13:37 |
| weather_daily.parquet | 153 | 2026-12-14 00:48 |
| weather_summary.json | 2 | 2026-12-14 00:48 |
