# filmforge: one command runs everything CI runs, except the external link check (that one needs the network).
#
#   make verify         everything below, in CI's order
#   make docs           links, anchors, images, size budgets, hygiene
#   make lint           every Python file compiles, shellcheck, markdownlint
#   make test           the tests, under pytest and under the plain runner
#   make install-check  both installers into a throwaway home folder, the tools run from there, and out again
#   make shots          run every documented session again, write what it prints into the pages, redraw the images
#
# Needs: python3 with the packages in requirements.txt and pytest; shellcheck; node (for markdownlint).
# Another interpreter: make verify PYTHON=/path/to/python
PYTHON ?= python3
MARKDOWNLINT ?= markdownlint-cli2@0.25.0

.PHONY: verify docs lint help-check test install-check shots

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
