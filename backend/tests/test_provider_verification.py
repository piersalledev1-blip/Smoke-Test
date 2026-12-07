import unittest
import httpx
from smoke_test.providers import ProviderFailure, verify_provider_key

class ProviderVerificationTests(unittest.IsolatedAsyncioTestCase):
    async def test_openrouter_authenticates_key_before_counting_models(self):
        calls=[]
        def handler(request):
            calls.append(request.url.path)
            if request.url.path.endswith("/key"):
                return httpx.Response(200,json={"data":{"label":"masked-key","usage":0,"is_free_tier":True}})
            return httpx.Response(200,json={"data":[{"id":"a"},{"id":"b"},{"id":"c"}]})
        transport=httpx.MockTransport(handler)
        result=await verify_provider_key("openrouter","test-key-123",transport)
        self.assertTrue(result["ok"])
        self.assertEqual(result["model_count"],3)
        self.assertEqual(result["models"],["a","b","c"])
        self.assertEqual(calls,["/api/v1/key","/api/v1/models"])

    async def test_openrouter_invalid_key_never_fetches_public_model_catalogue(self):
        calls=[]
        def handler(request):
            calls.append(request.url.path)
            return httpx.Response(401,json={"error":{"message":"unauthorized"}})
        with self.assertRaises(ProviderFailure):
            await verify_provider_key("openrouter","invalid-key-123",httpx.MockTransport(handler))
        self.assertEqual(calls,["/api/v1/key"])

    async def test_nvidia_model_list_count(self):
        transport=httpx.MockTransport(lambda request:httpx.Response(200,json={"data":[{"id":"nv/a"}]}))
        result=await verify_provider_key("nvidia","test-key-123",transport)
        self.assertEqual(result["model_count"],1)

    async def test_gemini_model_list_count(self):
        transport=httpx.MockTransport(lambda request:httpx.Response(200,json={"models":[{"name":"models/gemini-a"},{"name":"models/gemini-b"}]}))
        result=await verify_provider_key("gemini","test-key-123",transport)
        self.assertEqual(result["model_count"],2)
        self.assertEqual(result["models"],["gemini-a","gemini-b"])

    async def test_gemini_counts_models_across_pages(self):
        def handler(request):
            if request.url.params.get("pageToken") == "next":
                return httpx.Response(200,json={"models":[{"name":"models/model-c"}]})
            return httpx.Response(200,json={"models":[{"name":"models/model-a"},{"name":"models/model-b"}],"nextPageToken":"next"})
        result=await verify_provider_key("gemini","test-key-123",httpx.MockTransport(handler))
        self.assertEqual(result["model_count"],3)
        self.assertEqual(result["models"],["model-a","model-b","model-c"])

    async def test_invalid_key_is_rejected_without_echo(self):
        transport=httpx.MockTransport(lambda request:httpx.Response(401,json={"error":{"message":"invalid"}}))
        with self.assertRaises(ProviderFailure) as caught:
            await verify_provider_key("openrouter","secret-invalid-key",transport)
        self.assertIn("rejected",str(caught.exception))
        self.assertNotIn("secret-invalid-key",str(caught.exception))

    async def test_malformed_catalogue_is_rejected(self):
        transport=httpx.MockTransport(lambda request:httpx.Response(200,json={"unexpected":[]}))
        with self.assertRaises(ProviderFailure):
            await verify_provider_key("nvidia","test-key-123",transport)

    async def test_unreadable_json_is_rejected(self):
        transport=httpx.MockTransport(lambda request:httpx.Response(200,text="not-json"))
        with self.assertRaises(ProviderFailure):
            await verify_provider_key("gemini","test-key-123",transport)

    async def test_timeout_is_sanitized(self):
        def handler(request):
            raise httpx.ReadTimeout("secret-should-not-appear")
        transport=httpx.MockTransport(handler)
        with self.assertRaises(ProviderFailure) as caught:
            await verify_provider_key("openrouter","test-key-123",transport)
        self.assertIn("timed out",str(caught.exception))
        self.assertNotIn("secret-should-not-appear",str(caught.exception))

    async def test_network_failure_is_sanitized(self):
        def handler(request):
            raise httpx.ConnectError("connection refused")
        transport=httpx.MockTransport(handler)
        with self.assertRaises(ProviderFailure) as caught:
            await verify_provider_key("nvidia","test-key-123",transport)
        self.assertIn("Could not reach the provider",str(caught.exception))
        self.assertNotIn("test-key-123",str(caught.exception))

    async def test_legacy_key_is_not_used_until_verified(self):
        from unittest.mock import patch
        from smoke_test.providers import read_secret
        class MemoryKeyring:
            priority=1
            values={("smoke-test","inspect:openrouter"):"legacy-unverified-key"}
            def get_password(self,service,user): return self.values.get((service,user))
        memory=MemoryKeyring()
        with patch("smoke_test.providers.keyring.get_keyring",return_value=memory), patch("smoke_test.providers.keyring.get_password",side_effect=memory.get_password):
            self.assertIsNone(read_secret("openrouter","inspect"))
            memory.values[("smoke-test-verification","inspect:openrouter")]= "verified"
            self.assertEqual(read_secret("openrouter","inspect"),"legacy-unverified-key")

    async def test_provider_specific_auth_headers(self):
        seen={}
        def openrouter(request):
            seen[request.url.path]=request.headers.get("Authorization")
            if request.url.path.endswith("/key"):
                return httpx.Response(200,json={"data":{"label":"masked","usage":0}})
            return httpx.Response(200,json={"data":[]})
        await verify_provider_key("openrouter","auth-token-123",httpx.MockTransport(openrouter))
        self.assertEqual(seen["/api/v1/key"],"Bearer auth-token-123")
        self.assertEqual(seen["/api/v1/models"],"Bearer auth-token-123")
        def gemini(request):
            seen["gemini"]=request.headers.get("x-goog-api-key")
            return httpx.Response(200,json={"models":[]})
        await verify_provider_key("gemini","gemini-token-123",httpx.MockTransport(gemini))
        self.assertEqual(seen["gemini"],"gemini-token-123")

    async def test_custom_openai_compatible_provider_discovers_models(self):
        seen={}
        def handler(request):
            seen["url"]=str(request.url)
            seen["authorization"]=request.headers.get("X-API-Key")
            return httpx.Response(200,json={"data":[{"id":"custom-fast"},{"id":"custom-smart"}]})
        cfg={"name":"Private AI","base_url":"https://ai.example/v1","models_url":"https://ai.example/v1/models","auth_header":"X-API-Key","auth_prefix":""}
        result=await verify_provider_key("custom","custom-secret-123",httpx.MockTransport(handler),cfg)
        self.assertEqual(result["model_count"],2)
        self.assertEqual(result["models"],["custom-fast","custom-smart"])
        self.assertEqual(seen["authorization"],"custom-secret-123")

    async def test_custom_provider_rejects_invalid_model_catalogue(self):
        cfg={"name":"Custom","base_url":"https://ai.example/v1"}
        transport=httpx.MockTransport(lambda request:httpx.Response(200,json={"models":[]}))
        with self.assertRaises(ProviderFailure) as caught:
            await verify_provider_key("custom","custom-secret-123",transport,cfg)
        self.assertIn("OpenAI-compatible",str(caught.exception))

    async def test_provider_rate_limit_is_reported_clearly(self):
        transport=httpx.MockTransport(lambda request:httpx.Response(429,json={"error":"rate limited"}))
        with self.assertRaises(ProviderFailure) as caught:
            await verify_provider_key("nvidia","test-key-123",transport)
        self.assertIn("rate limit",str(caught.exception).lower())

    async def test_provider_forbidden_is_distinct_from_invalid_key(self):
        transport=httpx.MockTransport(lambda request:httpx.Response(403,json={"error":"forbidden"}))
        with self.assertRaises(ProviderFailure) as caught:
            await verify_provider_key("nvidia","test-key-123",transport)
        self.assertIn("permission",str(caught.exception).lower())

if __name__=="__main__":
    unittest.main()
