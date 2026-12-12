# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""A minimal harness: one model, three tools, one loop.

The model gets the task and three tools that act in the task container. Each
tool call runs there and its result goes back to the model, until the model
answers without calling a tool. That answer is the final message.
"""

import asyncio
import json
import os
import re
import shlex

import openai
import taskbridge

MODEL = os.environ["MODEL_NAME"]
# The model's highest reasoning level: max for Claude, GLM, GPT-6 and
# DeepSeek-V4, high for the others (Gemini refuses max). REASONING_EFFORT
# overrides it.
MAX_EFFORT_MODELS = ("claude", "glm", "gpt-6", "deepseek-v4")
EFFORT = os.environ.get("REASONING_EFFORT") or (
    "max" if any(m in MODEL.lower() for m in MAX_EFFORT_MODELS) else "high"
)
WRAP_UP_SEC = 240  # ask for the summary this long before the time limit
WRAP_UP = {
    "role": "user",
    "content": "Time is almost up. Stop and reply with your summary.",
}
# Most model calls one task may use. Each tool step costs one call, and every
# call resends the whole conversation, so the cost grows faster than the step
# count. Reaching it starts the same wrap-up as running out of time.
MAX_STEPS = int(os.environ.get("MAX_STEPS", "100"))
STEPS_UP = {
    "role": "user",
    "content": "The step budget is used up. Stop and reply with your summary.",
}
# Coverage: the model keeps a checklist of every requirement in the task
# container, outside every graded folder. Each turn the harness shows the open
# lines at the end of the conversation, where a small model attends best, and
# a reply that tries to finish with open lines is sent back this many times.
CHECKLIST = "/tmp/harness/checklist.md"
MAX_COVERAGE_NUDGES = 5
SHOW_OPEN = 12  # open lines quoted per reminder
BOX = re.compile(r"^\s*[-*]\s*\[([ xX])\]\s*(.+)$", re.M)
# A tick counts only with evidence the harness can check, or a stated reason:
#   - [x] <line> => evidence: <deliverable path> :: <exact text in that file>
#   - [x] <line> => n/a: <reason>
EVIDENCE = re.compile(r"=>\s*evidence:\s*(\S+)\s*::\s*(.+?)\s*$", re.I)
NOT_APPLICABLE = re.compile(r"=>\s*n/?a:\s*\S", re.I)
MIN_EVIDENCE_CHARS = 3  # shorter text matches almost any file
# A tested helper copied into the task container: cheapest feasible design by
# exhaustive search over discrete options (catalog items, sizes, spacings).
HELPER_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "designsearch.py")
HELPER_DST = "/tmp/harness/designsearch.py"
# Runs in the task container: opens each cited file (looking inside zip, xlsx,
# docx and nested archives) and prints the claims whose text is not found.
VERIFY = r"""
import html, io, json, os, re, sys, zipfile
def norm(s):
    return re.sub(r"\s+", " ", html.unescape(s)).strip().lower()
def texts(data, depth=0):
    if depth < 3 and data[:2] == b"PK":
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
            for name in z.namelist():
                yield from texts(z.read(name), depth + 1)
            return
        except Exception:
            pass
    raw = data.decode("utf-8", "replace")
    yield raw
    yield re.sub(r"<[^>]+>", " ", raw)
where = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
base, graded = where.get("base") or ".", where.get("graded") or []
haystack = None
if graded:  # what the grader reads: the text must be there, whatever was cited
    haystack = []
    for path in graded:
        try:
            haystack += [norm(t) for t in texts(open(path, "rb").read())]
        except Exception:
            pass
failed = []
for path, needle in json.loads(sys.argv[1]):
    want = norm(needle)
    if haystack is not None:
        if not any(want in t for t in haystack):
            failed.append([path, needle, "not in the graded file(s)"])
        continue
    try:
        data = open(os.path.join(base, path), "rb").read()
    except Exception as exc:
        failed.append([path, needle, "cannot open: " + type(exc).__name__])
        continue
    if not any(want in norm(t) for t in texts(data)):
        failed.append([path, needle, "text not found in the file"])
print(json.dumps(failed))
"""
# Graded files: the task text names absolute paths in backticks; those that do
# not exist yet when the run starts (and have a file extension) are the files
# to write. The first existing folder it names is the project folder.
PATH_IN_TEXT = re.compile(r"`(/[^`\s]+)`")
PROBE = r"""
import json, os, sys
out = {}
for p in json.loads(sys.argv[1]):
    if os.path.isdir(p):
        out[p] = "dir"
    elif os.path.isfile(p) and os.path.getsize(p) > 0:
        out[p] = "file"
    else:
        out[p] = "missing"
