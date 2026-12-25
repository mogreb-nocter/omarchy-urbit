"""What Lab does with a request it may or may not have sent. Uses a pretend Omabit command."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import lab

FAKE = """#!/usr/bin/python3 -IB
import json, os, signal, sys, time
from pathlib import Path
root, a = Path(__file__).parent, sys.argv[1:]
world = json.loads((root/'world.json').read_text())
flag = lambda n: a[a.index(n) + 1]
show = lambda v: print(json.dumps(v, separators=(',', ':')), flush=True)
def fail(text):
    print(text + ' login_code=SECRET', file=sys.stderr)
    sys.exit(1)
def save():
    (root/'world.tmp').write_text(json.dumps(world)); (root/'world.tmp').replace(root/'world.json')
target = dict(project_id='a'*32, generation=1, instance_id='zod', desk='hello', creator='manifest-workspace')
if 'instance' in world: target['instance_id'] = world['instance']
if a == ['runners']: show([dict(name='local', runner_id='r1')])
elif Path(sys.argv[0]).name == 'urbit-collector':
    show(dict(runner_id='r1', access_role='operator', mode='development-managed', features=['project-workspace-desks-v1']))
elif a[:2] == ['project', 'list']: show([world['state']])
elif a[:2] == ['project', 'observe']: show(dict(state=world['state']))
elif a[:2] == ['project', 'status']: show(world['state'])
elif a[:2] == ['project', 'operation'] or a[0] == 'desk-operation':
    project = a[0] == 'project'
    request = flag('--request-id' if project else '--id')
    if world['mode'] == 'offline': fail('dial unix: no such socket')
    if request not in world['ops']:
        fail('runner returned HTTP 404 (' + ('workspace_not_found' if project else 'desk_operation_not_found') + ')')
    end = world['ops'][request]
    show(dict(request=dict(request_id=request, project='hello', action=world['did'].get(request, 'stop')), status=end,
              error=world.get('error')) if project
         else dict(receipt=dict(intent=dict(id=request, target=target), steps=[dict(state=end)])))
elif a[0] == 'desk-inspect':
    show(dict(permissions=dict(create_desk=dict(value='allow'), commit=dict(value='allow')), observation=dict(
        observation=dict(exists=False, revision=1), selection=dict(target=dict(target, instance_id=flag('--instance'))))))
elif a[0] == 'desk-plan-create':
    world['instance'] = flag('--instance'); save()
    show(dict(intent=dict(id='d' + str(time.time_ns()), target=dict(target, instance_id=flag('--instance')), runtime_id='c')))
else:
    project, mode = a[0] == 'project', world['mode']
    request = flag('--request-id') if project else json.loads(flag('--plan-json'))['intent']['id']
    if mode in ('killed', 'orphan'):
        os.kill(os.getppid(), signal.SIGKILL)
    if mode == 'killed': sys.exit(1)
    if mode == 'orphan': time.sleep(1.5)
    if project: show(dict(status='submitting'))
    with open(root/'sent', 'a') as f: print(request, file=f)
    if mode == 'refused': fail('runner returned HTTP 409 (' + world.get('code', 'workspace_error') + ')')
    if mode == 'silent': fail('request outcome uncertain: connection reset')
    world['ops'][request] = world['end']
    if project:
        world['did'][request] = a[1]
        world['state']['operation'] = dict(request=dict(request_id=request, action=a[1]), status=world['end'], error=world.get('error'))
        if world['end'] == 'succeeded':
            for m in world['state']['members']: m['state'] = 'running' if a[1] == 'up' else 'stopped'
            if a[1] == 'reconcile': world['state']['recovery_required'] = False
    save()
    if mode == 'lost': fail('request outcome uncertain: connection reset')
    show(dict(status=world['end']) if project else dict(receipt={}))
