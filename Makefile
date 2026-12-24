# filmforge: one command runs everything CI runs, except the external link check (that one needs the network).
#
#   make verify         everything below, in CI's order
#   make docs           links, anchors, images, size budgets, hygiene
#   make lint           every Python file compiles, shellcheck, markdownlint
#   make test           the tests, under pytest and under the plain runner
#   make install-check  both installers into a throwaway home folder, the tools run from there, and out again
#   make shots          run every documented session again, write what it prints into the pages, redraw the images
#   make mutation       change the tools one step at a time and count the changes the tests catch (not in verify:
#                       it takes a while; docs/mutation-testing.md). Linux with bubblewrap: a changed tool can delete
#                       files, so its tests run only inside a sandbox
#   make sandbox-check  prove that sandbox with a planted change that tries to delete everything
#
# Needs: python3 with the packages in requirements.txt and pytest; shellcheck; node (for markdownlint).
# Another interpreter: make verify PYTHON=/path/to/python
PYTHON ?= python3
MARKDOWNLINT ?= markdownlint-cli2@0.25.0

# Mutation testing: the release of Cosmic Ray, how many changed copies are tested at once, and the lowest score that
# passes, a little under the score in docs/mutation-testing.md.
COSMIC_RAY ?= cosmic-ray==8.9.0
MUTATION_WORKERS ?= 2
MUTATION_MIN ?= 92
MUTATION_FLAGS ?=

.PHONY: verify docs lint help-check test install-check shots mutation sandbox-check

verify: docs lint help-check test install-check
	@echo "verify: all checks passed"

docs:
	$(PYTHON) scripts/check_docs.py

lint:
	git ls-files -z '*.py' | xargs -0 -r $(PYTHON) -m py_compile
	git ls-files -z '*.sh' | xargs -0 -r shellcheck
	npx --yes $(MARKDOWNLINT) "**/*.md"

help-check:
	@for t in tools/*.py; do [ "$$(basename "$$t")" = forgekit.py ] || $(PYTHON) "$$t" --help > /dev/null || exit 1; done
	@echo "every tool answers --help"

test:
	$(PYTHON) -m pytest -q tests
	$(PYTHON) tests/run_tests.py

install-check:
	PYTHON=$(PYTHON) scripts/install_check.sh

shots:
	$(PYTHON) docs/readme/src/session.py --refresh
	$(PYTHON) docs/readme/src/build.py

# The first run makes a virtual environment in .mutation/venv; nothing else here installs anything.
.mutation/venv/bin/cosmic-ray:
	$(PYTHON) -m venv .mutation/venv
	.mutation/venv/bin/python -m pip install --quiet -r requirements.txt pytest "$(COSMIC_RAY)"

mutation: .mutation/venv/bin/cosmic-ray
	.mutation/venv/bin/python scripts/mutation.py --workers $(MUTATION_WORKERS) --min-score $(MUTATION_MIN) $(MUTATION_FLAGS)

sandbox-check: .mutation/venv/bin/cosmic-ray
	.mutation/venv/bin/python scripts/sandbox_check.py
