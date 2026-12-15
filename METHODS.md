# Methods

How the numbers on the site are made. Every definition below matches the code it names.

## 1. Data and time windows

| Grid | Hourly source | Resolution | Local time zone |
|---|---|---|---|
| Brazil (SIN) | ONS `balanco_energia_subsistema_ho`, national total | hourly | America/Sao_Paulo (no DST since 2019) |
| California (CISO) | EIA-930 hourly balancing-authority data | hourly | America/Los_Angeles |
| Germany | Energy-Charts `public_power` (Fraunhofer ISE), checked against SMARD | 15 min, averaged to hours | Europe/Berlin |
| India | Grid-India control-room (NLDC SCADA) readings deposited on Mendeley Data; Ember's published figures for 2026 | 10 s to Dec 2023 (hourly medians), hourly from Jan 2024 to 24 Jun 2025 | Asia/Kolkata (no DST) |

Windows (`pipeline/config.py`):

- **Jan-Jun 2023** and **Jan-Jun 2026**, to match Ember's August 2026 report.
- **Jan-Jun 2024** and **Jan-Jun 2025**, only to show the change year by year (the same six months each year). California has none: EIA-930's California data for January 2024 to 15 December 2025 fail our timing check, so the pipeline drops them (DATA_ISSUES.md, issue 18).
- **Last 12 months**: Dec 2025 to Nov 2026, for emissions by hour. For California it starts on 16 Dec 2025 (350 days), for the same reason.
- **Weather analysis**: Jan 2025 to Nov 2026 (682 days with complete data).
- **Every month, Brazil**: Jan 2023 to Nov 2026 (`pipeline/seasons.py`). The Jan-Jun windows keep the four grids on the same months, but in Brazil they are the months when the reservoirs fill. Each month averages its days' evening climb and the split by source, and adds the energy stored in ONS's reservoirs (EAR, whole grid: stored energy over the maximum, summed over the four subsystems). A month counts when the data runs to its last day. July to November is compared with January to June in every year, because December 2026 is not complete. On every day the climb equals the change in hydro, thermal and net imports plus a closure residual; the stage stops if any month's split misses the climb by more than 0.05 GW.

All series are stored in UTC and converted to local time per grid. A day counts only if it has at least 23 distinct local hours, so DST days stay in. Every download is listed in `data/manifest.csv` with its URL, size, SHA-256 and time.

## 2. Common categories

Each source is mapped to one set of categories (`pipeline/harmonise.py`): nuclear, coal, gas, oil, thermal (Brazil only, all fuels together), bio and other, hydro, wind, solar, pumped storage, battery, net imports, other. Storage and imports are net: positive means supply to the grid. Mappings that need judgement:

- **California.** Demand = net generation minus total interchange (EIA "NG − TI"). This excludes battery charging, the same basis as CAISO's demand. EIA's own demand field includes charging; it is kept in `ca_side.parquet`. Batteries are EIA's "Other" fuel. Pumped storage is added to hydro.
- **Brazil.** ONS reports thermal plants of every fuel as one total. Since 29 April 2023 ONS adds its estimate of rooftop solar to both load and solar (DATA_ISSUES.md, issue 1).
- **Germany.** Demand is Energy-Charts' public load. Net imports are Energy-Charts' cross-border trading series. Its sign is the one that closes the hourly balance (`best_sign`; ONS and Energy-Charts use opposite conventions). Pumped storage is generation minus pumping.

## 3. Metrics (`pipeline/metrics.py`)

