"""What every tool's command line has in common: the help is the text at the top of the file, and a command that lacks an
option it needs says which one."""
from helpers import said

import archive
import beatmap
import budget
import contact_sheet
import ledger
import production
import shotlist

TOOLS = {t.__name__: t for t in (archive, beatmap, budget, contact_sheet, ledger, production, shotlist)}
NEEDS = [("archive", [], "cmd"), ("archive", ["build"], "folder"), ("contact_sheet", [], "cmd"),
         ("contact_sheet", ["build", "x"], "--out"), ("contact_sheet", ["zoom", "x"], "--out-dir"), ("ledger", [], "cmd"),
         ("ledger", ["check", "x"], "--shotlist"), ("ledger", ["palette", "x", "--shotlist", "y"], "--paintings"),
         ("ledger", ["prompts", "x", "--shotlist", "y", "--style", "z"], "--prompts"),
         ("ledger", ["prompts", "x", "--shotlist", "y", "--prompts", "z"], "--style"), ("production", [], "cmd"),
         ("production", ["spend", "1"], "--item"), ("production", ["signoff", "style", "--note", "x"], "--by"),
         ("production", ["signoff", "style", "--by", "x"], "--note"), ("shotlist", [], "cmd"),
         ("shotlist", ["retime", "x"], "--beatmap"), ("beatmap", [], "audio")]


def test_the_help_is_the_text_at_the_top_of_the_file():
    for name, tool in TOOLS.items():
        first, _, rest = tool.__doc__.split("\n", 2)
        code, out, err = said(tool.main, ["--help"])
        assert code == 0 and err == "" and first and "\n" + first + "\n" in out, (name, out)
        assert out.endswith("\n\n" + rest.strip("\n") + "\n") and out.count(first) == 1, (name, out)


def test_a_command_names_the_option_it_lacks():
    for name, args, missing in NEEDS:
        code, out, err = said(TOOLS[name].main, args)
        assert (code, out) == (2, "") and err.endswith(f"the following arguments are required: {missing}\n"), (name, args, err)
