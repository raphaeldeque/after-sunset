# Validation

Pipeline run: 2026-12-14 13:37 UTC.

## Ember's published numbers

| Check | Window | Hours | Basis | Ours (%) | Ember (%) |
|---|---|---|---|---|---|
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

| Check | Window | Hours | Basis | Ours (GW) | Ember (GW) | Ember's figure |
|---|---|---|---|---|---|---|
| Ember: India fossil generation, average day (GW) | H1 2023 | 13:00-13:59 | coal and lignite plus gas, NLDC SCADA, hourly medians | 134.2 | 135.0 | stated |
| Ember: India fossil generation, average day (GW) | H1 2023 | 17:00-06:59 | coal and lignite plus gas, NLDC SCADA, hourly medians | 145.7 | 146.0 | derived: 168 GW (H1 2026) minus 22 GW |

## Two ways (pandas vs duckdb SQL)

| Number | pandas | duckdb SQL | Match |
|---|---|---|---|
| CA h1_2026 battery share, hours 19, 20 | 0.261822 | 0.261822 | yes |
| BR h1_2026 hydro share, hours 19, 20 | 0.763421 | 0.763421 | yes |
| DE h1_2026 solar share, hours 11, 12, 13 | 0.515066 | 0.515066 | yes |
| BR h1_2026 mean duck depth (MW) | 40075.527 | 40075.527 | yes |
| CA h1_2026 mean duck depth (MW) | 24049.663 | 24049.663 | yes |
| DE h1_2026 mean duck depth (MW) | 30212.85 | 30212.85 | yes |
| IN h1_2023 mean duck depth (MW) | 32594.738 | 32594.738 | yes |

## eia_vs_caiso

```json
{
 "hours": 13101,
 "solar_corr_lag-1h": 0.9298,
 "solar_corr_lag+0h": 0.9991,
 "solar_corr_lag+1h": 0.9427,
 "by_source": {
  "solar": {
   "eia_over_caiso_mean": 0.884,
   "corr": 0.9991
  },
  "wind": {
   "eia_over_caiso_mean": 0.793,
   "corr": 0.9772
  },
  "gas": {
   "eia_over_caiso_mean": 1.011,
   "corr": 0.9878
  },
  "hydro": {
   "eia_over_caiso_mean": 1.0,
   "corr": 0.9992
  },
  "nuclear": {
   "eia_over_caiso_mean": 1.0,
   "corr": 1.0
  }
 },
 "eia_other_vs_caiso_battery_corr": 0.9984,
 "eia_other_minus_caiso_battery_median_mw": 1.2,
 "eia_battery_column_nonempty_hours": 0,
 "demand_excl_charging_vs_caiso_demand": {
  "median_diff_mw": -563.0,
  "corr": 0.9677
 },
 "reported_demand_gap_fit": {
  "what": "EIA reported demand - CAISO demand = a + b * battery charging",
  "intercept_mw": 419.0,
  "slope_per_mw_charging": 0.95,
  "r2": 0.93,
  "n": 13101
 },
 "eia_reported_demand_minus_ng_plus_ti": {
  "median_mw": 722.0,
  "p95_abs_mw": 8078.0
 },
 "gas_eia_minus_caiso": {
  "from 2023-01-01 to before 2023-07-01": {
   "mean_mw": -0.0,
   "night_0_5h_mw": 0.0,
   "midday_10_14h_mw": -7.0
  },
  "from 2025-12-01 to before 2025-12-16": {
   "mean_mw": 2590.0,
   "night_0_5h_mw": 857.0,
   "midday_10_14h_mw": 7219.0
  },
  "from 2025-12-16 to before 2026-12-01": {
   "mean_mw": 6.0,
   "night_0_5h_mw": -1.0,
   "midday_10_14h_mw": 14.0
  }
 },
 "headlines_by_source": {
  "h1_2023": {
   "battery_share_7_9pm": {
    "caiso_files": 0.0716,
    "eia_930": 0.0667
   },
   "duck_depth_mw": {
    "caiso_files": 18014.0,
    "eia_930": 14439.0
   },
   "evening_ramp_3h_mw": {
    "caiso_files": 14052.0,
    "eia_930": 11738.0
   }
  },
  "h1_2026": {
   "battery_share_7_9pm": {
    "caiso_files": 0.2732,
    "eia_930": 0.2618
   },
   "duck_depth_mw": {
    "caiso_files": 25518.0,
    "eia_930": 24050.0
   },
   "evening_ramp_3h_mw": {
    "caiso_files": 19533.0,
    "eia_930": 18246.0
   }
  }
 }
}
```

## caiso_battery_record

```json
{
 "day": "2026-07-09",
 "max_battery_mw_5min": 12994.0,
 "at_local": "20:20",
 "share_of_demand_pct": 36.5,
 "reported": "12,990 MW at 8:20pm, 36.3% of demand (SEIA, citing CAISO)"
}
```

## ons_vs_ember

```json
{
 "hydro before 29 Apr 2023": {
  "months": 3,
  "median_ratio_ons_to_ember": 1.0,
  "min": 1.0,
  "max": 1.0
 },
 "hydro from May 2023": {
  "months": 42,
  "median_ratio_ons_to_ember": 1.0,
  "min": 0.999,
  "max": 1.001
 },
 "wind before 29 Apr 2023": {
  "months": 3,
  "median_ratio_ons_to_ember": 1.02,
  "min": 1.017,
  "max": 1.022
 },
 "wind from May 2023": {
  "months": 42,
  "median_ratio_ons_to_ember": 1.012,
  "min": 0.944,
  "max": 1.021
 },
 "solar before 29 Apr 2023": {
  "months": 3,
  "median_ratio_ons_to_ember": 0.416,
  "min": 0.414,
  "max": 0.422
 },
 "solar from May 2023": {
  "months": 42,
  "median_ratio_ons_to_ember": 0.972,
  "min": 0.796,
  "max": 1.05
 },
 "thermal_mixed before 29 Apr 2023": {
  "months": 3,
  "median_ratio_ons_to_ember": 0.825,
  "min": 0.775,
  "max": 0.828
 },
 "thermal_mixed from May 2023": {
  "months": 42,
  "median_ratio_ons_to_ember": 1.037,
  "min": 0.819,
  "max": 1.234
 }
}
```

## ec_vs_smard

```json
{
 "solar": {
  "best_lag_h": 0,
  "corr": 1.0,
  "ratio_energy_charts_to_smard": 0.999,
  "hours": 4535
 },
 "wind": {
  "best_lag_h": 0,
  "corr": 0.9998,
  "ratio_energy_charts_to_smard": 0.997,
  "hours": 4535
 },
 "demand": {
  "best_lag_h": 0,
  "corr": 1.0,
  "ratio_energy_charts_to_smard": 1.0,
  "hours": 4535
 }
}
```

## ons_hour_convention

```json
{
 "NE": {
  "hour-start": 0.962,
  "hour-end": 0.914
 },
 "SE": {
  "hour-start": 0.981,
  "hour-end": 0.929
 }
}
```

## closure

```json
{
 "BR": {
  "p5_pct": -0.0,
  "median_pct": 0.0,
  "p95_pct": 0.01
 },
 "CA": {
  "p5_pct": -0.01,
  "median_pct": 0.0,
  "p95_pct": 0.01
 },
 "DE": {
  "p5_pct": -1.23,
  "median_pct": 5.43,
  "p95_pct": 9.76
 },
 "IN": {
  "p5_pct": -2.19,
  "median_pct": -1.05,
  "p95_pct": -0.08
 }
}
```
