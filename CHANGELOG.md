# Changelog

## 0.3.6 (December 2026)

- Shorter story. Running text is down from about 7,300 words to about 3,300: about 15 minutes to read, down from about 32. Each chapter keeps its finding, its main charts and "What our data adds" in the text. Side notes, data notes, seasons and regions, method details, policy timelines and "What this data cannot see" now sit in boxes that open on a click (`site/fold.lua`). The two rooftop data notes, the weather breakdown, the month-by-month and regional views keep all their numbers inside the boxes. A line under the opening says how long the story takes.
- "What to watch in 2027" is now a short chapter of its own, with five cards, each tied to a number from the story.
- "How we know" opens on a short method, the checks against Ember and the four data issues that shaped the results. The full method, the other checks and all 22 issues are in boxes.
- New opening picture: dusk blues instead of purple, a warm band of sky over the hills, a softer sun whose glow is no longer cut off at the Scroll button, fewer and fainter stars, calm water. The duck's eye and beak stay. The page accents lose their purple too, and the title is set in regular weight.
- A chart inside a closed box is drawn when the box opens, at its real width.

## 0.3.5 (December 2026)

- "What to watch in 2027" is shorter and keeps to the issues most likely to shape each grid's evenings in 2027: El Niño and Brazil's reservoirs, the bill on who pays for Brazil's batteries, the end of US federal credits for new solar, Germany's gas-plant tender and coal exit review, and India's battery build-out. Each item links to the best public place to follow it: ONS, the Chamber of Deputies, CAISO, the Bundesnetzagentur and CEA. The daylight saving item is gone: Brazil ended it in 2019 and it is not a live debate. New rows in the claims register: BR-16 to BR-19 and IN-08.
- Brazil's August 2026 timeline entry now says ONS studies do not support *bringing back* daylight saving time.
- Brazil: curtailment, from ONS's curtailment files (CC BY). For each large wind and solar plant ONS can limit, and every half-hour, they give what the plant produced, ONS's estimate of what it could have produced, and why ONS limited it. In Jan-Jun 2026 ONS cut 18% of what these plants could have produced (14.2 TWh); over Dec 2025-Nov 2026, 22%. Two-thirds of the cut was surplus energy, which the 2025 reform does not compensate. A new chart shows the cut by hour on the average day. New stage `curtailment`, ingest step `ons_coff`, outputs `br_curtailment_hourly.parquet` and `br_curtailment.json`.
- Data issue 15 explained: the large plants' potential output tracks satellite sunshine at r = 0.96, what they produced at 0.24. Data issue 19 explained: before 20 June 2026 the balance carried a rooftop estimate 2% to 22% below the load API's (national, by month); from that day the two agree. New issues: 21 (the curtailment files) and 22 (the 20 June 2026 step). The Brazil chapter's rooftop note, weather note and limitations use the measured plant output. The explainer, the lessons in chapter 6 and the methods chapter mention curtailment too. Issue 4 no longer reads the noon dip in our first large-plant series as curtailment: the measured plants show no dip.
- README and MAINTAINING: a first run downloads about 6.2 GB, not 5.4 GB.

## 0.3.4 (December 2026)

- The duck lab ("Watch the duck grow") is gone. The explainer builds the duck step by step and each chapter opens with its grid's average day, so an animated section before the chapters was one step too many. Its CSV download goes with it. The January-June 2024 and 2025 figures it drew stay in `data/processed/summary.json`, and Brazil's monthly chart shows every month since January 2023.

## 0.3.3 (December 2026)

Phones, after a reader's report: the charts zoomed when touched, the explainer's picture sat behind its text, and the charts were cramped.

- Touch: a swipe over a chart now scrolls the page. Before, Plotly's drag-to-zoom caught the swipe and cropped the chart (17 of 18 charts in a touch test; only the map scrolled). Zoom, pan and double-tap reset are off on every chart; a tap still shows the values.
- Explainer ("The problem") on phones: the picture now sticks just under the chapter bar, and each text card scrolls up into the space below it, then passes beneath it. Before, the cards covered the lower half of the picture and the chapter bar covered its top. A step starts when its card reaches the space under the picture. The data note moves below the last card, so a card fits under the picture on a 375 x 667 screen.
- Charts on phones use 75-85% of the screen width (was 25-62%). Cards have less padding. Keys sit in HTML above each chart, next to the marks, in place of Plotly legends that stacked one entry per row below the axis. Bar charts put each name above its bar. Line charts drop their end labels on phones, since the key names the lines. The unit sits above the axis in place of a rotated title.
- Two line charts (net load then and now, carbon intensity by hour) drew their lines across a third of the plot on phones: Plotly widened the time axis to fit the end labels. The hour axis now has a set range, and on desktop the labels sit in the margin.
- Shorter subtitles where the key now carries the detail. The sunshine chart's group names no longer turn sideways and clip. Its regression moves to the note. The map's long notes open on request.

## 0.3.2 (December 2026)

