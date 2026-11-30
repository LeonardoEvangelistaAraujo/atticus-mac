import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import atticus as a
import organizer


class OrganizerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for p in (patch.object(a, 'DIR', self.tmp.name), patch.object(a, 'wait_commit', return_value=True),
                  patch.dict(os.environ, {'ATTICUS_ASK': self.tmp.name, 'ATTICUS_AGENT_PREP': '0'})):
            p.start(); self.addCleanup(p.stop)

    def project(self, data): return json.loads(organizer.projects(a, [json.dumps(data)]))

    def test_project_survives_followups_with_stage_and_calendar_link(self):
        created = self.project({'action':'create', 'title':'Launch film', 'tasks':[{'title':'Script', 'stage':'pre-production'}]})
        project = created['project']; task = project['tasks'][0]
        self.assertFalse(created['calendarBooked'])
        self.project({'action':'update', 'id':project['id'], 'taskID':task['id'], 'changes':{'status':'done', 'eventID':'observed-event-id'}})
        listed = self.project({'action':'list'})['projects'][0]
        self.assertEqual(listed['tasks'][0]['status'], 'done')
        self.assertEqual(listed['tasks'][0]['eventID'], 'observed-event-id')
        self.assertEqual((self.root/'projects.json').stat().st_mode & 0o777, 0o600)

    def test_invalid_update_leaves_saved_plan_unchanged(self):
        project = self.project({'action':'create','title':'Film','tasks':[{'title':'Shoot','stage':'production'}]})['project']
        before = (self.root/'projects.json').read_bytes()
        result = self.project({'action':'update','id':project['id'],'taskID':project['tasks'][0]['id'],'changes':{'start':'2026-12-01T09:00:00'}})
        self.assertIn('error', result); self.assertEqual((self.root/'projects.json').read_bytes(), before)

    def test_corrupt_store_is_never_replaced(self):
        path = self.root/'projects.json'; path.write_text('{broken')
        self.assertIn('error', self.project({'action':'create','title':'Film'}))
        self.assertEqual(path.read_text(), '{broken')

    def test_custom_stages_archive_and_add_task(self):
        project = self.project({'action':'create','title':'Film'})['project']
        updated = self.project({'action':'add-task','id':project['id'],'task':{'title':'Publish','stage':'distribution'}})['project']
        self.assertEqual(updated['tasks'][0]['stage'], 'distribution')
        self.project({'action':'archive','id':project['id']})
        self.assertEqual(self.project({'action':'list'})['projects'], [])
        self.assertEqual(len(self.project({'action':'list','archived':True})['projects']), 1)

    def test_project_plan_never_calls_calendar(self):
        with patch.object(a, 'calendar_backend') as backend:
            self.project({'action':'create','title':'Film','tasks':[{'title':'Shoot','stage':'production','start':'2026-12-01T09:00:00-03:00','end':'2026-12-01T11:00:00-03:00'}]})
        backend.assert_not_called()

    def test_reminder_add_accepts_due_with_offset_and_never_guesses_time(self):
        data = {'action':'add','title':'Charge batteries','due':'2026-12-01T09:00:00-03:00'}
        with patch.object(organizer, 'reminder_backend', return_value={'reminder':{'id':'r'}}) as backend:
            self.assertIn('reminder', json.loads(organizer.reminders(a, [json.dumps(data)])))
            backend.assert_called_once_with(a, data)
        with patch.object(organizer, 'reminder_backend') as backend:
            result = organizer.reminders(a, [json.dumps({**data, 'due':'2026-12-01T09:00:00'})])
            self.assertIn('timezone', result)
        backend.assert_not_called()

    def test_conversational_reminder_creation_cannot_bypass_preview(self):
        with patch.dict(os.environ, ATTICUS_CONFIRM_CREATION='1'), patch.object(a,'ask_user',return_value='n'), patch.object(organizer,'reminder_backend') as backend:
            result=organizer.reminders(a,['{"action":"add","title":"Charge camera"}'])
        backend.assert_not_called(); self.assertIn('not approved',result)

    def test_reminder_edits_require_approval_and_fresh_snapshot(self):
        reminder = {'id':'r','title':'Shoot','modified':'version-one'}
        data = {'action':'update','id':'r','title':'B-roll'}
        for decision in ('n', 'y'):
            with self.subTest(decision=decision), patch.object(organizer, 'reminder_backend', side_effect=[{'reminder':reminder},{'reminder':{**reminder,'title':'B-roll'}}]) as backend, patch.object(a, 'ask_user', return_value=decision):
                result = organizer.reminders(a, [json.dumps(data)])
            self.assertEqual(backend.call_count, 2 if decision == 'y' else 1)
            if decision == 'y': self.assertEqual(backend.call_args.args[1]['expected'], reminder)
            else: self.assertIn('No change', result)

    def test_readonly_preparation_cannot_write_projects_or_reminders(self):
        with patch.dict(os.environ, ATTICUS_AGENT_PREP='1'), patch.object(organizer, 'reminder_backend') as backend:
            self.assertIn('read-only', organizer.projects(a, ['{"action":"create","title":"Film"}']))
            self.assertIn('read-only', organizer.reminders(a, ['{"action":"add","title":"Film"}']))
        backend.assert_not_called()

    def test_models_cannot_bypass_reminders_wrapper(self):
        with patch.object(a, 'preview_commands'):
            ok, reason = a.gate_verdict({'tool_name':'Bash','tool_input':{'command':a.APP+' --reminders'}})
        self.assertFalse(ok); self.assertIn('native actions', reason)


if __name__ == '__main__': unittest.main()
