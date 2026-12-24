#!/usr/bin/env bash
# install_check.sh: prove both installers from a clean folder, the way a first-time user meets them.
#
#   scripts/install_check.sh            # works in a new folder under the system's temporary folder
#   scripts/install_check.sh DIR        # works in DIR, which must be empty or not exist yet
#
# Each installer runs with HOME pointed at a new empty folder, so nothing in the real home folder is touched. For
# each one: nine skills land, every skill is self-contained, the tools run from the installed copy on a film made
# from the installed templates (no path into this repository), a folder the installer did not make is neither
# replaced nor removed, a link is not followed, and the uninstall takes away exactly what was installed.
# The work folder is left in place for you to look at; it holds a few empty folders and one note by the end.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PY=${PYTHON:-python3}
case "$PY" in */*) PY=$(cd "$(dirname "$PY")" && pwd)/$(basename "$PY") ;; esac

if [ $# -gt 0 ]; then
  WORK=$1
  mkdir -p "$WORK"
  [ -z "$(ls -A "$WORK")" ] || { echo "install_check.sh: $WORK is not empty" >&2; exit 1; }
  WORK=$(cd "$WORK" && pwd)
else
  WORK=$(mktemp -d)
fi

fail() { echo "install_check.sh: $*" >&2; exit 1; }

check() {    # check NAME COMMAND...: one installer, in its own empty home
  local name=$1 home="$WORK/$1/home" film="$WORK/$1/film" other="$WORK/$1/other"
  local linked="$WORK/$1/linked" target="$WORK/$1/target"
  shift
  mkdir -p "$home" "$film" "$other/forge-story"
  HOME="$home" PYTHON="$PY" "$@" > "$WORK/$name.log"
  local skills="$home/.claude/skills" n s f
  n=$(find "$skills" -mindepth 1 -maxdepth 1 -name 'forge-*' -type d | wc -l)
  [ "$n" -eq 9 ] || fail "$name: expected 9 skills, found $n"
  for s in "$skills"/forge-*/; do
    for f in SKILL.md .forge-engine scripts/forgekit.py scripts/beatmap.py config/prices.yaml templates/shotlist.yaml; do
      [ -f "$s$f" ] || fail "$name: $s is missing $f"
    done
  done

  # a first film, made from the installed templates and read by the installed tools, outside the repository
  cp "$skills/forge-director/templates/production.yaml" "$skills/forge-director/templates/shotlist.yaml" "$film/"
  (
    cd "$film"
    "$PY" "$skills/forge-director/scripts/production.py" status production.yaml > status.txt
    "$PY" "$skills/forge-story/scripts/budget.py" --prices > prices.txt
    "$PY" "$skills/forge-score/scripts/beatmap.py" --help > /dev/null
  )
  [ -s "$film/status.txt" ] && [ -s "$film/prices.txt" ] || fail "$name: the installed tools printed nothing"

  # a folder of the same name that the installer did not make is neither replaced nor removed
  echo mine > "$other/forge-story/note.txt"
  "$PY" "$ROOT/install.py" --dest "$other" > /dev/null
  [ "$(cat "$other/forge-story/note.txt")" = mine ] || fail "$name: replaced a folder it did not make"
  [ ! -e "$other/forge-story/SKILL.md" ] || fail "$name: wrote into a folder it did not make"
  "$PY" "$ROOT/install.py" --dest "$other" --uninstall > /dev/null
  [ -f "$other/forge-story/note.txt" ] || fail "$name: removed a folder it did not make"
  [ "$(find "$other" -mindepth 1 -maxdepth 1 | wc -l)" -eq 1 ] || fail "$name: uninstall left its own folders behind"

  # a link is left alone too, even when it points at a folder that carries the marker
  mkdir -p "$linked" "$target"
  echo '{}' > "$target/.forge-engine"
  ln -s "$target" "$linked/forge-story"
  HOME="$home" PYTHON="$PY" "$@" --dest "$linked" > /dev/null 2>&1 || true    # install.sh says so and exits with 1
  HOME="$home" PYTHON="$PY" "$@" --dest "$linked" --uninstall > /dev/null
  [ "$(ls -A "$target")" = .forge-engine ] || fail "$name: followed a link out of the skills folder"
  [ "$(ls -A "$linked")" = forge-story ] || fail "$name: removed a link, or left its own folders beside it"

  HOME="$home" PYTHON="$PY" "$@" --uninstall > /dev/null
  [ -z "$(ls -A "$skills")" ] || fail "$name: uninstall left files behind"
  echo "$name: 9 skills installed, the tools run from the installed copy, uninstalled cleanly"
}

check install.sh "$ROOT/install.sh"
check install.py "$PY" "$ROOT/install.py"
echo "install check passed (work folder: $WORK)"
