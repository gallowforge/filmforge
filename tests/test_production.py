import os
import shutil

from helpers import copy_example, paint_stand_ins, tmpdir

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
