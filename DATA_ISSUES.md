# Data issues

Every issue below was found while building this project, and each one was checked against the data. Each entry says what we saw, how we know, what it changes, and what the pipeline does about it. Numbers come from the pipeline run of 10 Dec 2026 unless stated.

| # | Source | Issue | Effect if ignored | Status |
|---|---|---|---|---|
| 1 | ONS balance | Since 29 Apr 2023, load and solar both include estimated rooftop solar. The data dictionary does not say so | Solar shares and demand levels shift on that date; net load does not | Handled: shares compared only on the same basis |
| 2 | ONS balance | Interchange is positive for exports | Supply overstated by twice the exports | Handled: sign chosen by balance closure |
| 3 | ONS balance | Timestamps mark the start of the hour | One-hour shift in every profile | Handled, verified with solar geometry |
| 4 | ONS load API | Half-hour stamps mark the end of each period | Rooftop estimate 30 minutes early | Found in our own code, fixed |
| 5 | CAISO | Files always have 288 five-minute rows, even on DST days | Wrong or failed timestamps on 2 days a year | Handled: invalid rows dropped |
| 6 | CAISO | Demand excludes battery charging | Two "California demands" differ by up to 7 GW at midday | Documented; our demand also excludes charging |
| 7 | CAISO | Supply exceeds demand by 0.55 GW (median), about 4 GW at spring middays | Shares of demand and of supply differ at midday | Documented |
| 8 | EIA-930 | California's batteries are reported as "Other", not "Battery Storage" | Battery output reads as zero | Handled in the loader |
| 9 | EIA-930 | California demand includes battery charging; generation nets it | Demand does not equal generation minus exports (gap up to 9 GW) | Handled: demand = generation minus net exports; EIA's figure kept on the side |
| 10 | EIA-930 | A column name is misspelled in EIA's own header ("Solar witho Integrated Battery Storage") | Column silently skipped | Handled in the loader |
| 11 | Energy-Charts | Public load exceeds public generation plus net imports by a median 4.9% | Shares depend on the denominator | Documented; both versions kept |
| 12 | INPE STAC | The GL1.2 catalogue lists some days more than once | Parallel downloads raced; 2 files logged with wrong hashes | Fixed: per-file locks, publisher checksums |
| 13 | Grid-India | Official hourly data unreachable from this machine | No official India hourly series | India uses the control room's readings deposited on Mendeley Data (issue 20); 2026 figures are Ember's, labelled |
| 14 | EIA-930 | Column names changed between the 2023 and 2025 files | Solar, wind and hydro silently empty for 2023 | Handled: both schemas mapped |
| 15 | ONS (MMGD) | Satellite sunlight explains ONS's rooftop estimate well (r = 0.93) but barely tracks utility-scale output (r = 0.07) | A weather model of "solar output" fits only half the fleet | Explained (Dec 2026): curtailment. What the large plants could have produced tracks sunlight at r = 0.96; what they produced, at 0.24 |
| 16 | CAISO | Terms of use restrict republishing material or information from its website | CAISO-based hourly data cannot go into an open dataset | Published data use EIA-930 (US public domain); CAISO files only for checks |
| 17 | EIA-930 vs CAISO | For the same area, EIA-930 shows 12% less solar and 21% less wind than CAISO's files, no biomass, and geothermal only from 2025 | California shares depend on the source | Documented; every California figure names its source |
| 18 | EIA-930 | From at least Jan 2024 to 2 Dec 2025, California's hourly data run about one hour late against the sun. Up to 15 Dec 2025, they also count a block that peaks at midday as natural gas | Profiles shifted by an hour; midday demand too high, so the duck looks shallower | Handled: those dates are dropped for California; a timing check runs on every grid and month |
| 19 | ONS balance vs ONS load API | ONS publishes two rooftop estimates, and by region they disagree. In the North and South, where almost all solar is rooftop, the balance's solar at noon is 25% and 18% below the load API's rooftop estimate (Jan-Jun 2026) | Large-plant solar computed as balance solar minus the API estimate goes below zero in most midday hours there; any rooftop/large-plant split is biased | Explained (Dec 2026): before 20 Jun 2026 the balance's estimate ran 2% to 22% below the load API's (national, by month); from 20 Jun they agree (issue 22). Large-plant output is now measured (issue 21) |
| 20 | Mendeley (NLDC SCADA, India) | A researchers' deposit, not an official release. Its title and description disagree on coverage; readings drop to zero for a minute or two several times a month; one tag stuck at zero for a day | Hourly means off by up to 14 GW; a day of hydro reads zero | Handled: hourly medians, stuck runs removed, files checked against published SHA-256; coverage stated |
| 21 | ONS curtailment (constrained-off) | Half-hour stamps mark the START of the period, unlike the load API (issue 4). Solar files start in April 2024. In 62 solar half-hours ONS gives a cut (GNRa) but no reason | Read as end stamps, plant output would sit 30 minutes early | Handled: start stamps, checked against the hourly balance on every run; those 62 half-hours count no cut (0.01% of the cut energy) |
| 22 | ONS balance | On 20 Jun 2026 ONS raised the rooftop estimate inside the hourly balance by about a quarter. Midday solar and demand both rose by about 4 GW from that day | Midday solar shares and demand levels break on that date; net load does not | Documented. Brazil's noon emission intensity over Dec 2025-Nov 2026 is about 1% lower than on the old basis |

