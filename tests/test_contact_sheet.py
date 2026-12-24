import os

from PIL import Image

from helpers import said, tmpdir

import contact_sheet as CS
import forgekit as fk


def _make(d, n=5):
    os.makedirs(os.path.join(d, "art"))
    for i in range(1, n + 1):
        size = (640, 360) if i != 3 else (360, 640)                  # one painting in the wrong aspect
        Image.new("RGB", size, (20 * i, 40, 60)).save(os.path.join(d, "art", f"s0{i}_shot.png"))
    sl = {"title": "t", "scenes": [{"id": "A"}],
          "shots": [{"id": f"s0{i}", "scene": "A", "dur": 4, "kind": "painting", "beat": f"beat {i}"} for i in range(1, n + 1)]}
    qa = {"frames": [{"shot": "s01", "verdict": "accept", "total": 17, "max": 18},
                     {"shot": "s02", "verdict": "fix", "total": 14, "max": 18},
                     {"shot": "s04", "verdict": "repaint", "total": 10, "max": 18}]}
    fk.dump_yaml(sl, os.path.join(d, "sl.yaml"))
    fk.dump_yaml(qa, os.path.join(d, "qa.yaml"))


def test_build_labels_verdicts_and_flags_aspect():
    with tmpdir() as d:
        _make(d)
        out, info = CS.build(os.path.join(d, "art"), os.path.join(d, "sheet.jpg"), os.path.join(d, "sl.yaml"),
                             os.path.join(d, "qa.yaml"), cols=3, thumb=200)
        assert os.path.exists(out)
        assert info["n"] == 5 and info["off_aspect"] == 1
        assert info["verdicts"] == {"accept": 1, "fix": 1, "repaint": 1}
        assert Image.open(out).size == info["size"]


def test_allowed_aspects_for_books():
    with tmpdir() as d:
        _make(d)
        _, info = CS.build(os.path.join(d, "art"), os.path.join(d, "s.png"), aspects=["16:9", "9:16"], thumb=160)
        assert info["off_aspect"] == 0


def test_zoom_crops_are_native_resolution():
    with tmpdir() as d:
        p = os.path.join(d, "big.png")
        Image.new("RGB", (2688, 1520), (10, 10, 10)).save(p)
        tiles = CS.zoom(p, os.path.join(d, "z"), grid="2x2")
        assert len(tiles) == 4
        w, h = Image.open(tiles[0][0]).size
        assert 1344 <= w <= 1460 and 760 <= h <= 830                  # half the frame plus overlap, unscaled
        box = CS.zoom(p, os.path.join(d, "z"), boxes=["100,200,500,450"])
        assert Image.open(box[0][0]).size == (400, 250)


def test_a_painting_finds_its_shot():
    shots = [{"id": "s1"}, {"id": "s1_b"}, {"id": "s2", "painting": "art/hero.png"}, {"id": 7}]
    for stem, want in (("s1", 0), ("s1_x", 0), ("s1-x", 0), ("s1 x", 0), ("s1_b_x", 1), ("s1_b", 1), ("s10", None), ("hero", 2),
                       ("7_x", 3), ("x_s1", None)):
        assert CS._match_shot(stem, shots) is (None if want is None else shots[want]), stem
        assert CS._match_shot(stem, shots[::-1]) is (None if want is None else shots[want]), stem


def test_verdicts_are_found_by_shot_and_by_file():
    a, b = {"shot": "s1", "file": "art/x_v2.png"}, {"shot": 2}
    assert CS._qa_index({"frames": [a, "junk", {"file": "y.png"}, b]}) == {"s1": a, "x_v2": a, "2": b}
    assert CS._qa_index(None) == {} and CS._qa_index({"frames": None}) == {}
    assert CS._ratio("16:9") == 16 / 9 and CS._ratio("3:4") == 0.75


def test_the_edges_of_every_crop():
    with tmpdir() as d:
        p = os.path.join(d, "a.png")
        im = Image.new("RGB", (300, 100))
        im.putpixel((95, 0), (255, 0, 0))
        im.save(p)
        out = os.path.join(d, "z")

        def boxes(**kw):
            return [(os.path.relpath(path, out), box) for path, box in CS.zoom(p, out, **kw)]
        # thirds of 100 x 50 with 8% of overlap: 8 pixels across, 4 down, and nothing past the edge
        assert boxes(grid="3X2") == [("a_r1c1.png", (0, 0, 108, 54)), ("a_r1c2.png", (92, 0, 208, 54)), ("a_r1c3.png", (192, 0, 300, 54)),
                                     ("a_r2c1.png", (0, 46, 108, 100)), ("a_r2c2.png", (92, 46, 208, 100)), ("a_r2c3.png", (192, 46, 300, 100))]
        assert Image.open(os.path.join(out, "a_r1c2.png")).getpixel((3, 0)) == (255, 0, 0)          # unscaled, not shifted
        assert boxes(grid="2x1", overlap=0) == [("a_r1c1.png", (0, 0, 150, 100)), ("a_r1c2.png", (150, 0, 300, 100))]
        assert len(boxes()) == 4
        assert boxes(boxes=["10,20,30,40", "-5,-5,900,900"]) == [("a_box1.png", (10, 20, 30, 40)), ("a_box2.png", (0, 0, 300, 100))]
        for bad in ("300,0,310,10", "0,100,10,110", "20,0,20,10", "0,20,10,20", "30,0,20,10"):
            assert said(CS.zoom, p, out, boxes=[bad]) == (1, "", f"error: box {bad} is outside the 300x100 image\n")


def test_the_contact_sheet_from_the_command_line():
    with tmpdir() as d:
        _make(d)
        art, out = os.path.join(d, "art"), os.path.join(d, "sheet.png")
        code, text, _ = said(CS.main, ["build", art, "--out", out, "--thumb", "100", "--shotlist", os.path.join(d, "sl.yaml"),
                                       "--qa", os.path.join(d, "qa.yaml"), "--cols", "3"])
        w, h = Image.open(out).size
        assert code == 0 and text == (f"wrote {out}: 5 paintings, 3x2 grid, {w}x{h} px, verdicts "
                                      "{'accept': 1, 'fix': 1, 'repaint': 1}, 1 off-aspect\n"), text
        text = said(CS.main, ["build", art, "--out", out, "--limit", "2", "--pattern", "s0*", "--title", "T"])[1]
        assert text.startswith(f"wrote {out}: 2 paintings, 4x1 grid, 2086x") and text.endswith(" px\n"), text      # 480 a cell
        assert "off-aspect" not in said(CS.main, ["build", art, "--out", out, "--thumb", "90", "--aspect", "16:9,9:16"])[1]
        z = os.path.join(d, "z")
        assert said(CS.main, ["zoom", os.path.join(art, "s01_shot.png"), "--out-dir", z, "--box", "1,2,30,40", "--box", "0,0,9,9"]) == (
            0, f"wrote {z}/s01_shot_box1.png  (pixels 1,2 to 30,40, 100%)\nwrote {z}/s01_shot_box2.png  (pixels 0,0 to 9,9, 100%)\n", "")
        assert said(CS.main, ["zoom", os.path.join(art, "s01_shot.png"), "--out-dir", z, "--grid", "3x1"])[1].count("wrote") == 3
