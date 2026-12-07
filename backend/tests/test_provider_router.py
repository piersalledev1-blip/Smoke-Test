import asyncio, unittest
from unittest.mock import patch
from smoke_test.providers import ProviderFailure, invoke_agent

class ProviderRouterTests(unittest.TestCase):
    def test_uses_ordered_backup_after_primary_failure(self):
        async def fake_call(provider, model, messages, max_tokens, agent):
            if provider == "openrouter":
                raise ProviderFailure(provider, "simulated rate limit", True)
            return {"text":"verified","provider":provider,"model":model,"usage":{"input_tokens":10,"output_tokens":4}}
        routes={"inspect":{"primary":{"provider":"openrouter","model":"primary-model"},"backups":[{"provider":"nvidia","model":"backup-model"}]}}
        with patch("smoke_test.providers.call_provider", side_effect=fake_call):
            result=asyncio.run(invoke_agent("inspect",[{"role":"user","content":"test"}],routes,120))
        self.assertEqual(result["provider"],"nvidia")
        self.assertEqual(result["fallbacks_used"],1)
        self.assertEqual(result["attempts"][0]["status"],"failed")
        self.assertEqual(result["usage"]["output_tokens"],4)

    def test_uses_different_provider_backup_after_non_retryable_primary_failure(self):
        async def fake_call(provider, model, messages, max_tokens, agent):
            if provider == "openrouter":
                raise ProviderFailure(provider, "simulated rejected key", False)
            return {"text":"backup", "provider":provider, "model":model, "usage":{}}
        routes={"inspect":{"primary":{"provider":"openrouter","model":"primary-model"},"backups":[{"provider":"nvidia","model":"backup-model"}]}}
        with patch("smoke_test.providers.call_provider", side_effect=fake_call):
            result=asyncio.run(invoke_agent("inspect",[{"role":"user","content":"test"}],routes,120))
        self.assertEqual(result["provider"],"nvidia")
        self.assertEqual(result["attempts"][0]["retryable"],False)

    def test_failure_retains_attempted_provider_and_model_chain(self):
        async def fail(provider, model, messages, max_tokens, agent):
            raise ProviderFailure(provider,"simulated outage",True)
        routes={"inspect":{"primary":{"provider":"openrouter","model":"primary-model"},"backups":[{"provider":"nvidia","model":"backup-model"}]}}
        with patch("smoke_test.providers.call_provider",side_effect=fail):
            with self.assertRaises(ProviderFailure) as raised:
                asyncio.run(invoke_agent("inspect",[{"role":"user","content":"test"}],routes,120))
        self.assertEqual(raised.exception.attempts[-1]["provider"],"nvidia")
        self.assertEqual(raised.exception.attempts[-1]["model"],"backup-model")

    def test_fails_closed_when_no_route_is_configured(self):
        with self.assertRaises(ProviderFailure):
            asyncio.run(invoke_agent("inspect",[{"role":"user","content":"test"}],{}))

if __name__=="__main__":
    unittest.main()
