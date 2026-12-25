"""Offline smoke-test scaffolding. Omabit, Docker and ship HTTP are replaced;
nothing here reaches a runner. The fakes in this module simulate the Hello
contract only; live evidence comes from ./lab smoke after a verified push."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import lab


class FakeOmabit:
    """Like tests/test_lab.py's Omabit, but the desk revision can move."""

    GOOD = {'create_desk': {'value': 'allow'}, 'commit': {'value': 'allow'}}

    def __init__(self, folder):
        self.folder, self.desks, self.writes, self.stages = folder, {}, [], {}
        self.gates, self.end, self.conflicts = self.GOOD, 'observed', 0
        self.uploads, self.mismatch = [], False
        self.features = [lab.FEATURE]
        self.revision = 1
        self.state = dict(id='a' * 32, runner_id='r1', generation=1, revision=1,
                          manifest={'project': 'hello'}, members=[
                              dict(state='running', published_http_port=1000 + n, container_id='c',
                                   config=dict(id=s[1:], ship=s, login_code='x'))
                              for n, s in enumerate(lab.SHIPS)])

    def __call__(self, tool, *args, **kw):
        a = list(map(str, args))
        flag = lambda name: a[a.index(name) + 1]
        if a == ['runners']:
            return [dict(name='Tellurian', runner_id='remote'), dict(name='local', runner_id='r1')]
        if a[-1] == 'hello' and tool == 'urbit-collector':
            assert flag('--expected-runner-id') == 'r1'
            return dict(runner_id='r1', access_role='operator', mode='development-managed',
                        features=self.features)
        assert flag('--runner') == 'local' and flag('--expected-runner-id') == 'r1', 'unpinned call'
        if a[0] == 'project':
            return [self.state] if a[1] == 'list' else dict(state=self.state)
        where = (flag('--instance'), flag('--desk')) if '--instance' in a else None
        target = dict(project_id='a' * 32, generation=1, instance_id=where[0], desk=where[1],
                      creator='manifest-workspace') if where else None
        if a[0] == 'desk-inspect':
            return dict(permissions=self.gates, observation=dict(
                observation=dict(exists=where in self.desks, revision=self.revision),
                selection=dict(target=dict(project_id='a' * 32, generation=1, instance_id=where[0],
                                           desk=where[1], creator='manifest-workspace'))))
        if a[0] == 'desk-app-status':
            live = [dict(name='hello', live=True)] if self.desks.get(where) else []
            return dict(observation=dict(application=dict(agents=live, expected_agents=['hello'])))
        if a[0].startswith('desk-plan-') and a[0] != 'desk-plan-commit':
            digest = str(sorted((p.name, p.read_text()) for p in Path(flag('--source-dir')).rglob('*.hoon'))) \
                if '--source-dir' in a else ''
            return dict(intent=dict(id=f'{a[0]}{len(self.writes)}', where=list(where),
                                    source_digest=digest, target=target, runtime_id='c'))
        if a[0] == 'desk-plan-commit':
            stage = self.stages[flag('--stage-id')]
            return dict(intent=dict(intent=dict(id='commit', where=stage['where'], runtime_id='c',
                                                target=stage['target'], source_digest=stage['source_digest'])),
                        review=dict(conflict_count=self.conflicts, change_count=1))
        if a[0] == 'desk-operation':
            return dict(receipt=dict(intent=self.last, steps=[dict(state=self.end)]))
        if a[0] == 'desk-stage-discard':
            del self.stages[flag('--id')]
            return None
        plan = json.loads(flag('--plan-json') if '--plan-json' in a else Path(flag('--plan-file')).read_text())
        intent = plan['intent'].get('intent', plan['intent'])
        if a[0] == 'desk-stage':
            self.uploads.append(intent['source_digest'])
            if self.mismatch and intent['where'][1] == 'hello':
                intent['source_digest'] = 'wrong'
            self.stages[intent['id']] = intent
            return dict(receipt=dict(intent=intent))
        self.last = intent
        where = tuple(intent['where'])
        self.writes.append((a[0], *where))
        if self.end == 'observed':
            self.desks[where] = a[0] == 'desk-release' or self.desks.get(where, False)
        return dict()