print(json.dumps(out))
"""
TARGETS_NOTE = """

Graded files: {files}. Only these exact absolute paths are graded. bash starts in {workdir}, not in the project \
folder, so write them by absolute path (or cd {project} first); a relative path can land outside the graded folder."""
# Some open models (Gemma on the Gemini API) put their reasoning into the
# reply text as <thought>...</thought>; only the text after it is the answer.
THOUGHT_TAG = re.compile(r"</?thought>", re.I)
RESULT_CHARS = 20_000  # a longer tool result loses its middle
# Seconds between retries once the SDK's own quick retries are exhausted.
RETRY_WAITS = (5, 15, 30, 60, 120)
# How endpoints word a 400 saying the conversation no longer fits the context
# window: Claude, OpenAI and vLLM, Gemini, xAI.
CONTEXT_FULL = re.compile(
    r"context.?(length|window)|prompt is too long|maximum prompt length"
    r"|exceed[^.]{0,40}(token|context)",
    re.I,
)
CUT_KEEP = 1000  # characters a tool result keeps once the context is full
# Every call resends the whole conversation, so its size is both the cost and,
# on free tiers, a wall: a request larger than the per-minute input-token
# quota fails forever. Before each call, old tool results are cut until the
# estimate fits this budget (about 4 characters per token).
CONTEXT_BUDGET = int(os.environ.get("CONTEXT_BUDGET_TOKENS", "120000"))
# How a 429 says the per-minute input-token quota, not the request count, ran out.
TOKEN_QUOTA = re.compile(r"input.?token", re.I)
# times in a row an empty or cut-off reply gets a "continue" before the run
# stops
MAX_NUDGES = 3
# lower it for a small context window
MAX_OUTPUT_TOKENS = int(os.environ.get("MAX_OUTPUT_TOKENS", "32000"))
# Claude caches a prompt prefix only when marked with cache_control. Each call
# marks the system prompt and the latest message (using 2 of Claude's 4 cache
# breakpoints) so each turn reads the prior conversation from cache. Other
# providers cache automatically without markers.
CACHE_MARK = "claude" in MODEL.lower()

# The evaluator sets OPENAI_BASE_URL and OPENAI_API_KEY for every model.
# The SDK handles quick retries; recover() handles longer backoffs. Because
# calls are non-streaming, a max-effort response can take over 15 minutes
# before any bytes arrive, so the timeout matches the egress proxy's 30-minute
# idle limit.
client = openai.AsyncOpenAI(max_retries=5, timeout=1800)

SYSTEM = """You are an expert engineer working on a task in a Linux container with no internet access. Your tools \
act inside it, and bash starts in {workdir}. Read the task and the files it points to before you start. Compute with \
code, not by hand. Write each deliverable exactly where and in the format the task asks, then open it again to check \
it. When you are done, reply without calling a tool: a short summary of each deliverable, where it is, and the key \
results.{targets}

A requirements analysis of this task is in {checklist}; its text follows the task below. Work through its lines \
and tick each one as soon as its result is in a deliverable, with evidence the harness can check:
`- [x] <line> => evidence: <deliverable file path> :: <short exact text from that file>`
The text is a value, clause number or phrase you wrote into that file (a .md, .json, .csv, .xlsx, .docx, .dxf or \
.zip is searched inside). If an item truly does not apply, write `- [x] <line> => n/a: <reason>`. A tick without \
evidence counts as open, and before you finish the harness opens each cited file and checks the text is there. If \
you find a requirement the analysis missed, add a line; never delete a line. You will see the open lines every \
turn, and you cannot finish while lines stay open.

Governing requirements: once the design exists, compute every numeric check in Python (demand and capacity in the \
same units) and write them to {checks} as a JSON list, one object per check:
`{{"id": "R12", "requirement": "...", "source": "<document> <clause>", "demand": 412.0, "capacity": 520.0, \
"register": "<short exact text of this check's row in the constraint register>"}}`
and one object per yes/no rule that applies (a required method, material, detail or document choice):
`{{"id": "R3", "requirement": "...", "source": "...", "rule": true, "register": "<exact text>"}}`
The harness recomputes demand / capacity. A check above 1.0 means the design fails it: change the design. A check \
at {ratio} or above, and every rule, governs the design, so its row must be in the graded deliverable; you cannot \
finish until it is.{helper}"""
# The worker's own check table, recomputed by the harness at the finish.
CHECKS = "/tmp/harness/checks.json"
GOVERNING_RATIO = float(os.environ.get("GOVERNING_RATIO", "0.8"))

HELPER_NOTE = """

