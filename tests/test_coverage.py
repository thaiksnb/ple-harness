"""Offline tests for the checklist gate in serve.py (no model, no container)."""
import asyncio, json, os, sys, unittest

os.environ.setdefault("MODEL_NAME", "test-model")
os.environ.setdefault("OPENAI_API_KEY", "unused")
sys.path.insert(0, os.path.expanduser("~/my-harness"))
import serve, taskbridge  # noqa: E402


EASY_CHECKS = '[{"id": "R0", "demand": 1, "capacity": 10}]'  # nothing governs


class FakeSession:
    def __init__(self, text=None, checks=None):
        self.text, self.checks = text, checks

    async def read_file(self, path):
        if path == serve.CHECKS:
            data = self.checks
        else:
            assert path == serve.CHECKLIST
            data = self.text
        if data is None:
            raise taskbridge.TaskError("No such file")
        return data.encode()


def run(coro):
    return asyncio.run(coro)


class ChecklistTests(unittest.TestCase):
    def test_missing_file_is_none(self):
        self.assertIsNone(run(serve.checklist(FakeSession(None))))

    def test_file_without_boxes_is_none(self):
        self.assertIsNone(run(serve.checklist(FakeSession("just notes\n"))))

    def test_counts_done_and_open(self):
        text = ("- [x] compute base shear => evidence: out/calc.md :: V = 120 kips\n- [ ] collector forces\n"
                "* [X] zip it => n/a: no zip asked\n- [ ] drift check\n")
        done, still_open = run(serve.checklist(FakeSession(text)))
        self.assertEqual(done, 2)
        self.assertEqual(still_open, ["collector forces", "drift check"])

    def test_tick_without_evidence_stays_open(self):
        done, still_open, claims, na = serve.parse_checklist("- [x] compute base shear\n")
        self.assertEqual((done, claims, na), (0, [], 0))
        self.assertEqual(still_open, ["(no evidence) compute base shear"])

    def test_evidence_too_short_stays_open(self):
        done, still_open, _, _ = serve.parse_checklist("- [x] R1 => evidence: a.md :: 5\n")
        self.assertEqual(done, 0)
        self.assertTrue(still_open[0].startswith("(no evidence)"))

    def test_parse_collects_claims_and_na(self):
        text = ("- [x] R1 - ASCE 7 => evidence: output/register.xlsx :: 12.11.2\n"
                "- [x] R2 => N/A: other building\n- [ ] R3\n")
        done, still_open, claims, na = serve.parse_checklist(text)
        self.assertEqual((done, na), (2, 1))
        self.assertEqual(claims, [["output/register.xlsx", "12.11.2"]])
        self.assertEqual(still_open, ["R3"])

    def test_note_lists_open_lines(self):
        note = serve.coverage_note((1, ["a", "b"]))
        self.assertIn("1 of 3 done", note)
        self.assertIn("Open: a; b", note)

    def test_note_caps_long_lists(self):
        items = [f"item {n}" for n in range(serve.SHOW_OPEN + 5)]
        note = serve.coverage_note((0, items))
        self.assertIn("(+5 more", note)
        self.assertNotIn(f"item {serve.SHOW_OPEN}", note)

    def test_note_all_done_and_missing(self):
        self.assertIn("all 4 lines done", serve.coverage_note((4, [])))
        self.assertIn("No checklist yet", serve.coverage_note(None))

    def test_system_prompt_names_checklist(self):
        text = serve.SYSTEM.format(workdir="/app", checklist=serve.CHECKLIST, helper="", targets="",
                                   checks=serve.CHECKS, ratio=serve.GOVERNING_RATIO)
        self.assertIn(serve.CHECKLIST, text)
        self.assertIn(serve.CHECKS, text)
        self.assertIn('{"id": "R12"', text)  # JSON braces survive format()

    def test_system_prompt_names_graded_files(self):
        targets = serve.TARGETS_NOTE.format(files="/p/output/a.zip", workdir="/fs", project="/p")
        text = serve.SYSTEM.format(workdir="/fs", checklist=serve.CHECKLIST, helper="", targets=targets,
                                   checks=serve.CHECKS, ratio=0.8)
        self.assertIn("Graded files: /p/output/a.zip", text)
        self.assertIn("cd /p first", text)

    def test_note_flags_deleted_lines(self):
        note = serve.coverage_note((3, []), floor=10)
        self.assertIn("lines were deleted", note)
        self.assertIn("had 10", note)

    def test_note_ignores_floor_when_lines_kept(self):
        self.assertIn("all 10 lines done", serve.coverage_note((10, []), floor=10))

    def test_analyst_prompt_formats(self):
        text = serve.ANALYST.format(workdir="/app", checklist=serve.CHECKLIST)
        for section in ("## Domain", "## Deliverables", "## Requirements", "## Hard limits", "## Conflicts"):
            self.assertIn(section, text)