- **Net load** = demand − solar − wind.
- **Evening climb** (duck depth) = highest net load between 16:00 and 23:59, minus lowest net load between 09:00 and 15:59, local time, on each day.
- **Steepest three hours** = the largest rise in net load from any hour between 12:00 and 20:00 to the hour three real hours later. The later hour is looked up by UTC time, not by row, so a missing hour can neither stretch nor hide a ramp.
- Both are also given as a share of that day's mean demand. Window values are means over complete days.
- **Ramp split** = change in each source's output between the hour of the midday low and the hour of the evening peak, on each day, then averaged. Demand change minus the sum of all source changes is the closure residual. This is accounting: it shows which sources changed, not why.
- **Evening mix** = mean output of each source at 19:00 to 20:59 local, divided by mean demand over the same hours (Ember's "7-9pm").
- **Midday mix** = the same for 11:00 to 13:59.
- **After-sunset mix** = the same for the first three whole hours after local sunset. Sunset comes from pvlib (SPA) at a point near each grid's solar fleet.
- **Typical day** = mean of each local hour over the window.

## 4. Emissions by hour (`pipeline/emissions.py`)

Life-cycle factors (g CO₂e/kWh) come from Ember's monthly data. We take the generation-weighted mean over the latest 12 months for each country and source. California uses the United States factors. Brazil's single thermal total uses Ember's Brazil coal, gas, other fossil and nuclear, weighted by generation; this is medium confidence. Hourly intensity = sum of (output × factor) over local generation, divided by local generation. Imports and storage are left out, because their emissions belong to wherever their power was made.

## 5. Weather and the evening climb, Brazil (`pipeline/weather.py`)

1. **Sunlight at the panels.** INPE's GL1.2 daily mean surface irradiance (0.04° grid), read where solar capacity is registered and weighted by capacity. Large plants: ANEEL SIGA coordinates, counted from their start date. Rooftop and small systems: ANEEL's distributed-generation register by municipality, placed at IBGE municipal centroids, with fixed weights (the register has no connection dates). Combined index: both, weighted by December 2026 capacity.
2. **Clear-sky index** = sunlight index ÷ clear-sky daily mean at the same places (pvlib, Ineichen model). It removes the seasons, so it measures clouds.
3. **Check 1.** Does the satellite see what the grid reports? Daily ONS solar output against the matching index, compared within each month. For the large plants, three series: balance solar minus the load API's rooftop estimate, the plants' output in ONS's curtailment files, and that output plus what ONS cut (section 11).
4. **Check 2.** Daily evening climb and steepest three hours against the clear-sky index. Ordinary least squares with month and weekday fixed effects. Standard errors are Newey-West (HAC, 7 lags), because neighbouring days are alike.
5. **Imagery days.** Weekdays from May 2025, holidays excluded. The two fleets often see different weather (within-month correlation of their daily clear-sky indices: 0.35), so a day counts as clear only if both were sunny (the lower of the two indices) and as cloudy only if both were cloudy (the higher of the two). In each month, the clearest and the cloudiest such day with complete imagery; the month with the widest gap between them wins. The index is a daily mean, while the loops show only 16:00 to 19:00.

These are associations across days, not causes.

## 6. Satellite imagery (`pipeline/imagery.py`)

GOES-19 ABI band 2 (red, 0.64 µm, 1 km), Level-2 Cloud and Moisture Imagery reflectance from INPE's STAC catalogue. Seven frames per day, from 19:00 to 22:00 UTC (16:00 to 19:00 Brasília time), about 30 minutes apart. A missing scan is replaced by the nearest scan within 10 minutes, and the frame is labelled with its real time. Frames are regridded to 0.05° by nearest neighbour, cropped to 34°S-2°N and 66°W-34°W (outside it: 0.6% of rooftop and small-scale capacity, under 0.1% of large plants). Amber dots: large solar plants (ANEEL SIGA) summed in 0.25° cells of at least 5 MW. Blue rings: rooftop and other small systems (ANEEL distributed-generation register, at municipal centroids) summed in 0.5° cells of at least 30 MW, which hold 81% of that capacity.

**Cloud over each fleet, in the frames.** The clear-sky index is a daily mean, so the frames are checked too. Band 2 CMI is a reflectance factor: Lambertian-equivalent albedo times the cosine of the solar zenith angle (the files' own `standard_name`). Dividing by that cosine (NOAA's general solar-position formulae, within 0.2° of pvlib at the points tested) gives albedo. Each fleet's capacity is summed on the same 0.05° grid (all plants and municipalities, not only the marker cells). For each frame we report the share of capacity with the sun higher than 15°, and the share of that capacity under bright cloud, at albedo thresholds of 0.3, 0.4 (the one quoted) and 0.5; no verdict when under half the fleet is sunlit. Clear land stays lower: at 16:00 on the clear day the median albedo over both fleets was 0.13 to 0.15. At 16:00, bright cloud lay over 13% of large-plant and 16% of rooftop capacity on 3 Nov 2026, and over 59% and 45% on 16 Nov 2026. The site build stops if the cloudy day is not cloudier than the clear day for both fleets at all three thresholds. Limits: one pixel per 0.05° cell (nearest neighbour), and a brightness threshold misses thin cloud and can flag bright ground.

## 7. Checks

- **Against Ember.** California's solar plus battery share at 7-9pm (H1 2023 and H1 2026), Germany's solar share at noon (H1 2026), and India's fossil generation at 1pm and from 5pm to 7am (H1 2023). Each is computed on more than one basis, because the denominator matters. Results are in `data/processed/validation.json` and on the site.
- **Two ways.** Seven headline numbers are computed with pandas and again with DuckDB SQL. They must match.
- **Across sources.** EIA-930 against CAISO's own five-minute files (California). Energy-Charts against SMARD (Germany). ONS monthly totals against Ember's monthly data (Brazil).
- **Closure.** For each hour, demand minus all reported supply. Reported as percentiles per grid.
- **Curtailment.** Our cut against ONS's own figure (GNRa), the files' time stamps against the hourly balance, and the solar reference against ONS's plant-level detail (section 11).
- **Tests.** `pytest`: known-answer ramps, DST days, the source mappings, the download manifest, the memory guard, the curtailment cut and timing.

## 8. What the method cannot do

- It cannot say why a source moved, only that it did.
- It sees only what each operator publishes: no rooftop meters, no German batteries, no fuel split inside Brazil's thermal total.
- Typical days hide day-to-day variation. The pipeline keeps the 10th and 90th percentiles of net load by hour, but the charts show averages.
- India is measured only to 24 June 2025, and by source only to December 2023.

## 9. Brazil by region (`pipeline/regions.py`)

ONS's hourly balance comes for each subsystem (North, Northeast, Southeast/Centre-West, South) and for the whole grid. Days count when all five series have 24 complete hours. On the average day of a window, the national evening climb is the SIN's net load at its evening peak (16:00-23:59) minus its midday low (9:00-15:59). Each subsystem's change in net load between those two hours is its share. Shares add up because net load is additive; averages of each day's own climb are not, so this section uses the average day, and its national climb (38.5 GW in Jan-Jun 2026) is a little below the site's headline (40.1 GW, the mean of daily climbs). In each subsystem, load = generation - interchange, so the change in net load splits into hydro, thermal and the change in power received from other subsystems. The four subsystems add up to the SIN within 0.1 GW for every column and hour. The rooftop check and the step test at 29 Apr 2023 are in DATA_ISSUES.md, issue 19.

**The region map (`pipeline/geo.py`).** Which state is in which region comes from ONS itself. Its load-interruption records (dataset `interrupcao_carga`, CC BY 4.0; 8,411 records from January 2007 to December 2026) name a state and a region on every record, and each of the 27 states appears in exactly one region. We check that pairing against the load data. ONS's data dictionary for verified load lists 26 geoelectric areas (one per state, with Bahia and Tocantins split in two) and four loss areas, without their regions. In May 2023 and May 2026, each region's load must equal its areas plus its losses at every half-hour, to within 1% of the region's mean load. The stage stops if the sums fail in the latest month or if the two ONS sources disagree on any state. In May 2026 the worst half-hour is 0.6% (North); the other regions close within 0.1%. In May 2023 the North closes only without Roraima (to 0.03%). Run on September 2025, the same test finds the half-hour when Roraima's load entered the North's total: the one ending at 10:30 on 18 September 2025. EPE, ONS and CCEE date Roraima's connection to the national grid to September 2025 (load forecast for the 2026-2030 operation plan, technical note EPE-DEA-SEE-013/2026). Every state's demand falls in one region, so the map colours whole states. Population is IBGE's 2022 census by state; the 27 states must add up to IBGE's figure for Brazil (203,080,756), or the stage stops. Capacity by region is ONS's register of the plants it dispatches (units in commercial operation; Paraguay's half of Itaipu excluded). The dots are ANEEL's SIGA plants in operation (hydro: UHE, PCH and CGH; wind; solar plants), summed in 0.5° squares and drawn at each square's capacity-weighted centre. Squares under 5 MW are not drawn (`config.MIN_SQUARE_MW`; the satellite images use the same rule on 0.25° squares). For solar they are three quarters of the squares but under 1% of the capacity, and many hold only systems under 10 kW; drawn at the minimum dot size, they made solar look spread across the South and the Amazon. Plants within 0.25° of the 1:50m outline count as inside, because the simplified coast cuts off beachfront wind farms. Land shares use a sinusoidal equal-area projection of Natural Earth's outlines: Brazil comes to 8.50 million km², 0.1% below IBGE's official 8,510,345 km².

## 10. India (`pipeline/sources/mendeley_india.py`)

Seven files from the Mendeley deposit (Jan-Jun 2023 monthly workbooks and the Jan 2024-Jun 2025 hourly workbook), each checked against Mendeley's SHA-256. In the 2023 workbooks, columns are found by SCADA tag name. Runs of 30 minutes or more of identical readings are removed, and each hour takes the median of its readings, if it has at least 90% of them. NLDC's "thermal only" maps to coal (coal and lignite); gas, hydro and nuclear map directly. Days from 2024 report only demand, wind and solar: they give net load and the evening climb, but no split by source, and their other sources stay missing. Timestamps are Indian Standard Time, hour start, checked against the sun like every other grid. Details and faults: DATA_ISSUES.md, issue 20.

## 11. Curtailment, Brazil (`pipeline/curtailment.py`)

ONS publishes, for every large wind and solar plant it can limit (types I, II-B and II-C) and every half-hour, the verified output, a reference output and, when it limited the plant, the reason (datasets `restricao_coff_fotovoltaica` and `restricao_coff_eolica_usi`, CC BY; solar from April 2024, wind from October 2021). The reference is ONS's estimate of what the plant could have produced without the limit (operating rule RO-AO.BR.13).

- **Cut** = reference minus verified, floored at zero, in half-hours with a reason. It matches ONS's own "geração não realizada apurada" (GNRa), except in 62 solar half-hours where ONS gives a GNRa but no reason (DATA_ISSUES.md, issue 21). **Potential** = verified + cut.
- **Reasons.** Surplus energy (ENE), reliability (CNF), external outages (REL) and grid-access terms (PAR). Each half-hour's cut goes to the reason ONS records for it.
- **Time.** The files stamp each half-hour at its start. Every run checks this: the Northeast's solar reference, read both ways, against the balance's Northeast solar. Read as start stamps, the two daily centroids agree to within a minute. Plants are summed in each half-hour, then each hour takes the mean of its two half-hours.
- **Windows.** Jan-Jun 2026 (the headline), Jan-Jun 2025 and the last 12 months. Share cut = cut ÷ potential, both summed over the window, so it is weighted by energy.
- **Where the solar reference comes from.** For one month (June 2026), each plant group's reference is compared with the sum of its plants' estimates in ONS's plant-level detail file (`restricao_coff_fotovoltaica_detail`), and the estimates are split by the source ONS gives for them.
- **Rooftop check.** Balance solar minus the plants' verified output leaves the balance's rooftop estimate plus any small plants outside the files. It is compared with the load API's rooftop estimate at 10:00-14:59, by month and day by day around 20 June 2026 (DATA_ISSUES.md, issues 19 and 22).

Outputs: `br_curtailment_hourly.parquet` (hourly, by region and source: verified output, cut by reason, potential) and `br_curtailment.json` (checks, timing, windows, monthly totals, the rooftop comparison).