When a design choice comes from discrete options (catalog items, member sizes, patterns, spacings) and the task \
rewards the cheapest design that meets every requirement, do not pick by judgment: write cost and check functions \
in Python and search every combination with the tested helper in the container:
`import sys; sys.path.insert(0, "/tmp/harness"); from designsearch import search`
`r = search(options={"deck": [...], "spacing_in": range(12, 49, 6)}, cost=lambda d: ..., feasible=lambda d: \
(ok, "reason"))`
`r["best"]` is the cheapest design that passes every check, and `r["rejected"]` lists the cheaper designs that \
failed and why (use them for the rejected alternatives). Put every requirement into `feasible`."""

# The analyst runs first, in its own short conversation, so the requirements
# are read with a clean context instead of being listed in passing.
ANALYST = """You are the requirements analyst for an engineering task in a Linux container with no internet \
access. Your tools act inside it, and bash starts in {workdir}. Do NOT solve the task and do NOT write any \
deliverable. Your only output is the file {checklist}.

1. Read the task, then list the folders it names and open every document that states requirements, criteria, \
standards, templates, revisions or addenda. Skim long standards for the clauses the project documents cite.
2. Write {checklist} with exactly these sections, every item a `- [ ]` line:
## Domain
- [ ] <field and problem type, one line>
## Deliverables
- [ ] <exact path> - <format> - <required keys, sheets, layers or sections>
## Requirements
- [ ] <requirement> - <document> <clause/table/section> - <value or limit> - (sure|unsure)
## Hard limits
- [ ] <safety, capacity or must-pass constraint> - <source> - (sure|unsure)
## Conflicts
- [ ] <what disagrees> - winner: <document that governs> because <newer revision of the same document | project-specific over general | stricter> - (sure|unsure)

