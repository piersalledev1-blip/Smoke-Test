import testenv  # noqa: F401
import unittest
from smoke_test.main import workflow_run_state

class WorkflowRunStatusTests(unittest.TestCase):
    def test_only_verified_agent_workflows_are_completed(self):
        for stage in ("complete", "begin_local_copy_debug"):
            with self.subTest(stage=stage):
                status, _ = workflow_run_state({"status": stage})
                self.assertEqual(status, "completed")

    def test_agent_errors_and_setup_gaps_are_blocked(self):
        for stage in ("agent_error", "needs_setup", "needs_human", "unknown"):
            with self.subTest(stage=stage):
                status, summary = workflow_run_state({"status": stage})
                self.assertEqual(status, "blocked")
                self.assertTrue(summary)

    def test_agent_error_summary_does_not_claim_a_successful_audit(self):
        _, summary = workflow_run_state({"status": "agent_error"})
        self.assertIn("AI agent review failed", summary)
        self.assertIn("No AI findings are confirmed", summary)

if __name__ == "__main__":
    unittest.main()
