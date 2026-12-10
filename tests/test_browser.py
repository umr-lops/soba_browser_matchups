"""Tests of the page builders on small fake run trees (one real STAC Item as the sample)."""

import json
import os
import shutil
import time
from pathlib import Path

import pytest

from soba_browser_matchups import cli, index, mapdata

ITEM = Path(__file__).parent / "data" / "hscat_item.json"


def add_run(root, relative, items=1, created="2026-11-27T10:00:00Z", item_text=None, **recipe):
    folder = Path(root) / relative
    (folder / "items").mkdir(parents=True)
    for number in range(items):
        (folder / "items" / f"item{number}.json").write_text(item_text or ITEM.read_text())
    manifest = {
        "stac_items": items,
        "matchup_imagette_cell_rows": items,
        "created_utc": created,
        "status": "complete",
        "schema_version": 24,
        "resolved_recipe": {"sar_missions": ["S1C"], **recipe},
    }
    (folder / "manifest.json").write_text(json.dumps(manifest))
    return folder


def expand(data):
    """The page's expandMap, in Python: the Items the map draws, from a data file."""
    items = []
    for it in data["items"]:
        properties = {**data["shared"], **it["p"]}
        if "s" in it:
            properties["sarmatchup:sar_safe"] = data["safes"][it["s"]]
        points = []
        for values in it["t"]:
            point = {"ref_file": data["files"][values[0]]}
            point.update({k: v for k, v in zip(data["keys"], values[1:]) if v is not None})
            points.append(point)
        items.append(
            {"id": it["i"], "name": it["n"], "rings": it["r"], "properties": properties, "points": points}
        )
    return items


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "root"
    add_run(root, "scat/hscat_hy-2b_25km/2026-11-10")                              # the oldest layout
    add_run(root, "alti/cci/2026-11-11")
    add_run(root, "swot/2026-11-12")
    add_run(root, "scat/hscat/hy-2b/25km/ocn/wv/2026-11-13", product_type="OCN", sar_mode="WV")
    add_run(root, "swot/d0/2026-11-20/ocn/wv", product_type="OCN", sar_mode="WV")  # the spec layout
    add_run(root, "swot/d2/2026-11-20/slc/iw", product_type="SLC", sar_mode="IW")
    add_run(root, "scat/hscat/2026-11-21/grd/iw", product_type="GRD", sar_mode="IW")
    return root


def test_every_layout_is_read_with_its_day_product_type_and_mode(tree):
    runs, skipped = index.collect(str(tree))
    by_path = {r["path"]: r for r in runs}
    assert skipped == [] and len(runs) == 7
    old = by_path["scat/hscat_hy-2b_25km/2026-11-10"]
    assert (old["day"], old["type"], old["mode"]) == ("2026-11-10", "OCN", "WV")
    assert old["product"] == "hscat_hy-2b_25km"
    assert by_path["swot/2026-11-12"]["product"] == "podaac-swot-karin-l2-windwave"
    spec = by_path["swot/d2/2026-11-20/slc/iw"]
    assert (spec["day"], spec["type"], spec["mode"]) == ("2026-11-20", "SLC", "IW")
    assert spec["product"] == "swot_d2"
    assert by_path["scat/hscat/2026-11-21/grd/iw"]["type"] == "GRD"
    assert by_path["scat/hscat/hy-2b/25km/ocn/wv/2026-11-13"]["product"] == "hscat/hy-2b/25km"


