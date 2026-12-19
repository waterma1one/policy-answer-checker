import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from checker import HIGH, LOW, OFF_TOPIC, check_answer

EXAMPLES = Path(__file__).with_name("examples")
POLICY = (EXAMPLES / "policy.txt").read_text(encoding="utf-8")


class CheckerTests(unittest.TestCase):
    def test_each_example(self):
        paths = sorted(EXAMPLES.glob("*.json"))
        self.assertTrue(paths)
        for path in paths:
            with self.subTest(case=path.stem):
                case = json.loads(path.read_text(encoding="utf-8"))
                result = check_answer(POLICY, case["answer"])
                self.assertEqual(
                    [claim["verdict"] for claim in result["claims"]],
                    case["expected_verdicts"],
                )
                self.assertEqual(result["off_topic"], case["off_topic"])
                for claim in result["claims"]:
                    for threshold in (OFF_TOPIC, LOW, HIGH):
                        self.assertGreater(
                            abs(claim["score"] - threshold), 0.05,
                            msg=f"{claim['claim']} scored {claim['score']} near {threshold}",
                        )

    def test_numbers_negation_and_stemming(self):
        cases = (
            ("Orders of $50 qualify for standard delivery.",
             "Orders of 50 dollars qualify for standard delivery.",
             "supported", "strong word overlap and compatible numbers and negation"),
            ("Orders of $50 qualify for standard delivery.",
             "Orders of $60 qualify for standard delivery.",
             "contradicted", "answer says $60, reference says $50"),
            ("The refund is 20.5 percent.",
             "The refund is 20.50%.",
             "supported", "strong word overlap and compatible numbers and negation"),
            ("Customers cannot request a refund.",
             "Customers can request a refund.",
             "contradicted", "negation appears only in the reference"),
            ("We accept returns within 29 days.",
             "We accept returns within twenty-nine days.",
             "supported", "strong word overlap and compatible numbers and negation"),
            ("Refunds go to the original payment method.",
             "Refunds go to the original payment method within 5 business days.",
             "partial", "reference doesn't mention 5 business days"),
            ("We shipped the replacement.",
             "We are shipping the replacement.",
             "supported", "strong word overlap and compatible numbers and negation"),
        )
        for reference, answer, verdict, reason in cases:
            with self.subTest(answer=answer):
                [claim] = check_answer(reference, answer)["claims"]
                self.assertEqual(claim["verdict"], verdict)
                self.assertEqual(claim["reason"], reason)
                self.assertEqual(claim["evidence"], reference)

    def test_empty_answer_and_missing_reference(self):
        self.assertEqual(check_answer(POLICY, "\n \n"), {"claims": [], "off_topic": False})
        result = check_answer("", "Refunds are available.")
        [claim] = result["claims"]
        self.assertEqual((claim["verdict"], claim["score"], claim["evidence"]),
                         ("unsupported", 0.0, None))
        self.assertTrue(result["off_topic"])

    def test_cli_json(self):
        case = json.loads((EXAMPLES / "in_between.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as directory:
            answer = Path(directory) / "answer.txt"
            answer.write_text(case["answer"], encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, "-m", "checker", str(EXAMPLES / "policy.txt"), str(answer), "--json"],
                cwd=EXAMPLES.parent, capture_output=True, text=True, check=True,
            )
        result = json.loads(completed.stdout)
        self.assertEqual(result, check_answer(POLICY, case["answer"]))
        self.assertFalse(result["off_topic"])
        self.assertEqual(len(result["claims"]), len(case["expected_verdicts"]))
        for claim, verdict in zip(result["claims"], case["expected_verdicts"]):
            self.assertEqual(set(claim), {"claim", "verdict", "evidence", "score", "reason"})
            self.assertEqual(claim["verdict"], verdict)

    def test_cli_file_error(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = str(Path(directory) / "missing.txt")
            completed = subprocess.run(
                [sys.executable, "-m", "checker", str(EXAMPLES / "policy.txt"), missing, "--json"],
                cwd=EXAMPLES.parent, capture_output=True, text=True, check=False,
            )
        self.assertNotEqual(completed.returncode, 0)
        self.assertEqual(completed.stdout, "")
        self.assertIn("missing.txt", completed.stderr)

    @unittest.expectedFailure
    def test_money_back_paraphrase(self):
        result = check_answer(POLICY, "You get your money back through the original payment method.")
        self.assertEqual(result["claims"][0]["verdict"], "supported")

    @unittest.expectedFailure
    def test_claim_needing_two_reference_sentences(self):
        result = check_answer(
            POLICY,
            "Refunds go to the original payment method and we cover return shipping for damaged items.",
        )
        self.assertEqual(result["claims"][0]["verdict"], "supported")


    @unittest.expectedFailure
    def test_returns_after_the_deadline(self):
        """Dropping direction words makes after 30 days look like within 30 days."""
        result = check_answer(POLICY, "Returns are accepted after 30 days of delivery.")
        [claim] = result["claims"]
        self.assertEqual(claim["verdict"], "contradicted")

    @unittest.expectedFailure
    def test_negation_targets_different_terms(self):
        """Sentence-wide negation matches no packaging to no charge."""
        result = check_answer(
            POLICY, "Orders of $50 qualify for standard delivery with no packaging."
        )
        [claim] = result["claims"]
        self.assertEqual(claim["verdict"], "partial")


if __name__ == "__main__":
    unittest.main()
