"""Command line: ``soba_browser_matchups update`` rebuilds the page from the matchup run folders."""

import argparse
import datetime
import filecmp
import os
import shutil
import sys
from importlib import resources

from . import index, mapdata

DEFAULT_ROOT = "/scale/project/lops-siam-sentinel1-workbench/data/ifremer/soba_matchups"
DEFAULT_WEB = "/legacy/project/cersat/public/cache/public/http/sar_matchups"


def _asset(name):
    return resources.files("soba_browser_matchups").joinpath("assets", name)


def sync_leaflet(web):
    """Copy the bundled Leaflet folder to the web folder; a file that is already identical stays."""
    source = _asset("leaflet")
    for path in sorted(p for p in source.rglob("*") if p.is_file()):
        relative = os.path.relpath(str(path), str(source))
        target = os.path.join(web, "leaflet", relative)
        if os.path.exists(target) and filecmp.cmp(str(path), target, shallow=False):
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(str(path), target + ".new")
        os.replace(target + ".new", target)


def update(root, web, force=False, log=print, rcm_days=None):
    """Write the data files, then the page; return the exit code (0 when everything was written).

    The data files come first, so the live page never points at a file that does not exist yet.
    A matchup whose data file fails is reported and the page of the others is still published, but
    the exit code is 1 so that a scheduler shows it. An empty tree or an unwritable web folder
    stops before anything is changed.

    The rcm rows go to one file per month (data/index/rcm/<month>.json), which the page loads on
    request; the page itself holds the other missions. rcm_days limits the rcm mission to the
    months of its last days (counted back from today, UTC): the older month files and data files
    are left as they are. None reads every day. The other missions are always read in full.
    """
    if not os.path.isdir(root):
        log("Root folder not found: %s" % root)
        return 2
    if not (os.path.isdir(web) and os.access(web, os.W_OK)):
        log("Not a writable folder: %s" % web)
        return 2
    since = None
    if rcm_days:
        since = index.month_start((datetime.datetime.now(datetime.timezone.utc).date()
                                   - datetime.timedelta(days=rcm_days)).isoformat())
    runs, skipped = index.collect(root, since)
    if not runs:
        log("No run found under %s; the page was not changed" % root)
        return 2
    sync_leaflet(web)
    counts = mapdata.write_all(root, os.path.join(web, "data"), force=force, log=log, rcm_since=since)
    log("data: %(written)d written (%(bytes)d bytes), %(up_to_date)d up to date, "
        "%(empty)d without matches, %(failed)d failed" % counts)
    rcm_months = index.write_rcm_months(runs, os.path.join(web, "data"))
    log("rcm: %d month files written" % len(rcm_months))
    rcm = index.rcm_summary(os.path.join(web, "data"))
    runs = [r for r in runs if r["mission"] != "rcm"]
    page = index.render(_asset("template.html").read_text(encoding="utf-8"), runs, rcm)
    target = os.path.join(web, "index.html")
    with open(target + ".new", "w", encoding="utf-8") as stream:
        stream.write(page)
    os.chmod(target + ".new", 0o664)
    os.replace(target + ".new", target)
    log("page: %d matchups (%d with matches, %d items) written to %s"
        % (len(runs), sum(1 for r in runs if r["items"]), sum(r["items"] for r in runs), target))
    for name, reason in skipped[:10]:
        log("skipped %s: %s" % (name, reason))
    return 1 if counts["failed"] else 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="soba_browser_matchups", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    up = commands.add_parser("update", help="rebuild the data files and the page")
    up.add_argument("--root", default=DEFAULT_ROOT, help="folder that holds scat/, swot/, alti/, buoy/")
    up.add_argument("--web", default=DEFAULT_WEB, help="folder served by the web server")
    up.add_argument("--force", action="store_true", help="rewrite data files that are up to date")
    up.add_argument(
        "--rcm-days", type=int, default=None, metavar="N",
        help="rebuild only the months of the last N days of the rcm mission (default: every day)",
    )
    args = parser.parse_args(argv)
    return update(
        os.path.abspath(args.root), os.path.abspath(args.web), force=args.force, rcm_days=args.rcm_days
    )


if __name__ == "__main__":
    sys.exit(main())
