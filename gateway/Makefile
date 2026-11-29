# Comandi di verifica. `make test` è il solo modo in cui questa suite va
# eseguita, così il comando vive nel repository invece che nella memoria di chi
# l'ha lanciato l'ultima volta (decision record 34).
#
# The suite runs through `scripts/run_suite.py` at the repository root, the same
# script CI runs (clodia-platform#748). It sets the test sandbox this Makefile
# used to export (no real data dir, no real gateway or agent-server:
# clodia-platform#219, #541, #545 §6) and checks the executed-test count.
PY ?= $(shell test -x .venv/bin/python && echo .venv/bin/python || echo python3)

.PHONY: test test-verbose test-one help

help:
	@echo "make test              tutta la suite, con il controllo sul numero di test eseguiti"
	@echo "make test-verbose      idem, con il nome di ogni test"
	@echo "make test-one T=...    un modulo, una classe o un metodo"
	@echo "                       es. T=server.api.test_channels.SelfTagTests"

# MIN_TEST: minimum executed tests; CI passes the same floor (ci.yml).
MIN_TEST ?= 0

test:
	$(PY) ../scripts/run_suite.py gateway --python $(PY) --min $(MIN_TEST)

test-verbose:
	$(PY) ../scripts/run_suite.py gateway --python $(PY) --min $(MIN_TEST) -v

test-one:
	@test -n "$(T)" || { echo "uso: make test-one T=server.api.test_channels"; exit 2; }
	$(PY) ../scripts/run_suite.py gateway --python $(PY) --one $(T)