def test_products_carry_their_product_name_and_the_path_stays_the_folder(tree):
    add_run(tree, "alti/cmems/2026-11-22/ocn/wv")
    add_run(tree, "alti/cmems/2026-11-23")
    add_run(tree, "alti/cci/2026-11-23/ocn/wv")
    add_run(tree, "alti/c3s/2026-11-23/ocn/wv")
    add_run(tree, "swot/d0/2026-11-23/ocn/iw")
    runs, _ = index.collect(str(tree))
    by_path = {r["path"]: r for r in runs}
    assert by_path["alti/cmems/2026-11-22/ocn/wv"]["product"] == "cmems-alti-l3-vavh"
    assert by_path["alti/cmems/2026-11-23"]["product"] == "cmems-alti-l3-vavh"
    assert by_path["alti/cci/2026-11-11"]["product"] == "cci-seatstate_alti_l2p-v5"
    assert by_path["alti/cci/2026-11-23/ocn/wv"]["product"] == "cci-seatstate_alti_l2p-v5"
    assert by_path["alti/c3s/2026-11-23/ocn/wv"]["product"] == "c3s-wave-l2p-interim"
    assert by_path["swot/d0/2026-11-20/ocn/wv"]["product"] == "swot_d0"
    assert by_path["swot/d0/2026-11-23/ocn/iw"]["product"] == "swot_d0"
    # a scatterometer product is not renamed; a name is mapped only under its own reference
    assert by_path["scat/hscat_hy-2b_25km/2026-11-10"]["product"] == "hscat_hy-2b_25km"
    add_run(tree, "scat/cci/2026-11-24")
    runs, _ = index.collect(str(tree))
    assert {r["path"]: r for r in runs}["scat/cci/2026-11-24"]["product"] == "cci"


def test_aside_temporary_bad_and_manifestless_folders_are_left_out(tree):
    add_run(tree, "alti/cci/2026-11-23.replaced-20261124T000000")
    add_run(tree, "alti/cci/.soba-tmp-1")
    add_run(tree, "scat/hscat/notaday/ocn/wv")
    add_run(tree, "swot/d0/2026-11-25/something/else")   # after the day: neither a type nor a mode
    (tree / "swot/d0/2026-11-24/ocn/wv/items").mkdir(parents=True)
    runs, skipped = index.collect(str(tree))
    assert len(runs) == 7
    assert sorted(s[0] for s in skipped) == ["scat/hscat/notaday/ocn/wv", "swot/d0/2026-11-25/something/else"]


def test_a_data_file_gives_back_the_item_it_was_made_from(tmp_path, tree):
    out = tmp_path / "data"
    counts = mapdata.write_all(str(tree), str(out))
    assert counts["written"] == 7 and counts["failed"] == 0
    data = json.loads((out / "swot/d0/2026-11-20/ocn/wv.json").read_text())
    (item,) = expand(data)
    source = json.loads(ITEM.read_text())
    assert item["id"] == source["id"]
    assert item["properties"]["sarmatchup:sar_safe"] == source["properties"]["sarmatchup:sar_safe"]
    sent = [p for g in source["properties"]["sarmatchup:matchups"] for p in g["points"]]
    assert len(item["points"]) == len(sent) > 0
    assert item["points"][0]["ref_lon"] == pytest.approx(sent[0]["ref_lon"], abs=1e-4)


def test_only_a_matchup_newer_than_its_data_file_is_rewritten(tmp_path, tree):
    out = tmp_path / "data"
    mapdata.write_all(str(tree), str(out))
    before = {p: p.stat().st_mtime_ns for p in out.rglob("*.json")}
    time.sleep(0.05)
    again = mapdata.write_all(str(tree), str(out))
    assert again["written"] == 0 and again["up_to_date"] == 7
    assert before == {p: p.stat().st_mtime_ns for p in out.rglob("*.json")}
    manifest = tree / "swot/2026-11-12" / "manifest.json"
    future = time.time() + 5
    os.utime(manifest, (future, future))
    assert mapdata.write_all(str(tree), str(out))["written"] == 1
    assert mapdata.write_all(str(tree), str(out), force=True)["written"] == 7


