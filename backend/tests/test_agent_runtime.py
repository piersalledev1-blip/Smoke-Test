try:
    import testenv  # noqa: F401  (isolates the suite from the live data directory)
except ModuleNotFoundError:  # ``python -m unittest tests.<module>``
    from . import testenv  # noqa: F401
import json
import unittest
from unittest.mock import AsyncMock, patch

from smoke_test.agent_runtime import AgentTools, MAX_TOOL_OUTPUT, _bounded_json, _json, run_agent, tool_definitions
from smoke_test.providers import ProviderFailure


def call(name, args=None, ident='1'):
    return {'id':ident,'type':'function','function':{'name':name,'arguments':json.dumps(args or {})}}


def response(tool_calls=None, text='', provider='nvidia'):
    return {'tool_calls':tool_calls or [],'text':text,'provider':provider,'model':'agent-model','usage':{}}


def plan_response(role='inspect'):
    return response([call('set_agent_plan',{'objective':role+' task','steps':['Read the task and evidence','Complete the assigned work']})])


class AgentToolPermissionTests(unittest.TestCase):
    def test_each_agent_has_a_distinct_toolset(self):
        names={role:{x['function']['name'] for x in tool_definitions(role)} for role in ('inspect','repair','verify')}
        self.assertIn('browser_probe',names['inspect'])
        self.assertIn('laya_checkpoint',names['inspect'])
        self.assertNotIn('laya_checkpoint',names['repair'])
        self.assertIn('record_candidate_finding',names['inspect'])
        self.assertIn('propose_file_change',names['repair'])
        self.assertIn('record_patch_review',names['verify'])
        self.assertNotIn('propose_file_change',names['inspect'])
        self.assertNotIn('record_patch_review',names['repair'])

    def test_repair_agent_can_only_propose_changes_to_existing_copied_files(self):
        tools=AgentTools('repair',{'files':[{'path':'index.html','content':'<main>old</main>'}]})
        tools.execute('set_agent_plan',{'objective':'Fix issue safely','steps':['Inspect source','Propose minimal change']})
        bad=tools.execute('propose_file_change',{'path':'../secret.css','content':'x','reason':'r','issue_title':'issue'})
        self.assertFalse(bad['accepted'])
        good=tools.execute('propose_file_change',{'path':'index.html','content':'<main>new</main>','reason':'Fix issue','issue_title':'Overflow'})
        self.assertTrue(good['accepted'])
        self.assertIn('awaiting_independent_review',good['status'])
        self.assertEqual(tools.source['index.html'],'<main>old</main>')

    def test_inspect_candidate_accepts_unique_source_basename(self):
        tools=AgentTools('inspect',{'files':[{'path':'assets/styles.css','content':'body{}'}]})
        tools.execute('set_agent_plan',{'objective':'Inspect evidence','steps':['Read source','Record candidate']})
        result=tools.execute('record_candidate_finding',{'title':'Responsive overflow','severity':'high','area':'UI','file_path':'styles.css','reproduction_steps':['Resize to 320px'],'expected':'No horizontal scrolling','actual':'The page overflows','evidence':'The rendered document is wider than the viewport','confidence':0.9})
        self.assertTrue(result['accepted'])
        self.assertEqual(tools.candidates[0]['file_path'],'assets/styles.css')

    def test_inspect_tool_rejects_findings_without_reproduction_evidence(self):
        tools=AgentTools('inspect',{})
        tools.execute('set_agent_plan',{'objective':'Inspect evidence','steps':['Read evidence','Validate issues']})
        result=tools.execute('record_candidate_finding',{'title':'Broken','severity':'high','area':'UI','reproduction_steps':[],'expected':'works','actual':'fails','evidence':'observed','confidence':0.9})
        self.assertFalse(result['accepted'])

    def test_verify_tool_rejects_approval_without_issue_mapping(self):
        tools=AgentTools('verify',{'findings':[{'title':'Mobile overflow'}],'changes':[{'path':'style.css'}]})
        tools.execute('set_agent_plan',{'objective':'Review patch independently','steps':['Inspect diff','Map issue coverage']})
        result=tools.execute('record_patch_review',{'approved':True,'reason':'Looks good','issue_coverage':[],'regression_checks':['mobile']})
        self.assertFalse(result['approved'])

    def test_verify_tool_accepts_complete_issue_to_patch_mapping(self):
        tools=AgentTools('verify',{'findings':[{'title':'Mobile overflow'}],'changes':[{'path':'style.css'}]})
        tools.execute('set_agent_plan',{'objective':'Review patch independently','steps':['Inspect diff','Map issue coverage']})
        result=tools.execute('record_patch_review',{'approved':True,'reason':'Patch addresses width constraint','issue_coverage':[{'issue_title':'Mobile overflow','change_path':'style.css','resolution_rationale':'Constrained content width'}],'regression_checks':['mobile viewport']})
        self.assertTrue(result['approved'])


