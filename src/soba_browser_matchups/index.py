"""The list of matchups shown in the page: one row per run folder, read from its manifest.

``collect(root)`` walks the root for run folders (a folder holding a manifest.json) and reads only
each manifest, never the STAC Items. The day may sit anywhere below the reference folder, so every
layout in use is read:

    <reference>/<collection>/<day>/<ocn|slc|grd>/<mode>     the soba_matchups spec
    <reference>/<product>/<ocn|slc|grd>/<mode>/<day>
    <reference>/<product>/<day>                             the oldest runs

A mission folder may come first: ``s1/`` for Sentinel-1 or ``rcm/`` for the RADARSAT Constellation
Mission. A run with none is Sentinel-1. An RCM run ends in ``<grd|slc>/<beam>``, and its beam
(``sc50ma``) is the mode shown.

``render(template, runs)`` writes the rows into the data block of the page template.
"""

import datetime
import json
import os
import re

DATA_BLOCK = re.compile(r'(<script id="data" type="application/json">)(.*?)(</script>)', re.S)
# Map data of one matchup: one file per run, written next to the page by the map builder.
MAP_LOADER = """// The data file is columnar (see mapdata.py); this gives back the Items the map draws.
function expandMap(d) {
  const items = d.items.map(it => {
    const properties = Object.assign({}, d.shared, it.p);
    if (it.s !== undefined) properties["sarmatchup:sar_safe"] = d.safes[it.s];
    return {
      id: it.i, name: it.n, rings: it.r, footprint: it.r[0] || [], properties,
      points: it.t.map(v => { const p = {ref_file: d.files[v[0]]}; d.keys.forEach((k, j) => { if (v[j + 1] !== null) p[k] = v[j + 1]; }); return p; }),
    };
  });
  return {created_utc: d.created_utc, items};
}
function loadMap(row) {
  return fetch("data/" + row.path + ".json").then(r => { if (!r.ok) throw new Error("no data"); return r.json(); }).then(expandMap);
}"""
BANNER = re.compile(r'<div class="placeholder">.*?</div>\s*', re.S)
DAYS = re.compile(r"\d{4}-\d{2}-\d{2}")
# Reference type of the first folder below the root, and the product label when the path has none.
DAGS = {"scat": None, "swot": "podaac-swot-karin-l2-windwave", "alti": None, "buoy": None}
# The product name shown in the page, for the folders that name a collection and not the product:
# (reference, folder) -> name. The folder stays the path of the matchup (the data file is named after
# it); scatterometer folders (hscat_hy-2b_25km, ...) are already the product and are left as they are.
PRODUCT_NAMES = {
    ("alti", "cmems"): "cmems-alti-l3-vavh",
    ("alti", "cci"): "cci-seatstate_alti_l2p-v5",
    ("alti", "c3s"): "c3s-wave-l2p-interim",
    ("swot", "d0"): "swot_d0",
    ("swot", "d2"): "swot_d2",
}
# The mission folders that may come first below the root; a path without one is Sentinel-1.
MISSIONS = {"s1", "rcm"}
TYPES = ("ocn", "slc", "grd")
# Folder levels that name the SAR product type or mode, not the reference product. The tree is
# <reference>/<product>/<ocn|slc>/<mode>/<day>; runs written before it have no such levels.
LEVELS = {"ocn", "slc", "grd", "wv", "iw", "ew", "sm"}


def find_runs(root, rcm_since=None):
    """Yield the folder of every run below root; replaced and temporary folders are left out.

    With rcm_since (a day, YYYY-MM-DD), the day folders of the rcm mission before it are not
    entered, so their manifests are never read: the rcm tree holds one run per day, product and
    beam since 2019, far more than a page can list. The other missions are read in full.
    """
    for folder, dirs, files in os.walk(root):
        # A run holds items/ and manifest.json: never look inside it, and skip aside folders.
        dirs[:] = [d for d in dirs if ".replaced-" not in d and not d.startswith(".soba-")]
        if rcm_since and os.path.relpath(folder, root).split(os.sep)[0] == "rcm":
            dirs[:] = [d for d in dirs if not (DAYS.fullmatch(d) and d < rcm_since)]
        if "manifest.json" in files:
            dirs[:] = []
            yield folder