## 1. ONS balance: rooftop solar enters load and solar on 29 Apr 2023

**What.** ONS dataset `balanco_energia_subsistema_ho` (hourly balance by subsystem). On 29 Apr 2023 the grid-wide (SIN) solar value at 11:00-13:59 jumps from 5.4 GW (28 Apr) to 14.7 GW (29 Apr). Load rises by a similar amount, but only shows week on week, because 29 Apr was a Saturday: midday load on Tuesday to Friday is 9.4 GW higher in the week after than in the week before, and solar 9.7 GW higher. ONS's own estimate averaged 10.9 GW at midday on 2 to 5 May. This is the date ONS began adding its estimate of distributed generation ("MMGD") to verified load. The dataset's data dictionary (version 1.0, 2 May 2023) describes `val_gersolar` and `val_carga` without mentioning it.

**How we know.** The step is in the data on that exact day. Net load (load minus solar minus wind) runs smoothly across it, which is what you expect if the same estimate is added to both columns. The balance still closes: the median gap between load and total supply is 0.0 MW.

**Effect.** Net load, the evening ramp and the duck depth are unaffected. Any solar share, demand level or "share of demand" at midday breaks on that date. A naive comparison of noon solar share would show 12% in H1 2023 against 40% in H1 2026, partly from accounting.

**What we do.** Ramp metrics use the full series. Shares are compared only within one basis. The H1 2023 window for Brazil is flagged. We split solar into utility-scale and rooftop using ONS's own rooftop estimate (issue 4) from May 2023 on.

**Context.** ONS's rooftop estimate depends on registered capacity. ONS technical report RT-ONS DPL 0149/2026 estimates 11.8 to 14.6 GW of unregistered distributed capacity in 2025, so the estimate itself is low.

## 2. ONS balance: interchange sign

`val_intercambio` for the SIN is positive when Brazil exports. Treating it as imports leaves a median imbalance of 25.5 MW and a 95th percentile of 3,845 MW. Flipped, the median is 0.0 MW and the 95th percentile 30 MW. The pipeline picks the sign by balance closure and logs both errors (`data/processed/harmonise_notes.json`).

## 3. ONS balance: hour-start timestamps

`din_instante` marks the start of the hour. Test (2025, `validate.py`): solar output against the sine of the sun's elevation at mid-hour gives r = 0.981 (Southeast) and 0.962 (Northeast) if stamps are hour-start, against 0.929 and 0.914 if hour-end.

Cross-check with Ember's monthly data (`validation.md`): ONS hourly hydro summed by month equals Ember's Brazil hydro to within 0.1% in all 42 months from May 2023 (median ratio 1.000). ONS solar was 42% of Ember's solar before 29 Apr 2023 and 97% after, which confirms issue 1 from an independent source.

