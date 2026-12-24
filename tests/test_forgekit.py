import os

import numpy as np
from PIL import Image

from helpers import ROOT, environment, said, tmpdir, write

import forgekit as fk


# ---- files -------------------------------------------------------------------------------------------------------------

def test_yaml_files_round_trip_in_order_and_a_missing_one_stops_the_tool():
    with tmpdir() as d:
        path = os.path.join(d, "a.yaml")
        fk.dump_yaml({"b": 1, "a": "naïve — " + "word " * 18}, path)
        text = open(path, encoding="utf-8").read()
        assert text.startswith("b: 1\na: ") and "naïve — word" in text          # order kept, not escaped
        assert text.count("\n") == 2, text                                      # 98 columns still fit on one line
        assert fk.load_yaml(path) == {"b": 1, "a": "naïve — " + "word " * 18}
        assert fk.load_yaml(write(d, "empty.yaml")) == {}
        assert said(fk.load_yaml, os.path.join(d, "no.yaml")) == (1, "", f"error: file not found: {d}/no.yaml\n")
    assert said(fk.die, "stop", 3) == (3, "", "error: stop\n")


def test_the_price_table_in_order_of_who_names_it():
    with tmpdir() as d:
        shipped = os.path.join(ROOT, "config", "prices.yaml")
        named = write(d, "p.yaml", "budget: {prices: mine.yaml}\n")
        silent = write(d, "q.yaml", "budget:\n")
        with environment(FORGE_PRICES=None):
            assert fk.default_prices() == shipped and fk.prices_path() == shipped
            assert fk.prices_path(production=os.path.join(d, "missing.yaml")) == shipped
        with environment(FORGE_PRICES="/env.yaml"):
            assert fk.prices_path(production=silent) == "/env.yaml"
            assert fk.prices_path(production=named) == os.path.join(d, "mine.yaml")
            assert fk.prices_path("cli.yaml", named) == "cli.yaml"


def test_images_are_listed_in_natural_order():
    with tmpdir() as d:
        for n in ("s10.png", "s2.JPG", "s1.webp", ".s0.png", "notes.txt", "s3.tiff"):
            write(d, n)
        names = [os.path.basename(p) for p in fk.list_images(d)]
        assert names == ["s1.webp", "s2.JPG", "s3.tiff", "s10.png"]
        assert fk.list_images(d, "s1*") == [os.path.join(d, "s1.webp"), os.path.join(d, "s10.png")]
        assert fk.list_images(os.path.join(d, "none")) == [] and fk.list_images(None) == []


def test_the_newest_version_of_a_painting_is_the_one_used():
    cases = [(["s04_x.png", "s04_x_v2.png", "s04_x_v10.png"], "s04_x_v10.png"),
             (["s04.png", "s04-v2.png"], "s04-v2.png"),                        # a hyphen sorts before the dot of .png
             (["s04_x.png", "s04_x v2.png"], "s04_x v2.png"),                   # and so does a space
             (["s04.v3.png", "s04.png"], "s04.v3.png"),
             (["s040_x.png", "s041.png"], None)]                                # another shot, not a version of this one
    for names, want in cases:
        with tmpdir() as d:
            for n in names:
                write(d, n)
            assert fk.find_painting(d, "s04") == (want and os.path.join(d, want)), names
            assert fk.find_painting(d, "s04", "gone.png") is None               # an explicit file is never replaced
            assert fk.find_painting(d, "s04", names[0]) == os.path.join(d, names[0])
            assert fk.find_painting("elsewhere", "s04", os.path.join(d, names[0])) == os.path.join(d, names[0])


# ---- shot lists and text -----------------------------------------------------------------------------------------------

def test_cut_times_add_up_durations_and_gaps():
    sl = {"shots": [{"id": "a", "dur": 2}, {"id": "b", "dur": 3.5, "gap": 0.5}, {"id": "c", "dur": None, "gap": None}, {}]}
    assert fk.cut_times(sl) == [2.0, 6.0, 6.0, 6.0]
    assert fk.shot_order({"shots": [{"id": "a"}, "junk", {"dur": 1}, {"id": "b"}]}) == {"a": 0, "b": 3}
    assert fk.shots_of({}) == [] and fk.shots_of({"shots": None}) == []


