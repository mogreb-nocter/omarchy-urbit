"""Offline. Omabit, Docker and ship HTTP are replaced; nothing here reaches a runner."""
import contextlib
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import lab

GOOD = {'create_desk': {'value': 'allow'}, 'commit': {'value': 'allow'}}
LOG = '''clay: %a build failed [%hello-check 0v1 /app/hello/hoon]
/app/hello/hoon::[1 1].[3 3]>
/app/hello/hoon::[2 5].[2 9]>
kiln: activation failed into %groups; retrying sync
-find.oops
'''


class Omabit:
    """A runner with one project and two ships, recording every write."""
    def __init__(self, folder):
        self.folder, self.desks, self.writes, self.stages = folder, {}, [], {}
        self.gates, self.end, self.conflicts = GOOD, 'observed', 0
        self.uploads, self.mismatch = [], False
        self.features = [lab.FEATURE]
        self.state = dict(id='a' * 32, runner_id='r1', generation=1, revision=1, manifest={'project': 'hello'}, members=[
            dict(state='running', published_http_port=1000 + n, container_id='c',
                 config=dict(id=s[1:], ship=s, login_code='x')) for n, s in enumerate(lab.SHIPS)])

    def __call__(self, tool, *args, **kw):
        a = list(map(str, args))
        flag = lambda name: a[a.index(name) + 1]
        if a == ['runners']:
            return [dict(name='Tellurian', runner_id='remote'), dict(name='local', runner_id='r1')]
        if a[-1] == 'hello' and tool == 'urbit-collector':
            assert flag('--expected-runner-id') == 'r1'
            return dict(runner_id='r1', access_role='operator', mode='development-managed', features=self.features)
        assert flag('--runner') == 'local' and flag('--expected-runner-id') == 'r1', 'unpinned call'
        if a[0] == 'project':
            return [self.state] if a[1] == 'list' else dict(state=self.state)
        where = (flag('--instance'), flag('--desk')) if '--instance' in a else None
        target = dict(project_id='a'*32, generation=1, instance_id=where[0], desk=where[1], creator='manifest-workspace') if where else None
        if a[0] == 'desk-inspect':
            return dict(permissions=self.gates, observation=dict(
                observation=dict(exists=where in self.desks, revision=1),
                selection=dict(target=dict(project_id='a' * 32, generation=1, instance_id=where[0], desk=where[1], creator='manifest-workspace'))))
        if a[0] == 'desk-app-status':
            live = [dict(name='hello', live=True)] if self.desks.get(where) else []
            return dict(observation=dict(application=dict(agents=live, expected_agents=['hello'])))
        if a[0].startswith('desk-plan-') and a[0] != 'desk-plan-commit':
            digest = str(sorted((p.name, p.read_text()) for p in Path(flag('--source-dir')).rglob('*.hoon'))) \
                if '--source-dir' in a else ''
            return dict(intent=dict(id=f'{a[0]}{len(self.writes)}', where=list(where), source_digest=digest, target=target, runtime_id='c'))
        if a[0] == 'desk-plan-commit':
            stage = self.stages[flag('--stage-id')]
            return dict(intent=dict(intent=dict(id='commit', where=stage['where'], runtime_id='c', target=stage['target'], source_digest=stage['source_digest'])),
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


class Lab(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict('os.environ', URBIT_LAB=str(home), XDG_STATE_HOME=str(home / 'state')))
        self.out = io.StringIO()
        self.enterContext(redirect_stdout(self.out))
        self.enterContext(patch('lab.time.sleep'))
        self.folder = home / 'hello'
        lab.scaffold(self.folder, 'hello')
        (self.folder / 'omabit.manifest').write_text('{"project": "hello"}')
        self.omabit = Omabit(self.folder)
        self.enterContext(patch('lab.run', self.omabit))
        (self.folder/'omabit.manifest').write_text(json.dumps(dict(project='hello', ships=[dict(ship=s,id=s[1:]) for s in lab.SHIPS])))
        lab.Project(self.folder).adopt('r1:' + 'a'*32 + ':1')
        self.results = []  # Replies from the ship; anything not listed passes.
        self.enterContext(patch.object(lab.Ship, 'thread', self.thread))
        self.enterContext(patch.object(lab.Ship, 'answers', lambda *a: True))
        self.enterContext(patch.object(lab.Ship, 'log', lambda *a: LOG))

    def thread(self, hoon):
        kind = 'loaded' if 'on-load' in hoon else 'compiled'
        return next((reply for match, reply in self.results if match in hoon), kind)

    def push(self):
        project = lab.Project(self.folder)
        with project.lock():
            lab.push(project, 'hello', project.ships())

    def live(self):
        return [w for w in self.omabit.writes if not w[2].endswith('-check')]

    def test_copy_cannot_control_original(self):
        import shutil
        copy = self.folder.parent / 'copy'
        shutil.copytree(self.folder, copy)
        with self.assertRaisesRegex(lab.Refused, 'folder|adopt'):
            lab.Project(copy).ships()
        self.assertFalse(self.omabit.writes)

    def test_original_edit_during_check_is_not_deployed(self):
        original = self.folder/'desks/hello/app/hello.hoon'
        def edit(ship, hoon):
            original.write_text('unchecked')
            return 'compiled'
        with patch.object(lab.Ship, 'thread', edit):
            self.push()
        self.assertNotIn('unchecked', str(self.omabit.uploads))

    def test_bad_stage_never_commits(self):
        self.omabit.mismatch = True
        with self.assertRaisesRegex(lab.Refused, 'digest'):
            self.push()
        self.assertFalse([w for w in self.live() if w[0] == 'desk-commit'])

    def test_interruption_blocks_replay_and_records_partial(self):
        with patch.object(lab.Ship, 'answers', lambda ship, desk, root: ship.name == '~zod'):
            with self.assertRaises(lab.Refused):
                self.push()
        self.assertIn('~zod', str(lab.Project(self.folder).progress.exists() and lab.Project(self.folder).progress.read_text()))
        self.omabit.end = 'uncertain'
        with self.assertRaises(lab.Refused):
            self.push()
        before = list(self.omabit.writes)
        with self.assertRaises(lab.Refused):
            self.push()
        self.assertEqual(before, self.omabit.writes)
        self.omabit.end = 'observed'
        p = lab.Project(self.folder)
        p.recover()
        self.assertFalse(p.pending.exists())
        self.assertEqual(before, self.omabit.writes)

    def test_changed_loopback_member_refused_before_login(self):
        ship = lab.Project(self.folder).ships()[0]
        self.omabit.state['members'][0]['published_http_port'] += 1
        with patch('urllib.request.build_opener') as opener, self.assertRaisesRegex(lab.Refused, 'origin'):
            ship.session()
        opener.assert_not_called()

    def test_wrong_members_refused_before_initial_up(self):
        project = lab.Project(self.folder)
        project.binding.unlink()
        (self.folder/'omabit.manifest').write_text('{"project":"hello","ships":[]}')
        calls = []
        def remote(*args, **kwargs):
            calls.append(args[:2])
            if args[:2] == ('project','up'):
                self.fail('sent malformed manifest')
            return []
        with patch.object(project.runner, 'omabit', remote), self.assertRaises(lab.Refused):
            project.power('up')
        self.assertNotIn(('project','up'), calls)

    def test_project_receipt_after_timeout_never_replays(self):
        project = lab.Project(self.folder)
        writes = []
        def remote(*args, **kwargs):
            if args[:2] == ('project','stop'):
                writes.append(args[args.index('--request-id')+1])
                raise subprocess.TimeoutExpired('omabit', 60)
            if args[:2] == ('project','operation'):
                self.assertEqual(args[-1], writes[0])
                return dict(request=dict(request_id=writes[0], project='hello', action='stop'), status='succeeded')
            return self.omabit('omabit', *args, '--runner','local','--expected-runner-id','r1')
        with patch.object(project.runner, 'omabit', remote):
            with self.assertRaises(subprocess.TimeoutExpired):
                project.power('stop')
            project.recover()
        self.assertEqual(len(writes), 1)
        self.assertFalse(project.pending.exists())

    def test_unavailable_tools_do_not_prevent_edit(self):
        with patch('lab.Runner', side_effect=AssertionError), patch('lab.launch') as launch:
            lab.menu('edit', 'hello')
            lab.menu('agent', 'hello')
        self.assertEqual([c.args[1] for c in launch.call_args_list], [self.folder]*2)

        argv = launch.call_args_list[-1].args[0]
        self.assertEqual(argv[-1], 'agent-start')
        self.assertNotIn('omarchy-agent', argv)

    def test_agent_follows_default_notifies_once(self):
        with patch('builtins.input', side_effect=AssertionError), patch('lab.subprocess.check_output',
                side_effect=['hermes', 'claude', 'pi', 'local']) as select, patch('lab.os.execvp') as start, \
                patch('lab.subprocess.run') as notice, patch('lab.shutil.which', return_value='/usr/bin/tool'):
            notice.return_value.returncode = 0
            for argv in (['hermes', 'chat', '--tui'], ['claude'], ['pi'],
                         ['omarchy-agent', '--inline', '--agent', 'local']):
                lab.agent_start()
                start.assert_called_with(argv[0], argv)
            self.assertEqual(select.call_count, 4)
            notice.assert_called_once()
            self.assertIn('Omarchy', notice.call_args.args[0][-1])

    def test_agent_never_guesses_or_runs_arbitrary_defaults(self):
        with patch('lab.subprocess.check_output', side_effect=['', '../../x', 'claude']), \
                patch('lab.os.execvp') as start, patch('lab.shutil.which', return_value=None), \
                patch('lab.subprocess.run'):
            for _ in range(3):
                self.assertEqual(lab.agent_start(), 1)
            start.assert_not_called()

    def test_scaffold_is_complete_and_runnable(self):
        text = [p for p in self.folder.rglob('*') if p.is_file()]
        self.assertFalse([p for p in text if '__NAME__' in p.name + p.read_text()])
        self.assertTrue((self.folder / 'desks/hello/app/hello/index.html').is_file())
        self.assertTrue((self.folder / 'lab').stat().st_mode & 0o100)
        self.assertEqual((self.folder / '.gitignore').read_text(), '.lab/\nomabit.manifest\n')
        for name in ('../x', 'Hello', 'a b', 'x-check', ''):
            with self.assertRaises(lab.Refused):
                lab.new(name)

    def test_push_checks_first_then_updates_both_ships_and_cleans_up(self):
        self.push()
        first = [w[2] for w in self.omabit.writes].index('hello')
        self.assertTrue(all(w[2] == 'hello-check' for w in self.omabit.writes[:first]))
        self.assertEqual({w[1][-3:] for w in self.live()}, {'zod', 'nec'})
        # The check desk never runs an agent: two desks cannot own the same one.
        self.assertFalse([w for w in self.omabit.writes if w[0] == 'desk-release' and w[2].endswith('-check')])
        self.assertEqual(self.omabit.stages, {})
        self.assertFalse(list(lab.Project(self.folder).records.glob('stage-*')))

    def test_unknown_file_type_is_refused_before_anything_is_sent(self):
        desk = self.folder/'desks/hello'
        (desk/'desk.docket-0').write_text('~')
        with self.assertRaisesRegex(lab.Refused, 'desk.docket-0 needs mar/docket-0.hoon'):
            self.push()
        self.assertEqual((self.omabit.writes, self.omabit.uploads), (type(self.omabit.writes)(), type(self.omabit.uploads)()))
        (desk/'mar/docket-0.hoon').write_text('::')
        self.push()
        self.assertTrue(self.live())

    def test_compile_error_shows_the_place_and_never_reaches_the_app(self):
        self.results = [('/app/hello/hoon', 'failed')]
        with self.assertRaisesRegex(lab.Refused, 'does not compile'):
            self.push()
        self.assertEqual(self.live(), [])
        self.assertIn('app/hello.hoon:2:5', self.out.getvalue())
        self.assertIn('-find.oops', self.out.getvalue())
        self.assertNotIn('kiln', self.out.getvalue())

    def test_upgrade_that_would_crash_on_either_ship_updates_neither(self):
        self.push()
        self.omabit.writes.clear()
        for ship in lab.SHIPS:
            with patch.object(lab.Ship, 'thread', lambda s, hoon: 'nest-fail\n-have.%~'
                              if s.name == ship and 'on-load' in hoon else 'compiled' if 'on-load' not in hoon else 'loaded'):
                with self.assertRaisesRegex(lab.Refused, rf"on-load crashes on {ship}'s saved data\n    nest-fail"):
                    self.push()
            self.assertEqual(self.live(), [])

    def test_no_permission_means_no_write(self):
        self.omabit.gates = dict(GOOD, commit={'value': 'block'})
        with self.assertRaisesRegex(lab.Refused, 'needs your permission first: Commit to Clay'):
            self.push()
        self.assertEqual(self.omabit.writes, [])

    def test_uncertain_write_stops_without_a_retry(self):
        self.push()
        self.omabit.writes.clear()
        self.omabit.end = 'uncertain'
        with self.assertRaisesRegex(lab.Refused, 'Do not retry'):
            self.push()
        self.assertEqual(len(self.omabit.writes), 1)
        self.assertTrue(list(lab.Project(self.folder).records.glob('*-receipt.json')))

    def test_changes_made_elsewhere_are_not_overwritten(self):
        self.omabit.conflicts = 1
        with self.assertRaisesRegex(lab.Refused, 'changed outside Lab'):
            self.push()
        self.assertFalse([w for w in self.omabit.writes if w[0] == 'desk-commit'])

    def test_needs_running_ships_and_a_capable_runner(self):
        self.omabit.state['members'][1]['state'] = 'stopped'
        with self.assertRaisesRegex(lab.Refused, 'not running'):
            self.push()
        self.omabit.features = []
        with self.assertRaisesRegex(lab.Refused, lab.FEATURE):
            self.push()
        self.assertEqual(self.omabit.writes, [])

    def test_two_writers_cannot_share_a_project(self):
        with lab.Project(self.folder).lock(), self.assertRaisesRegex(lab.Refused, 'Another Lab'):
            self.push()


class Review(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(contextlib.chdir(self.folder))
        self.git('init', '-q')
        self.notes = self.enterContext(patch('lab.agent_notice'))
        self.enterContext(patch('shutil.which', return_value='/usr/bin/hunk'))
        for name in ('kept', 'staged', 'omabit.manifest'):
            (self.folder/name).write_text('one\n')

    def git(self, *args):
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', *args], check=True,
                              capture_output=True, text=True).stdout

    def shown(self):
        """The files Git lists for exactly the revision and paths Hunk was given."""
        with patch('os.execvp') as run:
            self.assertEqual(lab.review_start(), 0)
        (tool, argv), _ = run.call_args
        self.assertEqual((tool, argv[0]), ('hunk', 'hunk'))
        paths = argv[argv.index('--'):]
        if argv[1] == 'show':
            return 'commit', set(self.git('show', '--format=', '--name-only', *paths).split())
        self.assertEqual(argv[1:4], ['diff', 'HEAD', '--watch'])  # Plain diff would hide staged work.
        return 'work', {line[3:] for line in self.git('status', '--porcelain', *paths).splitlines()}

    def test_shows_all_work_since_the_last_commit_but_never_the_login_codes(self):
        self.git('add', '.')
        self.git('commit', '-qm', 'one')
        self.assertEqual(self.shown(), ('commit', {'kept', 'staged'}))
        (self.folder/'omabit.manifest').write_text('two\n')
        self.assertEqual(self.shown(), ('commit', {'kept', 'staged'}))
        for name in ('kept', 'staged', 'new'):
            (self.folder/name).write_text('two\n')
        self.git('add', 'staged')
        self.assertEqual(self.shown(), ('work', {'kept', 'staged', 'new'}))
        self.notes.assert_not_called()

    def test_says_why_it_cannot_open(self):
        with patch('os.execvp') as run:
            self.assertEqual(lab.review_start(), 1)  # No commit to compare with.
            with patch('shutil.which', return_value=None):
                self.assertEqual(lab.review_start(), 1)
        run.assert_not_called()
        self.assertEqual([('commit' in c.args[0], 'Hunk' in c.args[0]) for c in self.notes.call_args_list],
                         [(True, False), (False, True)])


class Tools(unittest.TestCase):
    def test_uses_the_active_release_not_the_plugin_pin(self):
        with tempfile.TemporaryDirectory() as d, patch.dict('os.environ', XDG_STATE_HOME=d, XDG_CACHE_HOME='/cache'):
            state = Path(d) / 'omabit/bootstrap/state.json'
            with self.assertRaisesRegex(lab.Refused, 'not set up'):
                lab.tools()
            state.parent.mkdir(parents=True)
            state.write_text(json.dumps({'profiles': {'default': {'active': 'b' * 64}}}))
            self.assertEqual(lab.tools(), Path('/cache/omabit/releases') / ('b' * 64) / 'bin')

    def test_reads_the_last_progress_record_and_reports_errors_plainly(self):
        reply = lambda code, out: subprocess.CompletedProcess([], code, out, 'noise')
        with patch('lab.tools', return_value=Path('/x')), patch('subprocess.run') as run:
            run.return_value = reply(0, '{"n": 1}\n{"n": 2}\n')
            self.assertEqual(lab.run('omabit', 'x'), {'n': 2})
            run.return_value = reply(1, '{"error":"private data"}')
            with self.assertRaisesRegex(lab.Refused, '^Omabit unavailable'):
                lab.run('omabit', 'x')

    def test_jam(self):
        # (jam 0), (jam 1), (jam 'abc') as computed by a ship's encoding rules.
        self.assertEqual([int.from_bytes(lab.jam(n), 'little') for n in (0, 1)], [2, 12])
        n = int.from_bytes(b'abc', 'little')
        bits = int.from_bytes(lab.jam(n), 'little') >> 1
        size = (bits & -bits).bit_length() - 1
        width = 1 << size - 1 | bits >> size + 1 & (1 << size - 1) - 1
        self.assertEqual((width, bits >> 2 * size), (n.bit_length(), n))


if __name__ == '__main__':
    unittest.main()
