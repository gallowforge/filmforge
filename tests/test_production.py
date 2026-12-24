import os
import shutil

from helpers import copy_example, paint_stand_ins, said, tmpdir, write

import forgekit as fk
import production as P


def test_status_names_the_next_action():
    with tmpdir() as d:
        f = copy_example(d)
        p = P.Prod(os.path.join(f, "production.yaml"))
        st, act = P.next_action(p)
        assert st == "paint"
        assert "prompt passes the lint" in act and "ledger.py prompts" in act
        text = P.cmd_status(p)
        assert "spent" in text and "NEXT:" in text


def test_spend_is_refused_while_a_gate_is_open_and_logged_when_forced():
    with tmpdir() as d:
        f = copy_example(d)
        path = os.path.join(f, "production.yaml")
        assert P.main(["spend", "2.75", "--item", "s03 repaint", "--production", path]) == 1
        before = len(fk.load_yaml(path)["budget"]["spent"])
        assert P.main(["spend", "2.75", "--item", "s03 repaint", "--force", "test", "--production", path]) == 0
        spent = fk.load_yaml(path)["budget"]["spent"]
        assert len(spent) == before + 1 and "forced" in spent[-1]


def test_spend_never_reaches_into_the_reserve():
    with tmpdir() as d:
        f = copy_example(d)
        path = os.path.join(f, "production.yaml")
        assert P.main(["spend", "40", "--item", "too much", "--stage", "style", "--production", path]) == 1


def test_advance_refuses_a_failing_gate_and_signoff_records():
    with tmpdir() as d:
        f = copy_example(d)
        path = os.path.join(f, "production.yaml")
        assert P.main(["advance", path]) == 1
        assert fk.load_yaml(path)["stage"] == "paint"
        assert P.main(["signoff", "motion", "--by", "director", "--note", "watched the preview", "--production", path]) == 0
        assert fk.load_yaml(path)["stages"]["motion"]["signoff"]["by"] == "director"


def test_fixing_the_prompt_clears_the_lint_check():
    with tmpdir() as d:
        f = copy_example(d)
        paint_stand_ins(os.path.join(f, "paintings"), faults=False)
        qa = fk.load_yaml(os.path.join(f, "qa.yaml"))
        corrected = next(e for e in qa["frames"] if e["shot"] == "s03")["repaint"]["corrected_prompt"]
        with open(os.path.join(f, "prompts", "s03.md"), "w") as fh:
            fh.write("# s03\n\n```\n" + corrected.strip() + "\n```\n")
        p = P.Prod(os.path.join(f, "production.yaml"))
        res = P.gate(p, "paint")
        assert res[0][0], res[0]                       # the lint passes with QA's corrected prompt
        st, act = P.next_action(p)
        assert "repaint" in act                         # the next action moves on to the repaint


def test_score_stage_on_the_stand_in_score():
    """The example ships no audio. Its stand-in score is built from the brief's numbers, and on it the tools must
    find those numbers again: the tempo, the silence, the hit, and the cuts the shot list records."""
    import runpy

    import beatmap as B
    with tmpdir() as d:
        film = copy_example(d)
        wav = os.path.join(film, "score", "score.wav")
        runpy.run_path(os.path.join(film, "stand_in_score.py"))["main"](wav)
        sl = os.path.join(film, "shotlist.yaml")
        B.main([wav, "--shotlist", sl, "--end", "36.1667", "--intent", os.path.join(film, "intent.yaml"),
                "--json", os.path.join(film, "score", "beatmap.json")])
        import json
        bm = json.load(open(os.path.join(film, "score", "beatmap.json")))
        assert abs(bm["tempo"]["bpm"] - 120) < 0.3, bm["tempo"]
        assert any(abs(a - 23.5) < 0.1 and abs(b - 24.0) < 0.02 for a, b in bm["silences"]), bm["silences"]
        assert any(abs(t - 24.0) < 0.02 for t, _ in bm["hits"]), bm["hits"]
        assert bm["intent"]["hits_ok"] == 1
        shots = fk.shots_of(fk.load_yaml(sl))
        plan = bm["cut_plan"]["shots"]
        assert [p["cut"] for p in plan] == [s["cut"] for s in shots]
        assert all(abs(p["dur"] - float(s["dur"])) < 0.005 for p, s in zip(plan, shots))
        checks = P.gate(P.Prod(os.path.join(film, "production.yaml")), "score")
        assert all(ok for ok, _, _ in checks), checks


