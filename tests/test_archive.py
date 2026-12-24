import hashlib
import json
import os
import shutil
import subprocess

from helpers import said, tmpdir, write

import archive as AR


def _folder(d):
    f = os.path.join(d, "film")
    os.makedirs(os.path.join(f, "art", "film", "4k"))
    os.makedirs(os.path.join(f, "film"))
    os.makedirs(os.path.join(f, "__pycache__"))
    for p, txt in (("screenplay.md", "words"), ("art/film/s01_a.png", "png1"), ("art/film/s02_b.png", "png2"),
                   ("art/film/4k/s01_a.png", "cache"), ("film/Film_4K.mp4", "video"), ("__pycache__/x.pyc", "b")):
        with open(os.path.join(f, p), "w") as fh:
            fh.write(txt)
    with open(os.path.join(f, "shotlist.yaml"), "w") as fh:
        fh.write("title: t\nscenes: [{id: A}]\nshots:\n"
                 "  - {id: s01, scene: A, dur: 4, kind: painting, beat: a}\n"
                 "  - {id: s02, scene: A, dur: 4, kind: painting, beat: b}\n")
    with open(os.path.join(d, "req.txt"), "w") as fh:
        fh.write("# required\nscreenplay.md\nfilm/*_4K.mp4\n")
    return f


def test_build_then_verify_ok_and_left_out_recorded():
    with tmpdir() as d:
        f = _folder(d)
        m = AR.build(f, os.path.join(d, "req.txt"), os.path.join(f, "shotlist.yaml"), os.path.join(f, "art", "film"))
        assert m["complete"] and m["files"] == 5
        pats = {lo["pattern"]: lo for lo in m["left_out"]}
        assert "*/4k/" in pats and "__pycache__/" in pats             # caches left out, with reasons
        assert AR.verify(f)["ok"]


def test_verify_catches_changed_missing_and_edited_manifest():
    with tmpdir() as d:
        f = _folder(d)
        AR.build(f)
        open(os.path.join(f, "screenplay.md"), "w").write("edited")
        os.remove(os.path.join(f, "art", "film", "s02_b.png"))
        r = AR.verify(f)
        assert not r["ok"] and r["changed"] == ["screenplay.md"] and r["missing"] == ["art/film/s02_b.png"]
        AR.build(f)
        with open(os.path.join(f, AR.MANIFEST), "a") as fh:
            fh.write("0" * 64 + "  sneaky.txt\n")
        assert AR.verify(f)["tampered_manifest"]


def test_incomplete_when_required_or_painting_missing():
    with tmpdir() as d:
        f = _folder(d)
        os.remove(os.path.join(f, "film", "Film_4K.mp4"))
        os.remove(os.path.join(f, "art", "film", "s02_b.png"))
        m = AR.build(f, os.path.join(d, "req.txt"), os.path.join(f, "shotlist.yaml"), os.path.join(f, "art", "film"))
        assert not m["complete"]
        assert m["required_missing"] == ["film/*_4K.mp4"] and m["shots_missing"] == ["s02"]