def test_a_run_without_matches_gets_no_data_file_and_a_broken_one_is_counted(tmp_path, tree):
    add_run(tree, "alti/cmems/2026-11-22/ocn/wv", items=0)
    add_run(tree, "swot/d0/2026-11-22/ocn/wv", item_text="{ not json")
    messages = []
    counts = mapdata.write_all(str(tree), str(tmp_path / "data"), log=messages.append)
    assert counts["empty"] == 1 and counts["failed"] == 1 and counts["written"] == 7
    assert not (tmp_path / "data/alti/cmems/2026-11-22/ocn/wv.json").exists()
    assert "swot/d0/2026-11-22/ocn/wv" in messages[0]


def test_the_first_update_writes_data_page_and_leaflet(tmp_path, tree):
    web = tmp_path / "web"
    web.mkdir()
    assert cli.update(str(tree), str(web), log=lambda m: None) == 0
    page = (web / "index.html").read_text()
    assert page.count('"path":"swot/d2/2026-11-20/slc/iw"') == 1
    assert 'class="placeholder"' not in page and "/*MAPLOADER*/" not in page
    assert (web / "data/swot/d2/2026-11-20/slc/iw.json").is_file()
    assert (web / "leaflet/leaflet.js").is_file() and (web / "leaflet/images/marker-icon.png").is_file()
    assert not [p for p in web.rglob("*") if p.suffix in (".new", ".tmp")]
    assert oct((web / "index.html").stat().st_mode & 0o777) == "0o664"


def test_an_update_with_nothing_new_rewrites_no_data_file(tmp_path, tree):
    web = tmp_path / "web"
    web.mkdir()
    cli.update(str(tree), str(web), log=lambda m: None)
    before = {p: p.stat().st_mtime_ns for p in (web / "data").rglob("*.json")}
    time.sleep(0.05)
    assert cli.update(str(tree), str(web), log=lambda m: None) == 0
    assert before == {p: p.stat().st_mtime_ns for p in (web / "data").rglob("*.json")}


def test_a_new_day_adds_its_file_and_its_row_only(tmp_path, tree):
    web = tmp_path / "web"
    web.mkdir()
    cli.update(str(tree), str(web), log=lambda m: None)
    before = {p: p.stat().st_mtime_ns for p in (web / "data").rglob("*.json")}
    time.sleep(0.05)
    add_run(tree, "swot/d0/2026-11-21/ocn/wv")
    assert cli.update(str(tree), str(web), log=lambda m: None) == 0
    assert (web / "data/swot/d0/2026-11-21/ocn/wv.json").is_file()
    assert before == {p: p.stat().st_mtime_ns for p in before}
    assert "swot/d0/2026-11-21/ocn/wv" in (web / "index.html").read_text()


def test_a_broken_matchup_gives_exit_1_but_the_page_is_still_published(tmp_path, tree):
    web = tmp_path / "web"
    web.mkdir()
    add_run(tree, "swot/d0/2026-11-22/ocn/wv", item_text="{ not json")
    assert cli.update(str(tree), str(web), log=lambda m: None) == 1
    assert "swot/d0/2026-11-22/ocn/wv" in (web / "index.html").read_text()


def test_nothing_is_changed_for_an_empty_tree_an_unwritable_web_folder_or_a_missing_root(tmp_path, tree):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("old page")
    empty = tmp_path / "empty"
    empty.mkdir()
    assert cli.update(str(empty), str(web), log=lambda m: None) == 2
    assert cli.update(str(tmp_path / "nope"), str(web), log=lambda m: None) == 2
    assert cli.update(str(tree), str(tmp_path / "no_web"), log=lambda m: None) == 2
    assert (web / "index.html").read_text() == "old page" and not (web / "data").exists()
    if os.geteuid() != 0:
        web.chmod(0o555)
        try:
            assert cli.update(str(tree), str(web), log=lambda m: None) == 2
        finally:
            web.chmod(0o775)


def test_a_changed_leaflet_file_is_replaced_and_an_identical_one_is_left(tmp_path, tree):
    web = tmp_path / "web"
    web.mkdir()
    cli.update(str(tree), str(web), log=lambda m: None)
    leaflet = web / "leaflet" / "leaflet.css"
    stamp = leaflet.stat().st_mtime_ns
    cli.sync_leaflet(str(web))
    assert leaflet.stat().st_mtime_ns == stamp
    leaflet.write_text("changed")
    cli.sync_leaflet(str(web))
    assert leaflet.read_text() != "changed"