## 4. ONS load API: half-hour stamps mark the period end (our bug, fixed)

The verified-load API (`carga verificada`, half-hourly) labels each half-hour by its end: the first stamp of each local day is 00:30. We first floored stamps to the hour, which made the rooftop estimate 30 minutes early. The symptom: balance solar minus rooftop estimate peaked at 08:00 and went negative at 17:00. After the fix, balance solar centres at 11:55 local and the rooftop estimate at 12:06. Their difference is a broad 7 to 9.5 GW curve from 07:00 to 15:00, consistent with utility-scale solar. It dips at noon (9.5 GW at 08:00, 7.0 GW at 12:00). We first read the dip as a likely sign of midday curtailment. ONS's curtailment files (issue 21) show it is not: the plants' measured output has no noon dip (10.4 GW at 12:00 in Jan-Jun 2026, 11.2 GW at 14:00). The subtraction runs low when rooftop output peaks (issue 19). Curtailment flattens the plants' output instead: they could have produced 14.5 GW at noon.

## 5. CAISO: daylight saving days

CAISO's "Today's Outlook" history files hold 288 five-minute rows every day. On spring-forward days they list 02:00-02:55, a time that did not exist. On fall-back days they list 01:00-01:55 once, though that hour happened twice. We drop those 12 rows, leaving 23 clean hours (2023-03-12, 2026-03-08, 2026-11-01). The other timestamps are local clock time with DST: CAISO solar matches EIA-930 solar (UTC) best with no shift, in winter (r = 0.998) and in summer (r = 0.9997).

## 6. CAISO demand excludes battery charging

EIA-930's California demand minus CAISO's "Current demand" = 419 MW + 0.95 x battery charging (R² = 0.93, 13,101 hours in H1 2023 and Dec 2025 to Nov 2026). At night the two agree within a few hundred MW. At midday in July 2026 they differ by about 7 GW. The usual duck curve uses demand without charging, so our California demand is EIA's net generation minus net exports, which also leaves charging out (issue 9). At 19:00-20:59 batteries discharge, so the choice barely matters there: batteries meet 27.5% of demand without charging and 26.4% with it (H1 2026).

## 7. CAISO supply exceeds demand

Total supply in CAISO's fuel mix (including net imports and net battery output) exceeds CAISO demand by a median 0.55 GW (2.3%). The gap is about 0.5 GW at night and 1.5 GW at midday on average. In the worst 5% of hours, all spring middays with high solar, exports and battery charging, it reaches about 4 GW. Imports are net (r = 0.98 with EIA-930's interchange). Likely contributors: transmission losses, pumping load, and charging not visible in the battery series. We report the gap; it does not affect net load.

## 8 to 10. EIA-930: California's batteries hide in "Other"

In all six bulk files we hold (Jan-Jun 2023, 2024 and 2025, Jul 2025 to Dec 2026), `Net Generation (MW) from Battery Storage (Adjusted)` is empty or absent for CISO. The battery series sits in `Net Generation (MW) from Other Fuel Sources (Adjusted)`. It ranges from -10.9 GW to +11.6 GW, correlates with CAISO's battery series at r = 0.998, and differs from it by a median 1 MW. EIA's California demand also includes battery charging while its generation nets charging out. So reported demand minus (net generation minus total interchange) has a median of 1.0 GW, and its 95th percentile absolute value is 9.1 GW. We use net generation minus total interchange as demand: it closes the balance and excludes charging, like CAISO's demand. EIA's header also misspells one column ("Solar witho Integrated Battery Storage"). A loader that matches exact names skips it without error.

## 11. Energy-Charts: which load?

