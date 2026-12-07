import json
import unittest
from unittest.mock import patch
import httpx

from smoke_test.providers import call_provider


class AgentToolAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def _call_with_transport(self, provider, transport, **kwargs):
        original=httpx.AsyncClient
        with patch('smoke_test.providers.read_secret',return_value='private-test-token'), patch('smoke_test.providers.httpx.AsyncClient',side_effect=lambda **options: original(transport=transport,**options)):
            return await call_provider(provider,'test-model',[{'role':'user','content':'inspect'}],200,'inspect',**kwargs)

    async def test_openai_compatible_provider_sends_required_tools_and_parses_calls(self):
        seen={}
        def handler(request):
            seen['body']=json.loads(request.content)
            return httpx.Response(200,json={'choices':[{'message':{'content':None,'tool_calls':[{'id':'call-1','type':'function','function':{'name':'get_task_context','arguments':'{}'}}]}}],'usage':{'prompt_tokens':12,'completion_tokens':4}})
        tools=[{'type':'function','function':{'name':'get_task_context','description':'read state','parameters':{'type':'object','properties':{}}}}]
        result=await self._call_with_transport('nvidia',httpx.MockTransport(handler),tools=tools,tool_choice='required')
        self.assertEqual(seen['body']['tool_choice'],'required')
        self.assertEqual(seen['body']['tools'],tools)
        self.assertEqual(result['tool_calls'][0]['function']['name'],'get_task_context')
        self.assertEqual(result['usage']['input_tokens'],12)

    async def test_gemini_function_call_uses_native_function_declarations(self):
        seen={}
        def handler(request):
            seen['body']=json.loads(request.content)
            return httpx.Response(200,json={'candidates':[{'content':{'parts':[{'functionCall':{'name':'get_task_context','args':{}}}]}}],'usageMetadata':{'promptTokenCount':10,'candidatesTokenCount':3}})
        tools=[{'type':'function','function':{'name':'get_task_context','description':'read state','parameters':{'type':'object','properties':{},'additionalProperties':False}}}]
        result=await self._call_with_transport('gemini',httpx.MockTransport(handler),tools=tools,tool_choice='required')
        self.assertEqual(seen['body']['tools'][0]['functionDeclarations'][0]['name'],'get_task_context')
        self.assertEqual(seen['body']['toolConfig']['functionCallingConfig']['mode'],'ANY')
        self.assertEqual(result['tool_calls'][0]['function']['name'],'get_task_context')

    async def test_provider_error_body_cannot_echo_secret(self):
        def handler(request):
            return httpx.Response(400,text='rejected private-test-token')
        with self.assertRaises(Exception) as caught:
            await self._call_with_transport('nvidia',httpx.MockTransport(handler),tools=[{'type':'function','function':{'name':'get_task_context','parameters':{'type':'object','properties':{}}}}],tool_choice='required')
        self.assertNotIn('private-test-token',str(caught.exception))


if __name__=='__main__':
    unittest.main()
