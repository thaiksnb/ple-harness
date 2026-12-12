"""Offline tests for the checklist gate in serve.py (no model, no container)."""
import asyncio, os, sys, unittest

os.environ.setdefault("MODEL_NAME", "test-model")
os.environ.setdefault("OPENAI_API_KEY", "unused")
sys.path.insert(0, os.path.expanduser("~/my-harness"))
import serve, taskbridge  # noqa: E402


class FakeSession:
    def __init__(self, text=None):
        self.text = text

    async def read_file(self, path):
        assert path == serve.CHECKLIST
        if self.text is None:
            raise taskbridge.TaskError("No such file")
        return self.text.encode()


def run(coro):
    return asyncio.run(coro)


class ChecklistTests(unittest.TestCase):
    def test_missing_file_is_none(self):
        self.assertIsNone(run(serve.checklist(FakeSession(None))))

    def test_file_without_boxes_is_none(self):
        self.assertIsNone(run(serve.checklist(FakeSession("just notes\n"))))

    def test_counts_done_and_open(self):
        text = "- [x] compute base shear\n- [ ] collector forces\n* [X] zip it\n- [ ] drift check\n"
        done, still_open = run(serve.checklist(FakeSession(text)))
        self.assertEqual(done, 2)
        self.assertEqual(still_open, ["collector forces", "drift check"])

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
        text = serve.SYSTEM.format(workdir="/app", checklist=serve.CHECKLIST)
        self.assertIn(serve.CHECKLIST, text)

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