class BoundedJsonTests(unittest.IsolatedAsyncioTestCase):
    def test_large_tool_result_remains_valid_json_within_budget(self):
        encoded = _json({"report": {"evidence": "x" * 105917}})
        self.assertLessEqual(len(encoded), MAX_TOOL_OUTPUT)
        decoded = json.loads(encoded)
        self.assertIsInstance(decoded["report"]["evidence"], str)
        self.assertIn("truncated", decoded["report"]["evidence"])

    async def test_large_initial_payload_is_compacted_without_invalid_json(self):
        payload = {"stage": "test", "files": [{"path": f"file-{i}.css", "content": "x" * 30000} for i in range(8)]}
        with patch("smoke_test.providers.invoke_agent", new=AsyncMock(side_effect=[plan_response(), response([call("get_task_context", ident="2")]), response(text='{"summary":"ok","issues":[]}')])) as invoke:
            await run_agent("inspect", "Inspect evidence", payload, {"inspect": {}}, 100)
        first_user_message = invoke.await_args_list[0].args[1][1]["content"]
        self.assertLessEqual(len(first_user_message), 150000)
        decoded = json.loads(first_user_message)
        self.assertEqual(decoded["stage"], payload["stage"])
        self.assertEqual(len(decoded["files"]), 8)


class AgentLoopTests(unittest.IsolatedAsyncioTestCase):
    async def test_agent_plans_then_uses_tools_and_observes_results(self):
        plan=plan_response()
        context=response([call('get_task_context',ident='2')])
        final=response(text='{"summary":"inspected","tests_performed":["context read"],"issues":[],"unverified":[]}')
        with patch('smoke_test.providers.invoke_agent',new=AsyncMock(side_effect=[plan,context,final])) as invoke:
            result=await run_agent('inspect','Inspect evidence',{'stage':'test','files':[]},{'inspect':{}},100)
        self.assertEqual(result['result']['summary'],'inspected')
        self.assertEqual(result['steps'],2)
        self.assertEqual(result['plan']['objective'],'inspect task')
        self.assertEqual(invoke.await_args_list[0].kwargs['tool_choice'],'required')
        self.assertEqual([x['function']['name'] for x in invoke.await_args_list[0].kwargs['tools']],['set_agent_plan'])
        self.assertEqual(invoke.await_args_list[1].kwargs['tool_choice'],'auto')

    async def test_invalid_final_json_preserves_candidates_as_unconfirmed(self):
        candidate={'title':'Responsive overflow','severity':'high','area':'UI','file_path':'styles.css','reproduction_steps':['Resize to 320px'],'expected':'No horizontal scrolling','actual':'The page overflows','evidence':'The rendered document is wider than the viewport','confidence':0.9}
        plan=plan_response()
        record=response([call('record_candidate_finding',candidate,ident='2')])
        malformed=response(text=r'{"summary":"bad\q"}')
        with patch('smoke_test.providers.invoke_agent',new=AsyncMock(side_effect=[plan,record,malformed,malformed])):
            result=await run_agent('inspect','Inspect evidence',{'files':[{'path':'assets/styles.css','content':'body{}'}]}, {'inspect':{}},100)
        self.assertEqual(result['result']['inspection_status'],'needs_human')
        self.assertEqual(result['result']['issues'],[])
        self.assertEqual(len(result['result']['candidate_issues']),1)
        self.assertEqual(result['result']['candidate_issues'][0]['file_path'],'assets/styles.css')

    async def test_empty_final_response_preserves_unconfirmed_candidates(self):
        candidate={'title':'Responsive overflow','severity':'high','area':'UI','reproduction_steps':['Resize to 320px'],'expected':'No horizontal scrolling','actual':'The page overflows','evidence':'The rendered document is wider than the viewport','confidence':0.9}
        with patch('smoke_test.providers.invoke_agent',new=AsyncMock(side_effect=[plan_response(),response([call('record_candidate_finding',candidate,ident='2')]),response(text=None),response(text='{\"summary\":\"recovered\",\"issues\":[]}')])) as invoke:
            result=await run_agent('inspect','Inspect evidence',{'files':[]},{'inspect':{}},100)
        self.assertEqual(result['result']['summary'],'recovered')
        self.assertEqual(len(result['result']['issues']),1)
        recovery_messages=invoke.await_args_list[3].args[1]
        self.assertEqual(len(recovery_messages),2)
        self.assertIn('candidate_issues',recovery_messages[1]['content'])
        self.assertIsNone(invoke.await_args_list[3].kwargs['tools'])

    async def test_latest_browser_evidence_requires_checkpoint_and_preserves_candidates(self):
        from smoke_test.agent_runtime import AgentTools
        async def fake_probe(self,args):
            self.browser_probes.append({'url':'https://example.org/','viewport':{'width':375,'height':812},'visible_controls':[],'actions':[]})
            self.successful_tools.add('browser_probe')
            return {'ok':True,'url':'https://example.org/','viewport':{'width':375,'height':812}}
        candidate={'title':'Low contrast text','severity':'medium','area':'accessibility','reproduction_steps':['Open home page'],'expected':'Readable text','actual':'Text blends into background','evidence':'Computed contrast ratio is 1.4:1','confidence':0.8}
        final=response(text='{"summary":"finished","issues":[]}')
        with patch.object(AgentTools,'browser_probe',new=fake_probe), patch('smoke_test.providers.invoke_agent',new=AsyncMock(side_effect=[plan_response(),response([call('record_candidate_finding',candidate,ident='2')]),response([call('browser_probe',{'actions':[]},ident='3')]),final])) as invoke:
            result=await run_agent('inspect','Inspect website',{'target':'https://example.org','source_scope':{'page_count':1}},{'inspect':{}},100)
        pending_tools=invoke.await_args_list[3].kwargs['tools']
        self.assertEqual([item['function']['name'] for item in pending_tools],['laya_checkpoint'])
        self.assertEqual(invoke.await_args_list[3].kwargs['tool_choice'],'required')
        self.assertEqual(result['result']['inspection_status'],'needs_human')
        self.assertEqual(result['result']['issues'],[])
        self.assertEqual(result['result']['candidate_issues'][0]['title'],'Low contrast text')

    async def test_hidden_tools_are_rejected_until_laya_checkpoint_completes(self):
        from smoke_test.agent_runtime import AgentTools
        async def fake_probe(self,args):
            self.browser_probes.append({'url':'https://example.org/','viewport':{'width':375,'height':812},'visible_controls':[],'actions':[]})
            self.successful_tools.add('browser_probe')
            return {'ok':True,'url':'https://example.org/','viewport':{'width':375,'height':812}}
        candidate={'title':'Mobile overflow','severity':'high','area':'layout','reproduction_steps':['Resize to 375px'],'expected':'Content fits','actual':'Horizontal overflow occurs','evidence':'Document exceeds viewport width','confidence':0.9}
        checkpoint=call('laya_checkpoint',{'progress_summary':'Mobile viewport checked','remaining_features':[]},ident='5')
        final=response(text='{"summary":"finished","issues":[]}')
        decision={'response':{'action':'continue_exploration','reason':'The probe was reviewed.'}}
        with patch.object(AgentTools,'browser_probe',new=fake_probe), patch('smoke_test.orchestrator.request_decision',new=AsyncMock(return_value=decision)), patch('smoke_test.providers.invoke_agent',new=AsyncMock(side_effect=[plan_response(),response([call('record_candidate_finding',candidate,ident='2')]),response([call('browser_probe',{'actions':[]},ident='3')]),response([call('record_candidate_finding',{**candidate,'title':'Uncheckpointed duplicate'},ident='4')]),response([checkpoint]),final])) as invoke:
            result=await run_agent('inspect','Inspect website',{'target':'https://example.org','source_scope':{'page_count':1}},{'inspect':{}},100)
        self.assertEqual([item['function']['name'] for item in invoke.await_args_list[3].kwargs['tools']],['laya_checkpoint'])
        self.assertEqual([item['function']['name'] for item in invoke.await_args_list[4].kwargs['tools']],['laya_checkpoint'])
        self.assertEqual(invoke.await_args_list[4].kwargs['tool_choice'],'required')
        self.assertNotIn('laya_checkpoint',[item['function']['name'] for item in invoke.await_args_list[5].kwargs['tools']])
        self.assertEqual(result['result']['issues'][0]['title'],'Mobile overflow')
        rejected=[item for item in result['trace'] if item['tool']=='record_candidate_finding' and item['status']=='rejected']
        self.assertEqual(len(rejected),1)

    async def test_laya_pause_closes_tools_and_forces_final_report(self):
        from smoke_test.agent_runtime import AgentTools
        async def fake_probe(self,args):
            self.browser_probes.append({'url':'https://example.org/','viewport':{'width':1280,'height':800},'actions':[]})
            self.successful_tools.add('browser_probe')
            return {'ok':True,'url':'https://example.org/','viewport':{'width':1280,'height':800}}
        plan=plan_response()
        probe=response([call('browser_probe',{'viewport':{'width':1280,'height':800},'actions':[]},ident='2')])
        checkpoint=response([call('laya_checkpoint',{'progress_summary':'All discovered routes checked','remaining_features':[]},ident='3')])
        final=response(text='{"summary":"paused with gaps","issues":[],"scope_coverage":{"routes_discovered":1,"routes_tested":1,"routes_blocked":0,"routes_not_applicable":0,"components_discovered":0,"components_exercised":0,"components_blocked":0,"components_not_applicable":0,"state_transitions_tested":0,"viewport_combinations_tested":1,"remaining_gaps":["Contact route"]}}')
        decision={'response':{'action':'request_human','reason':'Human review is required.'}}
        with patch.object(AgentTools,'browser_probe',new=fake_probe), patch('smoke_test.orchestrator.request_decision',new=AsyncMock(return_value=decision)), patch('smoke_test.providers.invoke_agent',new=AsyncMock(side_effect=[plan,probe,checkpoint,final])) as invoke:
            result=await run_agent('inspect','Inspect website',{'target':'https://example.org','source_scope':{'page_count':1}},{'inspect':{}},100)
        self.assertEqual(result['result']['inspection_status'],'needs_human')
        self.assertIsNone(invoke.await_args_list[3].kwargs['tools'])
        self.assertEqual([item['tool'] for item in result['trace']],['set_agent_plan','browser_probe','laya_checkpoint'])

    async def test_duplicate_probe_before_checkpoint_requires_laya_review(self):
        from smoke_test.agent_runtime import AgentTools
        async def fake_probe(self,args):
            self.browser_probes.append({'url':'https://example.org/','viewport':{'width':375,'height':812},'visible_controls':[],'actions':[]})
            self.successful_tools.add('browser_probe')
            return {'ok':True,'url':'https://example.org/','viewport':{'width':375,'height':812}}
        repeated_probe=call('browser_probe',{'viewport':{'width':375,'height':812},'actions':[]},ident='2')
        checkpoint=call('laya_checkpoint',{'progress_summary':'Latest mobile menu evidence captured','remaining_features':[]},ident='3')
        final=response(text='{"summary":"Mobile menu inspected","issues":[],"scope_coverage":{"routes_discovered":1,"routes_tested":1,"routes_blocked":0,"routes_not_applicable":0,"components_discovered":0,"components_exercised":0,"components_blocked":0,"components_not_applicable":0,"state_transitions_tested":0,"viewport_combinations_tested":1,"remaining_gaps":["The run was stopped after a checkpoint."]}}')
        decision={'response':{'action':'finish_with_gaps','reason':'No additional scope was provided.'}}
        with patch.object(AgentTools,'browser_probe',new=fake_probe), patch('smoke_test.orchestrator.request_decision',new=AsyncMock(return_value=decision)), patch('smoke_test.providers.invoke_agent',new=AsyncMock(side_effect=[plan_response(),response([repeated_probe]),response([checkpoint]),final])) as invoke:
            result=await run_agent('inspect','Inspect mobile menu',{'target':'https://example.org','source_scope':{'page_count':1,'control_count':0}},{'inspect':{}},100)
        self.assertEqual(result['result']['summary'],'Mobile menu inspected')
        self.assertEqual(result['result']['inspection_status'],'completed_with_gaps')
        self.assertEqual([item['function']['name'] for item in invoke.await_args_list[2].kwargs['tools']],['laya_checkpoint'])
        self.assertEqual(result['laya_checkpoints'][0]['action'],'finish_with_gaps')

    async def test_inspect_preserves_final_report_when_scope_remains(self):
        from smoke_test.agent_runtime import AgentTools
        async def fake_probe(self,args):
            self.browser_probes.append({'url':'https://example.org/','viewport':{'width':1280,'height':800},'actions':[]})
            self.successful_tools.add('browser_probe')
            return {'ok':True,'url':'https://example.org/','viewport':{'width':1280,'height':800}}
        final=response(text='{"summary":"partial assessment","issues":[{"title":"Mobile overflow"}],"unverified":[],"scope_coverage":{"routes_discovered":2,"routes_tested":1,"routes_blocked":0,"routes_not_applicable":0,"components_discovered":0,"components_exercised":0,"components_blocked":0,"components_not_applicable":0,"state_transitions_tested":0,"viewport_combinations_tested":1,"remaining_gaps":["Contact route"]}}')
        decision={'response':{'action':'continue_exploration','reason':'The contact route remains.'}}
        with patch.object(AgentTools,'browser_probe',new=fake_probe), patch('smoke_test.orchestrator.request_decision',new=AsyncMock(return_value=decision)), patch('smoke_test.providers.invoke_agent',new=AsyncMock(side_effect=[plan_response(),response([call('browser_probe',{'actions':[]},ident='2')]),response([call('laya_checkpoint',{'progress_summary':'Home checked','remaining_features':['Contact route']},ident='3')]),final])) as invoke:
            result=await run_agent('inspect','Inspect website',{'target':'https://example.org','source_scope':{'page_count':2}},{'inspect':{}},100)
        self.assertEqual(result['result']['summary'],'partial assessment')
        exposed=[item['function']['name'] for item in invoke.await_args_list[3].kwargs['tools']]
        self.assertNotIn('laya_checkpoint',exposed)
        self.assertEqual(result['result']['inspection_status'],'needs_human')
        self.assertEqual(result['result']['issues'][0]['title'],'Mobile overflow')
        self.assertIn('Contact route',result['result']['unverified'][-1])

    async def test_agent_refuses_a_model_that_skips_tools(self):
        with patch('smoke_test.providers.invoke_agent',new=AsyncMock(return_value=response(text='{}'))):
            with self.assertRaisesRegex(ProviderFailure,'did not use the agent tools'):
                await run_agent('inspect','Inspect evidence',{}, {'inspect':{}},100)

    async def test_public_site_inspect_must_run_its_own_chromium_probe(self):
        with patch('smoke_test.providers.invoke_agent',new=AsyncMock(side_effect=[plan_response(),response([call('get_task_context',ident='2')]),response(text='{"summary":"done","issues":[]}')])):
            with self.assertRaisesRegex(ProviderFailure,'own Chromium browser probe'):
                await run_agent('inspect','Inspect website',{'target':'https://example.org','stage':'url_audit'},{'inspect':{}},100)

    async def test_repair_agent_cannot_return_unsubmitted_edits(self):
        final='{"summary":"fixed","changes":[{"path":"index.html","content":"<h1>new</h1>"}]}'
        with patch('smoke_test.providers.invoke_agent',new=AsyncMock(side_effect=[plan_response('repair'),response([call('get_task_context',ident='2')]),response(text=final)])):
            with self.assertRaisesRegex(ProviderFailure,'without submitting them'):
                await run_agent('repair','Fix issue',{'files':[{'path':'index.html','content':'<h1>old</h1>'}]},{'repair':{}},100)

    async def test_verifier_must_record_independent_patch_review(self):
        with patch('smoke_test.providers.invoke_agent',new=AsyncMock(side_effect=[plan_response('verify'),response([call('get_task_context',ident='2')]),response(text='{"approved":true,"reason":"looks good"}')])):
            with self.assertRaisesRegex(ProviderFailure,'independent patch review'):
                await run_agent('verify','Review patch',{'findings':[{'title':'Overflow'}],'changes':[{'path':'style.css'}]},{'verify':{}},100)

    async def test_repeated_idempotent_reads_reuse_results_without_closing_tools(self):
        plan=plan_response()
        repeated=response([call('get_task_context',ident='2'),call('get_task_context',ident='3')])
        final=response(text='{"summary":"completed with retrieved evidence","issues":[]}')
        with patch('smoke_test.providers.invoke_agent',new=AsyncMock(side_effect=[plan,repeated,final])) as invoke:
            result=await run_agent('inspect','Inspect evidence',{'stage':'test'},{'inspect':{}},100)
        self.assertEqual(result['result']['summary'],'completed with retrieved evidence')
        self.assertIsNotNone(invoke.await_args_list[2].kwargs['tools'])
        tool_results=[m["content"] for m in invoke.await_args_list[2].args[1] if m.get("role")=="tool" and m.get("name")=="get_task_context"]
        self.assertEqual(len(tool_results),2)
        self.assertEqual(tool_results[0],tool_results[1])

    async def test_repeated_evidence_reads_close_the_loop(self):
        plan=plan_response()
        reads=response([call('get_browser_evidence',{'section':section},ident=str(i)) for i,section in enumerate(['all','pages','findings','responsive','interactions'],start=2)])
        late=response([call('get_task_context',ident='7')])
        final=response(text='{"summary":"summarized once evidence reads were capped","issues":[]}')
        with patch('smoke_test.providers.invoke_agent',new=AsyncMock(side_effect=[plan,reads,late,final])) as invoke:
            result=await run_agent('inspect','Inspect evidence',{'stage':'test'},{'inspect':{}},100)
        self.assertEqual(result['result']['summary'],'summarized once evidence reads were capped')
        self.assertEqual(invoke.await_args_list[2].kwargs['tools'],None)
        self.assertTrue(any('Repeated evidence reads are closed' in str(m.get('content','')) for m in invoke.await_args_list[2].args[1]))

    async def test_tool_calls_are_not_executed_once_the_loop_is_closed(self):
        plan=plan_response()
        candidate={'title':'Repeated','severity':'high','area':'UI','reproduction_steps':['step'],'expected':'a','actual':'b','evidence':'c','confidence':0.5}
        repeated=response([call('record_candidate_finding',candidate,ident='2'),call('record_candidate_finding',candidate,ident='3'),call('record_candidate_finding',candidate,ident='4')])
        late=response([call('record_candidate_finding',{'title':'Late','severity':'high','area':'UI','reproduction_steps':['step'],'expected':'a','actual':'b','evidence':'c','confidence':0.5},ident='5')])
        final=response(text='{"summary":"closed","issues":[]}')
        with patch('smoke_test.providers.invoke_agent',new=AsyncMock(side_effect=[plan,repeated,late,final])) as invoke:
            result=await run_agent('inspect','Inspect evidence',{'stage':'test'},{'inspect':{}},100)
        self.assertEqual([issue['title'] for issue in result['result']['issues']],['Repeated'])
        self.assertTrue(any('Tool use is closed' in str(m.get('content','')) for m in invoke.await_args_list[2].args[1]))
        self.assertEqual([x['status'] for x in result['trace']][-1],'rejected')