def test_a_production_straight_from_the_template_does_not_pass_its_first_gate():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with tmpdir() as d:
        path = os.path.join(d, "production.yaml")
        shutil.copy(os.path.join(here, "templates", "production.yaml"), path)
        failing = [msg for ok, msg, _ in P.gate(P.Prod(path), "brief") if not ok]
        assert failing == ["the film has a title", "the credit ceiling is set",
                           "the owner of the credits approved the ceiling"]
        assert P.main(["advance", path]) == 1
        assert "NEXT: [brief] the film has a title: NO." in P.cmd_status(P.Prod(path))
        # filled in, it passes: any ceiling, in any unit
        p = P.Prod(path)
        p.d["title"] = "A Small Film"
        p.d["budget"].update(credits_available=12.5, approved_by="Alex")
        p.save()
        assert all(ok for ok, _, _ in P.gate(P.Prod(path), "brief"))


# ---- every gate, on a film that grows one file at a time ---------------------------------------------------------------

def _film(d, **state):
    """A production with nothing done yet: the state file names every file, and none of them exists."""
    files = {k: v for k, v in (("bible", "bible.md"), ("screenplay", "screenplay.md"), ("shotlist", "sl.yaml"),
                               ("style_lock", "style.yaml"), ("ledger", "led.yaml"), ("score_brief", "brief.md"),
                               ("score", "score.wav"), ("beatmap", "bm.json"), ("prompts", "prompts"), ("paintings", "art"),
                               ("qa", "qa.yaml"), ("preview", "preview.mp4"), ("mix", "mix.wav"), ("deliverables", "film"),
                               ("archive", "."), ("lessons", "lessons.md"))}
    path = os.path.join(d, "production.yaml")
    fk.dump_yaml(dict({"title": "Small", "budget": {"credits_available": 10}, "files": files}, **state), path)
    return path


def _put(d, name, data):
    fk.dump_yaml(data, os.path.join(d, name))


def _shown(path, stage):
    """The gate as a list of `x message` or `- message` lines."""
    return [("x " if ok else "- ") + msg for ok, msg, _ in P.gate(P.Prod(path), stage)]


SHOTS = {"title": "Small", "characters": ["girl"], "assets": [{"id": "sheet_girl", "kind": "sheet", "character": "girl"}],
         "shots": [{"id": "s1", "scene": "A", "dur": 4, "beat": "b", "characters": ["girl"], "refs": ["sheet_girl"]},
                   {"id": "s2", "scene": "A", "dur": 4, "beat": "b"}], "scenes": [{"id": "A"}]}


def test_the_brief_gate():
    with tmpdir() as d:
        path = _film(d, title="<Title>", budget=None)
        names = ["the film has a title", "format is set (width, height, fps)", "the credit ceiling is set",
                 "the owner of the credits approved the ceiling", "deliverables are listed"]
        assert _shown(path, "brief") == ["- " + n for n in names]
        fixes = [fix for _, _, fix in P.gate(P.Prod(path), "brief")]
        assert fixes[0] == "set title: in production.yaml" and "budget.approved_by" in fixes[3]
        ready = dict(title="Small", format={"width": 1, "height": 1, "fps": 24}, deliverables=["master"],
                     budget={"credits_available": 0.5, "approved_by": "Alex"})
        assert _shown(_film(d, **ready), "brief") == ["x " + n for n in names]
        for part in ("width", "height", "fps"):
            fm = {k: v for k, v in ready["format"].items() if k != part}
            assert _shown(_film(d, **dict(ready, format=fm)), "brief")[1].startswith("- "), part


