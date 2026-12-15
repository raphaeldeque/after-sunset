# After Sunset

How four power grids get through the evening when solar output fades: Brazil with its reservoirs, California with batteries, Germany with its neighbours and pumped storage, India with coal. Built from open hourly data, checked against published numbers, with the policy choices behind each approach.

Live site: https://raphaeldeque.github.io/after-sunset/ (version 0.3.3, data to December 2026)

## What is here

| Path | What it is |
|---|---|
| `pipeline/` | Download, harmonise, metrics, weather, imagery and validation stages (Python) |
| `tests/` | Known-answer tests for the metrics, downloads and source mappings |
| `data/manifest.csv` | Every downloaded file: URL, size, SHA-256, time |
| `data/processed/` | Harmonised hourly data, metrics, validation results |
| `site/` | The Quarto site: one scrolling page (`index.qmd`, chapters in `_story/`), chart code (`charts.py`), art drawn from the data (`art.py`), scroll and duck-lab script (`assets/js/`), frozen outputs, downloads |
| `METHODS.md` | Definitions of every metric and check |
| `DATA_ISSUES.md` | Problems found in the source data, and what we did about each |
| `DATA_LICENCES.md` | Source licences and what is redistributed |
| `CLAIMS.csv` | Every policy statement on the site, with its source and how it was checked |
| `DECISIONS.md` | Choices made while building, with reasons and alternatives |
| `AI_USE.md` | How AI was used and what checks its work |
| `RUN_REPORT.md` | Written by the pipeline after each run: stages, headline numbers, checks |
| `MAINTAINING.md` | How to change the text, refresh the data and publish |

## Run it

```bash
conda env create -f environment.yml
conda activate after-sunset
python -m pipeline run --all      # about 5.4 GB on the first run, 4.9 GB of it satellite files
pytest
```

Stages: ingest, harmonise, metrics, regions, geo, seasons, context, weather, imagery, validate, site, report. Each can run alone, e.g. `python -m pipeline run --stage metrics`. Each stage checks free memory before it starts (and free disk before large downloads), and records its status in `logs/` and `RUN_REPORT.md`.

The site renders from frozen outputs (`site/_freeze`), so GitHub Actions can publish it without downloading data (`.github/workflows/site.yml`). Each render records what it read (`site/stamp.py`), and CI refuses to publish a frozen page older than its inputs. `scripts/publish.sh` created the repository and turned on GitHub Pages. Changing, refreshing and publishing: `MAINTAINING.md`.

## Sources

ONS and ANEEL (Brazil), IBGE (2022 census), INPE (satellite sunlight and imagery), Natural Earth (map outlines), EIA-930 (California), Energy-Charts (Germany), Grid-India's control-room readings deposited on Mendeley Data by Mukherjee, Kalita and Kumar (India, to June 2025), Ember (emission factors and the published figures we check against). See `DATA_LICENCES.md`.

## Use of AI

Code and text were drafted with Claude Code (Anthropic) under the author's direction and reviewed by the author before publication. Tests gate the data transforms. Commits carry an AI co-author line. Details in `AI_USE.md`.

## Licence

Code: MIT. Derived data: CC BY 4.0, except files derived from ANEEL registers (ODbL). Source data keep their own terms.