if __name__=='__main__':
    unittest.main()


class AdaptiveBrowserToolTests(unittest.IsolatedAsyncioTestCase):
    def test_inspection_tool_exposes_adaptive_state_recovery_actions(self):
        definition = next(x for x in tool_definitions("inspect") if x["function"]["name"] == "browser_probe")
        schema = definition["function"]["parameters"]["properties"]["actions"]["items"]["properties"]["action"]["enum"]
        self.assertIn("close_dialog", schema)
        self.assertIn("press", schema)
        self.assertIn("navigate", schema)
        self.assertIn("select", schema)

    async def test_loopback_probe_requires_exact_backend_authorized_origin(self):
        tools = AgentTools("inspect", {
            "target": "http://127.0.0.1:43121/",
            "local_target": True,
            "local_origin": "http://127.0.0.1:43121",
        })
        tools.execute("set_agent_plan", {"objective": "Inspect local copy", "steps": ["Inventory source", "Explore browser states"]})
        denied = await tools.browser_probe({"url": "http://127.0.0.1:43122/"})
        self.assertFalse(denied["ok"])
        self.assertIn("exact target origin", denied["reason"])

    async def test_public_probe_cannot_change_target_origin(self):
        tools = AgentTools("inspect", {"target": "https://example.org"})
        tools.execute("set_agent_plan", {"objective": "Inspect public site", "steps": ["Inventory source", "Explore browser states"]})
        denied = await tools.browser_probe({"url": "https://other.example/"})
        self.assertFalse(denied["ok"])
        self.assertIn("exact target origin", denied["reason"])


    async def test_laya_must_review_each_probe_before_the_next_batch(self):
        tools = AgentTools("inspect", {"target": "https://example.org"})
        tools.execute("set_agent_plan", {"objective": "Explore website scope", "steps": ["Inspect routes", "Test interactive states"]})
        tools.browser_probes.append({"url": "https://example.org", "actions": [{"action": "inspect"}]})
        blocked = await tools.execute_tool("browser_probe", {"actions": [{"action": "inspect"}]})
        self.assertIn("Laya must review", blocked["error"])

    async def test_laya_checkpoint_records_coordinator_decision(self):
        tools = AgentTools("inspect", {"target": "https://example.org", "source_scope": {"page_count": 2}})
        tools.execute("set_agent_plan", {"objective": "Explore website scope", "steps": ["Inspect routes", "Test interactive states"]})
        tools.browser_probes.append({"url": "https://example.org", "actions": [{"action": "inspect"}]})
        with patch("smoke_test.orchestrator.request_decision", new=AsyncMock(return_value={"response": {"action": "continue_exploration", "reason": "Two routes remain."}})) as decision:
            result = await tools.laya_checkpoint({"progress_summary": "One route inspected.", "remaining_features": ["Contact route"]})
        self.assertEqual(result["decision"]["action"], "continue_exploration")
        sent_state=json.loads(decision.await_args.args[0])
        self.assertNotIn("finish_with_gaps",sent_state["allowed_actions"])
        self.assertNotIn("request_human",sent_state["allowed_actions"])
        self.assertEqual(tools.laya_checkpointed_probes, 1)
        self.assertEqual(tools.laya_exploration_action, "continue_exploration")


    async def test_laya_can_authorize_alternative_recovery_after_browser_failure(self):
        tools = AgentTools("inspect", {"target": "https://example.org"})
        tools.execute("set_agent_plan", {"objective": "Explore website scope", "steps": ["Inspect routes", "Test interactive states"]})
        with patch("smoke_test.main.playwright_module_path", return_value=None):
            failure = await tools.browser_probe({"actions": [{"action": "inspect"}]})
        self.assertFalse(failure["ok"])
        self.assertEqual(len(tools.browser_probes), 1)
        with patch("smoke_test.orchestrator.request_decision", new=AsyncMock(return_value={"response": {"action": "recover_and_continue", "reason": "Retry with the system Chromium executable after checking the Playwright module path."}})):
            decision = await tools.laya_checkpoint({"progress_summary": "The browser worker could not initialize.", "remaining_features": ["Navigation", "Contact dialog"]})
        self.assertEqual(decision["decision"]["action"], "recover_and_continue")
        self.assertEqual(tools.laya_remaining_features, ["Navigation", "Contact dialog"])