def test_the_story_gate():
    with tmpdir() as d:
        path = _film(d)
        assert _shown(path, "story") == ["- bible exists (bible.md)", "- screenplay exists (screenplay.md)",
                                         "- shotlist exists (sl.yaml)"]
        write(d, "bible.md")
        write(d, "screenplay.md")
        _put(d, "sl.yaml", SHOTS)
        # a sheet at 2.75 and half again, two paintings at 2.75 and a third again: 11.28 against 95% of 12
        path = _film(d, budget={"credits_available": 12})
        assert _shown(path, "story") == ["x bible exists (bible.md)", "x screenplay exists (screenplay.md)", "x shotlist exists (sl.yaml)",
                                         "x shot list validates (0 errors, 0 warnings)",
                                         "x the plan fits the credits (11.28 planned of 11.40 spendable)"]
        path = _film(d, budget={"credits_available": 12, "reserve_pct": 10})
        assert _shown(path, "story")[-1] == "- the plan fits the credits (11.28 planned of 10.80 spendable)"
        assert _shown(_film(d), "story")[-1] == "- the plan fits the credits (11.28 planned of 9.50 spendable)"
        for unset in ({}, {"credits_available": None}):                          # no ceiling yet is no credits
            path = _film(d, budget=unset)
            assert _shown(path, "story")[-1] == "- the plan fits the credits (11.28 planned of 0.00 spendable)"
            assert _shown(path, "brief")[2] == "- the credit ceiling is set"
            assert "\ncredits: 0.00 available, 0.00 spent, 0.00 left (reserve 5% = 0.00); plan" in P.cmd_status(P.Prod(path))
            code, out, _ = said(P.main, ["spend", "0.5", "--item", "x", "--stage", "brief", "--production", path])
            assert code == 1 and "this spend reaches into the reserve (0.50 > 0.00)" in out, out
        path = _film(d, budget={"credits_available": 12, "reserve_pct": 10})
        _put(d, "sl.yaml", dict(SHOTS, shots=[dict(SHOTS["shots"][0], dur=0, model="nope", framing="big")]))
        assert _shown(path, "story")[-2:] == ["- shot list validates (1 error, 1 warning)",
                                              "- the plan can be priced (\"model 'nope' is not in the price table\")"]
        assert "NEXT" in P.cmd_status(P.Prod(path)) and "plan" not in P.cmd_status(P.Prod(path)).split("credits: ")[1].split("\n")[0]
        assert _shown(_film(d, files={}), "story")[0] == "- bible exists (<files.bible>)"


def test_the_style_gate():
    signed = "- signed off after a review"
    with tmpdir() as d:
        path = _film(d)
        assert _shown(path, "style") == ["- style lock exists (style.yaml)", "- continuity ledger exists (led.yaml)", signed]
        _put(d, "sl.yaml", dict(SHOTS, assets=[]))
        write(d, "style.yaml", "looks: {ink: An ink drawing.}\n")
        assert _shown(path, "style") == [
            "x style lock exists (style.yaml)", "- style lock has its look(s) and its avoid tail",
            "- every character has a sheet (missing: girl)", "- continuity ledger exists (led.yaml)",
            "- sheets and proof frames passed QA (no qa file yet)", signed]
        write(d, "style.yaml", "looks: {ink: An ink drawing.}\navoid: No text.\n")
        _put(d, "sl.yaml", SHOTS)
        _put(d, "led.yaml", {"characters": {"girl": {}}, "shots": {"s1": {"characters": ["girl"]}}})
        _put(d, "qa.yaml", {"frames": [{"shot": "sheet_girl", "verdict": "repaint"}]})
        assert _shown(path, "style") == [
            "x style lock exists (style.yaml)", "x style lock has its look(s) and its avoid tail", "x every character has a sheet",
            "x continuity ledger exists (led.yaml)", "- continuity ledger is consistent (1 error)",
            "- sheets and proof frames passed QA (not yet: sheet_girl)", signed]
        _put(d, "led.yaml", {"characters": {"girl": {}}, "shots": {"s1": {"characters": ["girl"]}, "s2": {}}})
        # characters as a mapping, one sheet for two of them, a proof frame, and a plate that needs no verdict
        _put(d, "sl.yaml", dict(SHOTS, characters={"girl": {}, "moth": {}},
                                assets=[{"id": "both", "kind": "sheet", "character": ["girl", "moth"]}, {"id": "try", "kind": "proof"},
                                        {"id": "hill", "kind": "plate"}],
                                shots=[dict(SHOTS["shots"][0], refs=["both"]), SHOTS["shots"][1]]))
        for verdict, want in (("fix", "x sheets and proof frames passed QA"), ("accept", "x sheets and proof frames passed QA"),
                              ("pending", "- sheets and proof frames passed QA (not yet: try)")):
            _put(d, "qa.yaml", {"frames": [{"shot": "both", "verdict": "accept"}, {"shot": "try", "verdict": verdict}]})
            assert _shown(path, "style")[4:6] == ["x continuity ledger is consistent (0 errors)", want]
        write(d, "qa.yaml", "frames:\n")
        assert _shown(path, "style")[5].endswith("(not yet: both, try)")
        assert P.gate(P.Prod(path), "style")[-1][2].startswith("look at the sheets and proof frames, then: production.py signoff style")
        assert _shown(_film(d, stages={"style": {"signoff": {"by": "Alex"}}}), "style")[-1] == "x signed off after a review by Alex"
        assert _shown(_film(d, stages={"style": {"signoff": {"note": "x"}}}), "style")[-1] == signed