def test_manifest_is_plain_sha256sum_format():
    if not shutil.which("sha256sum"):
        return
    with tmpdir() as d:
        f = _folder(d)
        AR.build(f)
        r = subprocess.run(["sha256sum", "-c", "--quiet", AR.MANIFEST], cwd=f, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
        meta = json.load(open(os.path.join(f, AR.META)))
        assert meta["files"] == 5


def test_compare_proves_a_copy():
    with tmpdir() as d:
        f = _folder(d)
        c = os.path.join(d, "copy")
        shutil.copytree(f, c)
        assert AR.compare(f, c)["ok"]
        open(os.path.join(c, "screenplay.md"), "w").write("drift")
        r = AR.compare(f, c)
        assert not r["ok"] and r["differ"] == ["screenplay.md"]


# ---- each rule by itself -----------------------------------------------------------------------------------------------

def test_what_is_left_out():
    pats = list(AR.DEFAULT_EXCLUDE) + ["draft_*", "notes/*.txt"]
    for rel, want in ((".git/config", ".git/"), ("a/.git/b/c", ".git/"), (".gitignore", None), ("x/venv/lib/y", "venv/"),
                      ("venv", None), ("art/4k/s01.png", "*/4k/"), ("art/4k", None), ("a/b.pyc", "*.pyc"),
                      ("a/.DS_Store", ".DS_Store"), ("a/draft_1.md", "draft_*"), ("notes/a.txt", "notes/*.txt"),
                      ("a.txt", None), ("film.mp4", None)):
        assert AR._excluded(rel, pats) == want, rel


def test_walk_lists_files_in_natural_order_and_counts_the_rest():
    with tmpdir() as d:
        for n, text in (("s10.png", "x"), ("s2.png", "x"), ("sub/manifest.json", "x"), (AR.MANIFEST, "x"), (AR.META, "x"),
                        ("a/__pycache__/1.pyc", "123"), ("b/__pycache__/2.pyc", "4567")):
            write(d, n, text)
        os.symlink(os.path.join(d, "s2.png"), os.path.join(d, "link.png"))
        files, skipped = AR.walk(d, AR.DEFAULT_EXCLUDE)
        assert files == ["s2.png", "s10.png", "sub/manifest.json"]      # only the archive's own two files are passed over
        assert skipped == {"__pycache__/": (2, 7)}


def test_hashes_are_sha256_read_in_chunks():
    abc = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"        # the standard's own test vector
    with tmpdir() as d:
        write(d, "a", "abc")
        write(d, "b", "")
        for chunk in (1, 2, 3, 4, 1 << 20):
            assert AR.sha256(os.path.join(d, "a"), chunk) == abc
        for jobs in (None, 1, 3):
            got = AR.hash_all(d, ["a", "b"], jobs)
            assert got == {"a": abc, "b": hashlib.sha256(b"").hexdigest()}


def test_required_patterns_skip_comments_and_blank_lines():
    assert AR.required_missing("", ["film/a_4K.mp4", "x.md"],
                               ["# note", " ", "  x.md ", "film/*_4K.mp4", "y.md", "  # n", "cover-*"]) == ["y.md", "cover-*"]


def test_only_painting_shots_need_a_painting():
    with tmpdir() as d:
        write(d, "p/s01_a.png")
        write(d, "p/other.png")
        sl = write(d, "sl.yaml", "shots: [{id: s01}, {id: s02}, {id: s03, kind: video}, {id: s04, kind: painting},"
                                 " {id: s05, painting: other.png}, {id: s06, kind: reuse}, {id: s07}]\n")
        assert AR.shotlist_missing(d, sl, os.path.join(d, "p")) == ["s02", "s04", "s07"]


def _pack(d):
    f = os.path.join(d, "film")
    for n, text in (("a.md", "one"), ("b.MD", "three"), ("c.png", "12"), ("LICENSE", "x"), ("tmp/t.log", "12345"),
                    ("tmp/u.log", "1"), ("old.bak", "1234")):
        write(f, n, text)
    return f


def test_the_whole_record_of_a_build():
    with tmpdir() as d:
        f = _pack(d)
        req = write(d, "req.txt", "# required\n\n  # indented note\na.md\n  missing.mov\n")
        m = AR.build(f, req, exclude=["tmp/=scratch files", "*.bak"], jobs=2)
        text = open(os.path.join(f, AR.MANIFEST), encoding="utf-8").read()
        digest = {n: hashlib.sha256(t).hexdigest() for n, t in (("a.md", b"one"), ("b.MD", b"three"), ("c.png", b"12"),
                                                              ("LICENSE", b"x"))}
        assert text == "".join(f"{digest[n]}  {n}\n" for n in ("a.md", "b.MD", "c.png", "LICENSE"))
        assert m == dict(tool="archive", version=1, files=4, bytes=11, manifest_sha256=hashlib.sha256(text.encode()).hexdigest(),
                         by_type={".md": 2, ".png": 1, "(none)": 1},
                         left_out=[dict(pattern="*.bak", why="left out by the archivist", files=1, bytes=4),
                                   dict(pattern="tmp/", why="scratch files", files=2, bytes=6)],
                         required=["a.md", "missing.mov"], required_missing=["missing.mov"], shots_missing=[],
                         complete=False)
        assert list(m["by_type"])[0] == ".md"
        raw = open(os.path.join(f, AR.META), encoding="utf-8").read()
        assert json.loads(raw) == m and raw.startswith('{\n "tool"')
        assert not AR.build(f, shotlist=write(d, "sl.yaml", "shots: [{id: s01}]\n"), paintings=f)["complete"]
        assert AR.build(f)["complete"]


def test_verify_in_every_state():
    with tmpdir() as d:
        f = _pack(d)
        code, _, err = said(AR.verify, f)
        assert code == 1 and err == f"error: no MANIFEST.sha256 in {f}: run archive.py build first\n"
        AR.build(f, exclude=["tmp/=scratch", "*.bak"])
        clean = dict(ok=True, tampered_manifest=False, missing=[], changed=[], extra=[], checked=4, required_missing=[],
                     complete=True)
        assert AR.verify(f) == clean and AR.verify(f, strict=True) == clean        # what was left out is not extra
        write(f, "new.md", "n")
        assert AR.verify(f) == dict(clean, extra=["new.md"])
        assert AR.verify(f, strict=True) == dict(clean, ok=False, extra=["new.md"])
        os.remove(os.path.join(f, AR.META))                                     # the manifest is enough by itself
        with open(os.path.join(f, AR.MANIFEST), "a", encoding="utf-8") as fh:
            fh.write("\n")
        r = AR.verify(f)
        assert r["ok"] and r["checked"] == 4 and r["complete"] is None and r["required_missing"] == []
        assert r["extra"] == ["new.md", "old.bak", "tmp/t.log", "tmp/u.log"]
        write(f, AR.META, "{}")                                                 # a record without a digest
        assert AR.verify(f)["ok"]
        AR.build(f)
        write(f, AR.MANIFEST, "")
        assert AR.verify(f) == dict(ok=False, tampered_manifest=True, missing=[], changed=[], extra=[], checked=0)


def test_compare_names_what_is_missing_and_what_differs():
    with tmpdir() as d:
        f, c = _pack(d), os.path.join(d, "copy")
        shutil.copytree(f, c)
        write(c, "only-in-the-copy.md", "fine")
        assert AR.compare(f, c) == dict(ok=True, files=7, missing=[], differ=[])
        os.remove(os.path.join(c, "a.md"))
        write(c, "c.png", "13")
        os.remove(os.path.join(c, "tmp", "t.log"))
        assert AR.compare(f, c) == dict(ok=False, files=7, missing=["a.md", "tmp/t.log"], differ=["c.png"])
        assert AR.compare(f, c, ["tmp/", "c.png"]) == dict(ok=False, files=4, missing=["a.md"], differ=[])


def test_sizes_for_people():
    for n, want in ((0, "0 B"), (1023, "1023 B"), (1024, "1.0 KB"), (1536, "1.5 KB"), (5 << 20, "5.0 MB"),
                    (3 << 30, "3.0 GB"), (2 << 40, "2.0 TB"), (5000 << 40, "5000.0 TB")):
        assert AR._human(n) == want, n


# ---- the command line --------------------------------------------------------------------------------------------------

def test_build_and_verify_from_the_command_line():
    with tmpdir() as d:
        f = _pack(d)
        req = write(d, "req.txt", "a.md\nmissing.mov\n")
        sl = write(d, "sl.yaml", "shots: [{id: s01}]\n")
        code, out, _ = said(AR.main, ["build", f, "--require", req, "--require-shotlist", sl, "--paintings", f,
                                      "--exclude", "tmp/=scratch", "--exclude", "*.bak", "--jobs", "1"])
        digest = json.load(open(os.path.join(f, AR.META)))["manifest_sha256"][:16]
        assert code == 1 and out == (
            f"4 files, 11 B hashed into {f}/MANIFEST.sha256\n"
            "  left out on purpose: *.bak (1 file, 4 B): left out by the archivist\n"
            "  left out on purpose: tmp/ (2 files, 6 B): scratch\n"
            "  required deliverables: 1/2 present\n"
            "  MISSING required: missing.mov\n"
            "  MISSING painting for shot s01\n"
            f"manifest digest {digest}...  INCOMPLETE\n"), out
        code, out, _ = said(AR.main, ["verify", f])                             # intact, but built incomplete
        assert code == 1 and out == ("OK: 4 files checked, 0 missing, 0 changed, 0 not in the manifest; "
                                     "the build recorded missing deliverables\n"), out
        code, out, _ = said(AR.main, ["build", f])
        assert code == 0 and "required" not in out and out.endswith("COMPLETE\n") and "INCOMPLETE" not in out
        assert said(AR.main, ["build", f, "--require-shotlist", sl]) == (1, "", "error: --require-shotlist needs --paintings\n")

        write(f, "new.md")
        assert said(AR.main, ["verify", f])[:2] == (
            0, "new      new.md\nOK: 7 files checked, 0 missing, 0 changed, 1 not in the manifest\n")
        write(f, "c.png", "13")
        os.remove(os.path.join(f, "a.md"))
        assert said(AR.main, ["verify", f, "--strict"])[:2] == (
            1, "MISSING  a.md\nCHANGED  c.png\nEXTRA      new.md\n"
               "FAIL: 6 files checked, 1 missing, 1 changed, 1 not in the manifest\n")
        write(f, AR.MANIFEST, "edited")
        assert said(AR.main, ["verify", f])[:2] == (
            1, "FAIL: MANIFEST.sha256 does not match the digest recorded in manifest.json (the manifest was edited)\n")


def test_verify_without_a_record():
    with tmpdir() as d:
        f = _pack(d)
        AR.build(f)
        os.remove(os.path.join(f, AR.META))
        assert said(AR.main, ["verify", f]) == (0, "OK: 7 files checked, 0 missing, 0 changed, 0 not in the manifest\n", "")
        write(f, AR.MANIFEST, "\nnot a checksum\n")
        assert said(AR.main, ["verify", f]) == (1, "", "error: MANIFEST.sha256 line 2 is not a checksum line: not a checksum\n")


def test_a_shot_list_alone_asks_for_no_paintings():
    with tmpdir() as d:
        f = _pack(d)
        meta = AR.build(f, shotlist=write(d, "sl.yaml", "shots: [{id: s1}]\n"))
        assert meta["shots_missing"] == [] and meta["complete"]


def test_compare_from_the_command_line():
    with tmpdir() as d:
        f, c = _pack(d), os.path.join(d, "copy")
        shutil.copytree(f, c)
        assert said(AR.main, ["compare", f, c])[:2] == (0, "OK: 7 files, 0 missing, 0 different\n")
        os.remove(os.path.join(c, "a.md"))
        write(c, "c.png", "13")
        assert said(AR.main, ["compare", f, c, "--exclude", "tmp/", "--jobs", "2"])[:2] == (
            1, "MISSING in copy  a.md\nDIFFERENT        c.png\nFAIL: 5 files, 1 missing, 1 different\n")


def test_links_are_named_and_still_not_archived():
    with tmpdir() as d:
        f = _folder(d)
        plain = AR.build(f)
        write(d, "outside.png", "elsewhere")
        os.makedirs(os.path.join(d, "music"))
        os.makedirs(os.path.join(f, ".venv", "bin"))
        os.symlink(os.path.join("..", "..", "..", "outside.png"), os.path.join(f, "art", "film", "s03_c.png"))
        os.symlink(os.path.join("..", "music"), os.path.join(f, "score"))
        os.symlink("nowhere", os.path.join(f, "dead"))
        os.symlink("python3", os.path.join(f, ".venv", "bin", "python"))          # left out on purpose, as everything there
        os.symlink("nowhere", os.path.join(f, "venv"))
        os.symlink("nowhere", os.path.join(f, "notes.pyc"))
        listed = ("    art/film/s03_c.png -> ../../../outside.png\n    dead -> nowhere\n    score -> ../music\n")
        head = "  not archived: 3 links (copy what they point at into the folder to keep it)\n"
        code, out, _ = said(AR.main, ["build", f])
        assert code == 0 and head + listed in out and out.count("->") == 3, out
        again = AR.build(f)
        assert again == plain                                                     # the archive itself is what it was
        assert said(AR.main, ["verify", f])[1].startswith(head.replace("archived", "checked") + listed)
        os.makedirs(os.path.join(d, "copy"))
        out = said(AR.main, ["compare", f, os.path.join(d, "copy"), "--exclude", "dead", "--exclude", "art/"])[1]
        assert out.startswith("  not checked: 1 link (copy what it points at into the folder to keep it)\n    score -> ../music\n"), out
        assert AR.links(os.path.join(d, "music"), AR.DEFAULT_EXCLUDE) == []
        assert "links" not in said(AR.main, ["build", os.path.join(d, "music")])[1]