def test_the_command_line_runs_update(tmp_path, tree):
    web = tmp_path / "web"
    web.mkdir()
    assert cli.main(["update", "--root", str(tree), "--web", str(web)]) == 0
    assert (web / "index.html").is_file()
    shutil.rmtree(web / "data")


def test_the_page_has_no_points_per_footprint_menu_but_a_checkbox_for_the_selected_imagette(tmp_path, tree):
    """Drawing every point of every footprint crashed the page: all points are for one imagette only."""
    web = tmp_path / "web"
    web.mkdir()
    cli.update(str(tree), str(web), log=lambda m: None)
    page = (web / "index.html").read_text()
    assert "Points per footprint" not in page and 'id="limit"' not in page
    assert "LIMIT === Infinity" not in page and "LIMIT =" not in page.replace("const LIMIT = 5", "")
    assert 'id="t-all"' in page and "shownIdx" in page and "it.id === selId" in page


def test_the_page_has_a_reference_select_that_keeps_only_the_imagettes_both_matched(tmp_path, tree):
    """Colocations are joined in the page on the imagette name: no new data file and no server."""
    web = tmp_path / "web"
    web.mkdir()
    cli.update(str(tree), str(web), log=lambda m: None)
    page = (web / "index.html").read_text()
    assert 'id="co-sel"' in page and "Also matched by" in page
    assert "coVisible" in page and "coHits" in page and 'on("click", () => select(id))' in page
    assert "Nearest points between the two references" not in page and "median" not in page.lower()


def test_buoy_runs_are_read_and_the_page_knows_the_reference_and_the_wave_height(tree, tmp_path):
    add_run(tree, "buoy/ndbc_tao_cmems/2026-12-08/ocn/wv", product_type="OCN", sar_mode="WV")
    add_run(tree, "buoy/wv_cmems-cersat/2026-12-08/ocn/wv", product_type="OCN", sar_mode="WV")
    runs, skipped = index.collect(str(tree))
    buoys = {r["path"]: r for r in runs if r["dag"] == "buoy"}
    assert skipped == [] and len(buoys) == 2
    row = buoys["buoy/wv_cmems-cersat/2026-12-08/ocn/wv"]
    assert (row["product"], row["day"], row["type"], row["mode"]) == (
        "wv_cmems-cersat",
        "2026-12-08",
        "OCN",
        "WV",
    )
    template = (Path(index.__file__).parent / "assets" / "template.html").read_text()
    assert 'buoy: "Buoy"' in template and 'swh: "m"' in template


def test_a_mission_folder_gives_the_mission_and_an_rcm_beam_is_the_mode(tree):
    add_run(tree, "s1/alti/c3s/2026-12-08/ocn/wv", product_type="OCN", sar_mode="WV")
    add_run(tree, "rcm/scat/hscat_hy-2b_25km/2026-12-08/grd/sc50ma", sar_missions=["RCM1", "RCM2"])
    add_run(tree, "rcm/buoy/wv_cmems-cersat/2026-12-09/slc/sc30mb", sar_missions=["RCM3"])
    runs, skipped = index.collect(str(tree))
    by_path = {r["path"]: r for r in runs}
    assert skipped == []
    # No mission folder means Sentinel-1, so the older layouts are read as before.
    assert by_path["alti/cci/2026-11-11"]["mission"] == "s1"
    assert by_path["swot/d0/2026-11-20/ocn/wv"]["mission"] == "s1"
    s1 = by_path["s1/alti/c3s/2026-12-08/ocn/wv"]
    assert (s1["mission"], s1["dag"], s1["product"], s1["mode"]) == (
        "s1",
        "alti",
        "c3s-wave-l2p-interim",
        "WV",
    )
    rcm = by_path["rcm/scat/hscat_hy-2b_25km/2026-12-08/grd/sc50ma"]
    assert (rcm["mission"], rcm["type"], rcm["mode"], rcm["day"]) == (
        "rcm",
        "GRD",
        "SC50MA",
        "2026-12-08",
    )
    # The satellites of the run are their own field, not the mission.
    assert rcm["satellites"] == ["RCM1", "RCM2"] and "missions" not in rcm
    buoy = by_path["rcm/buoy/wv_cmems-cersat/2026-12-09/slc/sc30mb"]
    assert (buoy["dag"], buoy["type"], buoy["mode"]) == ("buoy", "SLC", "SC30MB")