class ReadChecksTests(unittest.TestCase):
    """#12: governing = ratio at the threshold or above, or a rule that applies."""

    def test_bag_example_weight_governs_length_does_not(self):
        table = json.dumps([
            {"id": "weight", "demand": 6.8, "capacity": 7, "register": "Bag 7 kg"},
            {"id": "length", "demand": 40, "capacity": 56, "register": "Bag 56 cm"},
        ])
        governing, failing, problems = serve.read_checks(table)
        self.assertEqual([g[0] for g in governing], ["weight"])
        self.assertEqual(governing[0][2], 0.971)
        self.assertEqual((failing, problems), ([], []))

    def test_rule_always_governs(self):
        governing, _, _ = serve.read_checks('[{"id": "R3", "rule": true, "register": "LRFD"}]')
        self.assertEqual(governing, [["R3", "LRFD", None]])

    def test_harness_recomputes_ratio_not_model_claim(self):
        table = '[{"id": "R1", "demand": 900, "capacity": 1000, "ratio": 0.1, "register": "R1 row"}]'
        self.assertEqual(serve.read_checks(table)[0][0][2], 0.9)

    def test_failing_check_reported(self):
        _, failing, _ = serve.read_checks('[{"id": "F1", "demand": 560, "capacity": 500, "register": "F1"}]')
        self.assertEqual(failing, [["F1", 1.12]])

    def test_unusable_entries_reported(self):
        table = json.dumps([{"id": "A", "demand": 5}, {"id": "B", "demand": 9, "capacity": 10},
                            {"id": "C", "demand": 1, "capacity": 0}, "text"])
        _, _, problems = serve.read_checks(table)
        self.assertEqual(len(problems), 4)
        self.assertTrue(any("B: governs but has no register text" in p for p in problems))

    def test_bad_json_and_empty_list(self):
        self.assertIn("not valid JSON", serve.read_checks("{oops")[2][0])
        self.assertIn("non-empty JSON list", serve.read_checks("[]")[2][0])


class GoverningCheckTests(unittest.TestCase):
    def setUp(self):
        import tempfile, zipfile
        d = tempfile.mkdtemp()
        self.graded = os.path.join(d, "submission.zip")
        with zipfile.ZipFile(self.graded, "w") as z:
            z.writestr("register.csv", "id,clause,value\nR7,Sec 12.11.2 wall anchorage,280 plf\n")

    def gate(self, checks):
        return run(serve.governing_check(GateSession("", checks=checks), "", [self.graded]))

    def test_missing_table_refused(self):
        self.assertIn("is missing", self.gate(None))

    def test_passes_when_governing_row_in_graded_zip(self):
        table = '[{"id": "R7", "demand": 270, "capacity": 280, "register": "Sec 12.11.2 wall anchorage"}]'
        self.assertEqual(self.gate(table), "")

    def test_refuses_governing_row_missing_from_register(self):
        table = '[{"id": "R9", "demand": 95, "capacity": 100, "register": "Table 12.2-1 R = 4"}]'
        note = self.gate(table)
        self.assertIn("no row in the graded deliverable", note)
        self.assertIn("R9", note)

    def test_refuses_failing_design(self):
        table = '[{"id": "R7", "demand": 300, "capacity": 280, "register": "Sec 12.11.2 wall anchorage"}]'
        self.assertIn("design fails 1 check(s): R7 ratio 1.071", self.gate(table))

    def test_finish_check_runs_governing_after_evidence(self):
        text = "- [x] R7 => evidence: x :: wall anchorage\n"
        table = '[{"id": "R9", "rule": true, "register": "no field welding"}]'
        s = GateSession(text, checks=table)
        note = run(serve.finish_check(s, 1, "", [self.graded]))
        self.assertIn("Governing check", note)


