# Maintaining After Sunset

How the site is built and published, how to change it, and what to check from time to time. Commands run from the repository folder, with the environment active:

```bash
conda activate after-sunset
cd after-sunset
```

## How publishing works

1. The pipeline downloads the source data and writes `data/processed/`. This runs on your computer.
2. Rendering the page runs its Python code on `data/processed/`. Quarto stores the result in `site/_freeze/`, and the page records what it read in `site/_freeze_sources.json`.
3. `git push` sends the commits to GitHub. GitHub Actions (`.github/workflows/site.yml`) then:
   - checks that the frozen page is current and that the site's links are filled in;
   - runs ruff and the tests;
   - renders the site from `site/_freeze/`, without downloading data or running Python;
   - publishes it on GitHub Pages.
4. The new version is live a few minutes after the push. The repository's Actions tab shows each run.

GitHub never runs the page's code. So a change to a chapter, the chart code or the data must be rendered on your computer before you push. If it is not, the "Frozen page is current" step fails, names the files, and nothing is published.

## Everyday commands

| Task | Command |
|---|---|
| Render the page (runs its code) | `python -m pipeline run --stage site` |
| Preview while you edit (reloads on save) | `quarto preview site/index.qmd` |
| Check before pushing | `ruff check . && ruff format --check . && pytest && python site/stamp.py` |
| Publish | `git add -A && git commit -m "What changed" && git push` |
| Follow the publishing run | `gh run watch` |

Stop a running preview (Ctrl+C) before you render with the pipeline.

## Change the text

1. Edit the chapter in `site/_story/`. There is one file per chapter; `site/index.qmd` includes them in order.
2. Render: `python -m pipeline run --stage site`.
3. Open `site/_site/index.html` in a browser. Check a narrow window too: below 560 pixels, charts switch to shorter labels.
4. Commit and push.

Most numbers in the text are code, for example `` `{python} N["br_2026_duck"]` ``, so they follow the data. `numbers()` in `site/charts.py` computes them. Type a number by hand only when it comes from a cited source, and cite it.

## Change a chart

Each chart is a function in `site/charts.py`, called from a chapter. Colours and labels for each source are set once, in `SOURCES` at the top of that file, so a source has the same colour in every chart. After a change, run `ruff check .`, render, and look at the chart at desktop and phone width.

## Refresh the data

```bash
python -m pipeline run --all
```

- The first run downloads about 6.2 GB, 5.1 GB of it satellite files. Later runs fetch again only files that can still change, such as 2026's ONS files, EIA-930's July to December 2026 file and recent Energy-Charts months; the rest come from the local copies. Every download is listed with its SHA-256 in `data/manifest.csv`.
- Each stage checks free memory before it starts and records its status in `logs/` and `RUN_REPORT.md`. A failed stage is recorded, and the stages that do not depend on it continue.

After a refresh:

1. Read `RUN_REPORT.md`. Every stage should say "ok", and the checks against Ember and the other sources should still pass.
2. Run `pytest`.
3. Re-read the chapters. The numbers update themselves; the sentences around them do not. A sentence like "about as large" or "roughly doubles" can stop being true.
4. Add a line to `CHANGELOG.md`, then commit and push.

## Move to a new year

The site is a snapshot: its windows and years are fixed in the code. The Jan-Jun windows match Ember's August 2026 report, so our numbers can be checked against its numbers. To move forward, for example once Jan-Jun 2027 is complete, change:

- `pipeline/config.py`: add `H1_2027` to `WINDOWS`, and move `LAST12` and `WEATHER`;
- `pipeline/run.py`: the year lists in the ingest stage;
- `pipeline/sources/ons.py` and `pipeline/sources/eia930.py`: the `refresh=` rules, which name 2026;
- the chapters: sentences that name a year or a window.

Keep the checks against Ember's 2026 figures, and add new ones when Ember publishes new figures. Then run the whole pipeline, re-read every chapter, and note the change in `CHANGELOG.md`.

