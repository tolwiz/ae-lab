# AE Lab. Every target runs from the repository root.
PY ?= python3 -B
BASELINE = $(PY) baseline/run_task.py {task} {theory} {budget}
NICE ?= nice -n 19

.PHONY: judge-selftest check-frozen baseline-fetch upstream-fetch baseline baseline-full scoreboard rejudge recount

judge-selftest:
	$(PY) judge/selftest.py

check-frozen:
	$(PY) tools/frozen.py check

baseline-fetch:
	sh baseline/fetch.sh

# The upstream files and clingo, without building the engine: enough to build the Fidelity tasks.
upstream-fetch:
	sh baseline/fetch.sh --no-build

# The baseline row of the scoreboard, quick size: Evans's engine under the judge.
baseline: check-frozen judge-selftest baseline-fetch
	$(NICE) $(PY) judge/harness.py --run baseline --track fidelity --size quick --solver '$(BASELINE)'
	$(NICE) $(PY) judge/harness.py --run baseline --track scale --size quick --solver '$(BASELINE)'
	$(NICE) $(PY) judge/harness.py --run baseline --track stream --size quick --solver '$(BASELINE)'
	$(NICE) $(PY) judge/harness.py --run baseline --track reuse --size quick --solver '$(BASELINE)'
	$(PY) judge/scoreboard.py
	$(PY) tools/scoreboard_status.py

# The same on the full size (hours).
baseline-full: check-frozen judge-selftest baseline-fetch
	$(NICE) $(PY) judge/harness.py --run baseline --track fidelity --size full --solver '$(BASELINE)'
	$(NICE) $(PY) judge/harness.py --run baseline --track scale --size full --solver '$(BASELINE)'
	$(NICE) $(PY) judge/harness.py --run baseline --track stream --size full --solver '$(BASELINE)'
	$(NICE) $(PY) judge/harness.py --run baseline --track reuse --size full --solver '$(BASELINE)'
	$(PY) judge/scoreboard.py
	$(PY) tools/scoreboard_status.py

scoreboard:
	$(PY) judge/scoreboard.py
	$(PY) tools/scoreboard_status.py

# Judge again the theories kept by a run: make rejudge RUN=baseline
rejudge: upstream-fetch
	$(PY) judge/rejudge.py $(RUN)

recount:
	$(PY) prior/recount.py