class VisibleTextTests(unittest.TestCase):
    """Inline <thought> reasoning (Gemma on the Gemini API) is not the answer."""

    def test_keeps_text_after_closing_tag(self):
        self.assertEqual(serve.visible("<thought>plan the zip</thought>\nDone: zip written."), "Done: zip written.")

    def test_nested_tags_with_nothing_after_is_empty(self):
        self.assertEqual(serve.visible("<thought><thought>\nFrom the JSON, sds = 0.44\n</thought></thought>"), "")

    def test_unclosed_tag_keeps_text_without_tag(self):
        self.assertEqual(serve.visible("<thought>Summary: all files written"), "Summary: all files written")

    def test_plain_text_and_none_unchanged(self):
        self.assertEqual(serve.visible("Summary."), "Summary.")
        self.assertEqual(serve.visible(None), "")


class ContextBudgetTests(unittest.TestCase):
    """Run 1212-1611: the conversation outgrew the per-minute token quota and every call failed."""

    def convo(self, n, size=20_000):
        msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "task"}]
        for i in range(n):
            msgs.append({"role": "assistant", "content": "", "tool_calls": [{"id": str(i)}]})
            msgs.append({"role": "tool", "tool_call_id": str(i), "content": f"result {i} " + "x" * size})
        return msgs

    def test_estimate_grows_with_content(self):
        self.assertGreater(serve.approx_tokens(self.convo(10)), serve.approx_tokens(self.convo(2)))

    def test_fits_budget_by_cutting_oldest_results_first(self):
        msgs, s = self.convo(49), AnalystSession(None)
        self.assertGreater(serve.approx_tokens(msgs), 200_000)
        size = run(serve.fit_budget(s, msgs, budget=60_000))
        self.assertLessEqual(size, 60_000)
        self.assertTrue(msgs[3]["content"].endswith("run the tool again if needed]"))  # oldest cut
        self.assertEqual(len(msgs[-1]["content"]), len("result 48 ") + 20_000)        # newest kept
        self.assertIn("context full", s.logs[0])

    def test_small_conversation_untouched(self):
        msgs = self.convo(3)
        before = json.dumps(msgs)
        run(serve.fit_budget(AnalystSession(None), msgs, budget=60_000))
        self.assertEqual(json.dumps(msgs), before)

    def test_stops_when_nothing_left_to_cut(self):
        msgs = [{"role": "user", "content": "y" * 400_000}]
        self.assertGreater(run(serve.fit_budget(AnalystSession(None), msgs, budget=1_000)), 1_000)

    def test_token_quota_429_cuts_and_retries(self):
        class Quota(Exception):
            status_code = 429
            def __str__(self):
                return "Error code: 429 GenerateContentInputTokensPerModelPerMinute-FreeTier"
        msgs, s = self.convo(6), AnalystSession(None)
        retry = run(serve.recover(s, msgs, Quota(), iter([0]), serve.WRAP_UP_SEC))
        self.assertTrue(retry)
        self.assertTrue(msgs[3]["content"].endswith("run the tool again if needed]"))


class FakeMessage:
    def __init__(self, content):
        self.content, self.tool_calls = content, None

    def model_dump(self, exclude_none=True):
        return {"role": "assistant", "content": self.content}


class FakeReply:
    def __init__(self, content):
        self.choices = [type("C", (), {"message": FakeMessage(content), "finish_reason": "stop"})()]
        self.usage = None


class AnalystSession(FakeSession):
    workdir, instruction = "/app", "Design the thing."

    def __init__(self, text):
        super().__init__(text)
        self.logs = []

    def time_left(self):
        return None

    async def log(self, text):
        self.logs.append(text)


