try:
    import testenv  # noqa: F401  (isolates the suite from the live data directory)
except ModuleNotFoundError:  # ``python -m unittest tests.<module>``
    from . import testenv  # noqa: F401
import io, json, tempfile, unittest, zipfile, copy
from pathlib import Path
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from smoke_test.main import app, NewRun, WORKSPACES, connect, normalize_ai_findings, _normalize_agent_routes, _route_has_credential, create_run

class SmokeTestApiTests(unittest.TestCase):
    def test_normalize_ai_findings_accepts_numbered_string_steps(self):
        findings=normalize_ai_findings([{"title":"Mobile overflow","severity":"high","area":"layout","page":"http://localhost/","reproduction_steps":"1. Open at 375px. 2. Observe horizontal overflow.","expected":"Content fits","actual":"Content overflows","evidence":"Document width is 744px at a 375px viewport.","confidence":0.95}])
        self.assertEqual(len(findings),1)
        self.assertEqual(findings[0]["steps"],["1. Open at 375px.","2. Observe horizontal overflow."])
        self.assertTrue(findings[0]["confirmed"])

    def test_normalize_ai_findings_deduplicates_same_issue_with_different_titles(self):
        common={"severity":"high","area":"functional","page":"https://example.com/","reproduction_steps":["Click menu","Links remain hidden"],"expected":"Navigation links appear.","actual":"Navigation links remain hidden.","evidence":"No visible links were added.","confidence":0.95}
        findings=normalize_ai_findings([{**common,"title":"Mobile menu does not open"},{**common,"title":"Menu fails to reveal links on mobile"}])
        self.assertEqual(len(findings),1)

    def test_normalize_ai_findings_deduplicates_reworded_responsive_overflow(self):
        common={"severity":"medium","area":"UX","page":"http://localhost/","expected":"Cards should fit without horizontal scrolling.","evidence":"At 375px and 480px the browser reports horizontal overflow; CSS shows .cards{min-width:520px}.","confidence":0.95}
        items=[
            {**common,"title":"Horizontal overflow on narrow viewports below 520px","reproduction_steps":["Resize to 375px"],"actual":"Horizontal overflow occurs; the Build article is offscreen"},
            {**common,"title":"Horizontal overflow on mobile/narrow viewports","reproduction_steps":["Resize to 375px or 480px","Observe scrollbar"],"actual":"Horizontal overflow occurs; the Build article is offscreen"},
            {**common,"title":"Horizontal overflow on narrow viewports due to cards min-width","reproduction_steps":"1. Resize to 375px. 2. Observe cards clipped.","actual":"Horizontal overflow occurs; the Build article and cards are offscreen"},
        ]
        self.assertEqual(len(normalize_ai_findings(items)),1)

    def test_normalize_ai_findings_merges_responsive_overflow_paraphrases(self):
        items=[
            {"title":"Horizontal overflow on narrow viewports","area":"UI","page":"http://localhost/","reproduction_steps":["Resize to 375px"],"expected":"Cards should wrap without horizontal overflow","actual":"Cards overflow horizontally creating horizontal scrollbar; document width 552px at 375px viewport","evidence":"offscreen cards at 375px","confidence":0.95},
            {"title":"Cards min-width prevents wrapping on mobile","area":"UI","page":"http://localhost/","reproduction_steps":["Resize to 375px","Observe cards do not wrap"],"expected":"Cards should wrap fluidly at mobile widths","actual":"Cards overflow horizontally because .cards has min-width:520px preventing wrap","evidence":"CSS .cards{min-width:520px}; browser reports overflow at 375px","confidence":0.95},
        ]
        self.assertEqual(len(normalize_ai_findings(items)),1)

    def test_normalize_ai_findings_rejects_valid_wrapping_label_and_working_anchor(self):
        common={"severity":"medium","area":"accessibility","page":"https://example.com/","reproduction_steps":["Inspect the contact form"],"confidence":0.95}
        items=[
            {**common,"title":"Label-input accessibility association missing","expected":"The email label should be associated with its input","actual":"No for/id pair is present","evidence":"HTML: <label>Email <input type=\"email\"></label>"},
            {**common,"title":"Contact link navigation to #contact section","area":"functional","expected":"Contact section should scroll into view","actual":"The Contact heading is visible and navigation works via native anchor behavior","evidence":"Clicking #contact leaves the Contact heading visible"},
        ]
        self.assertEqual(normalize_ai_findings(items),[])

    def test_normalize_ai_findings_rejects_weak_or_unsupported_items(self):
        findings=normalize_ai_findings([{"title":"Weak","reproduction_steps":"1. Click","evidence":"Observed","confidence":0.5},{"title":"No evidence","reproduction_steps":["Step"],"evidence":" ","confidence":0.9}])
        self.assertEqual(findings,[])

    def setUp(self):
        self.client=TestClient(app)
        with connect() as db:
            row=db.execute("SELECT value_json FROM settings WHERE key='agent_routes'").fetchone()
        self.original_routes=row["value_json"] if row else None
        with connect() as db:
            mode=db.execute("SELECT value_json FROM settings WHERE key='agent_mode'").fetchone()
        self.original_mode=mode["value_json"] if mode else None
        with connect() as db:
            catalogue=db.execute("SELECT value_json FROM settings WHERE key='provider_catalogues'").fetchone()
        self.original_catalogues=catalogue["value_json"] if catalogue else None
        with connect() as db:
            capabilities=db.execute("SELECT value_json FROM settings WHERE key='agent_capabilities'").fetchone()
        self.original_capabilities=capabilities["value_json"] if capabilities else None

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
            if self.original_catalogues is None:
                db.execute("DELETE FROM settings WHERE key='provider_catalogues'")
            else:
                db.execute("INSERT INTO settings(key,value_json) VALUES('provider_catalogues',?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json",(self.original_catalogues,))
            if self.original_capabilities is None:
                db.execute("DELETE FROM settings WHERE key='agent_capabilities'")
            else:
                db.execute("INSERT INTO settings(key,value_json) VALUES('agent_capabilities',?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json",(self.original_capabilities,))

    def test_health_reports_real_capabilities(self):
        response=self.client.get("/api/health")
        self.assertEqual(response.status_code,200)
        body=response.json()
        self.assertEqual(body["status"],"ok")
        self.assertIn("browser_worker",body)
        self.assertIn("keyring",body)


    def test_user_test_instructions_are_optional_and_bounded(self):
        base={"input_type":"url","target":"https://example.com"}
        self.assertEqual(NewRun.model_validate(base).instructions, "")
        self.assertEqual(NewRun.model_validate({**base,"instructions":"Check mobile navigation"}).instructions, "Check mobile navigation")
        with self.assertRaises(Exception):
            NewRun.model_validate({**base,"instructions":"x"*4001})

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
            with patch("smoke_test.main.require_autonomy") as gate, patch("smoke_test.main.schedule_source_project"):
                gate.return_value=None
                response=self.client.post("/api/local-project",json={"path":str(root)})
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json()["status"],"queued")
            self.assertEqual(response.json()["report"]["workflow"]["copied_files"],2)
            run_id=response.json()["id"]
            with connect() as db:
                db.execute("DELETE FROM run_events WHERE run_id=?",(run_id,));db.execute("DELETE FROM runs WHERE id=?",(run_id,))
            import shutil;shutil.rmtree(WORKSPACES/run_id,ignore_errors=True)

    def test_local_copy_endpoint_serves_assets_only_from_managed_capture_root(self):
        import uuid
        run_id=str(uuid.uuid4())
        capture_root=WORKSPACES/"site-captures"/run_id
        capture_root.mkdir(parents=True,exist_ok=True)
        (capture_root/"index.html").write_text("<h1>Local clone</h1>",encoding="utf-8")
        (capture_root/"styles.css").write_text("body{margin:0}",encoding="utf-8")
        report={"source_inspection":{"local_copy":{"path":str(capture_root)}}}
        with connect() as db:
            db.execute("INSERT INTO runs(id,input_type,target,status,created_at,updated_at,report_json) VALUES(?,?,?,?,?,?,?)",(run_id,"url","https://public.example","completed","now","now",json.dumps(report)))
        try:
            index=self.client.get(f"/api/runs/{run_id}/local-copy/index.html")
            css=self.client.get(f"/api/runs/{run_id}/local-copy/styles.css")
            traversal=self.client.get(f"/api/runs/{run_id}/local-copy/%2e%2e/secret")
            self.assertEqual(index.status_code,200)
            self.assertIn("Local clone",index.text)
            self.assertEqual(css.status_code,200)
            self.assertIn("margin:0",css.text)
            self.assertEqual(traversal.status_code,404)
        finally:
            with connect() as db:
                db.execute("DELETE FROM run_events WHERE run_id=?",(run_id,))
                db.execute("DELETE FROM runs WHERE id=?",(run_id,))
            import shutil;shutil.rmtree(capture_root,ignore_errors=True)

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

    def test_malformed_provider_backups_return_422_instead_of_500(self):
        base=self.client.get("/api/settings").json()["agent_routes"]
        for malformed in ("oops", None, 4, {}):
            routes=copy.deepcopy(base)
            routes["inspect"]["backups"]=malformed
            response=self.client.put("/api/settings",json={"agent_routes":routes})
            self.assertEqual(response.status_code,422,repr(malformed)+":"+response.text)

    def test_shared_inspect_credential_satisfies_single_mode_verify_route(self):
        route={"credential_agent":"inspect","primary":{"provider":"openrouter","model":"compatible-model"}}
        with patch("smoke_test.main.get_key",side_effect=lambda provider,agent: "configured" if agent=="inspect" else ""):
            self.assertTrue(_route_has_credential(route,"verify"))

    def test_url_run_preflights_verify_and_laya_before_creating_run(self):
        from fastapi import HTTPException
        async def scenario():
            with patch("smoke_test.main.validate_public_url",new=AsyncMock()), patch("smoke_test.main.require_autonomy",new=AsyncMock()) as autonomy, patch("smoke_test.orchestrator.laya_status",new=AsyncMock(return_value={"enabled":False})):
                with self.assertRaises(HTTPException) as raised:
                    await create_run(NewRun.model_validate({"input_type":"url","target":"https://example.com"}))
            self.assertEqual(raised.exception.status_code,503)
            self.assertEqual(autonomy.await_args.args[0],("inspect","verify"))
        import asyncio
        asyncio.run(scenario())

    def test_malformed_provider_entries_return_422(self):
        valid={role:{"primary":{"provider":"openrouter","model":"valid-model"}} for role in ("inspect","repair","verify")}
        for route_value in (None, "oops", [], 2):
            malformed=copy.deepcopy(valid)
            malformed["repair"]=route_value
            with self.assertRaises(Exception) as raised:
                _normalize_agent_routes(malformed)
            self.assertEqual(getattr(raised.exception,"status_code",None),422)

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
        from unittest.mock import AsyncMock
        with patch("smoke_test.main.keyring_module",return_value=MemoryKeyring()), patch("smoke_test.providers.verify_provider_key",new=AsyncMock(return_value={"ok":True,"provider":"openrouter","model_count":2,"models":["vendor/model-a","vendor/model-b"],"message":"Provider connection verified."})):
            saved=self.client.post("/api/settings/keys",json={"agent":"inspect","provider":"openrouter","api_key":"unit-test-dummy-key-123"})
            self.assertEqual(saved.status_code,200)
            self.assertEqual(saved.json()["model_count"],2)
            self.assertNotIn("unit-test-dummy-key-123",saved.text)
            body=self.client.get("/api/settings").json()
            self.assertTrue(any(c["agent"]=="inspect" and c["provider"]=="openrouter" and c["verified"] for c in body["configured_credentials"]))
            self.assertFalse(any(c["agent"]=="repair" and c["provider"]=="openrouter" for c in body["configured_credentials"]))
            self.assertNotIn("unit-test-dummy-key-123",json.dumps(body))
            deleted=self.client.delete("/api/settings/keys/inspect/openrouter")
            self.assertEqual(deleted.status_code,200)


    def test_invalid_api_key_is_redacted_from_validation_errors(self):
        response=self.client.post("/api/settings/keys",json={"agent":"inspect","provider":"openrouter","api_key":"short"})
        self.assertEqual(response.status_code,422)
        self.assertNotIn("short",response.text)

    def test_legacy_saved_key_is_not_eligible_until_provider_verified(self):
        from smoke_test.main import get_key
        class MemoryKeyring:
            values={("smoke-test","inspect:openrouter"):"legacy-unverified-key"}
            def get_password(self,service,user): return self.values.get((service,user))
        memory=MemoryKeyring()
        with patch("smoke_test.main.keyring_module",return_value=memory):
            self.assertIsNone(get_key("openrouter","inspect"))
            memory.values[("smoke-test-verification","inspect:openrouter")]= "verified"
            self.assertEqual(get_key("openrouter","inspect"),"legacy-unverified-key")

    def test_provider_verification_auto_saves_verified_key_and_returns_model_count(self):
        from unittest.mock import AsyncMock
        class MemoryKeyring:
            values={}
            def set_password(self,service,user,value): self.values[(service,user)]=value
            def get_password(self,service,user): return self.values.get((service,user))
            def delete_password(self,service,user): self.values.pop((service,user),None)
        memory=MemoryKeyring()
        result={"ok":True,"provider":"openrouter","model_count":3,"models":["models/a","models/b","models/c"],"message":"Provider connection verified."}
        routes=self.client.get("/api/settings").json()["agent_routes"]
        routes["inspect"]["primary"]["provider"]="openrouter"
        routes["inspect"]["primary"]["model"]="models/selected-primary"
        self.client.put("/api/settings",json={"agent_routes":routes,"agent_mode":"multi"})
        with patch("smoke_test.main.keyring_module",return_value=memory), patch("smoke_test.providers.verify_provider_key",new=AsyncMock(return_value=result)):
            response=self.client.post("/api/providers/verify",json={"agent":"inspect","provider":"openrouter","api_key":"temporary-test-key-123"})
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json()["model_count"],3)
            self.assertEqual(memory.values[("smoke-test","inspect:openrouter")],"temporary-test-key-123")
            self.assertEqual(memory.values[("smoke-test-verification","inspect:openrouter")],"verified")
            self.assertNotIn("temporary-test-key-123",response.text)
            settings=self.client.get("/api/settings").json()
            self.assertTrue(any(c["agent"]=="inspect" and c["provider"]=="openrouter" and c["verified"] and c["model_count"]==3 for c in settings["configured_credentials"]))
            self.assertEqual(settings["agent_routes"]["inspect"]["primary"]["model"],"models/selected-primary")
            self.assertNotIn("temporary-test-key-123",json.dumps(settings))

    def test_failed_verification_never_stores_or_replaces_existing_key(self):
        from unittest.mock import AsyncMock
        from smoke_test.providers import ProviderFailure
        class MemoryKeyring:
            values={("smoke-test","inspect:openrouter"):"previous-valid-key-123"}
            def set_password(self,service,user,value): self.values[(service,user)]=value
            def get_password(self,service,user): return self.values.get((service,user))
            def delete_password(self,service,user): self.values.pop((service,user),None)
        memory=MemoryKeyring()
        with patch("smoke_test.main.keyring_module",return_value=memory), patch("smoke_test.providers.verify_provider_key",new=AsyncMock(side_effect=ProviderFailure("openrouter","The provider rejected this API key.",False))):
            response=self.client.post("/api/settings/keys",json={"agent":"inspect","provider":"openrouter","api_key":"replacement-invalid-key"})
        self.assertEqual(response.status_code,401)
        self.assertEqual(memory.values[("smoke-test","inspect:openrouter")],"previous-valid-key-123")
        self.assertNotIn("replacement-invalid-key",response.text)

    def test_save_timeout_preserves_existing_key(self):
        from unittest.mock import AsyncMock
        from smoke_test.providers import ProviderFailure
        class MemoryKeyring:
            values={("smoke-test","repair:nvidia"):"previous-nvidia-key-123"}
            def set_password(self,service,user,value): self.values[(service,user)]=value
            def get_password(self,service,user): return self.values.get((service,user))
            def delete_password(self,service,user): self.values.pop((service,user),None)
        memory=MemoryKeyring()
        with patch("smoke_test.main.keyring_module",return_value=memory), patch("smoke_test.providers.verify_provider_key",new=AsyncMock(side_effect=ProviderFailure("nvidia","Provider verification timed out. No key was saved.",True))):
            response=self.client.post("/api/settings/keys",json={"agent":"repair","provider":"nvidia","api_key":"replacement-timeout-key"})
        self.assertEqual(response.status_code,504)
        self.assertEqual(memory.values[("smoke-test","repair:nvidia")],"previous-nvidia-key-123")
        self.assertNotIn("replacement-timeout-key",response.text)

    def test_provider_verify_timeout_does_not_store_key(self):
        from unittest.mock import AsyncMock
        from smoke_test.providers import ProviderFailure
        with patch("smoke_test.providers.verify_provider_key",new=AsyncMock(side_effect=ProviderFailure("nvidia","Provider verification timed out. No key was saved.",True))):
            response=self.client.post("/api/providers/verify",json={"agent":"repair","provider":"nvidia","api_key":"temporary-timeout-key"})
        self.assertEqual(response.status_code,504)
        self.assertNotIn("temporary-timeout-key",response.text)


    def test_verification_rejects_provider_that_does_not_match_selected_agent_route(self):
        from unittest.mock import AsyncMock
        with patch("smoke_test.providers.verify_provider_key",new=AsyncMock()) as verifier:
            response=self.client.post("/api/providers/verify",json={"agent":"inspect","provider":"gemini","api_key":"mismatched-provider-key"})
        self.assertEqual(response.status_code,409)
        verifier.assert_not_awaited()
        self.assertNotIn("mismatched-provider-key",response.text)


    def test_verification_rejects_mismatched_provider_adapter_result_without_storage(self):
        from unittest.mock import AsyncMock
        class MemoryKeyring:
            values={}
            def set_password(self,service,user,value): self.values[(service,user)]=value
            def get_password(self,service,user): return self.values.get((service,user))
            def delete_password(self,service,user): self.values.pop((service,user),None)
        memory=MemoryKeyring()
        routes=self.client.get("/api/settings").json()["agent_routes"]
        routes["inspect"]["primary"]["provider"]="openrouter"
        self.client.put("/api/settings",json={"agent_routes":routes})
        with patch("smoke_test.main.keyring_module",return_value=memory), patch("smoke_test.providers.verify_provider_key",new=AsyncMock(return_value={"ok":True,"provider":"gemini","model_count":4,"models":[],"message":"wrong adapter"})):
            response=self.client.post("/api/providers/verify",json={"agent":"inspect","provider":"openrouter","api_key":"provider-binding-key"})
        self.assertEqual(response.status_code,502)
        self.assertEqual(memory.values,{})
        self.assertNotIn("provider-binding-key",response.text)

    def test_auto_save_preserves_other_existing_agent_credentials(self):
        from unittest.mock import AsyncMock
        class MemoryKeyring:
            values={("smoke-test","repair:nvidia"):"existing-repair-key-123",("smoke-test-verification","repair:nvidia"):"verified"}
            def set_password(self,service,user,value): self.values[(service,user)]=value
            def get_password(self,service,user): return self.values.get((service,user))
            def delete_password(self,service,user): self.values.pop((service,user),None)
        memory=MemoryKeyring()
        routes=self.client.get("/api/settings").json()["agent_routes"]
        routes["inspect"]["primary"]["provider"]="openrouter"
        self.client.put("/api/settings",json={"agent_routes":routes})
        with patch("smoke_test.main.keyring_module",return_value=memory), patch("smoke_test.providers.verify_provider_key",new=AsyncMock(return_value={"ok":True,"provider":"openrouter","model_count":1,"models":["test/model"],"message":"verified"})):
            response=self.client.post("/api/providers/verify",json={"agent":"inspect","provider":"openrouter","api_key":"new-inspection-key-123"})
        self.assertEqual(response.status_code,200)
        self.assertEqual(memory.values[("smoke-test","repair:nvidia")],"existing-repair-key-123")
        self.assertEqual(memory.values[("smoke-test-verification","repair:nvidia")],"verified")
        self.assertNotIn("existing-repair-key-123",response.text)
        self.assertNotIn("new-inspection-key-123",response.text)

    def test_single_model_mode_reuses_inspect_route_for_three_roles(self):
        routes={"inspect":{"primary":{"provider":"openrouter","model":"unit/shared-model"},"backups":[]},"repair":{"primary":{"provider":"nvidia","model":"unit/unused"},"backups":[]},"verify":{"primary":{"provider":"gemini","model":"unit/unused"},"backups":[]}}
        response=self.client.put("/api/settings",json={"agent_routes":routes,"agent_mode":"single"})
        self.assertEqual(response.status_code,200)
        body=response.json()
        self.assertEqual(body["agent_mode"],"single")
        self.assertEqual(body["agent_routes"]["inspect"]["primary"]["model"],"unit/shared-model")
        self.assertEqual(body["agent_routes"]["repair"]["primary"]["model"],"unit/unused")
        from smoke_test.main import get_effective_agent_routes
        effective=get_effective_agent_routes()
        for role in ("inspect","repair","verify"):
            self.assertEqual(effective[role]["primary"]["model"],"unit/shared-model")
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

    def test_laya_is_mandatory_for_autonomous_url_runs(self):
        from smoke_test.orchestrator import laya_status
        with patch("smoke_test.orchestrator.laya_status", return_value={"enabled":False,"reason":"decision endpoint unavailable"}):
            response=self.client.post("/api/runs",json={"input_type":"url","target":"https://example.com","mode":"visual"})
        self.assertEqual(response.status_code,503)
        self.assertIn("Laya is mandatory",response.json()["detail"])

    def test_laya_must_authorize_run_start(self):
        from unittest.mock import AsyncMock
        with patch("smoke_test.main.validate_public_url", new=AsyncMock(return_value=None)), patch("smoke_test.main.agent_route_ready", return_value=True), patch("smoke_test.orchestrator.laya_status", new=AsyncMock(return_value={"enabled":True,"reason":"ok"})), patch("smoke_test.orchestrator.request_decision", new=AsyncMock(return_value={"response":{"action":"stop","reason":"hold"}})):
            response=self.client.post("/api/runs",json={"input_type":"url","target":"https://example.com","mode":"visual"})
        self.assertEqual(response.status_code,409)
        self.assertIn("Laya did not authorize",response.json()["detail"])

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
        with patch("smoke_test.orchestrator.request_decision", return_value={"response":{"action":"proceed","reason":"test gate"}}):
            response=self.client.post("/api/agents/inspect/invoke",json={"messages":[{"role":"user","content":"test"}]})
        self.assertEqual(response.status_code,502)
        self.assertIn("No configured provider",response.json()["detail"])


    def test_agent_tool_verification_records_non_secret_capability(self):
        from unittest.mock import AsyncMock
        routes=self.client.get("/api/settings").json()["agent_routes"]
        routes["inspect"]["primary"]={"provider":"nvidia","model":"unit/tool-capable-model"}
        self.client.put("/api/settings",json={"agent_routes":routes})
        tool_call={"id":"call-1","type":"function","function":{"name":"set_agent_plan","arguments":"{}"}}
        with patch("smoke_test.main.get_key",return_value="internal-test-secret"), patch("smoke_test.providers.invoke_agent",new=AsyncMock(return_value={"tool_calls":[tool_call],"provider":"nvidia","model":"unit/tool-capable-model","usage":{"input_tokens":1,"output_tokens":1}})):
            response=self.client.post("/api/agents/inspect/verify-tools")
        self.assertEqual(response.status_code,200)
        self.assertTrue(response.json()["tool_calling"])
        settings=self.client.get("/api/settings").json()
        capability=settings["agent_capabilities"]["inspect"]
        self.assertEqual(capability["model"],"unit/tool-capable-model")
        self.assertTrue(capability["tool_calling"])
        self.assertNotIn("internal-test-secret",json.dumps(settings))

    def test_preflight_requires_tool_calling_capability_for_each_agent(self):
        from unittest.mock import AsyncMock
        routes={role:{"primary":{"provider":"nvidia","model":"unit/tool-capable-model"},"backups":[]} for role in ("inspect","repair","verify")}
        self.client.put("/api/settings",json={"agent_routes":routes,"agent_mode":"multi"})
        with patch("smoke_test.main.get_key",return_value="present"), patch("smoke_test.main.keyring_module",return_value=None), patch("smoke_test.orchestrator.laya_status",new=AsyncMock(return_value={"enabled":True,"reason":"ready"})):
            before=self.client.get("/api/settings/preflight").json()
            self.assertFalse(before["ready"])
            self.assertTrue(before["agents"]["inspect"]["tool_call_needs_check"])
            with connect() as db:
                capabilities={role:{"tool_calling":True,"provider":"nvidia","model":"unit/tool-capable-model"} for role in ("inspect","repair","verify")}
                db.execute("INSERT INTO settings(key,value_json) VALUES('agent_capabilities',?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json",(json.dumps(capabilities),))
            after=self.client.get("/api/settings/preflight").json()
        self.assertTrue(after["ready"])
        self.assertTrue(all(x["tool_call_ready"] for x in after["agents"].values()))

    def test_route_update_allows_unconfigured_agents_while_setting_up_routes(self):
        routes=self.client.get("/api/settings").json()["agent_routes"]
        routes["inspect"]["primary"]["model"]=""
        response=self.client.put("/api/settings",json={"agent_routes":routes})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()["agent_routes"]["inspect"]["primary"]["model"],"")


    def test_custom_provider_configuration_is_saved_without_secrets(self):
        routes=self.client.get("/api/settings").json()["agent_routes"]
        config={"name":"Local Compatible API","base_url":"https://provider.example/v1","models_url":"","auth_header":"Authorization","auth_prefix":"Bearer"}
        response=self.client.put("/api/settings",json={"agent_routes":routes,"agent_mode":"multi","custom_provider":config})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()["custom_provider"]["name"],"Local Compatible API")
        self.assertNotIn("api_key",response.json()["custom_provider"])

    def test_route_update_persists_per_agent_provider_chains(self):
        routes={
          "inspect":{"primary":{"provider":"openrouter","model":"unit/inspection-model"},"backups":[{"provider":"nvidia","model":"unit/backup-model"}]},
          "repair":{"primary":{"provider":"nvidia","model":"unit/repair-model"},"backups":[]},
          "verify":{"primary":{"provider":"gemini","model":"unit/verification-model"},"backups":[]}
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
        with patch("smoke_test.main.require_autonomy") as gate, patch("smoke_test.main.schedule_source_project"):
            gate.return_value=None
            response=self.client.post("/api/uploads",data={"input_type":"project"},files={"file":("demo.zip",archive.getvalue(),"application/zip")})
        self.assertEqual(response.status_code,200)
        body=response.json()
        self.assertEqual(body["status"],"queued")
        self.assertEqual(body["report"]["workflow"]["kind"],"source_repair")
        self.assertEqual(body["report"]["files_extracted"],1)
        run_id=body["id"]
        with connect() as db:
            db.execute("DELETE FROM run_events WHERE run_id=?",(run_id,));db.execute("DELETE FROM runs WHERE id=?",(run_id,))
        import shutil;shutil.rmtree(WORKSPACES/run_id,ignore_errors=True)

    def test_rejects_zip_path_traversal(self):
        archive=io.BytesIO()
        with zipfile.ZipFile(archive,"w") as z:
            z.writestr("../outside.txt","bad")
        with patch("smoke_test.main.require_autonomy") as gate:
            gate.return_value=None
            response=self.client.post("/api/uploads",data={"input_type":"project"},files={"file":("unsafe.zip",archive.getvalue(),"application/zip")})
        self.assertEqual(response.status_code,422)

    def test_rejects_windows_zip_path_traversal(self):
        archive=io.BytesIO()
        with zipfile.ZipFile(archive,"w") as z:
            z.writestr("..\\outside.txt","bad")
        with patch("smoke_test.main.require_autonomy") as gate:
            gate.return_value=None
            response=self.client.post("/api/uploads",data={"input_type":"project"},files={"file":("windows-unsafe.zip",archive.getvalue(),"application/zip")})
        self.assertEqual(response.status_code,422)

    def test_rejects_cross_site_mutations_and_unknown_hosts(self):
        cross_site=self.client.post("/api/uploads",data={"input_type":"apk"},headers={"Origin":"https://evil.example"},files={"file":("sample.apk",b"x","application/vnd.android.package-archive")})
        self.assertEqual(cross_site.status_code,403)
        unknown_host=self.client.get("/api/health",headers={"Host":"rebind.evil.example"})
        self.assertIn(unknown_host.status_code,(400,421,403))

    def test_custom_provider_requires_https_and_blocks_private_targets(self):
        routes=self.client.get("/api/settings").json()["agent_routes"]
        for base in ("http://provider.example/v1","https://127.0.0.1/v1","https://169.254.169.254/latest"):
            response=self.client.put("/api/settings",json={"agent_routes":routes,"custom_provider":{"name":"Unsafe","base_url":base}})
            self.assertEqual(response.status_code,422,base)

    def test_stored_reports_redact_credential_shapes(self):
        from smoke_test.redaction import redact_json_text
        payload=json.dumps({"note":"Authorization: Bearer abcdefghijklmnop123456","key":"sk-abcdefgh12345678","token_field":"token=supersecretvalue123"})
        cleaned=redact_json_text(payload)
        for secret in ("abcdefghijklmnop123456","sk-abcdefgh12345678","supersecretvalue123"):
            self.assertNotIn(secret,cleaned)
        self.assertIn("[REDACTED]",cleaned)

if __name__=="__main__":
    unittest.main()