def test_an_rcm_run_with_an_unknown_ending_is_still_left_out(tree):
    add_run(tree, "rcm/scat/hscat_hy-2b_25km/2026-12-08/grd/sc50ma/extra")
    add_run(tree, "rcm/scat/hscat_hy-2b_25km/2026-12-08/xyz/sc50ma")
    runs, skipped = index.collect(str(tree))
    assert len(skipped) == 2 and all("rcm/" in path for path, _ in skipped)
    assert not [r for r in runs if r["mission"] == "rcm"]


def test_the_page_has_a_mission_filter_and_the_satellite_filter_is_renamed(tmp_path, tree):
    template = (Path(index.__file__).parent / "assets" / "template.html").read_text()
    assert 'id="f-mission"' in template and 'id="f-satellite"' in template
    assert "r.satellites.includes" in template and "r.missions" not in template
    assert "r.mission === curRow.mission" in template  # co-located matchups stay in one mission


def test_rcm_days_limit_the_rcm_walk_and_leave_the_other_missions_whole(tree, tmp_path):
    add_run(tree, "rcm/scat/hscat_hy-2b_25km/2026-11-01/grd/sc50ma")
    add_run(tree, "rcm/scat/hscat_hy-2b_25km/2026-12-05/grd/sc50ma")
    add_run(tree, "rcm/alti/cci/2026-12-08/slc/sc30mb")
    add_run(tree, "s1/alti/c3s/2026-11-02/ocn/wv", product_type="OCN", sar_mode="WV")
    # An old RCM manifest that cannot be read would make the run fail or be skipped: it must
    # not even be opened.
    old = tree / "rcm/scat/hscat_hy-2b_25km/2026-11-01/grd/sc50ma/manifest.json"
    old.write_text("{ not json")
    everything = {p for p in index.find_runs(str(tree))}
    limited = {os.path.relpath(p, tree) for p in index.find_runs(str(tree), "2026-12-01")}
    assert "rcm/scat/hscat_hy-2b_25km/2026-11-01/grd/sc50ma" in {os.path.relpath(p, tree) for p in everything}
    assert limited >= {
        "rcm/scat/hscat_hy-2b_25km/2026-12-05/grd/sc50ma",
        "rcm/alti/cci/2026-12-08/slc/sc30mb",
        "s1/alti/c3s/2026-11-02/ocn/wv",  # an old Sentinel-1 day is still there
        "alti/cci/2026-11-11",  # and so is a run with no mission folder
    }
    assert "rcm/scat/hscat_hy-2b_25km/2026-11-01/grd/sc50ma" not in limited
    runs, skipped = index.collect(str(tree), "2026-12-01")
    assert skipped == [] and not [r for r in runs if r["mission"] == "rcm" and r["day"] < "2026-12-01"]
    assert len([r for r in runs if r["mission"] == "rcm"]) == 2


def rcm_tree(tree):
    add_run(tree, "rcm/scat/hscat_hy-2b_25km/2020-01-01/grd/sc50ma")
    add_run(tree, "rcm/scat/hscat_hy-2b_25km/2020-01-01/grd/sc30mb")
    add_run(tree, "rcm/alti/cci/2020-01-15/slc/sc50ma")
    add_run(tree, "rcm/alti/cci/2020-02-03/slc/sc50ma")
    add_run(tree, "rcm/alti/cci/2020-02-04/slc/sc50ma", items=0)  # no match: not listed


