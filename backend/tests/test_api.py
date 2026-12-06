import io, json, tempfile, unittest, zipfile
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from smoke_test.main import app, NewRun, WORKSPACES, connect

class SmokeTestApiTests(unittest.TestCase):
    def setUp(self):
        self.client=TestClient(app)
        with connect() as db:
            row=db.execute("SELECT value_json FROM settings WHERE key='agent_routes'").fetchone()
        self.original_routes=row["value_json"] if row else None
        with connect() as db:
            mode=db.execute("SELECT value_json FROM settings WHERE key='agent_mode'").fetchone()
        self.original_mode=mode["value_json"] if mode else None

    def tearDown(self):
        # API tests share a laptop database; restore the exact saved route payload.
        with connect() as db:
            if self.original_routes is None:
                db.execute("DELETE FROM settings WHERE key='agent_routes'")
            else:
                db.execute("INSERT INTO settings(key,value_json) VALUES('agent_routes',?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json",(self.original_routes,))
            if self.original_mode is None:
                db.execute("DELETE FROM settings WHERE key='agent_mode'")
            else:
                db.execute("INSERT INTO settings(key,value_json) VALUES('agent_mode',?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json",(self.original_mode,))

    def test_health_reports_real_capabilities(self):
        response=self.client.get("/api/health")
        self.assertEqual(response.status_code,200)
        body=response.json()
        self.assertEqual(body["status"],"ok")
        self.assertIn("browser_worker",body)
        self.assertIn("keyring",body)


    def test_website_runs_are_always_visual(self):
        visual=NewRun.model_validate({"input_type":"url","target":"https://example.com"})
        self.assertEqual(visual.mode,"visual")
        for mode in ("background","hidden"):
            with self.assertRaises(Exception):
                NewRun.model_validate({"input_type":"url","target":"https://example.com","mode":mode})

    def test_bare_domain_is_normalized_and_scheduled_for_scheme_discovery(self):
        bare=NewRun.model_validate({"input_type":"url","target":"  holiness.plumbing.com  "})
        self.assertEqual(bare.target,"https://holiness.plumbing.com")
        self.assertTrue(bare.detect_scheme)
        explicit=NewRun.model_validate({"input_type":"url","target":"http://holiness.plumbing.com"})
        self.assertFalse(explicit.detect_scheme)

    def test_local_project_path_copies_static_site_and_never_executes_it(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/"index.html").write_text("<h1>Local demo</h1>");(root/"app.js").write_text("throw new Error('must not execute on API')")
            with patch("smoke_test.main.schedule_source_project"):
                response=self.client.post("/api/local-project",json={"path":str(root)})
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json()["status"],"queued")
            self.assertEqual(response.json()["report"]["workflow"]["copied_files"],2)

    def test_evidence_endpoint_serves_only_named_run_artifacts(self):
        import uuid
        run_id=str(uuid.uuid4())
        folder=WORKSPACES/run_id/"evidence"
        folder.mkdir(parents=True,exist_ok=True)
        artifact=folder/"test.png"
        artifact.write_bytes(b"test-image")
        try:
            response=self.client.get(f"/api/runs/{run_id}/evidence/test.png")
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.content,b"test-image")
            missing=self.client.get(f"/api/runs/{run_id}/evidence/..%2Fsecret")
            self.assertIn(missing.status_code,(400,404))
        finally:
            artifact.unlink(missing_ok=True)
            folder.rmdir()
            folder.parent.rmdir()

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
        class MemoryKeyring:
            values={}
            def set_password(self,service,user,value): self.values[(service,user)]=value
            def get_password(self,service,user): return self.values.get((service,user))
            def delete_password(self,service,user): self.values.pop((service,user),None)
        with patch("smoke_test.main.keyring_module",return_value=MemoryKeyring()):
            saved=self.client.post("/api/settings/keys",json={"agent":"inspect","provider":"openrouter","api_key":"unit-test-dummy-key-123"})
            self.assertEqual(saved.status_code,200)
            body=self.client.get("/api/settings").json()
            self.assertIn({"agent":"inspect","provider":"openrouter"},body["configured_credentials"])
            self.assertNotIn({"agent":"repair","provider":"openrouter"},body["configured_credentials"])
            self.assertNotIn("unit-test-dummy-key-123",json.dumps(body))
            deleted=self.client.delete("/api/settings/keys/inspect/openrouter")
            self.assertEqual(deleted.status_code,200)


    def test_single_model_mode_reuses_inspect_route_for_three_roles(self):
        routes={"inspect":{"primary":{"provider":"openrouter","model":"test/shared-model"},"backups":[]},"repair":{"primary":{"provider":"nvidia","model":"test/unused"},"backups":[]},"verify":{"primary":{"provider":"gemini","model":"test/unused"},"backups":[]}}
        response=self.client.put("/api/settings",json={"agent_routes":routes,"agent_mode":"single"})
        self.assertEqual(response.status_code,200)
        body=response.json()
        self.assertEqual(body["agent_mode"],"single")
        self.assertEqual(body["agent_routes"]["inspect"]["primary"]["model"],"test/shared-model")
        self.assertEqual(body["agent_routes"]["repair"]["primary"]["model"],"test/unused")
        from smoke_test.main import get_effective_agent_routes
        effective=get_effective_agent_routes()
        for role in ("inspect","repair","verify"):
            self.assertEqual(effective[role]["primary"]["model"],"test/shared-model")
        self.assertEqual(effective["repair"]["credential_agent"],"inspect")

    def test_delete_images_keeps_local_site_files_and_clears_image_references(self):
        import uuid
        run_id=str(uuid.uuid4());folder=WORKSPACES/run_id
        evidence=folder/"evidence";evidence.mkdir(parents=True)
        (evidence/"shot.png").write_bytes(b"image")
        (folder/"index.html").write_text("<h1>kept</h1>")
        report={"screenshots":[{"name":"shot","path":"shot.png"}],"findings":[{"title":"overflow","screenshot":"shot.png"}],"source_inspection":{"image_crops":[{"path":"shot.png"}]}}
        stamp="2026-01-01T00:00:00+00:00"
        with connect() as db:
            db.execute("INSERT INTO runs(id,input_type,target,status,created_at,updated_at,summary,findings_count,report_json) VALUES(?,?,?,?,?,?,?,?,?)",(run_id,"url","https://example.test","completed",stamp,stamp,"test",1,json.dumps(report)))
        try:
            response=self.client.delete(f"/api/runs/{run_id}/images")
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json()["deleted_images"],1)
            self.assertTrue((folder/"index.html").exists())
            cleaned=self.client.get(f"/api/runs/{run_id}").json()["report"]
            self.assertEqual(cleaned["screenshots"],[])
            self.assertNotIn("screenshot",cleaned["findings"][0])
        finally:
            with connect() as db:
                db.execute("DELETE FROM run_events WHERE run_id=?",(run_id,));db.execute("DELETE FROM runs WHERE id=?",(run_id,))
            import shutil;shutil.rmtree(folder,ignore_errors=True)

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

    def test_project_zip_is_queued_for_source_repair_workflow(self):
        archive=io.BytesIO()
        with zipfile.ZipFile(archive,"w") as z:
            z.writestr("demo/index.html","<h1>Demo</h1>")
        with patch("smoke_test.main.schedule_source_project"):
            response=self.client.post("/api/uploads",data={"input_type":"project"},files={"file":("demo.zip",archive.getvalue(),"application/zip")})
        self.assertEqual(response.status_code,200)
        body=response.json()
        self.assertEqual(body["status"],"queued")
        self.assertEqual(body["report"]["workflow"]["kind"],"source_repair")
        self.assertEqual(body["report"]["files_extracted"],1)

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