India's measured data end in June 2025 (the Mendeley Data deposit, data issue 20). Later years need a new source.

## When a source changes

| Source | Used for | Code | Known changes |
|---|---|---|---|
| ONS open data (Parquet files, load API) | Brazil: hourly by source, regions, reservoirs, curtailment | `pipeline/sources/ons.py` | One file per year (curtailment: one per month); region codes padded with spaces in the balance and reservoir files |
| ANEEL | Plant capacity and places, rooftop register | `pipeline/sources/aneel.py` | Decimal commas and points in coordinates |
| IBGE | Census population | `pipeline/sources/ibge.py` | |
| INPE STAC | Satellite sunlight (GL1.2) and images (GOES-19) | `pipeline/sources/inpe_stac.py` | Daily sunlight arrives about two days late |
| EIA-930 | California | `pipeline/sources/eia930.py` | A misspelled column name in the 2025-2026 files, handled |
| Energy-Charts | Germany | `pipeline/sources/energy_charts.py` | At most two requests a minute per endpoint |
| SMARD, CAISO | Cross-checks only | `pipeline/sources/smard.py`, `pipeline/sources/caiso.py` | CAISO files are never republished |
| Ember | Checks and emission factors | `pipeline/sources/ember.py` | File addresses changed once already |
| Mendeley Data | India, 2023 to June 2025 | `pipeline/sources/mendeley_india.py` | A fixed deposit |

When a download fails, `RUN_REPORT.md` marks the stage as failed and `logs/` holds the error. Fix the source module, add a test with a small sample of the new format, and run that stage again, e.g. `python -m pipeline run --stage ingest`.

## Policy panels and claims

Every statement about a law, an auction or a market rule has a row in `CLAIMS.csv`, with its source, the date it was read and a confidence level. Every three months, or after big news:

- re-read each grid's "What to watch" items and the latest entries in its policy panel;
- update the text and `CLAIMS.csv` together.

## Keeping publishing healthy

- **Dependabot.** Once a month, GitHub may open one pull request that updates the Actions in the workflow. Its checks run on the pull request. If they pass, merge it.
- **Quarto.** CI renders with Quarto 1.11.9, the version that wrote `site/_freeze`. To upgrade, change it in `environment.yml` and in `.github/workflows/site.yml` together, render, then push.
- **Python packages.** CI installs the versions locked in `uv.lock`; the conda environment uses `environment.yml`. After changing `pyproject.toml`, run `uv lock` and commit `uv.lock`.
- **No timers.** Nothing runs on a schedule. If you add a scheduled workflow: in a public repository, GitHub switches scheduled workflows off after 60 days without activity ([GitHub docs](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)).

## Costs and limits

Hosting is free: a public repository, GitHub Actions on GitHub's standard runners, which are free in public repositories ([GitHub docs](https://docs.github.com/en/billing/concepts/product-billing/github-actions)), and GitHub Pages. The limits that matter ([GitHub Pages limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits)):

- a published site of at most 1 GB (this one is about 10 MB);
- a soft limit of 100 GB of traffic a month;
- a deploy that takes longer than 10 minutes times out.

GitHub Pages is not for commercial sites; this one sells nothing. GitHub logs visitors' IP addresses for security. The page loads Plotly from cdn.plot.ly and has no analytics.

## If something goes wrong

| What you see | What to do |
|---|---|
| The run fails at "Frozen page is current" | Render (`python -m pipeline run --stage site`), commit, push |
| The run fails at ruff or the tests | Run the same command on your computer, fix, push |
| The deploy fails with a Pages error | Repository Settings > Pages > Source: GitHub Actions |
| You pushed, but the site did not change | A failed run publishes nothing: check the Actions tab. Then reload the page without the cache (Ctrl+Shift+R) |
| A mistake went live | `git revert <commit>`, then `git push`: the previous version goes back up |

## Versions

`CHANGELOG.md` says what changed in each version. To mark one on GitHub: `git tag v0.4.0 && git push --tags`.