def test_the_score_gate():
    with tmpdir() as d:
        path = _film(d)
        start = ["- music brief exists (brief.md)", "- the score exists (score.wav)", "- the score is measured (bm.json)"]
        assert _shown(path, "score") == start
        for n in ("brief.md", "score.wav"):
            write(d, n)
        write(d, "bm.json", "{}")
        _put(d, "sl.yaml", SHOTS)
        done = ["x" + line[1:] for line in start]
        assert _shown(path, "score") == done + ["- the beatmap holds a cut plan", "- every shot is retimed to the music (2 not yet)"]
        write(d, "bm.json", '{"cut_plan": {"shots": []}}')
        _put(d, "sl.yaml", dict(SHOTS, shots=[dict(s, cut="beat") for s in SHOTS["shots"]]))
        assert _shown(path, "score") == done + ["x the beatmap holds a cut plan", "x every shot is retimed to the music"]


def test_the_paint_gate():
    from PIL import Image
    with tmpdir() as d:
        path = _film(d)
        assert _shown(path, "paint") == []                                       # nothing to check before there are shots
        _put(d, "sl.yaml", dict(SHOTS, shots=SHOTS["shots"] + [{"id": "s3", "kind": "code"}]))
        assert _shown(path, "paint") == ["- every painting exists (0/2)", "- every painting has a QA verdict (missing: s1, s2)",
                                         "x no repaint is outstanding", "x every code fix is applied"]
        assert _shown(_film(d, files={"shotlist": "sl.yaml"}), "paint") == []
        path = _film(d)
        write(d, "style.yaml", "avoid: No text.\n")
        assert _shown(path, "paint")[0] == "- every painting exists (0/2)"         # no ledger yet: no lint
        _put(d, "led.yaml", {"colour": {"script": {"A": ["#ffffff"]}}})
        write(d, "prompts/s1.md", "A hill. No text.")
        Image.new("RGB", (8, 8)).save(os.path.join(os.path.dirname(write(d, "art/x")), "s1_a.png"))
        frames = [{"shot": "s1", "verdict": "repaint"}, {"shot": "s2", "verdict": "fix"}]
        _put(d, "qa.yaml", {"frames": frames})
        assert _shown(path, "paint") == [
            "- every prompt passes the lint (1 error in 1 prompt)", "- every painting exists (1/2)", "x every painting has a QA verdict",
            "- no repaint is outstanding (s1)", "- every code fix is applied (s2)", "- colour checks pass (1 error)"]
        write(d, "prompts/s2.md", "A hill. No text.")
        Image.new("RGB", (8, 8)).save(os.path.join(d, "art", "s2_a.png"))
        _put(d, "led.yaml", {})
        _put(d, "qa.yaml", {"frames": [dict(frames[0], verdict="accept"), dict(frames[1], fix={"done": True})]})
        assert _shown(path, "paint") == [
            "x every prompt passes the lint (0 errors in 2 prompts)", "x every painting exists (2/2)", "x every painting has a QA verdict",
            "x no repaint is outstanding", "x every code fix is applied", "x colour checks pass (0 errors)"]
        _put(d, "qa.yaml", {"frames": [frames[0], dict(frames[1], fix={"done": False})]})
        assert _shown(path, "paint")[4] == "- every code fix is applied (s2)"


