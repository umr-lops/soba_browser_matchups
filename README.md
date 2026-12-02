# soba_browser_matchups

A static web page to browse the Sentinel-1 matchups written by
[soba_matchups](https://github.com/umr-lops/soba_matchups): the list of matchups with filters and a
chart of the number of Items over time, and a map of the footprints and reference points of the
matchup you click.

Published at https://www.ifremer.fr/cerweb/datarmor/sar_matchups/

## What it builds

`soba_browser_matchups update` reads the run folders (`manifest.json` and `items/*.json` of each
matchup) and writes, in the web folder:

```
index.html          the page, with the list of matchups inside (read from the manifests only)
data/<path>.json    one compact file per matchup: footprints, reference points and main properties
leaflet/            Leaflet and the coastlines, bundled (the page makes no request to a web service)
```

The page fetches `data/<path>.json` when a row is clicked. A data file is rewritten only when the
manifest of its matchup is newer, so a daily update reads the new days only. The data files are written
before the page, and the page replaces `index.html` in one rename: a visitor never sees a page that
points at a file that does not exist yet.

The run folders are read in every layout in use:

```
<reference>/<collection>/<day>/<ocn|slc|grd>/<mode>     soba_matchups spec
<reference>/<product>/<ocn|slc|grd>/<mode>/<day>
<reference>/<product>/<day>                             oldest runs
```

## Usage

```
soba_browser_matchups update [--root MATCHUPS] [--web WEB_FOLDER] [--force]
```

Exit code 0: everything written. 1: the page was written but the data file of some matchups failed (each
is listed). 2: nothing was changed (matchup root not found, no run under it, web folder not writable).

No dependency beyond Python 3.9.

## Image and daily update

`apptainer.def` builds the image (`apptainer build soba_browser_matchups.sif apptainer.def`). The Airflow DAG
`sentinel1_soba_matchups_page` (airflow-aas-dags-siam) runs `soba_browser_matchups update` from that image
every day. The tool lives in this repository only: nothing else is copied to the cluster.

## Development

```
pip install -e ".[dev]"
pytest
ruff check .
```

The tests build small run trees around one real STAC Item (`tests/data/hscat_item.json`).
