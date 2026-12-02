# soba_browser_matchups

[![CI](https://github.com/umr-lops/soba_browser_matchups/actions/workflows/ci.yml/badge.svg)](https://github.com/umr-lops/soba_browser_matchups/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.9%2B-blue)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/github/license/umr-lops/soba_browser_matchups)](LICENSE)
[![Page](https://img.shields.io/badge/page-sar__matchups-0073e6)](https://www.ifremer.fr/cerweb/datarmor/sar_matchups/)

A static web page to browse the Sentinel-1 matchups written by [soba_matchups](https://github.com/umr-lops/soba_matchups): a filterable list, a chart of the Items over time, and a map of the footprints and reference points of the matchup you click. The map can keep only the imagettes also matched by another reference.

Published at https://www.ifremer.fr/cerweb/datarmor/sar_matchups/

## Usage

```
pip install .
soba_browser_matchups update --root MATCHUPS --web WEB_FOLDER
```

This reads the run folders under `MATCHUPS` (`manifest.json` and `items/*.json`) and writes `index.html`, `data/<path>.json` (one file per matchup) and `leaflet/` in `WEB_FOLDER`, which must already exist. A data file is rewritten only when its manifest is newer. The page makes no request to a web service, and the package has no dependency beyond Python 3.9.

Exit code 0: all written. 1: the page was written but some matchups failed. 2: nothing changed.

The page fetches its data files, so serve the folder over HTTP: opening `index.html` from disk does not work.

## Daily update

`apptainer.def` builds the image (`apptainer build soba_browser_matchups.sif apptainer.def`). The Airflow DAG `sentinel1_soba_matchups_page` runs `soba_browser_matchups update` from it every day.

## Development

```
pip install -e ".[dev]"
pytest
ruff check .
```

## License

MIT