Germany's public load exceeds public net generation plus net imports by a median 4.9% (2.5 GW), with the 5th to 95th percentile at -2.1% to +9.8%. The likely cause is industrial own generation that serves load but is not in the public series. The `total_power` series ("Load (incl. self-consumption)" and total generation) closes nearer zero (median -1.4%) but with more noise (-13% to +6%). We use public data as the main series, which matches the ENTSO-E basis, and keep total data for checks. Cross-border trading is positive for imports (median imbalance 2.6 GW against 10.3 GW with the other sign). The API returns HTTP 429 to bursts, so the pipeline sends one request every 4 seconds. Energy-Charts publishes no battery series, so German battery output is invisible here.

## 12. INPE STAC: repeated catalogue items

Listing GL1.2 items for May 2026 returns 37 items for 31 days. Our first parallel download fetched repeated days twice at once. Two files ended up with manifest hashes that did not match their bytes. Fixes:
- a lock per destination file;
- temporary names unique to each process and thread;
- hashing before the rename;
- checking every file against the publisher's SHA-256 (`checksum:multihash` in the STAC item).

The GL1.2 NetCDF files carry no units or scale attributes. The STAC item gives them: stored value x 0.1 = W/m², valid stored range 100 to 5000, nodata 65535.

## 13. India: official hourly data unreachable

From this machine, grid-india.in and its web API time out or reset (checked again on 14 Dec 2026: the connection is reset right after it opens). CEA and NPP respond. We did not try to get around the block. Since 14 Dec 2026 India's hourly data come from the control room's readings deposited on Mendeley Data (issue 20); for 2026 the India chapter quotes Ember's published figures, labelled as such. Files saved by hand into `data/manual/grid_india/` are counted but not yet parsed: a parser needs the real file layout first.

## 14. EIA-930: schema change between years

The 2023 bulk files name columns `Net Generation (MW) from Solar (Adjusted)`, `... Wind (Adjusted)` and `... Hydropower and Pumped Storage (Adjusted)`. The 2025 and 2026 files split solar and wind by "with/without Integrated Battery Storage" and separate pumped storage. A loader written for one schema reads the other as empty, without an error. The loader now maps both, and it stops with an error if a core column (demand, net generation, interchange, solar, wind, gas, hydro, other) is missing or empty for the area. A test covers this.

## 15. Satellite sunlight vs ONS solar: rooftop yes, utility no

Daily GL1.2 sunlight at the places where panels are (`weather.py`, month fixed effects):

- ONS's rooftop estimate vs sunlight at rooftop locations (ANEEL register by municipality, IBGE centroids): within-month correlation 0.93.
- Utility-scale output (ONS balance solar minus the rooftop estimate) vs sunlight at the big plants (ANEEL SIGA): within-month correlation 0.07.
- Example: from 3 to 21 Oct 2025 the satellite shows sunlight over the big plants falling from 296 to 155 W/m². ONS's total solar barely moves (11.4 to 10.6 GW), because the rooftop estimate rises.

**Tested (Dec 2026).** ONS's curtailment files (issue 21) give, for every large plant ONS can limit and every half-hour, what the plant produced and what it could have produced without the limit. Within-month correlation with daily sunlight at the big plants, 682 days:

| Large-plant series | r |
|---|---|
| Balance solar minus the load API's rooftop estimate (our first series) | 0.07 |
| What the plants produced (curtailment files) | 0.24 |
| What the plants could have produced: output plus curtailment | 0.96 |

The satellite sees the plants' weather: their potential output follows it closely. Curtailment flattens what they actually produce, because on sunny days ONS cuts them at midday. The step from 0.07 to 0.24 is issue 19: our first series subtracted one rooftop estimate from a balance that carried another. For solar, ONS computes the reference from the irradiance each plant reports (99% of it in June 2026, issue 21), so the 0.96 is also an indirect check of GL1.2 against ground measurements.

## 16. CAISO: terms of use restrict republishing

CAISO's website terms say that no material or information from the website may be copied, reproduced, republished, posted or distributed except as the terms authorise. The full text did not load for us (the legal page returned an error to our fetch), so we could not check the exceptions. We chose the safe reading. The published dataset uses EIA-930 for California, which is US government data in the public domain and is itself compiled from what CAISO reports. CAISO's own five-minute files serve only as a cross-check: their values never enter `hourly.parquet` or the site's downloads. The 12.99 GW battery record check (validation) reports one number from them.

