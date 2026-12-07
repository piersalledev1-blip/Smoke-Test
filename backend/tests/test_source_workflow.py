import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from smoke_test.source_workflow import decide, normalize_scope_coverage, parse_json, ready, safe_file


class SourceWorkflowUnitTests(unittest.TestCase):
    def test_agent_json_response_extracts_object(self):
        self.assertEqual(parse_json('result: {"approved": true}'), {"approved": True})

    def test_custom_provider_routes_are_ready_for_the_source_workflow(self):
        routes = {role: {"primary": {"provider": "custom", "model": "compatible-model"}} for role in ("inspect", "repair", "verify")}
        with patch("smoke_test.source_workflow.get_key", return_value="stored-secret"):
            for role in ("inspect", "repair", "verify"):
                self.assertTrue(ready(routes, role))

    def test_patch_can_only_change_existing_static_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "styles.css").write_text("body{}")
            self.assertEqual(safe_file(root, "styles.css").name, "styles.css")
            with self.assertRaises(ValueError):
                safe_file(root, "../outside.css")
            (root / "run.py").write_text("print('no')")
            with self.assertRaises(ValueError):
                safe_file(root, "run.py")


class LayaDecisionTests(unittest.IsolatedAsyncioTestCase):
    async def test_laya_choice_is_recorded_as_run_evidence(self):
        report = {}
        with patch("smoke_test.orchestrator.request_decision", new=AsyncMock(return_value={"response": {"action": "inspect", "reason": "One finding needs diagnosis."}})), \
             patch("smoke_test.source_workflow.event") as event, patch("smoke_test.source_workflow.save_run"):
            action = await decide("run-id", "baseline", ["inspect", "complete"], {"findings": ["overflow"]}, {}, report)
        self.assertEqual(action, "inspect")
        self.assertEqual(report["laya_decisions"][0]["stage"], "baseline")
        event.assert_called_once()

    async def test_laya_cannot_choose_unlisted_action(self):
        with patch("smoke_test.orchestrator.request_decision", new=AsyncMock(return_value={"response": {"action": "repair", "reason": ""}})), \
             patch("smoke_test.source_workflow.event"), patch("smoke_test.source_workflow.save_run"):
            with self.assertRaises(ValueError):
                await decide("run-id", "baseline", ["inspect", "complete"], {}, {}, {})


if __name__ == "__main__":
    unittest.main()


class ScopeCompletionGateTests(unittest.TestCase):
    def test_coverage_requires_all_discovered_routes_and_components_dispositioned(self):
        from smoke_test.source_workflow import _coverage_complete
        scope = {"page_count": 2, "control_count": 4}
        inspection = {"scope_coverage": {
            "routes_discovered": 2, "routes_tested": 2, "routes_blocked": 0, "routes_not_applicable": 0,
            "components_discovered": 4, "components_exercised": 3, "components_blocked": 1, "components_not_applicable": 0,
            "state_transitions_tested": 3, "viewport_combinations_tested": 4, "remaining_gaps": []
        }}
        self.assertTrue(_coverage_complete(inspection, scope))
        inspection["scope_coverage"]["components_blocked"] = 0
        self.assertFalse(_coverage_complete(inspection, scope))

    def test_coverage_rejects_remaining_gaps_and_missing_viewport_checks(self):
        from smoke_test.source_workflow import _coverage_complete
        scope = {"page_count": 1, "control_count": 0}
        coverage = {"routes_discovered": 1, "routes_tested": 1, "components_discovered": 0,
                    "components_exercised": 0, "viewport_combinations_tested": 1, "remaining_gaps": ["contact dialog"]}
        self.assertFalse(_coverage_complete({"scope_coverage": coverage}, scope))
        coverage["remaining_gaps"] = []
        coverage["viewport_combinations_tested"] = 0
        self.assertFalse(_coverage_complete({"scope_coverage": coverage}, scope))

    def test_coverage_normalizes_list_counts_and_string_notes(self):
        from smoke_test.source_workflow import _coverage_complete
        raw = {
            "routes_discovered": ["/", "/contact"], "routes_tested": ["/", "/contact"],
            "routes_blocked": [], "routes_not_applicable": [],
            "components_discovered": ["menu"], "components_exercised": ["menu"],
            "components_blocked": [], "components_not_applicable": [],
            "state_transitions_tested": ["menu opened"],
            "viewport_combinations_tested": [{"width": 375}, {"width": 1280}],
            "remaining_gaps": "none", "coverage_notes": "Mobile menu checked.",
        }
        coverage = normalize_scope_coverage(raw)
        self.assertEqual(coverage["routes_discovered"], 2)
        self.assertEqual(coverage["components_exercised"], 1)
        self.assertEqual(coverage["viewport_combinations_tested"], 2)
        self.assertEqual(coverage["coverage_notes"], ["Mobile menu checked."])
        self.assertTrue(_coverage_complete({"scope_coverage": raw}, {"page_count": 2, "control_count": 1}))
        raw["remaining_gaps"] = "No further gaps - all discovered features were dispositioned."
        self.assertTrue(_coverage_complete({"scope_coverage": raw}, {"page_count": 2, "control_count": 1}))
        raw["remaining_gaps"] = "Keyboard behavior still needs review."
        self.assertFalse(_coverage_complete({"scope_coverage": raw}, {"page_count": 2, "control_count": 1}))


class ScopeGapPhraseTests(unittest.TestCase):
    def test_no_gap_explanations_are_not_mistaken_for_unfinished_scope(self):
        coverage={"routes_discovered":1,"routes_tested":1,"components_discovered":0,"components_exercised":0,"state_transitions_tested":0,"viewport_combinations_tested":5,"remaining_gaps":["None beyond the known overflow issue at narrow widths."]}
        self.assertEqual(normalize_scope_coverage(coverage)["remaining_gaps"],[])
        coverage["remaining_gaps"]=["No further routes or states to test within current scope. Contrast defects need styling changes."]
        self.assertEqual(normalize_scope_coverage(coverage)["remaining_gaps"],[])
        coverage["remaining_gaps"]=["The settings dialog still needs keyboard review."]
        self.assertEqual(normalize_scope_coverage(coverage)["remaining_gaps"],["The settings dialog still needs keyboard review."])
