import json
import os
import shutil
import subprocess
import threading
import tempfile
import unittest
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "test-fixtures" / "adaptive-probe-site"
WORKER = ROOT / "backend" / "smoke_test" / "agent_probe.cjs"
PLAYWRIGHT = ROOT / "frontend" / "node_modules" / "playwright"


@unittest.skipUnless(shutil.which("node") and PLAYWRIGHT.exists(), "Node and the local Playwright package are required")
class AdaptiveBrowserProbeIntegrationTests(unittest.TestCase):
    def test_contact_dialog_is_closed_and_navigation_and_responsive_states_are_explored(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(FIXTURE)))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        origin = f"http://127.0.0.1:{server.server_port}"
        env = os.environ.copy()
        env["SMOKE_TEST_ALLOW_LOCALHOST"] = "1"
        env["SMOKE_TEST_LOCAL_ORIGIN"] = origin
        payload = {
            "target": origin + "/",
            "viewport": {"width": 1280, "height": 800},
            "actions": [
                {"action": "click", "selector": "#menu-toggle"},
                {"action": "click", "selector": "#contact-open"},
                {"action": "close_dialog"},
                {"action": "navigate", "url": "/contact.html"},
                {"action": "fill", "selector": "#email"},
                {"action": "fill", "selector": "#message"},
                {"action": "focus", "selector": "#email"},
                {"action": "press", "key": "Enter"},
                {"action": "resize", "width": 390, "height": 844},
                {"action": "back"},
            ],
        }
        try:
            result = subprocess.run(
                ["node", str(WORKER), json.dumps(payload)],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                timeout=40,
                check=True,
            )
            report = json.loads(result.stdout)
        finally:
            server.shutdown()
            server.server_close()
        close = next(x for x in report["actions"] if x["action"] == "close_dialog")
        self.assertTrue(close["closed"], str(close) + " actions=" + str(report["actions"]))
        self.assertEqual(close["method"], "visible_close_control")
        self.assertEqual(report["dialogs"], [])
        self.assertTrue(next(x for x in report["actions"] if x["action"] == "fill")["synthetic"])
        self.assertTrue(report["blocked_form_submit_attempts"])
        enter_attempt = next(x for x in report["actions"] if x["action"] == "press")
        self.assertEqual(enter_attempt["status"], "performed")
        self.assertTrue(report["url"].endswith("/contact.html"))


    def test_mobile_menu_click_reports_state_change_without_visible_navigation(self):
        benchmark_zip = ROOT / "test-fixtures" / "benchmark" / "packages" / "07-mobile-menu.zip"
        with tempfile.TemporaryDirectory() as directory:
            with zipfile.ZipFile(benchmark_zip) as archive:
                archive.extractall(directory)
            server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=directory))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            origin = f"http://127.0.0.1:{server.server_port}"
            env = os.environ.copy()
            env["SMOKE_TEST_ALLOW_LOCALHOST"] = "1"
            env["SMOKE_TEST_LOCAL_ORIGIN"] = origin
            payload = {
                "target": origin + "/",
                "viewport": {"width": 1280, "height": 800},
                "actions": [
                    {"action": "resize", "width": 375, "height": 812},
                    {"action": "click", "selector": "#menu"},
                ],
            }
            try:
                result = subprocess.run(
                    ["node", str(WORKER), json.dumps(payload)],
                    cwd=ROOT,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=40,
                    check=True,
                )
                report = json.loads(result.stdout)
            finally:
                server.shutdown()
                server.server_close()
        click = next(x for x in report["actions"] if x["action"] == "click")
        effect = click["visible_effect"]
        self.assertEqual(effect["target_before"]["expanded"], "false")
        self.assertEqual(effect["target_after"]["expanded"], "true")
        self.assertEqual(effect["visible_link_count_after"], effect["visible_link_count_before"])
        self.assertEqual(effect["visible_controls_added"], [])



    def test_low_contrast_fixture_reports_measured_visible_text_contrast(self):
        benchmark_zip = ROOT / "test-fixtures" / "benchmark" / "packages" / "03-low-contrast.zip"
        with tempfile.TemporaryDirectory() as directory:
            with zipfile.ZipFile(benchmark_zip) as archive:
                archive.extractall(directory)
            server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=directory))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            origin = f"http://127.0.0.1:{server.server_port}"
            env = os.environ.copy()
            env["SMOKE_TEST_ALLOW_LOCALHOST"] = "1"
            env["SMOKE_TEST_LOCAL_ORIGIN"] = origin
            payload = {"target": origin + "/", "viewport": {"width": 1440, "height": 900}, "actions": [{"action": "inspect"}]}
            try:
                result = subprocess.run(["node", str(WORKER), json.dumps(payload)], cwd=ROOT, env=env, capture_output=True, text=True, timeout=40, check=True)
                report = json.loads(result.stdout)
            finally:
                server.shutdown()
                server.server_close()
        issues = report["layout"].get("contrast_issues", [])
        self.assertTrue(issues)
        self.assertTrue(any(issue["contrast_ratio"] < issue["required_ratio"] for issue in issues))



if __name__ == "__main__":
    unittest.main()