List every numbered item, criterion, table row, load case, limit and format rule: completeness matters more than \
brevity (a real task usually has 20 to 60 requirement lines). One requirement per line. When unsure, add the line.
End each Requirements, Hard limits and Conflicts line with your confidence: (sure) when you read the value and its \
source in the documents, (unsure) when you inferred it, could not find the clause, or the documents may disagree.
3. Reply with the single word ANALYSIS-DONE once the file is written."""
ANALYST_STEPS = 40  # model calls the analyst may use


def tool(name, description, **params):
  """Builds an OpenAI function-tool definition dictionary.

  Args:
    name: Tool function name.
    description: Human-readable tool description.
    **params: Parameter names mapped to their JSON Schema type strings.

  Returns:
    An OpenAI function-tool specification dictionary.
  """
  return {
      "type": "function",
      "function": {
          "name": name,
          "description": description,
          "parameters": {
              "type": "object",
              "properties": {k: {"type": v} for k, v in params.items()},
              "required": list(params),
          },
      },
  }


TOOLS = [
    tool(
        "bash",
        "Run a bash command (120 s limit) and return its exit code and output.",
        command="string",
    ),
    tool("read_file", "Read a text file.", path="string"),
    tool(
        "write_file",
        "Create or overwrite a file; parent folders are created.",
        path="string",
        content="string",
    ),
]


def clip(text):
  """Truncates `text` in the middle if it exceeds `RESULT_CHARS` characters.

  Args:
    text: Tool output string to clip.

  Returns:
    The original string if within `RESULT_CHARS`, or a middle-truncated string.
  """
  if len(text) <= RESULT_CHARS:
    return text
  half = RESULT_CHARS // 2
  return (
      f"{text[:half]}\n[... {len(text) - RESULT_CHARS} characters cut"
      f" ...]\n{text[-half:]}"
  )


def visible(text):
  """Returns the answer part of a reply, without inline <thought> reasoning.

  Text after the last closing tag is the answer; with no closing tag, only
  the tags themselves are removed.
  """
  if not text:
    return ""
  parts = re.split(r"</thought>", text, flags=re.I)
  return THOUGHT_TAG.sub("", parts[-1]).strip()


def marked(messages):
  """Returns the messages a model call sends.

  For Claude, this is a copy whose system prompt and newest message carry
  `cache_control`. The stored conversation stays as it is, so each turn marks
  its own newest message.

  Args:
    messages: The conversation so far, in OpenAI chat format.

  Returns:
    `messages` itself for other models, or the marked copy for Claude.
  """
  if not CACHE_MARK:
    return messages
  out = list(messages)
  for i in {0, len(out) - 1}:
    m, content = out[i], out[i].get("content")
    if isinstance(content, str) and content:
      out[i] = {
          **m,
          "content": [{
              "type": "text",
              "text": content,
              "cache_control": {"type": "ephemeral"},
          }],
      }
    else:
      out[i] = {**m, "cache_control": {"type": "ephemeral"}}
  return out


async def run_tool(session, fn):
  """Executes a single tool call in the task container and returns its output.

  Rewrites `fn["arguments"]` as canonical JSON (or `"{}"` if invalid) so the
  conversation history remains valid for strict endpoints. Any tool failure is
  returned as an error string for the model.

  Args:
    session: Active `taskbridge.Session` connected to the task container.
    fn: Function-call dictionary containing `name` and `arguments`.

  Returns:
    The clipped tool output or error string to send back to the model.
  """
  name = fn["name"]
  try:
    args = json.loads(fn["arguments"] or "{}")
    if not isinstance(args, dict):
      raise TypeError("not a JSON object")
    fn["arguments"] = json.dumps(args, allow_nan=False)
  except (TypeError, ValueError) as exc:
    fn["arguments"] = "{}"
    return (
        f"error: the arguments are not a JSON object ({exc}); send the call"
        " again"
    )
  try:
    if name == "bash":
      result = await session.exec(args["command"])
      return clip(f"exit code {result['exit_code']}\n{result['output']}")
    if name == "read_file":
      return clip(
          (await session.read_file(args["path"])).decode("utf-8", "replace")
      )
    if name == "write_file":
      return (
          f"wrote {await session.write_file(args['path'], args['content'])}"
          f" bytes to {args['path']}"
      )
    return f"error: there is no tool named {name}"
  # ValueError: content with an unpaired surrogate
  except (taskbridge.TaskError, KeyError, ValueError) as exc:
    return f"error: {type(exc).__name__}: {exc}"


async def recover(session, messages, exc, waits, until):
  """Handles a failed model call and returns whether to retry.

  On a 400 context-overflow error, shortens the oldest tool results. On a rate
  limit, server error, or connection drop, sleeps for the next interval in
  `RETRY_WAITS` (capped at the wrap-up deadline). Errors are logged rather than
  added to the conversation.

  Args:
    session: Active `taskbridge.Session` for the task.
    messages: The conversation, shortened in place when the context is full.
    exc: The `openai.APIError` the call raised.
    waits: Iterator over the remaining intervals in `RETRY_WAITS`.
    until: Seconds before the time limit at which the wrap-up starts.

  Returns:
    `True` to retry the call, `False` to re-raise.
  """
  status = getattr(exc, "status_code", None)  # None: no HTTP answer
  if status == 400 and CONTEXT_FULL.search(str(exc)):
    return await shorten(session, messages)
  if status == 429 and TOKEN_QUOTA.search(str(exc)):
    await shorten(session, messages)  # a smaller request may fit the quota
  wait = next(waits, None)
  if wait is None or not (
      status is None or status in (408, 409, 429) or status >= 500
  ):
    return False
  left = session.time_left()
  if left is not None and left > until:
    wait = min(wait, left - until)
  await session.log(
      f"model call failed ({str(exc)[:200]}); again in {wait:.0f} s"
  )
  await asyncio.sleep(wait)
  return True


async def shorten(session, messages):
  """Truncates the older half of long tool results to `CUT_KEEP` characters.

  Repeated calls truncate progressively newer results. Claude's thinking blocks
  are kept intact because each block's signature is self-contained and Claude
  rejects tool loops if the latest assistant turn loses its thinking block.

  Args:
    session: Active `taskbridge.Session` for the task.
    messages: The conversation, modified in place.

  Returns:
    Whether any tool result was truncated.
  """
  long = [
      n
      for n, m in enumerate(messages)
      if m["role"] == "tool" and len(m["content"]) > 2 * CUT_KEEP
  ]
  if not long:
    return False
  cut = long[: max(1, len(long) // 2)]
  for n in cut:
    messages[n]["content"] = (
        messages[n]["content"][:CUT_KEEP]
        + "\n[... cut to save context; run the tool again if needed]"
    )
  await session.log(f"context full: cut {len(cut)} old tool results")
  return True


def approx_tokens(messages):
  """Estimates a conversation's input tokens at 4 characters per token."""
  return sum(len(json.dumps(m, ensure_ascii=False)) for m in messages) // 4