class AnalyzeTests(unittest.TestCase):
    def setUp(self):
        self.calls = []

        async def fake_create(**kwargs):
            self.calls.append(kwargs)
            return FakeReply("ANALYSIS-DONE")

        self.saved = serve.client.chat.completions.create
        serve.client.chat.completions.create = fake_create

    def tearDown(self):
        serve.client.chat.completions.create = self.saved

    def test_returns_checklist_written_by_analyst(self):
        s = AnalystSession("## Domain\n- [ ] structural\n## Requirements\n- [ ] R1 - doc 1 - 5 kips\n")
        text = run(serve.analyze(s))
        self.assertIn("R1", text)
        self.assertEqual(len(self.calls), 1)
        self.assertIn("requirements analyst", self.calls[0]["messages"][0]["content"])
        self.assertIn("analyst wrote 2 checklist lines", s.logs[-1])

    def test_logs_confidence_counts(self):
        s = AnalystSession("## Requirements\n- [ ] R1 - doc - 5 - (sure)\n- [ ] R2 - doc - 6 - (unsure)\n"
                           "- [ ] R3 - doc - 7 - (Unsure)\n")
        run(serve.analyze(s))
        self.assertIn("3 checklist lines (1 sure, 2 unsure)", s.logs[-1])

    def test_analyst_prompt_asks_for_confidence(self):
        text = serve.ANALYST.format(workdir="/app", checklist=serve.CHECKLIST)
        self.assertIn("(sure|unsure)", text)

    def test_returns_empty_when_no_file(self):
        self.assertEqual(run(serve.analyze(AnalystSession(None))), "")


class VerifyScriptTests(unittest.TestCase):
    """Runs the real VERIFY script locally on real files (as it runs in the container)."""

    def setUp(self):
        import tempfile, zipfile
        self.dir = tempfile.mkdtemp()
        self.md = os.path.join(self.dir, "basis.md")
        with open(self.md, "w") as f:
            f.write("Governing clause ASCE 7-22 §12.11.2,\n wall anchorage   280 plf\n")
        inner = os.path.join(self.dir, "register.xlsx")
        with zipfile.ZipFile(inner, "w") as z:  # xlsx-like: XML split across tags
            z.writestr("xl/sharedStrings.xml", "<sst><si><t>Table 12.2-1</t></si><si><t>R &amp; Cd</t></si></sst>")
        self.zip = os.path.join(self.dir, "submission.zip")
        with zipfile.ZipFile(self.zip, "w") as z:  # nested: xlsx inside the zip
            z.write(inner, "register.xlsx")

    def check(self, claims):
        import subprocess
        out = subprocess.run([sys.executable, "-c", serve.VERIFY, json.dumps(claims)],
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out.strip().splitlines()[-1])

    def test_finds_text_in_plain_file_ignoring_spacing_and_case(self):
        self.assertEqual(self.check([[self.md, "wall anchorage 280 PLF"]]), [])

    def test_finds_text_inside_nested_archive_and_unescapes_xml(self):
        self.assertEqual(self.check([[self.zip, "Table 12.2-1"], [self.zip, "R & Cd"]]), [])

    def test_reports_missing_text_and_missing_file(self):
        failed = self.check([[self.md, "Table 99"], [os.path.join(self.dir, "nope.md"), "x y z"]])
        self.assertEqual([f[2] for f in failed], ["text not found in the file", "cannot open: FileNotFoundError"])


class GateSession(AnalystSession):
    """Fake session whose exec runs the VERIFY command locally."""

    def __init__(self, text, checks=EASY_CHECKS):
        super().__init__(text)
        self.checks = checks

    async def exec(self, command, timeout_sec=120):
        import subprocess
        out = subprocess.run(["bash", "-c", command.replace("python3 ", sys.executable + " ", 1)],
                             capture_output=True, text=True)
        return {"exit_code": out.returncode, "output": out.stdout + out.stderr}