def test_times_are_rounded_before_the_minutes_are_split_off():
    for seconds, want in ((0, "0:00.0"), (-5, "0:00.0"), (9.04, "0:09.0"), (59.94, "0:59.9"), (59.96, "1:00.0"),
                          (60, "1:00.0"), (119.97, "2:00.0"), (125.3, "2:05.3"), (600, "10:00.0")):
        assert fk.fmt_time(seconds) == want, (seconds, fk.fmt_time(seconds))
    assert [fk.fmt_time(s, 0) for s in (59.4, 59.6, 61)] == ["0:59", "1:00", "1:01"]
    assert fk.fmt_time(65.126, 2) == "1:05.13"


def test_plurals():
    assert [fk.plural(n, "shot") for n in (0, 1, 2)] == ["0 shots", "1 shot", "2 shots"]
    assert fk.plural(1, "child", "children") == "1 child" and fk.plural(3, "child", "children") == "3 children"


def test_findings_wrap_with_a_hanging_indent():
    text = fk.finding("ERROR", "word " * 30 + "x-ray")
    lines = text.split("\n")
    assert lines[0] == "ERROR   " + " ".join(["word"] * 16)                     # 8 + 79 columns; one more is 92
    assert lines[1].startswith("        word") and not lines[1].startswith(" " * 9)
    assert text.endswith("word x-ray")
    assert fk.finding("warning", "a" * 100, width=20) == "warning " + "a" * 100  # a long word is never broken
    assert fk.finding("W", "aaaa bbbb-cccc", width=18) == "W       aaaa\n        bbbb-cccc"


def test_a_finding_is_88_columns_wide():
    """One-letter words after an even or an odd start: the longest line that fits is 88 columns, or 87."""
    for start, want in (("x", 87), ("xx", 88)):
        assert len(fk.finding("ERROR", start + " x" * 100).split("\n")[0]) == want


def test_tables_align_and_fill_short_rows():
    assert fk.table([["a", 1], ["long", 22, "x"]], ["name", "n"], "lr") == (
        "name   n\n"
        "----  --  -\n"
        "a      1\n"
        "long  22  x")
    assert fk.table([["a", "b"], ["ccc", "d"]]) == "a    b\nccc  d"
    assert fk.table([]) == "" and fk.table([], ["a", "b"]) == "a  b\n-  -"


# ---- colour ------------------------------------------------------------------------------------------------------------

def test_hex_colours():
    assert fk.hex_to_rgb("#102030") == (16, 32, 48) and fk.hex_to_rgb(" abc ") == (170, 187, 204)
    assert fk.rgb_to_hex((16, 32, 48)) == "#102030" and fk.rgb_to_hex((-3, 127.6, 300)) == "#0080ff"
    assert fk.rgb_to_hex((0.6, 254.4, 255)) == "#01feff"


def test_lab_matches_the_published_values():
    """The sRGB primaries in CIE Lab under D65, then greys on both sides of the two linear segments: grey 10 is on
    the straight part of the sRGB curve, 11 is not; Lab's own knee (Y = 0.008856) lies between greys 23 and 24."""
    published = {(255, 255, 255): (100, 0.0053, -0.0104), (255, 0, 0): (53.2408, 80.0925, 67.2032),
                 (0, 255, 0): (87.7347, -86.1827, 83.1793), (0, 0, 255): (32.2970, 79.1875, -107.8602),
                 (0, 0, 0): (0, 0, 0)}
    for rgb, lab in published.items():
        assert np.allclose(fk.srgb_to_lab(rgb), lab, atol=0.011), (rgb, fk.srgb_to_lab(rgb))
    for grey, y in ((10, 0.0030352698), (11, 0.0033465358), (20, 0.0069954048), (23, 0.0085681256), (24, 0.0091340587),
                    (27, 0.0109600940), (128, 0.2158605001)):
        L = 903.2962963 * y if y <= 216 / 24389 else 116 * y ** (1 / 3) - 16
        assert abs(fk.srgb_to_lab((grey,) * 3)[0] - L) < 2e-5, (grey, L, fk.srgb_to_lab((grey,) * 3)[0])
    both = fk.srgb_to_lab(np.array([[255, 0, 0], [0, 0, 0]]))
    assert both.shape == (2, 3) and abs(both[0, 0] - 53.2408) < 0.01