"""


class Receipts(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict('os.environ', URBIT_LAB=str(self.home), XDG_STATE_HOME=str(self.home/'state'),
                                     XDG_CACHE_HOME=str(self.home/'cache')))
        self.out = io.StringIO()
        self.enterContext(redirect_stdout(self.out))
        self.enterContext(patch('lab.time.sleep'))
        if hasattr(lab.tools, 'cache_clear'):
            lab.tools.cache_clear()
            self.addCleanup(lab.tools.cache_clear)
        release = 'b' * 64
        self.bin = self.home/'cache/omabit/releases'/release/'bin'
        self.bin.mkdir(parents=True)
        for name in ('omabit', 'urbit-collector'):
            (self.bin/name).write_text(FAKE)
            (self.bin/name).chmod(0o755)
        state = self.home/'state/omabit/bootstrap/state.json'
        state.parent.mkdir(parents=True)
        state.write_text(json.dumps({'profiles': {'default': {'active': release}}}))
        folder = self.home/'hello'
        self.world = dict(mode='ok', end='succeeded', ops={}, did={}, state=dict(
            id='a'*32, runner_id='r1', generation=1, revision=1, manifest=dict(project='hello'), members=[
                dict(state='stopped', published_http_port=1000+n, container_id='c',
                     config=dict(id=s[1:], ship=s, login_code='x')) for n, s in enumerate(lab.SHIPS)]))
        self.set()
        lab.scaffold(folder, 'hello')
        (folder/'omabit.manifest').write_text(json.dumps(dict(
            project='hello', ships=[dict(ship=s, id=s[1:]) for s in lab.SHIPS])))
        self.project = lab.Project(folder)
        self.project.adopt('r1:' + 'a'*32 + ':1')

    def set(self, **changes):
        path = self.bin/'world.json'
        if path.exists():
            self.world = json.loads(path.read_text())
        self.world.update(changes)
        path.write_text(json.dumps(self.world))

    def ships(self, kind):
        # Stop ends with stopped ships; desks need running ones.
        state = json.loads((self.bin/'world.json').read_text())['state']
        for member in state['members']:
            member['state'] = 'stopped' if kind == 'project' else 'running'
        self.set(state=state)

    def sent(self):
        path = self.bin/'sent'
        return path.read_text().split() if path.exists() else []

    def act(self, kind):
        self.ships(kind)
        if kind == 'project':
            self.project.power('stop')
        else:
            self.project.ships()[0].create('hello')

    def refused(self, kind, words=''):
        with self.assertRaises(lab.Refused) as caught:
            self.act(kind) if kind else self.project.recover()
        self.assertNotIn('SECRET', str(caught.exception) + self.out.getvalue())
        self.assertIn(words, str(caught.exception))

    def results(self):
        rows = [json.loads(p.read_text()) for p in sorted(self.project.records.glob('*-receipt.json'))]
        return [r['result'] for r in rows if 'result' in r]

    def apart(self, kind):
        """Act in a separate Lab process, which the pretend Omabit kills."""
        self.ships(kind)
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import lab; p = lab.Project(sys.argv[2]); "
                + ("p.power('stop')" if kind == 'project' else "p.ships()[0].create('hello')"))
        root = str(Path(lab.__file__).parent)
        self.assertEqual(subprocess.run([sys.executable, '-IBc', code, root, str(self.project.folder)],
                                        capture_output=True, env=dict(os.environ)).returncode, -9)

    def settle(self):
        until = time.monotonic() + 10
        while lab.held(self.project.cli) and time.monotonic() < until:
            pass

    def both(self):
        for kind in ('project', 'desk'):
            with self.subTest(kind=kind):
                for path in (self.bin/'sent', self.project.pending):
                    path.unlink(missing_ok=True)
                for path in self.project.records.glob('*-receipt.json'):
                    path.unlink()
                yield kind

    def test_refused_clears_and_can_be_tried_again(self):
        for kind in self.both():
            self.set(mode='refused')
            self.refused(kind, 'refused')
            self.assertEqual((self.project.pending.exists(), self.results()), (False, ['not accepted']))
            self.set(mode='ok', end='succeeded' if kind == 'project' else 'observed')
            self.act(kind)

    def test_killed_before_submission_clears(self):
        self.set(mode='killed')
        self.apart('project')
        self.settle()
        self.assertTrue(self.project.pending.exists())
        self.project.recover()
        self.assertEqual((self.project.pending.exists(), self.sent(), self.results()), (False, [], ['not accepted']))

    def test_killed_between_marking_and_sending_clears(self):
        for kind in self.both():
            with patch.object(lab.Project, 'submit', side_effect=KeyboardInterrupt, create=True):
                with self.assertRaises(KeyboardInterrupt):
                    self.act(kind)
            self.assertTrue(self.project.pending.exists())
            self.project.recover()
            self.assertEqual((self.project.pending.exists(), self.sent()), (False, []))

    def test_desk_killed_without_a_reply_stays_blocked_until_restart(self):
        # Unlike a project request, a desk request prints nothing before it is sent.
        self.set(mode='killed')
        self.apart('desk')
        self.settle()
        self.refused(None, 'may still arrive')
        self.assertTrue(self.project.pending.exists())
        with patch('lab.boot', return_value='another boot'):
            self.project.recover()
        self.assertFalse(self.project.pending.exists())

    def test_orphan_still_sending_is_waited_for(self):
        for kind in self.both():
            self.set(mode='orphan', end='succeeded' if kind == 'project' else 'observed')
            self.apart(kind)
            self.refused(None, 'still working')
            self.assertTrue(self.project.pending.exists())
            self.settle()
            self.project.recover()
            self.assertEqual((len(self.sent()), self.project.pending.exists()), (1, False))

    def test_lost_reply_uses_the_receipt(self):
        for kind in self.both():
            self.set(mode='lost', end='succeeded' if kind == 'project' else 'observed')
            self.act(kind)
            self.assertEqual((len(self.sent()), self.project.pending.exists()), (1, False))

    def test_lost_reply_without_a_receipt_stays_blocked(self):
        for kind in self.both():
            self.set(mode='silent')  # Both ships are stopped throughout. That proves nothing.
            self.refused(kind, 'may still arrive')
            self.refused(None, 'may still arrive')
            self.refused(kind)
            self.assertEqual((len(self.sent()), self.project.pending.exists()), (1, True))
        self.set(mode='ok')

    def test_newer_project_revision_rules_out_a_late_arrival(self):
        self.set(mode='silent')
        self.refused('project')
        self.set(state=dict(self.world['state'], revision=2))
        self.project.recover()
        self.assertEqual((self.project.pending.exists(), self.results()), (False, ['not accepted']))

    def test_failed_lookup_proves_nothing(self):
        for kind in self.both():
            self.set(mode='silent')
            self.refused(kind)
            self.set(mode='offline')
            with patch('lab.boot', return_value='another boot'):
                self.refused(None)
            self.assertTrue(self.project.pending.exists())

    def test_finished_without_success_clears_but_is_not_success(self):
        for kind, ends in (('project', ('failed', 'interrupted')), ('desk', ('interrupted', 'blocked', 'rejected'))):
            for end in ends:
                with self.subTest(kind=kind, end=end):
                    self.set(mode='ok', end=end)
                    self.refused(kind)
                    self.assertFalse(self.project.pending.exists())
                    self.assertEqual(self.results()[-1], end)

    def test_uncertain_stays_blocked(self):
        self.set(mode='ok', end='uncertain')
        self.refused('desk', 'stuck')
        self.refused(None, 'Outcome still unknown')
        with patch('lab.boot', return_value='another boot'):
            self.refused(None, 'Outcome still unknown')
        self.refused('desk')
        self.assertEqual((len(self.sent()), self.project.pending.exists()), (1, True))

    def test_succeeded(self):
        for kind in self.both():
            end = 'succeeded' if kind == 'project' else 'observed'
            self.set(mode='ok', end=end)
            self.act(kind)
            self.assertEqual((len(self.sent()), self.project.pending.exists(), self.results()), (1, False, [end]))

    # Ships that did not stop through Lab

    def stopped_as(self, state, **more):
        world = json.loads((self.bin/'world.json').read_text())['state']
        for member in world['members']:
            member['state'] = state
        self.set(state=dict(world, **more))

    def asked(self):
        did = json.loads((self.bin/'world.json').read_text())['did']
        return [did[r] for r in self.sent()]

    def test_disk_renumbered_by_a_restart_is_the_same_project(self):
        saved = json.loads(self.project.binding.read_text())
        self.assertNotIn('device', saved)
        self.project.binding.write_text(json.dumps(dict(saved, device=99999)))  # as older versions of Lab saved it
        self.assertTrue(self.project.refresh())
        self.project.binding.write_text(json.dumps(dict(saved, inode=1)))
        with self.assertRaisesRegex(lab.Refused, 'Workspace changed'):
            self.project.refresh()

    def test_start_settles_a_shutdown_first(self):
        self.stopped_as('exited')
        self.project.power('up')
        self.assertEqual(self.asked(), ['stop', 'up'])

    def test_a_failure_is_acknowledged_only_on_request(self):
        self.stopped_as('exited', recovery_required=True)
        with self.assertRaisesRegex(lab.Refused, '--acknowledge'):
            self.project.power('up')
        self.assertEqual((self.sent(), self.project.pending.exists()), ([], False))
        self.project.power('up', acknowledge=True)
        self.assertEqual(self.asked(), ['reconcile', 'up'])

    def test_running_ships_are_never_reconciled(self):
        self.stopped_as('running', recovery_required=True)
        with self.assertRaisesRegex(lab.Refused, 'Stop the ships first'):
            self.project.power('up', acknowledge=True)
        self.assertEqual(self.sent(), [])

    def test_a_failed_first_start_stays_linked(self):
        self.project.binding.unlink()
        self.set(end='failed', error='zod: member exited with 137 (OOM: true) SECRET')
        real = lab.Project.refresh
        with patch.object(lab.Project, 'refresh', lambda p: real(p) if p.binding.exists() else None):
            with self.assertRaisesRegex(lab.Refused, 'ran out of memory') as caught:
                self.project.power('up')
        self.assertNotIn('SECRET', str(caught.exception))
        self.assertTrue(self.project.refresh())

    def test_unresolved_earlier_change_is_reported_as_stuck(self):
        self.set(mode='refused', code='desk_outcome_unresolved')
        self.refused('desk', 'When a desk is stuck')
        self.assertFalse(self.project.pending.exists())
        self.assertIn('## When a desk is stuck', (Path(lab.__file__).parent/'docs/lab.md').read_text())


if __name__ == '__main__':
    unittest.main()