class SmokeBase(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict('os.environ', URBIT_LAB=str(home), XDG_STATE_HOME=str(home / 'state')))
        self.enterContext(patch('lab.time.sleep'))
        self.folder = home / 'hello'
        lab.scaffold(self.folder, 'hello')
        (self.folder / 'omabit.manifest').write_text('{"project": "hello"}')
        self.omabit = FakeOmabit(self.folder)
        self.enterContext(patch('lab.run', self.omabit))
        (self.folder / 'omabit.manifest').write_text(
            json.dumps(dict(project='hello', ships=[dict(ship=s, id=s[1:]) for s in lab.SHIPS])))
        lab.Project(self.folder).adopt('r1:' + 'a' * 32 + ':1')
        self.enterContext(patch.object(lab.Ship, 'thread', lambda self, hoon: 'loaded' if 'on-load' in hoon else 'compiled'))
        self.enterContext(patch.object(lab.Ship, 'answers', lambda *a: True))
        self.enterContext(patch.object(lab.Ship, 'origin',
                                       lambda self, state=None: self.__dict__.setdefault('_origin', object())
                                       or self.__dict__['_origin']))

    def push(self):
        project = lab.Project(self.folder)
        with project.lock():
            lab.push(project, 'hello', project.ships())

    def project(self):
        return lab.Project(self.folder)

    def progress(self):
        return json.loads(self.project().progress.read_text())


class PushEvidence(SmokeBase):
    def test_push_records_digest_and_revision_per_member(self):
        self.push()
        record = self.progress()
        for ship in lab.SHIPS:
            self.assertEqual(record[ship]['outcome'], 'verified')
            self.assertTrue(record[ship]['source_hash'])
            self.assertTrue(record[ship]['stage_digest'])
            self.assertEqual(record[ship]['revision'], 1)

    def test_legacy_string_progress_has_no_digest_evidence(self):
        self.push()
        self.project().record(self.project().progress, {'~zod': 'verified', '~nec': 'verified'})
        with self.assertRaisesRegex(lab.Refused, 'digest evidence'):
            lab.eligible(self.project(), 'hello', self.project().ships())


class Eligibility(SmokeBase):
    def test_eligible_after_complete_push(self):
        self.push()
        self.assertEqual(lab.eligible(self.project(), 'hello', self.project().ships())['desk'], 'hello')

    def test_hoon_only_edit_refused(self):
        self.push()
        (self.folder / 'desks/hello/app/hello.hoon').write_text(
            (self.folder / 'desks/hello/app/hello.hoon').read_text() + '\n:: edited\n')
        with self.assertRaisesRegex(lab.Refused, 'Source changed'):
            lab.eligible(self.project(), 'hello', self.project().ships())

    def test_partial_push_refused(self):
        self.enterContext(patch.object(lab.Ship, 'answers', lambda ship, desk, root=None: ship.name == '~zod'))
        with self.assertRaises(lab.Refused):
            self.push()
        with self.assertRaisesRegex(lab.Refused, 'not complete'):
            lab.eligible(self.project(), 'hello', self.project().ships())

    def test_live_revision_drift_refused(self):
        self.push()
        self.omabit.revision = 2
        with self.assertRaisesRegex(lab.Refused, 'revision'):
            lab.eligible(self.project(), 'hello', self.project().ships())

    def test_missing_evidence_refused(self):
        self.push()
        self.project().progress.unlink()
        with self.assertRaisesRegex(lab.Refused, 'No push evidence'):
            lab.eligible(self.project(), 'hello', self.project().ships())

    def test_other_desk_refused(self):
        self.push()
        with self.assertRaisesRegex(lab.Refused, 'bound to %hello'):
            lab.eligible(self.project(), 'other', self.project().ships())

    def test_answers_failure_refused(self):
        self.push()
        self.enterContext(patch.object(lab.Ship, 'answers', lambda *a: False))
        with self.assertRaisesRegex(lab.Refused, 'does not answer'):
            lab.eligible(self.project(), 'hello', self.project().ships())


if __name__ == '__main__':
    unittest.main()