async def fit_budget(session, messages, budget=None):
  """Cuts old tool results until the conversation fits `budget` tokens.

  Returns:
    The estimated size after cutting (it can stay over the budget when no
    long tool result is left to cut).
  """
  budget = CONTEXT_BUDGET if budget is None else budget
  size = approx_tokens(messages)
  while size > budget and await shorten(session, messages):
    size = approx_tokens(messages)
  return size


async def checklist(session):
  """Reads the model's checklist from the task container.

  Args:
    session: Active `taskbridge.Session` for the task.

  Returns:
    `(done, open_items)`, or `None` when the file is missing or has no
    `- [ ]` / `- [x]` lines.
  """
  try:
    text = (await session.read_file(CHECKLIST)).decode("utf-8", "replace")
  except taskbridge.TaskError:
    return None
  parsed = parse_checklist(text)
  return None if parsed is None else parsed[:2]


def parse_checklist(text):
  """Splits checklist text into done lines, open lines and evidence claims.

  A ticked line is done only with `=> evidence: <path> :: <text>` (text of
  at least `MIN_EVIDENCE_CHARS`) or `=> n/a: <reason>`; otherwise it stays
  open, marked "(no evidence)".

  Returns:
    `(done, open_items, claims, not_applicable)` where `claims` lists
    `[path, text]` pairs to verify, or `None` when there are no box lines.
  """
  boxes = BOX.findall(text)
  if not boxes:
    return None
  done, still_open, claims, not_applicable = 0, [], [], 0
  for mark, item in boxes:
    item = item.strip()
    if mark == " ":
      still_open.append(item)
      continue
    found = EVIDENCE.search(item)
    if found and len(found.group(2)) >= MIN_EVIDENCE_CHARS:
      done += 1
      claims.append([found.group(1), found.group(2)])
    elif NOT_APPLICABLE.search(item):
      done += 1
      not_applicable += 1
    else:
      still_open.append(f"(no evidence) {item}")
  return done, still_open, claims, not_applicable


async def verify_evidence(session, claims, project="", graded=()):
  """Checks in the task container that each cited text is where it counts.

  With graded files known, the text must be in one of them (searched inside
  archives), whatever file the line cites: that is what the grader reads.
  Without them, the cited file is opened, relative to the project folder.

  Returns:
    The failed claims as `[path, text, reason]`, or `[]` when all pass or
    the check itself cannot run (logged; the finish is then not blocked).
  """
  if not claims:
    return []
  where = json.dumps({"base": project, "graded": list(graded)})
  command = (
      f"python3 -c {shlex.quote(VERIFY)} {shlex.quote(json.dumps(claims))}"
      f" {shlex.quote(where)}"
  )
  try:
    result = await session.exec(command, timeout_sec=120)
    return json.loads(result["output"].strip().splitlines()[-1])
  except (taskbridge.TaskError, ValueError, IndexError, KeyError) as exc:
    await session.log(f"evidence check could not run: {exc!r}"[:200])
    return []


async def probe(session, paths):
  """Returns `{path: "dir" | "file" | "missing"}` from the task container.

  An empty file counts as missing. Returns `None` when the probe cannot run.
  """
  if not paths:
    return {}
  command = f"python3 -c {shlex.quote(PROBE)} {shlex.quote(json.dumps(list(paths)))}"
  try:
    result = await session.exec(command, timeout_sec=60)
    return json.loads(result["output"].strip().splitlines()[-1])
  except (taskbridge.TaskError, ValueError, IndexError, KeyError) as exc:
    await session.log(f"path probe could not run: {exc!r}"[:200])
    return None


async def find_targets(session):
  """Finds the project folder and the graded files the task text names.

  Run before anything is written: a named absolute path with a file extension
  that does not exist yet is a file the task asks for.

  Returns:
    `(project, graded)`: the first existing folder named ("" if none) and the
    list of files to write (empty when the text names none).
  """
  named = list(dict.fromkeys(
      p.rstrip("/") or "/" for p in PATH_IN_TEXT.findall(session.instruction)
  ))
  named = [p for p in named if not p.startswith("/tmp/harness")]
  state = await probe(session, named) or {}
  project = next((p for p in named if state.get(p) == "dir" and p != "/"), "")
  graded = [
      p for p in named
      if state.get(p) == "missing" and "." in os.path.basename(p)
  ]
  await session.log(
      f"project folder: {project or '(none named)'};"
      f" graded files: {', '.join(graded) or '(none named)'}"
  )
  return project, graded