def test_the_motion_and_sound_gates():
    with tmpdir() as d:
        path = _film(d)
        assert _shown(path, "motion") == ["- a preview render exists (preview.mp4)", "- signed off after a review"]
        assert _shown(path, "sound") == ["- the mix exists (mix.wav)"]
        shots = [dict(SHOTS["shots"][0], narration="one two three four five six seven eight nine ten"), dict(SHOTS["shots"][1], motion="none"),
                 {"id": "s3", "kind": "reuse"}, {"id": "s4", "kind": "video"}, {"id": "s5", "kind": "code"}]
        _put(d, "sl.yaml", dict(SHOTS, shots=shots))
        write(d, "preview.mp4")
        write(d, "mix.wav")
        assert _shown(path, "motion")[:2] == ["- every painted shot has a motion plan (or motion: none) (2 missing)",
                                              "x a preview render exists (preview.mp4)"]
        assert _shown(path, "sound") == ["- narration fits its shots (1 too fast)", "x the mix exists (mix.wav)"]
        _put(d, "sl.yaml", dict(SHOTS, shots=[dict(s, motion={"fog": 1}) for s in SHOTS["shots"]]))
        assert _shown(path, "motion")[0] == "x every painted shot has a motion plan (or motion: none)"
        assert _shown(path, "sound")[0] == "x narration fits its shots"
        assert P.gate(P.Prod(path), "motion")[-1][2].startswith("look at the preview with sound, then: production.py signoff motion")


def test_the_deliver_and_retro_gates():
    import archive as AR
    with tmpdir() as d:
        path = _film(d)
        assert _shown(path, "deliver") == ["- deliverables folder exists (film)", "- the archive manifest exists",
                                           "- signed off after a review"]
        assert P.gate(P.Prod(path), "deliver")[-1][2].startswith("look at the master, then: production.py signoff deliver")
        write(d, "film/master.mp4", "m")
        AR.build(d)
        good = ["x deliverables folder exists (film)", "x the archive manifest exists",
                "x the archive verifies (2 files, 0 missing, 0 changed)"]
        assert _shown(path, "deliver")[:3] == good
        files = {"deliverables": "film"}                                         # no archive folder named: the film's own
        fk.dump_yaml({"files": files}, path)
        assert _shown(path, "deliver")[2] == "- the archive verifies (2 files, 0 missing, 1 changed)"
        AR.build(d, require=write(d, "req.txt", "cover.png\n"))
        assert _shown(path, "deliver")[2] == "- the archive verifies (3 files, 0 missing, 0 changed)"    # built incomplete
        path = _film(d)
        assert _shown(path, "retro") == ["- lessons are written (lessons.md)"]
        write(d, "lessons.md", "x" * 40)
        assert _shown(path, "retro") == ["- lessons are written (lessons.md)"]
        write(d, "lessons.md", "x" * 41)
        assert _shown(path, "retro") == ["x lessons are written (lessons.md)"]


# ---- the state file ----------------------------------------------------------------------------------------------------

def test_template_placeholders_do_not_count_as_filled():
    assert [P.filled(v) for v in ("Title", "a <b> c", 3, "<Title>", " <who> ", "", None, 0)] == [True] * 3 + [False] * 5


def test_the_state_of_a_new_file():
    with tmpdir() as d:
        p = P.Prod(write(d, "p.yaml", "title: x\n"))
        assert p.stage == "brief" and p.status_of("brief") == "open" and p.spent() == 0 and p.f("score") is None
        assert not p.exists("score") and p.d == {"title": "x", "stages": {}, "budget": {"spent": []}}
        p = P.Prod(write(d, "p.yaml", "files: {mix: a.wav}\nbudget: {spent: [{credits: 2}, {item: x}, {credits: 0.5}]}\n"))
        assert p.spent() == 2.5 and p.f("mix") == os.path.join(d, "a.wav")


