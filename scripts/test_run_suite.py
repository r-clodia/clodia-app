"""The suite runner reads unittest's tail correctly and judges it the way CI
needs: a red exit code and a short count are two different failures, and the
Windows ratchet only fails on a drop below the measured baseline."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_suite  # noqa: E402

GREEN = "....\n----------------------------------------------------------------------\nRan 1304 tests in 41.2s\n\nOK (skipped=12)\n"
RED = "F.E\n----------------------------------------------------------------------\nRan 1181 tests in 30.0s\n\nFAILED (failures=2, errors=1, skipped=5)\n"
NOT_LOADED = "\n----------------------------------------------------------------------\nRan 0 tests in 0.000s\n\nNO TESTS RAN\n"


class ParsesTheUnittestTail(unittest.TestCase):
    def test_green_run(self):
        c = run_suite.parse_counts(GREEN)
        self.assertEqual((c["ran"], c["skipped"], c["executed"], c["passed"]), (1304, 12, 1292, 1292))

    def test_red_run(self):
        c = run_suite.parse_counts(RED)
        self.assertEqual((c["failures"], c["errors"], c["executed"], c["passed"]), (2, 1, 1176, 1173))

    def test_suite_that_did_not_load(self):
        c = run_suite.parse_counts(NOT_LOADED)
        self.assertEqual((c["ran"], c["executed"], c["passed"]), (0, 0, 0))

    def test_no_summary_at_all_counts_zero_not_a_guess(self):
        self.assertEqual(run_suite.parse_counts("Traceback ...\nImportError\n")["passed"], 0)

    def test_the_last_summary_wins(self):
        """A test that prints a nested unittest run must not fool the count."""
        c = run_suite.parse_counts("Ran 3 tests in 0.1s\n\nOK\n" + GREEN)
        self.assertEqual(c["ran"], 1304)


class JudgesWithAMinimum(unittest.TestCase):
    def test_green_and_enough_tests(self):
        ok, _ = run_suite.judge_min(0, run_suite.parse_counts(GREEN), 1250)
        self.assertTrue(ok)

    def test_red_exit_code_fails_even_with_enough_tests(self):
        ok, why = run_suite.judge_min(1, run_suite.parse_counts(GREEN), 1250)
        self.assertFalse(ok)
        self.assertIn("exited 1", why)

    def test_green_exit_code_with_too_few_tests_fails(self):
        """The failure mode of clodia-platform#263: exit 0, nothing ran."""
        ok, why = run_suite.judge_min(0, run_suite.parse_counts(NOT_LOADED), 1150)
        self.assertFalse(ok)
        self.assertIn("minimum 1150", why)


class JudgesAgainstTheWindowsBaseline(unittest.TestCase):
    def test_at_or_above_the_baseline_passes_despite_failures(self):
        ok, _ = run_suite.judge_baseline(run_suite.parse_counts(RED), {"gateway": 1173}, "gateway")
        self.assertTrue(ok)

    def test_below_the_baseline_fails(self):
        ok, why = run_suite.judge_baseline(run_suite.parse_counts(RED), {"gateway": 1174}, "gateway")
        self.assertFalse(ok)
        self.assertIn("1174", why)

    def test_missing_entry_is_measuring_and_says_what_to_record(self):
        ok, why = run_suite.judge_baseline(run_suite.parse_counts(RED), {}, "orchestrator")
        self.assertTrue(ok)
        self.assertIn('"orchestrator": 1173', why)


class TheTestSandbox(unittest.TestCase):
    def test_no_real_data_dir_and_no_real_gateway(self):
        live = "/Users/x/Library/Application Support/Clodia"
        env = run_suite.test_env({"CLODIA_HOME": live})
        self.assertNotEqual(env["CLODIA_HOME"], live)          # the live data root (#750)
        self.assertIn("clodia-suite-", env["CLODIA_HOME"])
        self.assertEqual(env["CLODIA_TOOLS_MCP_URL"], "http://127.0.0.1:9/mcp/")
        self.assertEqual(env["AGENT_SERVER_URL"], "http://127.0.0.1:9")


if __name__ == "__main__":
    unittest.main()
