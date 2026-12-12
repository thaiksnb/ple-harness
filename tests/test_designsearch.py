"""Tests for designsearch.py, the exhaustive design search helper."""
import os, sys, unittest

sys.path.insert(0, os.path.expanduser("~/my-harness"))
import designsearch  # noqa: E402

OPTIONS = {"deck": ["light", "medium", "heavy"], "spacing": [12, 24, 36]}
PRICE = {"light": 10, "medium": 20, "heavy": 40}
CAPACITY = {"light": 1.0, "medium": 2.0, "heavy": 4.0}


def cost(d):
    return PRICE[d["deck"]] * 36 / d["spacing"]  # wider spacing is cheaper


def feasible(d):
    demand = 2.5 * d["spacing"] / 24  # wider spacing raises demand
    ok = CAPACITY[d["deck"]] >= demand
    return ok, "" if ok else f"capacity {CAPACITY[d['deck']]} < demand {demand:.2f}"


class SearchTests(unittest.TestCase):
    def test_finds_cheapest_feasible_design(self):
        r = designsearch.search(OPTIONS, cost, feasible)
        passing = [d for d in designsearch.designs(OPTIONS) if feasible(d)[0]]
        cheapest = min(cost(d) for d in passing)
        self.assertEqual(r["best_cost"], cheapest)
        self.assertIn(r["best"], [d for d in passing if cost(d) == cheapest])

    def test_rejected_are_cheaper_and_explain_why(self):
        r = designsearch.search(OPTIONS, cost, feasible)
        self.assertTrue(all(x["cost"] <= r["best_cost"] for x in r["rejected"]))
        self.assertTrue(all("capacity" in x["reason"] for x in r["rejected"]))

    def test_cost_first_checks_fewer_than_all(self):
        r = designsearch.search(OPTIONS, cost, feasible)
        self.assertEqual(r["total"], 9)
        self.assertLess(r["checked"], r["total"])
        self.assertEqual(r["checked"], len(r["rejected"]) + 1)

    def test_none_when_nothing_passes(self):
        r = designsearch.search(OPTIONS, cost, lambda d: False)
        self.assertIsNone(r["best"])
        self.assertEqual(r["checked"], 9)
        self.assertEqual(r["rejected"][0]["reason"], "fails a check")

    def test_accepts_plain_bool_and_ranges(self):
        r = designsearch.search({"n": range(1, 11)}, cost=lambda d: d["n"], feasible=lambda d: d["n"] ** 2 >= 50)
        self.assertEqual(r["best"], {"n": 8})  # plug back in: 8*8=64 >= 50, 7*7=49 < 50

    def test_refuses_huge_spaces(self):
        with self.assertRaises(ValueError):
            designsearch.search({"a": range(1000), "b": range(1000)}, cost=sum, feasible=bool, max_designs=1000)

    def test_ties_keep_input_order(self):
        r = designsearch.search({"x": ["first", "second"]}, cost=lambda d: 1, feasible=lambda d: True)
        self.assertEqual(r["best"], {"x": "first"})


class HarnessWiringTests(unittest.TestCase):
    def test_serve_installs_and_mentions_helper(self):
        os.environ.setdefault("MODEL_NAME", "test-model")
        os.environ.setdefault("OPENAI_API_KEY", "unused")
        import serve
        self.assertTrue(os.path.exists(serve.HELPER_SRC))
        text = serve.SYSTEM.format(workdir="/app", checklist=serve.CHECKLIST, helper=serve.HELPER_NOTE, targets="",
                                   checks=serve.CHECKS, ratio=0.8)
        self.assertIn("from designsearch import search", text)
        self.assertIn('options={"deck"', text)  # single braces survive formatting
        self.assertNotIn("{helper}", serve.SYSTEM.format(workdir="/app", checklist="c", helper="", targets="",
                                                           checks="k", ratio=0.8))


if __name__ == "__main__":
    unittest.main(verbosity=2)