def test_the_reserve_is_the_production_s_then_the_price_table_s():
    with tmpdir() as d:
        write(d, "prices.yaml", "models: {}\npolicy: {reserve_pct: 12}\n")
        for budget, want in (("{reserve_pct: 7, prices: prices.yaml}", 7), ("{reserve_pct: 0}", 0), ("{prices: prices.yaml}", 12),
                             ("{prices: none.yaml}", 5), ("{}", 5)):
            write(d, "none.yaml", "models: {}\n")
            assert P.Prod(write(d, "p.yaml", f"budget: {budget}\n")).reserve_pct() == want, budget


def test_the_whole_status():
    with tmpdir() as d:
        path = _film(d, stage="score", stages={s: {"status": "passed"} for s in ("brief", "story", "style")},
                     budget={"credits_available": 20, "reserve_pct": 10,
                             "spent": [{"stage": "style", "credits": 2.75}, {"credits": 1}, {"stage": "style", "credits": 2}, {"stage": "score"}]})
        _put(d, "sl.yaml", dict(SHOTS, shots=[dict(s, cut="beat") for s in SHOTS["shots"]]))
        write(d, "brief.md")
        assert P.cmd_status(P.Prod(path)) == """\
Small  (stage: score)

stage    status  skill
-------  ------  ------------------------------  -------
brief    passed  forge-director
story    passed  forge-story
style    passed  forge-style-lock
score    open    forge-score                     <- here
paint    open    forge-painter + forge-frame-qa
motion   open    forge-motion
sound    open    forge-sound
deliver  open    forge-deliver
retro    open    forge-director

credits: 20.00 available, 5.75 spent, 14.25 left (reserve 10% = 2.00); plan 11.28 (fits)
spent by stage: style 4.75, ? 1.00, score 0.00

gate 'score':
  [x] music brief exists (brief.md)
  [ ] the score exists (score.wav)
  [ ] the score is measured (bm.json)
  [x] every shot is retimed to the music

NEXT: [score] the score exists (score.wav): NO.
  do: forge-score: generate the score from the brief
  skill: forge-score"""
        path = _film(d, stage="retro", stages={s: {"status": "passed"} for s in P.STAGES})
        text = P.cmd_status(P.Prod(path))
        assert text.endswith("\n\ncredits: 10.00 available, 0.00 spent, 10.00 left (reserve 5% = 0.50); plan 11.28 (OVER BUDGET)\n\n"
                             "NEXT: the production is finished and archived"), text
        path = _film(d, stages={"brief": {"status": "blocked"}})
        write(d, "lessons.md", "x" * 50)
        assert "brief    blocked  forge-director                  <- here" in P.cmd_status(P.Prod(path))
        done = {s: {"status": "passed"} for s in P.STAGES if s != "retro"}
        assert P.next_action(P.Prod(_film(d, stages=done))) == ("retro", "[retro] the gate passes: run production.py advance")


# ---- the command line --------------------------------------------------------------------------------------------------

def test_status_and_gate_from_the_command_line():
    with tmpdir() as d:
        path = _film(d, stage="retro")
        assert said(P.main, ["status", path]) == (0, P.cmd_status(P.Prod(path)) + "\n", "")
        fail = ("[ ] lessons are written (lessons.md)\n"
                "      do: forge-director: write what failed, what fixed it, what changes in the method\ngate 'retro': FAIL\n")
        assert said(P.main, ["gate", "--production", path]) == (1, fail, "")
        write(d, "lessons.md", "x" * 50)
        assert said(P.main, ["gate", "retro", "--production", path]) == (0, "[x] lessons are written (lessons.md)\ngate 'retro': PASS\n", "")
        assert said(P.main, ["gate", "sound", "--production", path])[0] == 1
        assert said(P.main, ["gate", "lunch", "--production", path]) == (
            1, "", "error: unknown stage 'lunch' (one of brief, story, style, score, paint, motion, sound, deliver, retro)\n")
        assert said(P.main, ["spend", "1", "--item", "x", "--stage", "lunch", "--production", path])[2] == "error: unknown stage 'lunch'\n"