- Overview cards ("Four grids, four answers") show each chapter's opening picture, with the sources that meet the evening in colour and a one-line key, instead of the same twilight ridge for every grid. One function draws the picture for both the chapter and its card. Each card has its own scale; the note under the cards says so.
- A late sunset's label stays inside a small picture.

## 0.3.1 (December 2026, first public version)

- Publishing: GitHub Actions checks that the frozen page is current before it publishes (`site/stamp.py`), installs locked package versions (`uv.lock`, Python 3.12) and pins the Actions it uses. One of them named a version that does not exist, which would have stopped the first run. Dependabot proposes Action updates once a month.
- The pipeline's site stage now runs the page's code every time. Before, a data refresh left the old numbers on the page, because a project render reuses the frozen page.
- `MAINTAINING.md`: how to change the text, refresh the data, move to a new year and publish.
- About: a link to the repository, where errors can be reported as issues.
- `scripts/publish.sh` keeps commit dates when it sets the author, fills in the site and repository links, and switches Pages on before the first deploy.
- Region map: squares under 5 MW are no longer drawn, the rule the satellite images already used. Before, three quarters of the solar dots stood for under 1% of solar capacity, many of them systems under 10 kW in Pará and Mato Grosso do Sul, so solar looked spread across the South and the Amazon. ANEEL lists many of those systems under people's names; no processed file or chart keeps those names now.
- 82 tests (was 78).
- Published as a single commit. The versions below were built locally, so commit ids from before 0.3.1 (as in `RUN_REPORT.md`) are not in this repository.

## 0.3.0 (December 2026, not yet published)

- India measured: Grid-India's control-room readings, deposited on Mendeley Data by Mukherjee, Kalita and Kumar (2025, CC BY 4.0). By source for Jan-Jun 2023, net load for Jan-Jun 2024 and 2025 (to 24 June). Fossil output matches Ember's H1 2023 figures within 1 GW. The India chapter now shows an average day, who meets the climb (coal and hydro), and how the climb grew; 2026 figures stay Ember's, labelled. India joins the duck lab and the comparison.
- Brazil by region: the national evening climb split across the four subsystems, with the power each sends to the others (`pipeline/regions.py`).
- A map of Brazil's four grid regions (`pipeline/geo.py`): states by region from ONS's load-interruption records, checked against ONS's load areas (the build stops if they disagree), with the half-hour Roraima joined the North (18 September 2025); each region's share of people (2022 census) and of demand; hydro, wind and solar plants from ANEEL's register; Natural Earth outlines. Phones get a map that fills the width and shorter labels.
- Brazil month by month (`pipeline/seasons.py`): the evening climb and what met it, wind's rise into the evening and ONS's reservoir storage, January 2023 to November 2026, with the Jan-Jun windows shaded.
- Fixed: chart labels overlapped bar ends in the regional chart; the checks against Ember were unreadable on phones; the duck lab opened India on a year without data.
- New data issue 19: ONS publishes two rooftop estimates, and by region they disagree. New data issue 20: the India deposit, its coverage and its glitches.
- Fixed: Ember's report is CC BY-SA 4.0, not CC BY 4.0; a quote about coal units was paired with the wrong number.

## 0.2.0 (December 2026, not yet published)

- One scrolling page instead of eight tabs. A chapter bar follows the reader; charts load as they come into view.
- Art from data: the opening sunset is Brazil's average day drawn as a ridge, with the sun at the real average sunset time. Chapters open in daylight, each with its grid's average day and the sources that meet its evening. A five-step explainer builds the duck curve as you scroll. A duck lab morphs the curve by grid and year.
- Phones: the explainer has its own layout with larger text, and wide tables scroll inside their own box (one used to make the whole page zoom out).
- Jan-Jun 2024 and 2025 windows added, for year-by-year change.
- New data issue 18: EIA-930's California series ran about an hour late against the sun from January 2024 to early December 2025, and counted a midday block as gas until mid-December. Those dates are left out for California. A sun-timing check now fails the build if any published month drifts by more than 0.5 hours.
- Satellite band: rooftop and small systems (blue rings) shown next to large plants (amber dots). Example days now need both fleets to agree, holidays excluded (November 2026 instead of October). Cloud over each fleet is also measured in the frames, and the build stops if the images contradict the captions. Frames download four at a time.
- 50 tests (was 42).

## 0.1.0 (December 2026, not yet published)

- Pipeline for four grids: ingest (ONS, ANEEL, EIA-930, CAISO cross-check, Energy-Charts, SMARD, Ember, INPE STAC), harmonise, metrics, weather, imagery, validate, site, report.
- California switched from CAISO files to EIA-930 for licensing reasons. CAISO files stay as a cross-check only (DATA_ISSUES 16 and 17).
- Brazil weather analysis: INPE GL1.2 sunlight where solar capacity is registered (rooftop systems by municipality), against the evening climb.
- GOES-19 imagery of two sunsets over Brazil, days chosen by a stated rule.
- Site: eight pages, numbers inserted by code, chart data downloadable as CSV.
- Policy panels for each grid, with every statement in `CLAIMS.csv`.
- Checks: Ember's published figures, two-way computation, cross-source comparisons, 42 tests (including daylight-saving days).
