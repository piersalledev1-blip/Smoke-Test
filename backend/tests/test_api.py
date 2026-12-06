import io, json, unittest, zipfile
from fastapi.testclient import TestClient
from smoke_test.main import app

class SmokeTestApiTests(unittest.TestCase):
    def setUp(self):
        self.client=TestClient(app)

    def test_health_reports_real_capabilities(self):
        response=self.client.get("/api/health")
        self.assertEqual(response.status_code,200)
        body=response.json()
        self.assertEqual(body["status"],"ok")
        self.assertIn("browser_worker",body)
        self.assertIn("keyring",body)

    def test_usage_does_not_invent_cost_or_quota(self):
        response=self.client.get("/api/usage")
        self.assertEqual(response.status_code,200)
        body=response.json()
        self.assertIsNone(body["quota_remaining"])
        self.assertIsNone(body["estimated_cost"])
        self.assertIn("not yet available",body["quota_note"])

    def test_settings_never_returns_secret_values(self):
        response=self.client.get("/api/settings")
        self.assertEqual(response.status_code,200)
        body=response.json()
        self.assertEqual(set(body["agent_routes"].keys()),{"inspect","repair","verify"})
        self.assertNotIn("api_key",json.dumps(body).lower())

    def test_provider_credentials_are_scoped_to_agent_and_never_returned(self):
        saved=self.client.post("/api/settings/keys",json={"agent":"inspect","provider":"openrouter","api_key":"unit-test-dummy-key-123"})
        self.assertEqual(saved.status_code,200)
        body=self.client.get("/api/settings").json()
        self.assertIn({"agent":"inspect","provider":"openrouter"},body["configured_credentials"])
        self.assertNotIn({"agent":"repair","provider":"openrouter"},body["configured_credentials"])
        self.assertNotIn("unit-test-dummy-key-123",json.dumps(body))
        deleted=self.client.delete("/api/settings/keys/inspect/openrouter")
        self.assertEqual(deleted.status_code,200)

    def test_rejects_non_http_targets(self):
        response=self.client.post("/api/runs",json={"input_type":"url","target":"file:///etc/passwd"})
        self.assertEqual(response.status_code,422)

    def test_blocks_private_network_targets(self):
        response=self.client.post("/api/runs",json={"input_type":"url","target":"http://127.0.0.1:8000"})
        self.assertEqual(response.status_code,422)

    def test_agent_invocation_fails_truthfully_without_agent_key(self):
        routes={
          "inspect":{"primary":{"provider":"openrouter","model":"unit-test-model"},"backups":[]},
          "repair":{"primary":{"provider":"nvidia","model":"unit-test-model"},"backups":[]},
          "verify":{"primary":{"provider":"gemini","model":"unit-test-model"},"backups":[]}
        }
        self.client.put("/api/settings",json={"agent_routes":routes})
        response=self.client.post("/api/agents/inspect/invoke",json={"messages":[{"role":"user","content":"test"}]})
        self.assertEqual(response.status_code,502)
        self.assertIn("No configured provider",response.json()["detail"])

    def test_route_update_requires_explicit_model_ids(self):
        routes=self.client.get("/api/settings").json()["agent_routes"]
        routes["inspect"]["primary"]["model"]=""
        response=self.client.put("/api/settings",json={"agent_routes":routes})
        self.assertEqual(response.status_code,422)

    def test_route_update_persists_per_agent_provider_chains(self):
        routes={
          "inspect":{"primary":{"provider":"openrouter","model":"test/inspection-model"},"backups":[{"provider":"nvidia","model":"test/backup-model"}]},
          "repair":{"primary":{"provider":"nvidia","model":"test/repair-model"},"backups":[]},
          "verify":{"primary":{"provider":"gemini","model":"test/verification-model"},"backups":[]}
        }
        response=self.client.put("/api/settings",json={"agent_routes":routes})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()["agent_routes"],routes)

    def test_apk_upload_is_stored_but_not_executed(self):
        response=self.client.post("/api/uploads",data={"input_type":"apk"},files={"file":("sample.apk",b"not-a-real-apk","application/vnd.android.package-archive")})
        self.assertEqual(response.status_code,200)
        body=response.json()
        self.assertEqual(body["status"],"blocked")
        self.assertIn("not configured",body["summary"].lower())
        self.assertEqual(body["report"]["execution"],"not_started")

    def test_project_zip_is_extracted_to_workspace_without_execution(self):
        archive=io.BytesIO()
        with zipfile.ZipFile(archive,"w") as z:
            z.writestr("demo/index.html","<h1>Demo</h1>")
        response=self.client.post("/api/uploads",data={"input_type":"project"},files={"file":("demo.zip",archive.getvalue(),"application/zip")})
        self.assertEqual(response.status_code,200)
        body=response.json()
        self.assertEqual(body["status"],"blocked")
        self.assertEqual(body["report"]["files_extracted"],1)
        self.assertEqual(body["report"]["execution"],"not_started")

    def test_rejects_zip_path_traversal(self):
        archive=io.BytesIO()
        with zipfile.ZipFile(archive,"w") as z:
            z.writestr("../outside.txt","bad")
        response=self.client.post("/api/uploads",data={"input_type":"project"},files={"file":("unsafe.zip",archive.getvalue(),"application/zip")})
        self.assertEqual(response.status_code,422)

    def test_rejects_windows_zip_path_traversal(self):
        archive=io.BytesIO()
        with zipfile.ZipFile(archive,"w") as z:
            z.writestr("..\\outside.txt","bad")
        response=self.client.post("/api/uploads",data={"input_type":"project"},files={"file":("windows-unsafe.zip",archive.getvalue(),"application/zip")})
        self.assertEqual(response.status_code,422)

if __name__=="__main__":
    unittest.main()
