"""The map data of the page: one compact JSON file per matchup.

For each matchup (a folder with manifest.json and items/*.json) ``write_all`` writes
<out>/<path>.json, the file the page fetches when a row is clicked. The file holds, for each STAC
Item, the footprint, the reference points and the main properties; it is an extract, not a copy:
the STAC JSON stays where it is.

The file is columnar to stay small: the names of the point fields appear once ("keys"), each point
is a list of values in that order, the reference file names and the SAFE names are listed once and
referred to by position, and the properties every Item shares are written once ("shared"). The
page expands it back.

A file is rewritten only when the manifest of the matchup is newer than the file (or with
``force``), so a daily pass reads only the new days. Nothing is written under the root of the
matchups.
"""

import json
import os

# Point fields the page does not use, left out to keep the files small.
DROP = {"record_id"}


def rounded(value):
    """Round floats to 4 decimals (11 m on a position): below any field's resolution, shorter in JSON."""
    return round(value, 4) if isinstance(value, float) else value


def rings(geometry):
    """Return the footprint as a list of rings of [lon, lat] (a polygon cut at the dateline has two)."""
    if geometry["type"] == "Polygon":
        polygons = [geometry["coordinates"]]
    elif geometry["type"] == "MultiPolygon":
        polygons = geometry["coordinates"]
    else:
        return []
    return [[[rounded(x), rounded(y)] for x, y in polygon[0]] for polygon in polygons]


def extract(item):
    """Return the compact form of one STAC Item."""
    properties = item["properties"]
    points = []
    for group in properties.get("sarmatchup:matchups", []):
        for point in group.get("points", []):
            row = {k: rounded(v) for k, v in point.items() if k not in DROP}
            row["ref_file"] = group.get("reference_file")
            points.append(row)
    kept = {k: v for k, v in properties.items() if k != "sarmatchup:matchups"}
    found = rings(item["geometry"])
    return {
        "id": item["id"],
        "name": os.path.splitext(item.get("title") or item["id"])[0],
        "rings": found,
        "footprint": found[0] if found else [],
        "properties": kept,
        "points": points,
    }


def pack(items):
    """Return the columnar form of the compact Items (see the module text)."""
    keys, files, safes = [], [], []
    for item in items:
        for point in item["points"]:
            for k in point:
                if k != "ref_file" and k not in keys:
                    keys.append(k)
    shared = {}
    if items:
        shared = {
            k: v
            for k, v in items[0]["properties"].items()
            if all(i["properties"].get(k) == v for i in items)
        }

    def index(table, value):
        if value not in table:
            table.append(value)
        return table.index(value)

    packed = []
    for item in items:
        props = {k: v for k, v in item["properties"].items() if k not in shared}
        entry = {"i": item["id"], "n": item["name"], "r": item["rings"], "p": props}
        if "sarmatchup:sar_safe" in props:
            entry["p"] = {k: v for k, v in props.items() if k != "sarmatchup:sar_safe"}
            entry["s"] = index(safes, props["sarmatchup:sar_safe"])
        entry["t"] = [
            [index(files, point.get("ref_file"))] + [point.get(k) for k in keys] for point in item["points"]
        ]
        packed.append(entry)
    return {"v": 2, "keys": keys, "files": files, "safes": safes, "shared": shared, "items": packed}


def build_one(folder, target):
    """Write the data file of one matchup; return its size in bytes."""
    items = []
    names = sorted(n for n in os.listdir(os.path.join(folder, "items")) if n.endswith(".json"))
    for name in names:
        with open(os.path.join(folder, "items", name)) as stream:
            item = json.load(stream)
        compact = extract(item)
        compact["name"] = name[: -len(".json")]
        if compact["points"]:
            items.append(compact)
    with open(os.path.join(folder, "manifest.json")) as stream:
        created = json.load(stream).get("created_utc")
    data = {"created_utc": created, **pack(items)}
    os.makedirs(os.path.dirname(target), exist_ok=True)
    temporary = target + ".tmp"
    with open(temporary, "w") as stream:
        json.dump(data, stream, separators=(",", ":"), allow_nan=False)
    os.replace(temporary, target)
    return os.path.getsize(target)


def find_matchups(root):
    """Yield the folder of every matchup below root; replaced and temporary folders are left out."""
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if ".replaced-" not in d and not d.startswith(".soba-")]
        if "manifest.json" in files:
            dirs[:] = []
            yield folder


def write_all(root, out, only="", force=False, log=print):
    """Write the data file of every matchup below root that needs one.

    Return a dict of counts: written, bytes, up_to_date, empty, failed. A matchup that fails is
    reported through ``log`` and the others are still written.
    """
    counts = {"written": 0, "bytes": 0, "up_to_date": 0, "empty": 0, "failed": 0}
    for folder in sorted(find_matchups(root)):
        relative = os.path.relpath(folder, root).replace(os.sep, "/")
        if only not in relative:
            continue
        manifest = os.path.join(folder, "manifest.json")
        try:
            with open(manifest) as stream:
                if not json.load(stream).get("stac_items"):
                    counts["empty"] += 1
                    continue
            target = os.path.join(out, relative + ".json")
            current = os.path.exists(target) and os.path.getmtime(target) >= os.path.getmtime(manifest)
            if current and not force:
                counts["up_to_date"] += 1
                continue
            counts["bytes"] += build_one(folder, target)
            counts["written"] += 1
        except (OSError, ValueError, KeyError) as exc:
            counts["failed"] += 1
            log("FAILED %s: %s" % (relative, exc))
    return counts