def describe(root, folder):
    """Return the row of one run, or (None, reason) when its path or manifest is unusable."""
    relative = os.path.relpath(folder, root).replace(os.sep, "/")
    parts = relative.split("/")
    mission = "s1"
    if parts[0] in MISSIONS:
        mission, parts = parts[0], parts[1:]
    # The first date below the reference folder is the matched day; what follows it may only be
    # the product type and the SAR mode.
    days = [i for i, p in enumerate(parts) if i > 0 and DAYS.fullmatch(p)]
    after = parts[days[0] + 1 :] if days else []
    # An RCM run ends in <grd|slc>/<beam>, and its beam is any folder name.
    if mission == "rcm":
        after_ok = len(after) <= 2 and (not after or after[0] in TYPES)
    else:
        after_ok = all(p in LEVELS for p in after)
    if parts[0] not in DAGS or not days or not after_ok:
        return None, "path is not [<mission>/]<reference>/.../<day>[/<type>/<mode>]"
    before, day = parts[1 : days[0]], parts[days[0]]
    try:
        with open(os.path.join(folder, "manifest.json")) as stream:
            manifest = json.load(stream)
    except (OSError, ValueError) as exc:
        return None, "manifest unreadable: %s" % exc
    recipe = manifest.get("resolved_recipe") or {}
    product = "/".join(p for p in before if p not in LEVELS) or DAGS[parts[0]]
    product = PRODUCT_NAMES.get((parts[0], product), product)
    in_path = [p for p in before + after if p in LEVELS]
    beam = after[1] if mission == "rcm" and len(after) == 2 else None
    coast = manifest.get("distance_to_coast")
    return (
        {
            "mission": mission,
            "dag": parts[0],
            "product": product,
            "day": day,
            # Manifests written before product_type existed are OCN.
            "type": str(
                recipe.get("product_type") or next((p for p in in_path if p in TYPES), "ocn")
            ).upper(),
            "mode": str(
                beam
                or manifest.get("sar_mode")
                or recipe.get("sar_mode")
                or next((p for p in in_path if p not in TYPES), "wv" if mission == "s1" else "")
            ).upper(),
            # The satellites of the run (S1A, S1C, ...); "mission" above is the programme.
            "satellites": sorted(recipe.get("sar_missions") or []),
            "items": int(manifest.get("stac_items") or 0),
            "points": int(manifest.get("matchup_imagette_cell_rows") or 0),
            "generated": manifest.get("created_utc"),
            "status": manifest.get("status") or "unknown",
            "schema": manifest.get("schema_version"),
            "dist": coast.get("status", "absent") if isinstance(coast, dict) else "absent",
            "angles": "sar_angles" in manifest,
            "root": root,
            "path": relative,
        },
        None,
    )


def collect(root, rcm_since=None):
    """Return (runs, skipped): the rows of every run folder below root, and the folders left out."""
    runs, skipped = [], []
    for folder in find_runs(root, rcm_since):
        row, reason = describe(root, folder)
        if row is None:
            skipped.append((os.path.relpath(folder, root), reason))
        else:
            runs.append(row)
    runs.sort(key=lambda r: (r["dag"], r["product"], r["day"], r["type"]))
    return runs, skipped


def render(template, runs, rcm_since=None):
    """Return the page: the template with the rows in its data block and the map loader in place.

    rcm_since, when given, is written in the data block so that the page says which day the rcm
    runs start on.
    """
    if len(DATA_BLOCK.findall(template)) != 1:
        raise ValueError('The page needs exactly one <script id="data" type="application/json"> block')
    built = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    data = json.dumps(
        {"built": built, "runs": runs, **({"rcm_since": rcm_since} if rcm_since else {})},
        separators=(",", ":"),
    )
    # "</" would end the script block early; no run field holds it, but make sure.
    data = data.replace("</", "<\\/")
    page = DATA_BLOCK.sub(lambda m: m.group(1) + data + m.group(3), template)
    page = BANNER.sub("", page)
    return page.replace("/*MAPLOADER*/", MAP_LOADER)
