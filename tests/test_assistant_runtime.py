"""Local execution, escalation boundaries, and provider protocol contracts."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import atticus as a
import assistant_runtime as runtime


def response(kind='answer', text='Hello.', args=None):
    return {'kind': kind, 'text': text, 'args': args or []}


class AssistantRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.prefs = {'client': 'ollama', 'speak': False, 'draw': False}
        for p in (patch.object(a, 'pref', side_effect=lambda k, d: self.prefs.get(k, d)),
                  patch.object(a, 'DIR', self.tmp.name), patch.object(a, 'wait_commit', return_value=True),
                  patch.object(a, 'say'), patch.dict(os.environ, {'ATTICUS_ASK': self.tmp.name, 'ATTICUS_UI': '0'})):
            p.start(); self.addCleanup(p.stop)

    def test_local_chat_never_starts_cloud_or_claude_bridge(self):
        with patch.object(runtime, 'ollama_turn', return_value=response()) as local, patch.object(runtime, 'cloud_turn') as cloud, patch.object(a, 'start_claude') as bridge:
            self.assertEqual(a.run('hello', request='hello'), ('Hello.', 0, []))
        cloud.assert_not_called(); bridge.assert_not_called()
        self.assertIn('hello', local.call_args.args[1][-2]['content'])
        self.assertTrue(a.run.ok)

    def test_portuguese_speech_selection_sets_response_language(self):
        self.prefs['speechLanguage']='pt-BR'
        with patch.object(runtime,'ollama_turn',return_value=response(text='Sim, posso ajudar.')) as local:
            a.run('Olá',request='Olá')
        self.assertIn('Brazilian Portuguese',local.call_args.args[1][0]['content'])

    def test_invalid_local_response_is_repaired_before_using_cloud(self):
        self.prefs['cloudFallback'] = 'codex-claude'
        with patch.object(runtime, 'ollama_turn', side_effect=[ValueError('Invalid args'), response(text='What time should it start?')]) as local, patch.object(runtime, 'cloud_turn') as cloud:
            reply, _, _ = a.run('Create a calendar event', request='Create a calendar event')
        self.assertEqual(local.call_count, 2); cloud.assert_not_called()
        self.assertEqual(reply, 'What time should it start?')

    def test_conversation_helpers_require_creation_preview_and_restore_environment(self):
        def act(args):
            self.assertEqual(os.environ.get('ATTICUS_CONFIRM_CREATION'), '1')
            return '{"events":[]}', False
        with patch.dict(os.environ, ATTICUS_CONFIRM_CREATION='previous'), patch.object(runtime, 'ollama_turn', side_effect=[response('tool','Checking',['--calendar','{"action":"list"}']),response()]), patch.object(a,'do_action',side_effect=act):
            a.run('Read calendar',request='Read calendar')
            self.assertEqual(os.environ['ATTICUS_CONFIRM_CREATION'],'previous')

    def test_permission_receipt_is_not_mistaken_for_a_saved_calendar_event(self):
        create=response('tool','Creating event',['--calendar','{"action":"add","title":"Cinema"}'])
        with patch.object(runtime,'ollama_turn',side_effect=[create,create,response(text='Saved')]), patch.object(a,'do_action',side_effect=[('Calendar is on now. Retry the calendar tool.',False),('{"event":{"id":"saved-event"}}',False)]) as act:
            a.run('Create event',request='Create event')
        self.assertEqual(act.call_count,2)

    def test_helper_receipt_goes_back_to_model(self):
        receipts = []
        def turn(host, messages):
            receipts.append(copy.deepcopy(messages))
            return response('tool', 'Reading your projects', ['--projects', '{"action":"list"}']) if len(receipts) == 1 else response(text='You have no projects yet.')
        with patch.object(runtime, 'ollama_turn', side_effect=turn), patch.object(a, 'do_action', return_value=('{"projects":[]}', False)) as act:
            reply, cost, steps = a.run('List my projects', request='List my projects')
        self.assertEqual(reply, 'You have no projects yet.')
        self.assertEqual(steps, ['Reading your projects'])
        act.assert_called_once_with(['--projects', '{"action":"list"}'])
        self.assertIn('projects', receipts[1][-1]['content'])
        self.assertEqual(len(a.run.ran), 1)

    def test_cloud_off_is_enforced_even_when_model_requests_escalation(self):
        with patch.object(runtime, 'ollama_turn', return_value=response('escalate', 'I need help.')), patch.object(runtime, 'cloud_turn') as cloud:
            reply, _, _ = a.run('hard task', request='hard task')
        cloud.assert_not_called()
        self.assertIn('Settings', reply); self.assertFalse(a.run.ok)

    def test_escalation_keeps_completed_receipts_and_only_calls_selected_provider(self):
        self.prefs['cloudFallback'] = 'codex'
        seen = []
        def cloud(host, provider, messages):
            seen.append((provider, copy.deepcopy(messages)))
            return response(text='The project is saved. Here is your plan.')
        with patch.object(runtime, 'ollama_turn', side_effect=[response('tool', 'Saving project', ['--projects', '{"action":"create"}']), response('escalate', 'Need planning help.')]), \
             patch.object(a, 'do_action', return_value=('{"project":{"id":"saved-project"}}', False)) as act, patch.object(runtime, 'cloud_turn', side_effect=cloud):
            a.run('plan my video', request='plan my video')
        self.assertEqual(act.call_count, 1)
        self.assertEqual(seen[0][0], 'codex')
        self.assertIn('saved-project', json.dumps(seen[0][1]))

    def test_mutation_key_ignores_json_whitespace_and_field_order(self):
        self.assertEqual(runtime.action_key(['--projects','{"action":"create","title":"Film"}']), runtime.action_key(['--projects','{ "title": "Film", "action": "create" }']))

    def test_local_connection_failure_uses_configured_fallback_only(self):
        for fallback in ('off', 'claude'):
            self.prefs['cloudFallback'] = fallback
            with patch.object(runtime, 'ollama_turn', side_effect=OSError('offline')), patch.object(runtime, 'cloud_turn', return_value=response()) as cloud:
                a.run('hello', request='hello')
            self.assertEqual(cloud.call_count, int(fallback == 'claude'))

    def test_codex_failure_continues_with_claude_and_keeps_tool_receipts(self):
        self.prefs['cloudFallback'] = 'codex-claude'
        seen = []
        write = response('tool', 'Saving', ['--projects', '{"action":"create","title":"Film"}'])
        def cloud(host, provider, messages):
            seen.append((provider, copy.deepcopy(messages)))
            if provider == 'codex': raise ValueError('Codex is unavailable')
            return write if len(seen) == 2 else response(text='Saved your film project.')
        with patch.object(runtime, 'ollama_turn', side_effect=[write, response('escalate', 'Need help')]), \
             patch.object(runtime, 'cloud_turn', side_effect=cloud), \
             patch.object(a, 'do_action', return_value=('{"project":{"id":"saved-project"}}', False)) as act:
            reply, cost, _ = a.run('Save my film project', request='Save my film project')
        self.assertEqual([provider for provider, _ in seen], ['codex', 'claude', 'claude'])
        self.assertIn('saved-project', json.dumps(seen[1][1]))
        act.assert_called_once()
        self.assertEqual(reply, 'Saved your film project.'); self.assertIsNone(cost)
        self.assertEqual(a.run.provider, 'claude'); self.assertTrue(a.run.ok)

    def test_both_cloud_orders_continue_on_explicit_escalation(self):
        for chain, expected in [('codex-claude', ['codex','claude']), ('claude-codex', ['claude','codex'])]:
            self.prefs['cloudFallback'] = chain
            with self.subTest(chain=chain), patch.object(runtime, 'ollama_turn', return_value=response('escalate','Need help')), \
                 patch.object(runtime, 'cloud_turn', side_effect=[response('escalate','Need more help'), response(text='Finished')]) as cloud:
                self.assertEqual(a.run('hard task', request='hard task')[0], 'Finished')
            self.assertEqual([call.args[1] for call in cloud.call_args_list], expected)

    def test_codex_success_does_not_contact_claude(self):
        self.prefs['cloudFallback'] = 'codex-claude'
        with patch.object(runtime, 'ollama_turn', side_effect=OSError('offline')), patch.object(runtime, 'cloud_turn', return_value=response()) as cloud:
            a.run('hello', request='hello')
        self.assertEqual([call.args[1] for call in cloud.call_args_list], ['codex'])

    def test_chain_stops_after_all_providers_fail(self):
        self.prefs['cloudFallback'] = 'codex-claude'
        with patch.object(runtime, 'ollama_turn', side_effect=OSError('offline')) as local, patch.object(runtime, 'cloud_turn', side_effect=ValueError('not signed in')) as cloud:
            reply, _, _ = a.run('hello', request='hello')
        local.assert_called_once()
        self.assertEqual([call.args[1] for call in cloud.call_args_list], ['codex','claude'])
        self.assertIn('Claude could not finish', reply); self.assertFalse(a.run.ok)

    def test_empty_cloud_response_tries_next_provider(self):
        self.prefs['cloudFallback'] = 'codex-claude'
        with patch.object(runtime, 'ollama_turn', return_value=response('escalate','Need help')), patch.object(runtime, 'cloud_turn', side_effect=[response(text=''), response(text='Finished')]) as cloud:
            self.assertEqual(a.run('hello', request='hello')[0], 'Finished')
        self.assertEqual([call.args[1] for call in cloud.call_args_list], ['codex','claude'])

    def test_cancelling_during_codex_failure_does_not_contact_claude(self):
        self.prefs['cloudFallback'] = 'codex-claude'
        def cloud(*args):
            commit.return_value = False
            raise ValueError('Codex stopped')
        with patch.object(runtime, 'ollama_turn', return_value=response('escalate','Need help')), patch.object(a,'wait_commit',return_value=True) as commit, patch.object(runtime, 'cloud_turn', side_effect=cloud) as remote:
            a.run('hello', request='hello')
        remote.assert_called_once(); self.assertEqual(a.run.why, 'cancelled')

    def test_unsupported_shell_never_executes(self):
        with patch.object(runtime, 'ollama_turn', side_effect=[response('tool', 'Trying', ['bash', '-c', 'rm -rf /']), response(text='I cannot do that.')]), patch.object(a, 'do_action') as act:
            a.run('task', request='task')
        act.assert_not_called()

    def test_cancelled_request_never_contacts_model(self):
        with patch.object(a, 'wait_commit', return_value=False), patch.object(runtime, 'ollama_turn') as local:
            a.run('hello', request='hello')
        local.assert_not_called(); self.assertEqual(a.run.why, 'cancelled')

    def test_decode_rejects_malformed_or_ambiguous_actions(self):
        for value in ({}, response('tool'), response(args=['--projects']), response(args=[1]), response('shell')):
            with self.subTest(value=value), self.assertRaises(ValueError): runtime.decode(value)

    def test_ollama_http_contract_is_structured_and_contains_history(self):
        reply = Mock(); reply.__enter__ = Mock(return_value=reply); reply.__exit__ = Mock(return_value=False)
        reply.read.return_value = json.dumps({'message': {'content': json.dumps(response())}}).encode()
        with patch.object(runtime.urllib.request, 'urlopen', return_value=reply) as urlopen:
            runtime.ollama_turn(a, [{'role': 'user', 'content': 'hello'}])
        req = urlopen.call_args.args[0]
        self.assertEqual(req.full_url, 'http://localhost:11434/api/chat')
        payload = json.loads(req.data)
        self.assertFalse(payload['stream']); self.assertEqual(payload['format'], runtime.RESPONSE_SCHEMA)
        self.assertEqual(payload['messages'][0]['content'], 'hello')

    def test_natural_conversation_retains_twenty_turns_and_brief_keeps_three(self):
        with patch.object(a, 'RECENT', str(Path(self.tmp.name) / 'recent.jsonl')):
            for n in range(25): a.remember_turn(f'Question {n}', f'Answer {n}')
            self.assertEqual(len(a.recent()), 20)
            self.prefs['conversationStyle'] = 'brief'
            a.remember_turn('Brief', 'Brief')
            self.assertEqual(len(a.recent()), 3)

    def test_claude_prompt_natural_and_brief_modes(self):
        self.assertIn('answer naturally', a.system_prompt(a.ASK_FIRST))
        self.prefs['conversationStyle'] = 'brief'
        self.assertIn('≤3 short sentences', a.system_prompt(a.ASK_FIRST))

    def test_repeated_successful_project_write_is_not_executed_twice_after_escalation(self):
        self.prefs['cloudFallback'] = 'codex'
        write = response('tool', 'Saving', ['--projects', '{"action":"create","title":"Film"}'])
        with patch.object(runtime, 'ollama_turn', side_effect=[write, response('escalate', 'Need help')]), \
             patch.object(runtime, 'cloud_turn', side_effect=[write, response(text='Saved')]), \
             patch.object(a, 'do_action', return_value=('{"project":{"id":"one"}}', False)) as act:
            a.run('Save my project', request='Save my project')
        self.assertEqual(act.call_count, 1)

    def test_cloud_clis_cannot_execute_ungated_shell_or_load_user_connectors(self):
        def spawn(args, **kwargs):
            if 'exec' in args:
                Path(args[args.index('--output-last-message')+1]).write_text(json.dumps(response()))
            process = Mock(); process.returncode = 0
            process.communicate.return_value = (json.dumps({'structured_output':response()}), None)
            return process
        for provider in ('codex','claude'):
            with self.subTest(provider=provider), patch.object(runtime.shutil,'which',return_value='/usr/bin/'+provider), patch.object(runtime.subprocess,'Popen',side_effect=spawn) as popen:
                self.assertEqual(runtime.cloud_turn(a,provider,[{'role':'user','content':'Hello'}]),response())
                args=popen.call_args.args[0]
                if provider=='codex':
                    self.assertIn('--ignore-user-config',args); self.assertIn('features.shell_tool=false',args)
                    self.assertEqual(args[args.index('--sandbox')+1],'read-only')
                else:
                    self.assertEqual(args[args.index('--tools')+1],'')
                    self.assertIn('--strict-mcp-config',args)


if __name__ == '__main__': unittest.main()