async def analyze(session):
  """Runs the analyst's own conversation, which writes the checklist.

  Args:
    session: Active `taskbridge.Session` for the task.

  Returns:
    The checklist text, or "" when the analyst wrote none.
  """
  prompt = ANALYST.format(workdir=session.workdir, checklist=CHECKLIST)
  messages = [
      {"role": "system", "content": prompt},
      {"role": "user", "content": session.instruction},
  ]
  waits = iter(RETRY_WAITS)
  for _ in range(ANALYST_STEPS):
    left = session.time_left()
    if left is not None and left < 4 * WRAP_UP_SEC:
      break  # leave the time to the worker
    await fit_budget(session, messages)
    try:
      reply = await client.chat.completions.create(
          model=MODEL,
          messages=marked(messages),
          tools=TOOLS,
          reasoning_effort=EFFORT,
          max_completion_tokens=MAX_OUTPUT_TOKENS,
      )
    except openai.APIError as exc:
      if await recover(session, messages, exc, waits, WRAP_UP_SEC):
        continue
      break
    waits = iter(RETRY_WAITS)
    if reply.usage:
      details = getattr(reply.usage, "prompt_tokens_details", None)
      await session.usage(
          MODEL,
          reply.usage.prompt_tokens,
          reply.usage.completion_tokens,
          getattr(details, "cached_tokens", 0) or 0,
      )
    message = reply.choices[0].message
    turn = message.model_dump(exclude_none=True)
    messages.append(turn)
    if not message.tool_calls:
      break  # the analyst says it is done
    for call in turn["tool_calls"]:
      await session.log(
          f"analyst {call['function']['name']}"
          f" {call['function']['arguments'][:200]}"
      )
      content = await run_tool(session, call["function"])
      messages.append(
          {"role": "tool", "tool_call_id": call["id"], "content": content}
      )
  try:
    text = (await session.read_file(CHECKLIST)).decode("utf-8", "replace")
  except taskbridge.TaskError:
    text = ""
  boxes = BOX.findall(text)
  unsure = sum("(unsure)" in item.lower() for _, item in boxes)
  sure = sum("(sure)" in item.lower() for _, item in boxes)
  await session.log(
      f"analyst wrote {len(boxes)} checklist lines"
      f" ({sure} sure, {unsure} unsure)"
  )
  return text


async def install_helper(session):
  """Copies designsearch.py into the task container.

  Returns:
    Whether it was copied; when not, the prompt leaves the helper out.
  """
  try:
    with open(HELPER_SRC, encoding="utf-8") as fh:
      await session.write_file(HELPER_DST, fh.read())
    return True
  except (OSError, taskbridge.TaskError) as exc:
    await session.log(f"design search helper not installed: {exc!r}"[:200])
    return False


async def finish_check(session, floor, project="", graded=()):
  """Decides whether the model may finish.

  Returns:
    "" to allow the finish, or the reason it is refused (a graded file
    missing or empty, open or deleted lines, ticks without evidence, or
    evidence not in the graded files).
  """
  if graded:
    state = await probe(session, graded)
    missing = [p for p in graded if state is not None and state.get(p) != "file"]
    if missing:
      await session.log(f"finish check: graded file missing: {', '.join(missing)}")
      return (
          f"[Deliverable check: the grader reads only {', '.join(missing)},"
          " and it does not exist there or is empty. Write it at that exact"
          f" absolute path (bash starts in {session.workdir}, so a relative"
          " path lands elsewhere).]"
      )
  try:
    text = (await session.read_file(CHECKLIST)).decode("utf-8", "replace")
  except taskbridge.TaskError:
    text = ""
  parsed = parse_checklist(text)
  if parsed is None:
    return coverage_note(None, floor)
  done, still_open, claims, not_applicable = parsed
  if still_open or done < floor:
    return coverage_note((done, still_open), floor)
  failed = await verify_evidence(session, claims, project, graded)
  await session.log(
      f"finish check: {done} lines done ({not_applicable} n/a),"
      f" evidence {len(claims) - len(failed)}/{len(claims)} found"
  )
  if not failed:
    return await governing_check(session, project, graded)
  shown = "; ".join(
      f"{path} :: {needle[:60]} ({why})" for path, needle, why in failed[:SHOW_OPEN]
  )
  return (
      f"[Evidence check: {len(failed)} of {len(claims)} cited texts were not"
      f" found. {shown}. Put the result into the graded file, or fix the"
      " citation, then tick again.]"
  )


