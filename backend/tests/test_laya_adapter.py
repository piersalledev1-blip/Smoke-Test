import json
import unittest
import httpx
from unittest.mock import AsyncMock, patch
from smoke_test import orchestrator

class LayaAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_status_requires_a_successful_systemone_decision_probe(self):
        with patch.object(orchestrator, "_model_inventory", new=AsyncMock(return_value=(True,"laya:latest","http://127.0.0.1:11434/v1/systemone",""))), patch.object(orchestrator, "_call_laya", new=AsyncMock(side_effect=orchestrator.LayaUnavailable("endpoint rejected"))):
            status=await orchestrator.laya_status()
        self.assertTrue(status["model_available"])
        self.assertFalse(status["decision_ready"])
        self.assertFalse(status["enabled"])

    async def test_status_is_ready_only_after_expected_health_action(self):
        with patch.object(orchestrator, "_model_inventory", new=AsyncMock(return_value=(True,"laya:latest","http://127.0.0.1:11434/v1/systemone",""))), patch.object(orchestrator, "_call_laya", new=AsyncMock(return_value={"action":"ready","reason":"ok","confidence":0.9})):
            status=await orchestrator.laya_status()
        self.assertTrue(status["enabled"])
        self.assertTrue(status["decision_ready"])

    async def test_systemone_uses_json_typed_choice_contract_and_maps_response(self):
        captured={}
        response=httpx.Response(200,json={"model":"laya:latest","answers":{"action":{"type":"choice","choice":"proceed","probabilities":{"proceed":0.91,"stop":0.09},"confidence":0.82}},"usage":{"input_tokens":40,"output_tokens":0}})
        def handler(request):
            captured["content_type"]=request.headers.get("content-type")
            captured["payload"]=json.loads(request.content)
            return response
        transport=httpx.MockTransport(handler)
        state=json.dumps({"stage":"handoff","allowed_actions":["proceed","stop"],"rule":"Authorize the named agent only."})
        result=await orchestrator._call_laya("http://laya.test/v1/systemone",state,"Choose proceed or stop.",transport)
        self.assertEqual(captured["content_type"],"application/json")
        self.assertEqual(captured["payload"]["model"],"laya:latest")
        self.assertEqual(captured["payload"]["state"],state)
        self.assertEqual(captured["payload"]["questions"]["action"]["type"],"choice")
        self.assertEqual(set(captured["payload"]["questions"]["action"]["criteria"]),{"proceed","stop"})
        self.assertEqual(result["action"],"proceed")
        self.assertAlmostEqual(result["confidence"],0.82)
        self.assertIn("typed choices",result["reason"])

    async def test_systemone_rejects_action_outside_allowed_choices(self):
        response=httpx.Response(200,json={"answers":{"action":{"type":"choice","choice":"delete_everything","probabilities":{"delete_everything":0.99}}}})
        transport=httpx.MockTransport(lambda request:response)
        state=json.dumps({"allowed_actions":["proceed","stop"]})
        with self.assertRaises(orchestrator.LayaUnavailable):
            await orchestrator._call_laya("http://laya.test/v1/systemone",state,"Choose.",transport)

    async def test_systemone_rejects_malformed_or_missing_answer(self):
        state=json.dumps({"allowed_actions":["proceed","stop"]})
        for body in ({"unexpected":True},{"answers":{"action":{"choice":"proceed"}}}):
            transport=httpx.MockTransport(lambda request, body=body:httpx.Response(200,json=body))
            with self.assertRaises(orchestrator.LayaUnavailable):
                await orchestrator._call_laya("http://laya.test/v1/systemone",state,"Choose.",transport)

    async def test_systemone_rejects_http_error_and_non_json(self):
        state=json.dumps({"allowed_actions":["proceed","stop"]})
        for response in (httpx.Response(400,json={"error":"bad request"}),httpx.Response(200,text="not-json")):
            transport=httpx.MockTransport(lambda request, response=response:response)
            with self.assertRaises(orchestrator.LayaUnavailable):
                await orchestrator._call_laya("http://laya.test/v1/systemone",state,"Choose.",transport)

    async def test_decision_state_requires_allowed_actions(self):
        with self.assertRaises(orchestrator.LayaUnavailable):
            await orchestrator._call_laya("http://laya.test/v1/systemone","{}","Choose.",httpx.MockTransport(lambda request:httpx.Response(200,json={})))

    async def test_request_decision_uses_laya_systemone_endpoint(self):
        state=json.dumps({"allowed_actions":["proceed","stop"]})
        with patch.object(orchestrator, "_model_inventory", new=AsyncMock(return_value=(True,"laya:latest","http://127.0.0.1:11434/v1/systemone",""))), patch.object(orchestrator, "_call_laya", new=AsyncMock(return_value={"action":"proceed","reason":"approved","confidence":0.9})) as call:
            result=await orchestrator.request_decision(state, "Choose proceed or stop.")
        self.assertEqual(result["response"]["action"],"proceed")
        call.assert_awaited_once_with("http://127.0.0.1:11434/v1/systemone",state,"Choose proceed or stop.")

if __name__ == "__main__":
    unittest.main()
