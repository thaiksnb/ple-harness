"""harness.py: named entry point for the PLE submission.

The evaluator starts the harness with the `serve` command in submission.yaml,
which runs serve.py (agent loop, tools, finish gate). taskbridge.py holds the
connection to the evaluator, and designsearch.py the design-search helper.
Running `python harness.py` starts the same server as serve.py. This file adds
no behavior of its own.
"""
import runpy
from pathlib import Path

if __name__ == "__main__":
  runpy.run_path(str(Path(__file__).with_name("serve.py")), run_name="__main__")