def read_checks(text):
  """Parses the worker's check table and recomputes each ratio.

  Returns:
    `(governing, failing, problems)`: `governing` lists `[id, register text,
    ratio or None for a rule]` for checks at `GOVERNING_RATIO` or above and
    every rule; `failing` lists `[id, ratio]` above 1.0; `problems` lists
    entries the harness could not use, with the reason.
  """
  try:
    items = json.loads(text)
  except ValueError as exc:
    return [], [], [f"{CHECKS} is not valid JSON ({exc})"]
  if not isinstance(items, list) or not items:
    return [], [], [f"{CHECKS} must be a non-empty JSON list"]
  governing, failing, problems = [], [], []
  for n, item in enumerate(items):
    if not isinstance(item, dict):
      problems.append(f"entry {n + 1} is not an object")
      continue
    ident = str(item.get("id") or f"entry {n + 1}")
    register = str(item.get("register") or "").strip()
    if item.get("rule") is True:
      ratio = None
    else:
      try:
        demand, capacity = float(item["demand"]), float(item["capacity"])
        if capacity <= 0:
          raise ValueError("capacity must be positive")
        ratio = demand / capacity
      except (KeyError, TypeError, ValueError) as exc:
        problems.append(f"{ident}: needs numeric demand and capacity ({exc})")
        continue
      if ratio > 1.0:
        failing.append([ident, round(ratio, 3)])
      if ratio < GOVERNING_RATIO:
        continue
    if len(register) < MIN_EVIDENCE_CHARS:
      problems.append(f"{ident}: governs but has no register text")
      continue
    governing.append([ident, register, None if ratio is None else round(ratio, 3)])
  return governing, failing, problems


async def governing_check(session, project="", graded=()):
  """Checks the design against the worker's own recomputed check table.

  Returns:
    "" when every check passes and each governing row is in the graded
    files, otherwise the reason the finish is refused.
  """
  try:
    text = (await session.read_file(CHECKS)).decode("utf-8", "replace")
  except taskbridge.TaskError:
    await session.log("governing check: no check table")
    return (
        f"[Governing check: {CHECKS} is missing. Compute each numeric check"
        " (demand, capacity) and each applying rule in Python and write the"
        " table as the instructions describe.]"
    )
  governing, failing, problems = read_checks(text)
  claims = [[f"register row {ident}", register] for ident, register, _ in governing]
  missing = await verify_evidence(session, claims, project, graded)
  await session.log(
      f"governing check: {len(governing)} governing, {len(failing)} failing,"
      f" {len(problems)} unusable, {len(missing)} not in the graded files"
  )
  notes = []
  if failing:
    shown = "; ".join(f"{i} ratio {r}" for i, r in failing[:SHOW_OPEN])
    notes.append(f"the design fails {len(failing)} check(s): {shown}. Change the design")
  if problems:
    notes.append("unusable entries: " + "; ".join(problems[:SHOW_OPEN]))
  if missing:
    shown = "; ".join(f"{p[len('register row '):]} :: {t[:60]}" for p, t, _ in missing[:SHOW_OPEN])
    notes.append(
        f"{len(missing)} governing requirement(s) have no row in the graded"
        f" deliverable: {shown}. Add a register row for each"
    )
  return f"[Governing check: {'. '.join(notes)}.]" if notes else ""


def coverage_note(state, floor=0):
  """Formats the checklist state as a one-line reminder for the model.

  Args:
    state: `(done, open_items)` from `checklist()`, or `None`.
    floor: Line count the analyst wrote; fewer lines means some were deleted.
  """
  if state is None:
    return f"[No checklist yet: write {CHECKLIST} before other work.]"
  done, still_open = state
  total = done + len(still_open)
  if total < floor:
    return (
        f"[Checklist: {total} lines, but the analysis had {floor}: lines were"
        f" deleted. Restore them in {CHECKLIST}; tick lines, never delete"
        " them.]"
    )
  if not still_open:
    return f"[Checklist: all {total} lines done.]"
  shown = "; ".join(item[:120] for item in still_open[:SHOW_OPEN])
  more = len(still_open) - SHOW_OPEN
  extra = f" (+{more} more in {CHECKLIST})" if more > 0 else ""
  return f"[Checklist: {done} of {total} done. Open: {shown}{extra}]"