def test_the_rcm_rows_go_to_one_file_per_month_and_not_into_the_page(tmp_path, tree):
    rcm_tree(tree)
    web = tmp_path / "web"
    web.mkdir()
    assert cli.update(str(tree), str(web), log=lambda m: None) == 0
    months = sorted(p.name for p in (web / "data/index/rcm").glob("*.json"))
    assert months == ["2020-01.json", "2020-02.json"]
    january = json.loads((web / "data/index/rcm/2020-01.json").read_text())
    assert len(january) == 3 and {r["mission"] for r in january} == {"rcm"}
    assert {r["mode"] for r in january} == {"SC50MA", "SC30MB"}
    assert january == sorted(january, key=lambda r: (r["day"], r["dag"], r["product"], r["type"], r["mode"]))
    page = (web / "index.html").read_text()
    data = json.loads(index.DATA_BLOCK.search(page).group(2))
    assert not [r for r in data["runs"] if r["mission"] == "rcm"]
    assert [r for r in data["runs"] if r["mission"] == "s1" or r["dag"] == "scat"]  # the others stay
    assert data["rcm"]["months"] == {"2020-01": [3, 3, 3], "2020-02": [1, 1, 1]}
    assert data["rcm"]["values"]["mode"] == ["SC30MB", "SC50MA"]
    assert data["rcm"]["products"]["cci-seatstate_alti_l2p-v5"] == "alti"
    # the per-run data files are still written
    assert (web / "data/rcm/scat/hscat_hy-2b_25km/2020-01-01/grd/sc50ma.json").exists()


def test_rcm_days_rebuild_the_recent_months_and_keep_the_older_ones(tmp_path, tree):
    rcm_tree(tree)
    today = time.strftime("%Y-%m-%d", time.gmtime())
    add_run(tree, f"rcm/alti/cci/{today}/slc/sc50ma")
    web = tmp_path / "web"
    web.mkdir()
    assert cli.update(str(tree), str(web), log=lambda m: None) == 0
    january = web / "data/index/rcm/2020-01.json"
    before = january.read_text()
    january.write_text(before)  # same content; a rebuild would also give it back
    os.utime(january, (1, 1))
    assert cli.update(str(tree), str(web), log=lambda m: None, rcm_days=30) == 0
    assert os.path.getmtime(january) == 1  # an old month is not rewritten
    assert (web / f"data/index/rcm/{today[:7]}.json").exists()
    data = json.loads(index.DATA_BLOCK.search((web / "index.html").read_text()).group(2))
    assert set(data["rcm"]["months"]) == {"2020-01", "2020-02", today[:7]}  # but the page lists it


def test_a_tree_without_rcm_gives_a_page_without_the_month_list(tmp_path, tree):
    web = tmp_path / "web"
    web.mkdir()
    assert cli.update(str(tree), str(web), log=lambda m: None) == 0
    data = json.loads(index.DATA_BLOCK.search((web / "index.html").read_text()).group(2))
    assert "rcm" not in data and not (web / "data/index").exists()


def test_the_page_loads_one_rcm_month_at_a_time(tmp_path, tree):
    rcm_tree(tree)
    web = tmp_path / "web"
    web.mkdir()
    assert cli.update(str(tree), str(web), log=lambda m: None) == 0
    page = (web / "index.html").read_text()
    assert 'id="f-rcm"' in page and "data/index/rcm/" in page and "rcm_since" not in page
    assert 'value="*">All months' in page
    assert '$("f-rcm").value = "*"' in page  # all the months are loaded when the page opens


def test_the_command_line_takes_rcm_days(tmp_path, tree, capsys):
    web = tmp_path / "web"
    web.mkdir()
    assert cli.main(["update", "--root", str(tree), "--web", str(web), "--rcm-days", "7"]) == 0
