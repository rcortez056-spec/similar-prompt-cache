import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from similar_prompt_cache import SimilarCache, compare
from similar_prompt_cache.cli import evaluate, load_pairs, main


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class CompareTests(unittest.TestCase):
    def test_identical_after_case_and_spacing(self):
        self.assertEqual(compare("Hello  World", "hello world"), (1.0, True))

    def test_filler_words_may_differ(self):
        score, ok = compare("How do I reset my password?", "how can I reset my password")
        self.assertTrue(ok)
        self.assertGreaterEqual(score, 0.7)

    def test_changed_number_is_blocked(self):
        self.assertFalse(compare("Refund order 123", "Refund order 456")[1])

    def test_changed_content_word_is_blocked(self):
        self.assertFalse(compare("capital of France", "capital of Spain")[1])

    def test_negation_is_blocked(self):
        self.assertFalse(compare("Delete my account", "Do not delete my account")[1])
        self.assertFalse(compare("Is it safe?", "Is it isn't safe?")[1])

    def test_quoted_text_is_blocked(self):
        self.assertFalse(compare('Reply with "yes"', 'Reply with "no"')[1])

    def test_no_meaning_match(self):
        score, _ = compare("cancel my order", "stop my purchase")
        self.assertLess(score, 0.5)


class CacheTests(unittest.TestCase):
    def test_exact_and_similar_hit(self):
        c = SimilarCache()
        c.put("How do I reset my password?", "Use the reset link.")
        exact = c.get("how do i reset my password?")
        self.assertTrue(exact.exact)
        similar = c.get("How can I reset my password")
        self.assertFalse(similar.exact)
        self.assertEqual(similar.response, "Use the reset link.")
        self.assertEqual(similar.prompt, "How do I reset my password?")
        self.assertEqual((c.stats["hits"], c.stats["exact_hits"]), (2, 1))

    def test_miss_and_guard_counter(self):
        c = SimilarCache(threshold=0.5)
        c.put("Refund order 123 please", "ok")
        self.assertIsNone(c.get("Refund order 456 please"))
        self.assertEqual(c.stats["guard_blocked"], 1)
        self.assertIsNone(c.get("something else entirely"))
        self.assertEqual(c.stats["misses"], 2)

    def test_namespaces_do_not_mix(self):
        c = SimilarCache()
        c.put("hello there", "a", namespace="model-1")
        self.assertIsNone(c.get("hello there", namespace="model-2"))
        self.assertEqual(c.get("hello there", namespace="model-1").response, "a")

    def test_ttl(self):
        clock = Clock()
        c = SimilarCache(ttl=10, clock=clock)
        c.put("hello there", "a")
        clock.now += 9
        self.assertIsNotNone(c.get("hello there"))
        clock.now += 2
        self.assertIsNone(c.get("hello there"))
        self.assertEqual(len(c), 0)

    def test_lru_eviction(self):
        c = SimilarCache(max_entries=2)
        c.put("alpha question", 1)
        c.put("beta question", 2)
        c.get("alpha question")  # alpha is now the most recent
        c.put("gamma question", 3)
        self.assertIsNone(c.get("beta question"))
        self.assertIsNotNone(c.get("alpha question"))
        self.assertEqual(c.stats["evictions"], 1)

    def test_newer_answer_replaces_same_prompt(self):
        c = SimilarCache()
        c.put("same prompt", "old")
        c.put("Same  prompt", "new")
        self.assertEqual(len(c), 1)
        self.assertEqual(c.get("same prompt").response, "new")

    def test_best_match_wins(self):
        c = SimilarCache(threshold=0.5)
        c.put("write a short bio for me", "short")
        c.put("write a long detailed bio for me", "long")
        self.assertEqual(c.get("write me a short bio").response, "short")

    def test_get_or_call_and_wrap(self):
        calls = []

        def model(prompt):
            calls.append(prompt)
            return prompt.upper()

        c = SimilarCache()
        self.assertEqual(c.get_or_call("hello world", model)[1], None)
        response, hit = c.get_or_call("Hello world", model)
        self.assertEqual((response, hit.exact), ("HELLO WORLD", True))
        wrapped = c.wrap(model)
        self.assertEqual(wrapped("hello world"), "HELLO WORLD")
        self.assertEqual(calls, ["hello world"])

    def test_file_persistence(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "cache.jsonl")
            SimilarCache(path=path).put("persist me", {"a": 1})
            again = SimilarCache(path=path)
            self.assertEqual(again.get("persist me").response, {"a": 1})

    def test_bad_file_names_the_line(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "cache.jsonl")
            with open(path, "w") as fh:
                fh.write("not json\n")
            with self.assertRaisesRegex(ValueError, "line 1"):
                SimilarCache(path=path)

    def test_bad_arguments(self):
        for kwargs in ({"threshold": 0}, {"threshold": 1.5}, {"threshold": True}, {"ttl": 0}, {"max_entries": 0}):
            with self.assertRaises(ValueError):
                SimilarCache(**kwargs)
        c = SimilarCache()
        for bad in ("", "   ", None):
            with self.assertRaises(ValueError):
                c.put(bad, "x")
            with self.assertRaises(ValueError):
                c.get(bad)


class CliTests(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_score_hit_and_miss(self):
        code, out, _ = self.run_cli("score", "How do I reset my password?", "how can I reset my password")
        self.assertEqual(code, 0)
        self.assertIn("HIT", out)
        code, out, _ = self.run_cli("score", "Refund order 123", "Refund order 456")
        self.assertEqual(code, 1)
        self.assertIn("content words differ", out)

    def test_eval_on_shipped_pairs(self):
        path = os.path.join(os.path.dirname(__file__), "..", "examples", "pairs.jsonl")
        rows = evaluate(load_pairs(path), [0.7])
        self.assertEqual(rows[0]["wrong_hits"], 0)
        self.assertGreaterEqual(rows[0]["right_hits"], 10)
        code, out, _ = self.run_cli("eval", path, "--json")
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(out)), 4)

    def test_bad_pairs_file_exits_2(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "p.jsonl")
            with open(path, "w") as fh:
                fh.write('{"a": "x", "b": "y"}\n')
            code, _, err = self.run_cli("eval", path)
        self.assertEqual(code, 2)
        self.assertIn("line 1", err)
        code, _, err = self.run_cli("eval", "/no/such/file")
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
