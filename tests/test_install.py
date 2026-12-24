"""The installer deletes folders, so what it must leave alone is tested one case at a time, in temporary folders."""
import os
import sys

from helpers import ROOT, said, tmpdir

if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import install  # noqa: E402

NAME = "forge-story"


def write(path, text="mine"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def run(dest, *flags):
    code, out, _ = said(install.main, ["--dest", dest, *flags])
    assert code == 0
    return out


def test_a_second_install_replaces_its_own_folder_and_nothing_else():
    with tmpdir() as d:
        assert f"installed {os.path.join(d, NAME)} (" in run(d)
        stale = write(os.path.join(d, NAME, "scripts", "gone_from_the_new_version.py"))
        note = write(os.path.join(d, "another-skill", "SKILL.md"))
        run(d)
        assert not os.path.exists(stale) and os.path.isfile(os.path.join(d, NAME, "SKILL.md"))
        out = run(d, "--uninstall")
        assert out.count("removed ") == 9 and os.listdir(d) == ["another-skill"] and os.path.isfile(note)


def test_a_dry_run_changes_nothing():
    with tmpdir() as d:
        assert run(d, "--dry-run").count("would install") == 9 and os.listdir(d) == []
        run(d)
        note = write(os.path.join(d, NAME, "note.txt"))
        assert "would install" in run(d, "--dry-run")
        assert run(d, "--uninstall", "--dry-run").count("would remove") == 9
        assert os.path.isfile(note) and len(os.listdir(d)) == 9


def test_a_folder_without_the_marker_is_left_alone():
    with tmpdir() as d:
        note = write(os.path.join(d, NAME, "note.txt"))
        os.makedirs(os.path.join(d, "forge-score", install.MARKER))        # a folder of that name is not the marker
        write(os.path.join(d, "forge-sound"))                              # not a folder at all
        for flags, word in (((), "skipped"), (("--uninstall",), "left")):
            out = run(d, *flags)
            for name in (NAME, "forge-score", "forge-sound"):
                assert f"{word} {os.path.join(d, name)}: it was not made by this installer" in out
        assert os.path.isfile(note) and sorted(os.listdir(d)) == ["forge-score", "forge-sound", NAME]


def test_a_link_is_left_alone_even_to_a_folder_with_the_marker():
    with tmpdir() as d:
        dest, target = os.path.join(d, "skills"), os.path.join(d, "elsewhere")
        write(os.path.join(target, install.MARKER), "{}")
        note = write(os.path.join(target, "note.txt"))
        os.makedirs(dest)
        os.symlink(target, os.path.join(dest, NAME))
        os.symlink(os.path.join(d, "nowhere"), os.path.join(dest, "forge-score"))
        for flags, word in (((), "skipped"), (("--uninstall",), "left")):
            out = run(dest, *flags)
            for name in (NAME, "forge-score"):
                assert f"{word} {os.path.join(dest, name)}: it is a link" in out
        assert sorted(os.listdir(target)) == [install.MARKER, "note.txt"] and os.path.isfile(note)
        assert sorted(os.listdir(dest)) == ["forge-score", NAME] and not os.path.exists(os.path.join(d, "nowhere"))


def test_the_skills_folder_itself_may_be_a_link():
    with tmpdir() as d:
        os.makedirs(os.path.join(d, "real"))
        os.symlink(os.path.join(d, "real"), os.path.join(d, "skills"))
        assert run(os.path.join(d, "skills")).count("installed ") == 9
        assert run(os.path.join(d, "skills"), "--uninstall").count("removed ") == 9
        assert os.listdir(os.path.join(d, "real")) == []


def test_only_a_folder_directly_inside_the_skills_folder_is_removed():
    with tmpdir() as d:
        dest = os.path.join(d, "skills")
        os.makedirs(dest)
        for path in (os.path.join(d, NAME), os.path.join(dest, "deeper", NAME)):
            write(os.path.join(path, install.MARKER), "{}")
            code, _, _ = said(install.remove, path, dest)
            assert code == f"install.py: will not remove {path}: it is not directly inside {dest}"
            assert os.path.isfile(os.path.join(path, install.MARKER))
        for path in (os.path.join(dest, "..", NAME), os.path.join(dest, ".."), dest, os.path.join(dest, "deeper")):
            assert said(install.remove, path, dest)[0].startswith("install.py: will not remove ")
        write(os.path.join(dest, NAME, install.MARKER), "{}")
        install.remove(os.path.join(dest, NAME), dest)
        assert os.listdir(dest) == ["deeper"] and os.path.isdir(os.path.join(d, NAME))