class FinishCheckTests(VerifyScriptTests):
    def test_allows_finish_when_all_evidence_found(self):
        text = f"- [x] R1 => evidence: {self.md} :: 280 plf\n- [x] R2 => n/a: not this building\n"
        self.assertEqual(run(serve.finish_check(GateSession(text), floor=2)), "")

    def test_refuses_when_evidence_not_found(self):
        text = f"- [x] R1 => evidence: {self.md} :: 999 kips\n"
        note = run(serve.finish_check(GateSession(text), floor=1))
        self.assertIn("1 of 1 cited texts were not found", note)

    def test_refuses_bulk_ticks_without_evidence(self):
        text = "".join(f"- [x] requirement {n}\n" for n in range(71))
        note = run(serve.finish_check(GateSession(text), floor=71))
        self.assertIn("0 of 71 done", note)
        self.assertIn("(no evidence)", note)

    def test_refuses_deleted_lines(self):
        text = f"- [x] R1 => evidence: {self.md} :: 280 plf\n"
        self.assertIn("lines were deleted", run(serve.finish_check(GateSession(text), floor=5)))


class GradedFileTests(unittest.TestCase):
    """#10: check the files the grader reads, at the paths the task names."""

    def setUp(self):
        import tempfile, zipfile
        self.fs = tempfile.mkdtemp()                      # plays /filesystem (bash start)
        self.project = os.path.join(self.fs, "task_x")    # plays the project folder
        os.makedirs(os.path.join(self.project, "docs"))
        self.graded = os.path.join(self.project, "output", "submission.zip")
        self.wrong = os.path.join(self.fs, "output", "submission.zip")  # last run's bug
        self.staging = os.path.join(self.project, "output", "basis.md")
        os.makedirs(os.path.dirname(self.graded))
        os.makedirs(os.path.dirname(self.wrong))
        with open(self.staging, "w") as f:
            f.write("Collector force 18.4 kips\nDraft note only in staging\n")
        with zipfile.ZipFile(self.wrong, "w") as z:
            z.writestr("basis.md", "Collector force 18.4 kips")
        self.zipfile = zipfile

    def session(self, checklist=""):
        s = GateSession(checklist)
        s.workdir = self.fs
        s.instruction = (f"You are working in `{self.project}`. Read `{self.project}/docs/` and "
                         f"`/tmp/harness/checklist.md`; write your deliverable to `{self.graded}`.")
        return s

    def write_graded(self, text="Collector force 18.4 kips"):
        with self.zipfile.ZipFile(self.graded, "w") as z:
            z.writestr("basis.md", text)

    def test_find_targets_reads_project_and_graded_file(self):
        s = self.session()
        project, graded = run(serve.find_targets(s))
        self.assertEqual(project, self.project)
        self.assertEqual(graded, [self.graded])   # docs/ exists, /tmp/harness is ours
        self.assertIn("graded files:", s.logs[-1])

    def test_existing_file_is_not_a_target(self):
        self.write_graded()
        self.assertEqual(run(serve.find_targets(self.session()))[1], [])

    def test_refuses_file_written_at_wrong_path(self):
        # The exact failure of run 1212-1504: zip at /filesystem/output, not in the project.
        text = f"- [x] R1 => evidence: {self.wrong} :: 18.4 kips\n"
        note = run(serve.finish_check(self.session(text), 1, self.project, [self.graded]))
        self.assertIn("Deliverable check", note)
        self.assertIn(self.graded, note)

    def test_refuses_empty_graded_file(self):
        open(self.graded, "w").close()
        note = run(serve.finish_check(self.session(""), 0, self.project, [self.graded]))
        self.assertIn("is empty", note)

    def test_evidence_must_be_in_graded_file_not_staging(self):
        self.write_graded()
        text = f"- [x] R1 => evidence: {self.staging} :: Draft note only in staging\n"
        note = run(serve.finish_check(self.session(text), 1, self.project, [self.graded]))
        self.assertIn("not in the graded file(s)", note)

    def test_allows_finish_when_text_is_in_graded_zip(self):
        self.write_graded()
        text = "- [x] R1 => evidence: output/basis.md :: collector force 18.4 KIPS\n"
        self.assertEqual(run(serve.finish_check(self.session(text), 1, self.project, [self.graded])), "")

    def test_relative_evidence_resolves_in_project_without_graded(self):
        text = "- [x] R1 => evidence: output/basis.md :: 18.4 kips\n"
        self.assertEqual(run(serve.finish_check(self.session(text), 1, self.project, [])), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