## 17. EIA-930 and CAISO count California differently

Hour by hour over 13,101 hours (H1 2023 and Dec 2025 to Nov 2026), EIA-930 for CISO against CAISO's own files:

| Series | EIA / CAISO (mean) | Correlation |
|---|---|---|
| Solar | 0.884 | 0.999 |
| Wind | 0.793 | 0.977 |
| Gas | 1.011 | 0.988 |
| Hydro | 1.000 | 0.999 |
| Nuclear | 1.000 | 1.000 |
| Batteries (EIA "Other") | median difference 1 MW | 0.998 |

EIA's files have no biomass column (CAISO: about 0.4 GW), and the 2023 files have no geothermal (CAISO: about 0.9 GW). EIA's demand without charging is a median 0.56 GW below CAISO's demand. Timing agrees: solar correlates best with no lag (0.999, against 0.93 and 0.94 one hour either way). We have not found the reason for the solar and wind gap documented. One possible cause is resources that CAISO counts as its own but that sit outside its balancing area, which EIA would count as imports. Effect on our results (`validation.json`, `headlines_by_source`):

| Window | Metric | EIA-930 | CAISO files |
|---|---|---|---|
| H1 2026 | Batteries, share of 7-9pm demand | 26.2% | 27.3% |
| H1 2026 | Duck depth | 24.1 GW | 25.5 GW |
| H1 2026 | Evening 3-hour ramp | 18.2 GW | 19.5 GW |
| H1 2023 | Batteries, share of 7-9pm demand | 6.7% | 7.2% |
| H1 2023 | Duck depth | 14.4 GW | 18.0 GW |
| H1 2023 | Evening 3-hour ramp | 11.7 GW | 14.1 GW |

The gap is wider in 2023, so growth since 2023 depends on the source: the duck deepened 67% on EIA's numbers and 42% on CAISO's. We compare years within one source only, and say which.

## 18. EIA-930: California's 2024 and 2025 data run an hour late and count a midday block as gas

We found this on 13 Dec 2026, when we added Jan-Jun 2024 and 2025 to show the change year by year. California's duck then seemed to deepen by 7 GW in one year (16.8 GW in 2025, 24.0 GW in 2026) while its mean demand fell 10%. Two tests show the problem is in the 2024-2025 data.

