import tempfile
import unittest
from pathlib import Path

import verify_flow_second_opinions as study


def sample(name):
    filename, pin = study.RECORDINGS[name]
    return study.load_rows(study.EVIDENCE / filename, pin)


class SecondOpinionTests(unittest.TestCase):
    def test_released_results_and_reviewed_ids(self):
        expected_reviews = {
            "triage-25e3f4e423109529fef80930", "triage-effb2986dc8a7b024fc24109",
            "triage-b77d64361f04908dd74ca059", "triage-117bda9435055166c42207da",
            "triage-14019a90f547869f24631adc",
        }
        for name, attacks, old_false, new_false, calls, moved in (
            ("Muhstik", 64, 57, 52, 121, expected_reviews),
            ("Mirai 35-1", 79, 80, 80, 159, set()),
        ):
            with self.subTest(name=name):
                before, after, reviewed, opinions = study.score(sample(name))
                self.assertEqual(before["malicious"], after["malicious"])
                self.assertEqual(len(after["malicious"]), attacks)
                self.assertEqual((len(before["benign"]), len(after["benign"])), (old_false, new_false))
                self.assertEqual((set(reviewed), opinions), (moved, calls))

    def test_swapped_decisions_with_same_total_fail(self):
        rows = sample("Muhstik")
        moved = next(r for r in rows if r["second"] == "benign")
        kept = next(r for r in rows if r["second"] == "uncertain")
        moved["after_review"], kept["after_review"] = kept["after_review"], moved["after_review"]
        with self.assertRaisesRegex(ValueError, "disagrees with the rule"):
            study.score(rows)

    def test_missing_extra_or_duplicate_case_fails(self):
        rows = sample("Mirai 35-1")
        for bad in (rows[:-1], rows + [rows[0]], [rows[1], *rows[1:]]):
            with self.subTest(size=len(bad)), self.assertRaises(ValueError):
                study.score(bad)

    def test_second_opinion_only_on_flags(self):
        for parent, bad in (("malicious", "not_requested"), ("uncertain", "benign")):
            rows = sample("Mirai 35-1")
            next(r for r in rows if r["parent"] == parent)["second"] = bad
            with self.subTest(parent=parent), self.assertRaisesRegex(ValueError, "second opinion"):
                study.score(rows)

    def test_modified_bytes_fail_before_scoring(self):
        filename, pin = study.RECORDINGS["Mirai 35-1"]
        with tempfile.TemporaryDirectory() as folder:
            altered = Path(folder) / filename
            altered.write_bytes((study.EVIDENCE / filename).read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "differs from the reviewed export"):
                study.load_rows(altered, pin)


if __name__ == "__main__":
    unittest.main()
