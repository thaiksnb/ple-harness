# thai-ple-harness

A tool-calling agent harness for Physical-Engineering's Last Exam (PLE), built on
the `minimal` sample from the official starter kit (Apache-2.0). One model works
through a task in a container; the harness adds a requirement checklist that it
verifies against the delivered files.

## How it works

1. **Analyst pass.** A separate conversation reads the task and writes
   `/tmp/harness/checklist.md`: one line per requirement.
2. **Worker loop.** The model works with three tools (`bash`, `read_file`,
   `write_file`) and sees the open checklist lines every turn.
3. **Finish gate.** The model cannot finish while a line is open. A tick must cite
   `evidence: <file> :: <exact text>`. The harness opens the cited file, at the
   exact path the task names, and rejects the tick if the text is absent.
4. **Guards.** A context budget trims old tool results, transient API errors are
   retried, model calls are capped (`MAX_STEPS`), and `python -c "..."` scripts
   whose `$` bash would expand are refused.

The gate checks that text is present, not that it is correct. See the writeup for
what that does and does not catch.

| File | Purpose |
|---|---|
| `serve.py` | Agent loop, analyst pass, tools, finish gate |
| `harness.py` | Named entry point that runs `serve.py` unchanged |
| `designsearch.py` | Cheapest-feasible search helper copied into the task container |
| `taskbridge.py` | Evaluator protocol (from the starter kit) |
| `tests/` | Unit tests |
| `artifacts/` | Dev-set output exported by `eval/run.py` |

## How the dev artifacts were made

Read this before comparing scores.

- `submission.yaml` declares `google-cloud/gemini-3.8-flash`. The committed
  `artifacts/` were made with **`gemini-3.5-flash-lite`** through a free personal
  AI Studio key, because the author had no budget for Google Cloud billing. They
  are not evidence of how the declared model performs.
- This departs from the starter kit's Fair play rule, which asks for artifacts made
  with the declared `model_api`. It is stated here so that the organizers can
  decide whether the entry is eligible.
- The local judge was also `gemini-3.5-flash-lite`.
- Only part of the 29 dev tasks was run. Missing tasks count as 0.
- The artifacts come from several commits of this harness. `artifacts/manifest.json`
  records the harness digest of each run and has not been edited.

## AI assistance

An AI coding assistant, Claude Code, wrote most of the harness code and drafted
the documentation and the writeup, under the author's direction.

## Run

```bash
uv run python -m kit check ../ple-submission
uv run python -m kit artifacts ../ple-submission
```

To run locally with a personal key, set `model_api: gemini/<model>` in
`submission.yaml` and provide `GEMINI_API_KEY`.

## License

Apache-2.0. See `LICENSE`.