def test_hsv_round_the_colour_wheel():
    wheel = {(255, 0, 0): 0, (255, 255, 0): 60, (0, 255, 0): 120, (0, 255, 255): 180, (0, 0, 255): 240,
             (255, 0, 255): 300, (255, 0, 51): 348, (255, 51, 0): 12, (51, 255, 0): 108, (0, 51, 255): 228}
    for rgb, hue in wheel.items():
        h, s, v = fk.rgb_to_hsv(rgb)
        assert abs(h - hue) < 1e-6 and abs(s - 1) < 1e-9 and v == 1.0, (rgb, h, s, v)
    for rgb, hue in (((51, 102, 76.5), 150), ((76.5, 51, 102), 270), ((102, 51, 76.5), 330), ((255, 0, 1), 360 - 60 / 255)):
        assert abs(fk.rgb_to_hsv(rgb)[0] - hue) < 1e-6, rgb                         # muted colours, and the last of the reds
    h, s, v = fk.rgb_to_hsv((102, 51, 51))
    assert abs(s - 0.5) < 1e-9 and abs(v - 0.4) < 1e-9 and h == 0
    assert [float(x) for x in fk.rgb_to_hsv((0, 0, 0))] == [0.0, 0.0, 0.0]
    assert float(fk.rgb_to_hsv((90, 90, 90))[1]) == 0.0


def test_a_hue_band_can_wrap_past_red():
    h = np.array([0, 10, 15, 16, 180, 344, 345, 359])
    assert fk.hue_in(h, 345, 15).tolist() == [True, True, True, False, False, False, True, True]
    assert fk.hue_in(h, 10, 180).tolist() == [False, True, True, True, True, False, False, False]
    assert fk.hue_in(h, 370, 375).tolist() == [False, True, True, False, False, False, False, False]
    assert fk.hue_in(np.array([10, 11]), 10, 10).tolist() == [True, False]
    assert fk.hue_in(np.array([0, 1, 10]), 361, 10).tolist() == [False, True, True]
    assert fk.hue_in(np.array([0, 1, 359]), 0, 360).tolist() == [True, False, False]


def test_images_load_as_rgb_and_shrink_only_when_too_big():
    with tmpdir() as d:
        png, jpg = os.path.join(d, "a.png"), os.path.join(d, "a.jpg")
        Image.new("L", (400, 200), 90).save(png)
        Image.new("RGB", (1600, 800), (90, 90, 90)).save(jpg)
        full = fk.load_rgb(png)
        assert full.size == (400, 200) and full.mode == "RGB" and full.getpixel((5, 5)) == (90, 90, 90)
        assert fk.load_rgb(png, 100).size == (100, 50) and fk.load_rgb(png, 400).size == (400, 200)
        assert fk.load_rgb(jpg).size == (1600, 800) and fk.load_rgb(jpg, 100).size == (100, 50)


def _striped(widths, colours, size=(100, 40)):
    im, x = Image.new("RGB", size), 0
    for w, c in zip(widths, colours):
        im.paste(c, (x, 0, x + w, size[1]))
        x += w
    return im


def test_a_palette_finds_the_colours_and_their_shares():
    navy, gold, teal = (20, 27, 38), (242, 192, 64), (10, 140, 130)
    im = _striped((60, 30, 10), (navy, gold, teal))
    pal = fk.palette(im, k=3)
    assert [(h, round(f, 6)) for h, f, _ in pal] == [("#141b26", 0.6), ("#f2c040", 0.3), ("#0a8c82", 0.1)]
    for hx, _, lab in pal:
        assert np.allclose(lab, fk.srgb_to_lab(fk.hex_to_rgb(hx)), atol=1e-6)
    assert [h for h, _, _ in fk.palette(im, k=6)] == ["#141b26", "#f2c040", "#0a8c82"]   # no empty colour is listed
    assert len(fk.palette(im, k=1)) == 1
    flat = fk.palette(Image.new("RGB", (10, 10), navy))
    assert [(h, f) for h, f, _ in flat] == [("#141b26", 1.0)]


def test_a_palette_settles_on_the_mean_of_each_group():
    """Two tight groups of four greys each: two colours must land on the two group means, whatever the seed."""
    im = Image.new("RGB", (8, 1))
    for x, g in enumerate((10, 12, 14, 16, 200, 202, 204, 206)):
        im.putpixel((x, 0), (g, g, g))
    for seed in range(8):
        assert [(h, f) for h, f, _ in sorted(fk.palette(im, k=2, seed=seed))] == [("#0d0d0d", 0.5), ("#cbcbcb", 0.5)], seed