async def solve(session):
  """Runs the minimal tool-calling loop on `session` until completion.

  Args:
    session: Active `taskbridge.Session` for the task.

  Returns:
    The final summary message from the model.
  """
  project, graded = await find_targets(session)  # before anything is written
  analysis = await analyze(session)
  floor = len(BOX.findall(analysis))  # lines the worker may tick, not delete
  helper = await install_helper(session)
  targets = TARGETS_NOTE.format(
      files=", ".join(graded),
      workdir=session.workdir,
      project=project or os.path.dirname(graded[0]),
  ) if graded else ""
  messages = [
      {
          "role": "system",
          "content": SYSTEM.format(
              workdir=session.workdir,
              checklist=CHECKLIST,
              helper=HELPER_NOTE if helper else "",
              targets=targets,
              checks=CHECKS,
              ratio=GOVERNING_RATIO,
          ),
      },
      {"role": "user", "content": session.instruction},
      {
          "role": "user",
          "content": (
              f"Requirements analysis ({CHECKLIST}):\n\n{analysis}"
              if analysis
              else f"The analysis wrote no checklist: write {CHECKLIST} first."
          ),
      },
  ]
  # head: the start of an answer cut off at the output limit
  nudges, head, waits, steps = 0, "", iter(RETRY_WAITS), 0
  coverage_nudges = 0  # finishes refused because checklist lines were open
  while True:
    left = session.time_left()  # None when the task has no time limit
    out_of_time = left is not None and left < WRAP_UP_SEC
    out_of_steps = steps >= MAX_STEPS
    wrap_up = out_of_time or out_of_steps
    # asked once, also on a retry
    if wrap_up and messages[-1:] not in ([WRAP_UP], [STEPS_UP]):
      if out_of_steps and not out_of_time:
        await session.log(f"step budget of {MAX_STEPS} calls used up")
      messages.append(dict(WRAP_UP if out_of_time else STEPS_UP))
    await fit_budget(session, messages)
    try:  # a call still running when the wrap-up starts is stopped
      reply = await asyncio.wait_for(
          client.chat.completions.create(
              model=MODEL,
              messages=marked(messages),
              tools=TOOLS,
              tool_choice="none" if wrap_up else "auto",
              reasoning_effort=EFFORT,
              max_completion_tokens=MAX_OUTPUT_TOKENS,
          ),
          None if left is None or wrap_up else left - WRAP_UP_SEC,
      )
    except asyncio.TimeoutError:
      continue
    except openai.APIError as exc:
      if await recover(session, messages, exc, waits, WRAP_UP_SEC):
        continue
      raise
    waits = iter(RETRY_WAITS)
    steps += 1
    if reply.usage:
      details = getattr(reply.usage, "prompt_tokens_details", None)
      await session.usage(
          MODEL,
          reply.usage.prompt_tokens,
          reply.usage.completion_tokens,
          getattr(details, "cached_tokens", 0) or 0,
      )
    message, cut = (
        reply.choices[0].message,
        reply.choices[0].finish_reason == "length",
    )
    text = head + visible(message.content)
    if text:
      # what taskbridge sends if the time runs out first
      session.final_message = text
    # Send the message back as the endpoint returned it: Gemini refuses a tool
    # call that comes back without its thought signature, which is one of the
    # endpoint's own fields.
    turn = message.model_dump(exclude_none=True)
    if wrap_up or not message.tool_calls:
      wants_to_finish = bool(visible(message.content)) and not cut
      if (
          wants_to_finish
          and not wrap_up
          and coverage_nudges < MAX_COVERAGE_NUDGES
      ):
        # The model says it is done; the checklist and its evidence decide.
        note = await finish_check(session, floor, project, graded)
        if note:
          coverage_nudges += 1
          await session.log(f"finish refused ({coverage_nudges}): {note[:200]}")
          messages.append(turn)
          messages.append({
              "role": "user",
              "content": (
                  f"Not finished yet. {note} Work on the open lines, put each"
                  " result into the deliverable, and tick the line when it is"
                  " there."
              ),
          })
          continue
      if wrap_up or wants_to_finish or nudges == MAX_NUDGES:
        return session.final_message
      nudges, head = nudges + 1, text
      if message.content:  # cut off at the output limit
        messages.append(turn)
      messages.append({
          "role": "user",
          "content": (
              "Your reply was cut off; continue where it stopped."
              if cut
              else "Continue the task, and finish with your summary."
          ),
      })
      continue
    nudges, head = 0, ""
    messages.append(turn)
    for call in turn["tool_calls"]:
      await session.log(
          f"{call['function']['name']} {call['function']['arguments'][:200]}"
      )
      content = await run_tool(session, call["function"])
      messages.append(
          {"role": "tool", "tool_call_id": call["id"], "content": content}
      )
    # The latest message is where a small model looks: remind it what is open.
    messages[-1]["content"] += "\n" + coverage_note(
        await checklist(session), floor
    )
    if left is not None:
      messages[-1][
          "content"
      ] += f"\n[{int(session.time_left() // 60)} minutes left]"


if __name__ == "__main__":
  taskbridge.run(solve)
