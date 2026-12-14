# Use of AI in this project

This project was built with Claude Code (Anthropic, model Claude Opus 5.5) working in the author's terminal. This note says what the AI did, what checks its work, and what is still the author's job.

## What the AI did

- Drafted the pipeline code, the tests, the site pages and these documents.
- Searched the web and read primary sources for the policy panels. Every policy statement has a row in `CLAIMS.csv` with its source and how it was checked.
- Ran the pipeline, inspected the outputs and logged the problems it found in `DATA_ISSUES.md`.
- Made the choices marked "Default" in `DECISIONS.md` while the author was away.

## What checks its work

- **Tests.** Known-answer tests for the metrics (synthetic ramps, DST days, missing hours), the source mappings and the download manifest.
- **Two ways.** Six headline numbers are computed with pandas and again with DuckDB SQL.
- **Outside references.** Our figures are compared with Ember's published numbers for California and Germany. EIA-930 is compared with CAISO's own files, Energy-Charts with SMARD, and ONS with Ember's monthly data.
- **Provenance.** Every download is listed with its URL, size and SHA-256 in `data/manifest.csv`.
- **Numbers in the text.** They are inserted from the pipeline outputs by code, not typed.
- **Claims register.** Statements about laws and decisions link to the source. Where a primary page could not be read directly, the row says so and the confidence is lowered.

## What the author owns

- The question, the choice of grids and the framing.
- Review of the methods, the code changes and every chapter before publishing.
- The final wording of anything published under his name.

## Commits

Commits made with AI help carry a `Co-Authored-By: Claude` line.