def test_as_many_colours_as_there_are_are_all_found():
    """The starting colours are drawn by distance from those already drawn, so none is drawn twice while another is left:
    twelve colours, some of them a single line, are all found whatever the seed. Six are asked for unless told."""
    colours = [(20 * k, 250 - 20 * k, 90 * (k % 3)) for k in range(12)]
    im = _striped([40, 20, 12, 9, 6, 4, 3, 2, 1, 1, 1, 1], colours)
    want = sorted(fk.rgb_to_hex(c) for c in colours)
    for seed in range(12):
        assert sorted(h for h, _, _ in fk.palette(im, k=12, seed=seed)) == want, seed
    assert len(fk.palette(im)) == 6


def test_a_palette_is_settled():
    """k-means stops when nothing moves: every colour is the mean of the pixels that are nearest to it."""
    rng = np.random.default_rng(3)
    a = rng.integers(0, 256, (12, 20, 3)).astype(np.uint8)
    lab = fk.srgb_to_lab(a.reshape(-1, 3))
    for seed in range(6):
        pal = fk.palette(Image.fromarray(a), k=4, seed=seed)
        cent = np.array([c for _, _, c in pal])
        near = np.argmin(((lab[:, None] - cent[None]) ** 2).sum(-1), 1)
        for j, (_, share, c) in enumerate(pal):
            assert np.abs(lab[near == j].mean(0) - c).max() < 0.01 and abs(np.mean(near == j) - share) < 1e-9, (seed, j)


def test_how_many_pixels_a_palette_reads():
    sizes, real = [], fk.srgb_to_lab
    try:
        fk.srgb_to_lab = lambda px: sizes.append(len(px)) or real(px)
        for size in ((1200, 600), (100, 40)):
            fk.palette(Image.new("RGB", size), k=2)
    finally:
        fk.srgb_to_lab = real
    assert sizes == [160 * 80, 100 * 40]                                            # 160 on the longer side, never enlarged


def test_a_big_painting_is_sampled_small():
    with tmpdir() as d:
        path = os.path.join(d, "big.png")
        _striped((900, 300), ((0, 0, 0), (255, 255, 255)), (1200, 600)).save(path)
        for source in (path, Image.open(path)):
            pal = fk.palette(source, k=2)
            assert pal[0][0] == "#000000" and abs(pal[0][1] - 0.75) < 0.01, pal
        assert Image.open(path).size == (1200, 600)


def test_palette_distance_is_weighted_by_share():
    black, white = ("#000000", 0.75, None), ("#ffffff", 0.25, None)
    assert abs(fk.palette_distance([black, white], ["#000000"]) - 25) < 1e-3       # white is 100 delta E from black
    assert abs(fk.palette_distance([black, white], ["#000000", "#ffffff"])) < 1e-9
    assert abs(fk.palette_distance([("#ffffff", 0.2, None)], ["#000000"]) - 100) < 1e-3   # shares need not add up to 1
    assert abs(fk.palette_distance([("#ffffff", 1.0, np.zeros(3))], ["#000000"])) < 1e-9  # a measured Lab value wins
    assert fk.palette_distance([], ["#000000"]) is None and fk.palette_distance([black], []) is None


# ---- durations ---------------------------------------------------------------------------------------------------------

def test_a_duration_is_a_number_or_missing_and_anything_else_stops_the_tool():
    assert [fk.dur_of(s) for s in ({"id": "a"}, {"id": "a", "dur": None}, {"id": "a", "dur": 0}, {"id": "a", "dur": 4},
                                   {"id": "a", "dur": 2.5}, {"id": "a", "dur": "3.5"})] == [0, 0, 0, 4, 2.5, 3.5]
    for bad in ("4s", "soon", [4], {"s": 4}):
        want = "error: shot s02: dur must be a positive number of seconds\n"
        assert said(fk.dur_of, {"id": "s02", "dur": bad}) == (1, "", want), bad
        assert said(fk.cut_times, {"shots": [{"id": "s01", "dur": 4}, {"id": "s02", "dur": bad}]}) == (1, "", want), bad
    assert said(fk.dur_of, {"dur": "4s"})[2] == "error: shot without an id: dur must be a positive number of seconds\n"