*Timing.* For each month we compare when solar output peaks with when clear-sky sunshine peaks (pvlib, at the grid's solar point): the output-weighted mean hour of each, subtracted. A correct series sits within a few tenths of an hour of zero. Brazil and Germany stay within ±0.21 h in every month. California stays within -0.33 to -0.00 h in Jan-Jun 2023 and from Dec 2025. From Jan 2024 to Nov 2025 it sits at +0.77 to +0.94 h in every month we hold: the whole series is stamped about one hour late. Day by day, the shift ends between 2 and 3 Dec 2025. Against CAISO's own files, every series lines up at zero lag in December 2025.

*Gas.* EIA's California gas equals CAISO's in Jan-Jun 2023 (mean difference 0 MW) and from 16 Dec 2025 (6 MW). From 1 to 15 Dec 2025 it is 2,590 MW higher on average: 857 MW at night and 7,219 MW between 10:00 and 14:59, a solar-shaped block. On 10 Dec 2025, EIA reports 12.9 GW of gas at 10:00 and 7.2 GW before dawn; physical gas output in California dips at midday. Total net generation equals the sum of the fuel columns, so the block also inflates our demand (net generation minus net exports) at midday. EIA's average gas profile has the same midday hump in Jan-Jun 2024 (8.3 GW at noon, 7.2 GW before dawn) and Jan-Jun 2025 (9.6 and 6.7 GW), while 2023 and 2026 dip at midday. We hold no CAISO files for 2024 or 2025, so we cannot measure the block there directly.

*Source.* The raw, imputed and adjusted columns are identical in these hours, so EIA's own adjustment did not cause either problem. EIA says it publishes each balancing authority's hourly data "exactly as we received the data" ([About the EIA-930 data](https://www.eia.gov/electricity/930-content/about.html)). We found no notice of either change on that page or in a web search (13 Dec 2026).

*Effect and handling.* The pipeline drops California for 1 Jan 2024 to 15 Dec 2025 (`config.EXCLUDED`): 90,076 rows. California therefore has no Jan-Jun 2024 or 2025 figures, and its last 12 months start on 16 Dec 2025. Keeping 1-15 Dec 2025 would have made the last-12-months duck 0.6 GW shallower (24.1 GW instead of 24.6 GW) and midday gas 1.5 points higher. The Jan-Jun 2023 and 2026 windows, and so the comparison with Ember, are unaffected. `validate.py` now runs the timing check on every grid and month (`solar_timing` in `validation.json`), and a test checks that it finds a one-hour shift.

## 19. ONS: two rooftop estimates that disagree by region

ONS adds its rooftop estimate ("MMGD") to load and solar in the hourly balance from 29 Apr 2023 (issue 1). Its verified load API publishes a rooftop estimate for each area too. Our large-plant solar series is the balance's solar minus the API's estimate. Region by region (`pipeline/regions.py`, `br_regions.json`), the two estimates do not agree.

*Step test.* Mean balance solar at 11:00-13:59, 15-28 Apr 2023 against 1-14 May 2023: North 3 to 745 MW, South 2 to 1,977 MW, Northeast 3,114 to 5,109 MW, Southeast/Centre-West 2,248 to 7,683 MW. Each jump is 82% (North), 84% (South), 99% (Northeast) and 88% (Southeast) of the API's estimate for the same hours of 1-14 May (the weather differs between the two fortnights, so these are rough). So the balance carries a rooftop estimate in every region, and in the North and South its solar is almost all rooftop.

*Gap.* Average day, Jan-Jun 2026, 12:00: balance solar 1.85 GW in the North against the API's 2.45 GW (25% lower), and 4.47 GW in the South against 5.44 GW (18% lower). Balance solar minus the API estimate is below -0.1 GW in 94% (North) and 88% (South) of hours from 9:00 to 15:59; over Dec 2025-Nov 2026, 67% and 75%. Nationally at noon: 32.5 GW of balance solar and 27.6 GW of API estimate leave 5.0 GW for large plants, which hold 23.6 GW of registered capacity.

*Effect.* Net load is unaffected: the balance adds its own estimate to load and solar alike. Anything that splits solar between rooftop and large plants is affected: the large-plant series in issue 15, the midday dip in large-plant output, and any regional split.

*Measured plants (Dec 2026).* ONS's curtailment files measure the large solar plants directly (issue 21). Balance solar minus those plants leaves the balance's own rooftop estimate, plus any small plants outside ONS's control. At noon in Jan-Jun 2026 that came to 75% of the load API's estimate in the North, 77% in the Northeast, 82% in the South and 82% in the Southeast: the same gap in every region. Nationally the large plants produced 10.4 GW at noon, against 5.0 GW implied by subtracting the API's estimate.

*What changed.* Month by month (`br_curtailment.json`, `rooftop_ratio`), the national ratio moved between 0.78 and 0.98 from April 2024 to May 2026, and has stayed between 0.98 and 0.99 since July 2026. The step came on 20 June 2026 (issue 22). From that day the two estimates agree.

*What we do.* The site quotes the gap for Jan-Jun 2026, when it was largest, and says it closed on 20 June 2026. Large-plant figures come from the curtailment files, not from the subtraction. Still open, a question for ONS: which basis is right for the months before the change?

## 20. India: a researchers' deposit of the control room's readings

*What it is.* Mukherjee, Kalita and Kumar (2025), "Electricity Demand, Solar and Wind Generation Data (September 2021- June 2025) of India at 1-hour interval", Mendeley Data V2, doi:10.17632/y58jknpgs8.2, CC BY 4.0. The description says the data are "provided by North-Eastern Regional Load Despatch Centre, Grid-India under the Ministry of Power". It is not an official Grid-India release. Mendeley's licence text adds that "further permission may be required for any content within the dataset that is identified as belonging to a third party"; Grid-India's own terms could not be read from here (issue 13).

*The page and the files disagree.* The title says September 2021 to June 2025. The description says "1-hour interval" and "September 2021 to December 2023", and calls the data PMU readings. The files: monthly workbooks of SCADA tags to December 2023 (5-minute readings to September 2022, 10-second readings from October 2022), then one hourly workbook from 1 January 2024 to 24 June 2025 with demand, wind, solar and total generation only. One file name is misspelled ("Novemeber 2023.xlsx").

*Checks.* Every file matched the SHA-256 that Mendeley publishes. Columns are found by SCADA tag name, not position. Timing against the sun: within 0.2 hours in every month, in both layouts. Ember's H1 2023 figures: 134.2 GW of fossil output at 1pm against 135 GW, and 145.7 GW from 5pm to 7am against 146 GW (Ember's 168 GW for H1 2026 minus its stated 22 GW rise).

*Faults.* (a) The whole feed drops to zero for one to three minutes, a few times a month. In 4 to 18 hours a month, the hourly mean of demand differs from the hourly median by more than 1 GW; one dropout moved an hourly mean of coal by 13.8 GW (21 Feb 2023, 11:00). Each hour therefore takes the median of its 360 readings. (b) The hydro reading was exactly 0 from 28 Jan 2023 05:30 to 29 Jan 05:30 (8,641 readings). Runs of 30 minutes or more of identical readings are removed, and an hour needs 90% of its readings. (c) The six source totals exceed demand by a median 1.9 GW (5th to 95th percentile: 0.2 to 4.0 GW). The gap does not follow coal output (correlation -0.03), so plants' own use is an unlikely cause; exchanges with neighbouring countries and sources outside the six totals are more likely. India's closure residual is about -1% of demand.

*Category.* NLDC's "thermal only" total excludes gas; we map it to coal (coal and lignite). Coal plus gas matches Ember's fossil figure within 1 GW.

*Effect.* India has a split by source for Jan-Jun 2023, and net load only for Jan-Jun 2024 and Jan-Jun 2025 (to 24 June, 175 days). Days without a split keep their other sources missing, never zero (a test covers this). For 2026 the India chapter quotes Ember.

## 21. ONS curtailment files: start stamps, and a few cuts without a reason

*What they are.* ONS's datasets `restricao_coff_fotovoltaica` and `restricao_coff_eolica_usi` (CC BY), one Parquet file per month (solar from April 2024, wind from October 2021). For every plant or plant group ONS can limit (types I, II-B and II-C) and every half-hour: verified output, a reference output (what the plant could have produced without the limit, estimated under ONS's operating rule RO-AO.BR.13), and, when ONS limited it, the reason: ENE (energy: more power than the grid can use), REL (external: outages), CNF (reliability) or PAR (grid-access terms). We read 90 solar and 182 wind units from April 2024 to November 2026: 3,220,560 and 7,250,928 half-hours.

*Where the solar reference comes from.* ONS's plant-level detail files (`restricao_coff_fotovoltaica_detail`) give each plant's estimated output and its source. The pipeline checks one month, June 2026 (`br_curtailment.json`, `checks.solar_reference_source`). In plant groups holding 99.4% of the reference energy, each group's reference equals the sum of its plants' estimates, and 99% of that energy came from the irradiance each plant reports, through its irradiance-to-power curve. The rest came from past output or the plant's certified energy ("garantia física"). We did not check wind.

*Our definition.* Cut = reference minus verified, floored at zero, in half-hours with a limit. Potential = verified + cut. That is ONS's own "geração não realizada apurada" (GNRa). The two agree exactly for wind. For solar they agree except in 62 half-hours, one plant group on each of four days (13 Sep 2024, 25 May 2025, 7 Jun 2025, 24 Feb 2026), where ONS gives a GNRa but no reason. We count no cut there: 0.01% of the cut energy.

*Timing.* The load API stamps each half-hour at its end (issue 4). These files stamp it at its start. Read that way, the Northeast's solar reference output has the same daily centroid as the hourly balance's Northeast solar (-0.7 minutes over the whole period, -10.7 to +4.7 by month). Read as end stamps, it would sit 31 minutes early. `curtailment.py` runs this check every time and records it; a test checks that it finds the right reading.

*Coverage.* Large plants only. Rooftop systems and small plants outside ONS's control are not in these files. The files hold no solar plants in the North or South.

## 22. ONS balance: a larger rooftop estimate from 20 June 2026

*What.* Balance solar minus the large plants (issue 21) leaves the balance's own rooftop estimate, plus any small plants outside ONS's control. At 10:00-14:59, all four regions, it was 79% of the load API's estimate in the 30 days before 20 June 2026 and 98% in the 30 days after. Day by day the ratio jumps from 0.77 on 19 June to 0.97 on 20 June and stays near 1.

*Which estimate moved.* Per W/m² of satellite sunlight at rooftop locations (`weather_summary.json`), the load API's estimate was 41.8 MW before and 41.5 MW after. The balance's went from 32.9 to 40.8 MW: up 24%. The balance's demand moved with it. Against the load API's total load (which includes rooftop), balance demand was -7.1 GW at midday before and -3.2 GW after, while the night-time gap barely moved (-2.3 and -2.6 GW). The dataset page and its data dictionary (version 1.0, 2 May 2023) do not mention it.

*Effect.* As in issue 1, the same amount enters solar and demand, so net load, the evening climb and the duck depth are unaffected. Midday solar shares and demand levels break on 20 June 2026. Jan-Jun 2026 has 11 days after the change. Dec 2025-Nov 2026 has 164. Brazil's noon emission intensity over Dec 2025-Nov 2026 is 91.9 g/kWh as published; with the step taken out of noon solar it would be 92.8 g/kWh (`br_curtailment.json`, `rooftop_step_effect`). The 8pm figure is unaffected.

*What we do.* Documented; the published series keep ONS's values.

## Smaller notes

- ONS's load-area dictionary does not say which region each area belongs to. ONS's load-interruption records do, for every state, and the load areas add up to match (METHODS.md, section 9). Roraima's demand (about 200 MW) entered the North's total in the half-hour ending 10:30 on 18 September 2025, when the state joined the national grid. The North's figures for Jan-Jun 2023, 2024 and 2025 leave Roraima out; those for Jan-Jun 2026 and Dec 2025-Nov 2026 include it. The effect on the North's evening climb is under 0.2 GW. The area "TOCO" (Tocantins) carried no load in either month: all of Tocantins's demand is in "TON", in the North. ONS assigns Tocantins's three large dams (Lajeado, Peixe Angical, São Salvador; 1.6 GW) to the Southeast and Centre-West.
- ANEEL's SIGA register lists 383 plants in operation (407 MW, mostly small solar) without coordinates. The region map does not draw them.
- SIGA also lists 15,996 solar systems under 10 kW (median 1 kW), 13,100 of them in Pará and 2,864 in Mato Grosso do Sul, many under people's names. Drawn at the minimum dot size, they filled the region map with solar dots worth under 1% of solar capacity. Both maps now draw only squares of 5 MW or more, and no processed file or chart keeps plant names for the small systems.
- ONS's reservoir file (`ear-diario-por-subsistema`) pads two subsystem codes with a space ("N " and "S "). The loader strips them; before that fix, the whole-grid storage had no days with all four subsystems.
- Germany's nuclear reports nothing after 15 Apr 2023. A source with no value for a whole day counts as 0; gaps inside a day stay missing. Its emission factor comes from Ember's Germany data for May 2022 to Apr 2023, the last 12 months it ran (logged in `emission_factors_provenance.json`).
- Germany's geothermal (about 0.02 GW) sits in "bio_other". California's geothermal (about 0.7 GW, EIA files from 2025 only) sits in "other", whose emission factor is Ember's US "Other renewables". The effect on any German figure is below 0.1%.
- California has no Ember series of its own; its emission factors are Ember's United States values.
