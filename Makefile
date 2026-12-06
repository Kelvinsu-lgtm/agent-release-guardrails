PY ?= python3

.PHONY: setup test demo demo-release demo-parity screenshots

setup:
	$(PY) -m pip install -r requirements.txt
	$(PY) -m playwright install chromium

test:
	$(PY) -m unittest discover -b -s tests -v

demo: ; $(PY) demo/run_demo.py all
demo-release: ; $(PY) demo/run_demo.py release
demo-parity: ; $(PY) demo/run_demo.py parity
screenshots: ; $(PY) demo/make_screenshots.py