def test_advance_from_the_command_line():
    with tmpdir() as d:
        path = _film(d, stage="sound")
        assert said(P.main, ["advance", path]) == (
            1, "gate 'sound' fails; not advancing:\n  [ ] the mix exists (mix.wav)\n      do: forge-sound: build the mix\n", "")
        write(d, "mix.wav")
        assert said(P.main, ["advance", path]) == (0, "gate 'sound' passed; now in 'deliver'\n", "")
        state = fk.load_yaml(path)
        assert state["stage"] == "deliver" and state["stages"] == {"sound": {"status": "passed"}}
        path = _film(d, stage="retro")
        write(d, "lessons.md", "x" * 50)
        assert said(P.main, ["advance", path]) == (0, "gate 'retro' passed; now in 'retro'\n", "")
        assert fk.load_yaml(path)["stages"]["retro"]["status"] == "passed"


def test_spending_from_the_command_line():
    with tmpdir() as d:
        passed = {s: {"status": "passed"} for s in ("brief", "story", "style")}
        path = _film(d, stage="score", stages=passed, budget={"credits_available": 10, "reserve_pct": 20, "spent": [{"credits": 5}]})
        assert said(P.main, ["spend", "3", "--item", "cue", "--production", path]) == (
            0, "logged 3.00 credits for cue in 'score'; 2.00 left\n", "")                    # exactly down to the reserve
        code, out, _ = said(P.main, ["spend", "0.01", "--item", "cue", "--production", path])
        assert code == 1 and out == ("REFUSED: this spend reaches into the reserve (8.01 > 8.00)\n"
                                     "  fix the gate first, or pass --force \"reason\" (the reason is logged)\n"), out
        code, out, _ = said(P.main, ["spend", "0.12345", "--item", "x", "--stage", "motion", "--note", "n", "--force", "why",
                                     "--production", path])
        assert code == 0 and out == "logged 0.12 credits for x in 'motion'; 1.88 left\n", out
        assert fk.load_yaml(path)["budget"]["spent"][1:] == [
            {"stage": "score", "item": "cue", "credits": 3.0},
            {"stage": "motion", "item": "x", "credits": 0.123, "note": "n",
             "forced": "why | stage 'score' has not passed its gate; stage 'paint' has not passed its gate; "
                       "this spend reaches into the reserve (8.12 > 8.00)"}]
        # no reserve named: the shipped table's 5%; a forced spend that broke no rule is an ordinary one
        path = _film(d, stage="brief", budget={"credits_available": 10})
        assert said(P.main, ["spend", "9.6", "--item", "x", "--production", path])[0] == 1
        assert said(P.main, ["spend", "9.5", "--item", "x", "--force", "why", "--production", path])[0] == 0
        assert fk.load_yaml(path)["budget"]["spent"] == [{"stage": "brief", "item": "x", "credits": 9.5}]


def test_the_lint_holds_back_paint_and_only_paint():
    with tmpdir() as d:
        passed = {s: {"status": "passed"} for s in ("brief", "story", "style", "score")}
        path = _film(d, stage="paint", stages=passed, budget={"credits_available": 100})
        spend = ["spend", "1", "--item", "x", "--production", path]
        assert said(P.main, spend)[0] == 0                                       # no shot list: nothing to lint
        _put(d, "sl.yaml", SHOTS)
        assert said(P.main, spend)[0] == 0                                       # the first failing check is not the lint
        _put(d, "led.yaml", {})
        write(d, "style.yaml", "avoid: No text.\n")
        assert said(P.main, spend)[1].startswith("REFUSED: the prompts do not pass the lint\n")
        assert said(P.main, spend + ["--stage", "score"])[0] == 0
        for s in ("s1", "s2"):
            write(d, f"prompts/{s}.md", "No text.")
        assert said(P.main, spend)[0] == 0


def test_signing_off_from_the_command_line():
    with tmpdir() as d:
        path = _film(d)
        assert said(P.main, ["signoff", "style", "--by", "Alex", "--note", "both sheets", "--production", path]) == (
            0, "signed off 'style' by Alex\n", "")
        assert fk.load_yaml(path)["stages"] == {"style": {"signoff": {"by": "Alex", "note": "both sheets"}}}
