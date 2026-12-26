"""Offline smoke-test scaffolding. Omabit, Docker and ship HTTP are replaced;
nothing here reaches a runner. The fakes in this module simulate the Hello
contract only; live evidence comes from ./lab smoke after a verified push."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import time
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


class SSEParserTests(unittest.TestCase):
    def test_single_event(self):
        events = lab.SSEParser().feed('id: 7\ndata: {"id": 1, "response": "diff", "json": []}\n\n')
        self.assertEqual(events, [('7', {'id': 1, 'response': 'diff', 'json': []})])

    def test_split_frames_across_feeds(self):
        parser = lab.SSEParser()
        self.assertEqual(parser.feed('id: 1\ndata: {"id":'), [])
        events = parser.feed(' 1, "response": "watch", "ok": "ok"}\n\n')
        self.assertEqual(events, [('1', {'id': 1, 'response': 'watch', 'ok': 'ok'})])

    def test_multiple_events_and_crlf(self):
        events = lab.SSEParser().feed('id: 1\r\ndata: {"a": 1}\r\n\r\nid: 2\r\ndata: {"a": 2}\r\n\r\n')
        self.assertEqual(events, [('1', {'a': 1}), ('2', {'a': 2})])

    def test_comments_and_multiline_data(self):
        events = lab.SSEParser().feed(': ping\ndata: {"a":\ndata: 1}\n\n')
        self.assertEqual(events, [(None, {'a': 1})])

    def test_malformed_json_raises(self):
        with self.assertRaises(ValueError):
            lab.SSEParser().feed('id: 1\ndata: {nope}\n\n')

    def test_incomplete_block_waits(self):
        self.assertEqual(lab.SSEParser().feed('id: 1\ndata: {"a": 1}\n'), [])


class FakeOpener:
    """Scripted HTTP: GET streams queued lines; PUTs are recorded."""

    def __init__(self, lines):
        self.lines, self.puts, self.deleted = list(lines), [], False
        self._pos, self._started = 0, False

    def open(self, request, timeout=None):
        if isinstance(request, str) or request.get_method() == 'GET':
            return FakeResponse(self)
        body = json.loads(request.data)
        self.puts.append(body)
        if body and body[0].get('action') == 'delete':
            self.deleted = True
        return FakeResponse(self, [])

    def next_line(self):
        if not self._started:  # A server only answers after a request.
            for _ in range(100):
                if self.puts:
                    break
                time.sleep(0.01)
            self._started = True
        if self._pos >= len(self.lines):
            raise EOFError('stream ended')
        line, self._pos = self.lines[self._pos], self._pos + 1
        return line.encode()


class FakeResponse:
    def __init__(self, opener, lines=None):
        self.opener, self.lines = opener, lines

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def readline(self):
        if self.lines is not None:
            if not self.lines:
                raise EOFError('stream ended')
            return self.lines.pop(0).encode()
        return self.opener.next_line()

    def read(self):
        return b''

    def close(self):
        pass


class FakeShip:
    def __init__(self, name, opener):
        self.name, self.url, self._opener = name, f'http://127.0.0.1:{1000 if name == "~zod" else 1001}', opener

    def session(self):
        return self._opener


class FakeServer:
    """Dynamic offline Eyre fake: answers each PUT by echoing its request id.
    diffs maps path -> initial json; poke_results is a queue of 'ok'/'err'."""

    def __init__(self, diffs=None, poke_results=None):
        import queue
        self.queue = queue.Queue()
        self.puts, self.deleted = [], False
        self.diffs = diffs or {}
        self.poke_results = list(poke_results or [])
        self._event_id = 0

    def open(self, request, timeout=None):
        if isinstance(request, str):
            return ServerResponse(self)
        body = json.loads(request.data)
        self.puts.append(body)
        for message in body:
            self._event_id += 1
            if message.get('action') == 'subscribe':
                self.queue.put(f'id: {self._event_id}\ndata: {json.dumps({"id": message["id"], "response": "subscribe", "ok": "ok"})}\n\n')
                self.queue.put(f'id: {self._event_id + 1}\ndata: {json.dumps({"id": message["id"], "response": "diff", "json": self.diffs.get(message["path"], [])})}\n\n')
                self._event_id += 1
            elif message.get('action') == 'poke':
                result = self.poke_results.pop(0) if self.poke_results else 'ok'
                payload = {'id': message['id'], 'response': 'poke',
                           'ok': 'ok' if result == 'ok' else None}
                payload.pop('ok') if result != 'ok' else None
                if result != 'ok':
                    payload['err'] = 'rejected'
                self.queue.put(f'id: {self._event_id}\ndata: {json.dumps(payload)}\n\n')
            elif message.get('action') == 'delete':
                self.deleted = True
                self.queue.put(None)
        return ServerResponse(self, [])


class ServerResponse:
    def __init__(self, server, lines=None):
        self.server, self.lines = server, lines

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def readline(self):
        if self.lines is not None:
            if not self.lines:
                raise EOFError('stream ended')
            return self.lines.pop(0).encode()
        item = self.server.queue.get()
        return b'' if item is None else item.encode()

    def read(self):
        return b''

    def close(self):
        pass


class ChannelTests(unittest.TestCase):
    def make(self, **kw):
        server = FakeServer(**kw)
        channel = lab.Channel(FakeShip('~zod', server))
        channel.open()
        self.addCleanup(channel.close)
        return channel, server

    def test_subscribe_watch_ack_and_diff(self):
        channel, server = self.make(diffs={'/entries': [['a', False]]})
        sub = channel.subscribe('/entries')
        channel.wait_watch(sub)
        channel.wait_diff(sub, lambda latest: latest == [['a', False]], timeout=5)
        deadline = time.time() + 5
        while True:
            acks = [m for body in server.puts for m in body if m.get('action') == 'ack']
            if len(acks) >= 2 or time.time() > deadline:
                break
            time.sleep(0.02)
        self.assertEqual(len(acks), 2)
        self.assertTrue(all(isinstance(m.get('event-id'), int) for m in acks))

    def test_poke_response_and_rejection(self):
        channel, _ = self.make(poke_results=['ok', 'err'])
        ok = channel.poke({'add': 'x'})
        self.assertEqual(channel.wait_response(ok)['ok'], 'ok')
        bad = channel.poke({'add': 'y'})
        self.assertIn('err', channel.wait_response(bad))

    def test_remote_poke_carries_target_ship(self):
        channel, server = self.make()
        channel.poke({'add': 'R'}, ship='zod')
        sent = server.puts[-1][0]
        self.assertEqual((sent['ship'], sent['action']), ('zod', 'poke'))

    def test_unknown_ids_do_not_crash_or_leak(self):
        channel, server = self.make(diffs={'/entries': [['a', False]]})
        sub = channel.subscribe('/entries')
        channel.wait_diff(sub, lambda latest: latest == [['a', False]], timeout=5)
        self.assertEqual(channel.snapshot(sub), [['a', False]])

    def test_stream_loss_fails_closed(self):
        opener = FakeOpener([])
        channel = lab.Channel(FakeShip('~zod', opener))
        channel.open()
        self.addCleanup(channel.close)
        with self.assertRaises(lab.TransportLost):
            channel.wait_diff(1, lambda latest: True, timeout=5)

    def test_wait_times_out(self):
        class BlockingOpener(FakeOpener):
            def next_line(self):
                if self._pos < len(self.lines):
                    return super().next_line()
                time.sleep(2)
                raise EOFError('stream ended')
        opener = BlockingOpener(['id: 41\n', 'data: {"id": 1, "response": "watch", "ok": "ok"}\n', '\n'])
        channel = lab.Channel(FakeShip('~zod', opener))
        channel.open()
        self.addCleanup(channel.close)
        sub = channel.subscribe('/entries')
        channel.wait_watch(sub)
        with self.assertRaises(lab.SmokeTimeout):
            channel.wait_diff(sub, lambda latest: False, timeout=0.3)

    def test_stream_opens_after_first_put(self):
        """Eyre creates a channel on the first PUT; GET before that is 404."""
        import urllib.error
        class LateServer(FakeServer):
            def open(self, request, timeout=None):
                if isinstance(request, str) and not self.puts:
                    raise urllib.error.HTTPError(request, 404, 'missing',
                                                 {}, io.BytesIO(b''))
                return super().open(request, timeout=timeout)
        server = LateServer(diffs={'/entries': [['a', False]]})
        channel = lab.Channel(FakeShip('~zod', server))
        channel.open()
        self.addCleanup(channel.close)
        sub = channel.subscribe('/entries')
        channel.wait_watch(sub)
        channel.wait_diff(sub, lambda latest: latest == [['a', False]], timeout=5)

    def test_close_deletes_channel(self):
        channel, server = self.make()
        self.assertTrue(channel.close())
        self.assertTrue(server.deleted)


class JournalTests(SmokeBase):
    def journal(self, run_id='run123'):
        evidence = dict(pair=list(lab.SHIPS), source_hash='a' * 64)
        return lab.SmokeJournal(self.project(), run_id, evidence,
                                dict(local='smoke-run123-L', remote='smoke-run123-R',
                                     accept='smoke-run123-A', decline='smoke-run123-B'))

    def test_journal_written_atomically_with_no_secrets(self):
        journal = self.journal()
        data = json.loads(journal.path.read_text())
        self.assertEqual(data['status'], 'running')
        self.assertEqual(data['desk'], 'hello')
        text = journal.path.read_text()
        self.assertNotIn('login', text.lower())
        self.assertNotIn('cookie', text.lower())

    def test_step_intent_before_outcome(self):
        journal = self.journal()
        journal.intent('delivery-a', request_id=7)
        self.assertEqual(json.loads(journal.path.read_text())['steps']['delivery-a']['status'], 'submitted')
        journal.outcome('delivery-a', 'passed', request_id=7)
        self.assertEqual(json.loads(journal.path.read_text())['steps']['delivery-a']['status'], 'passed')

    def test_unfinished_blocks_new_run_and_inspect_explains(self):
        journal = self.journal()
        journal.intent('delivery-a', request_id=7)
        with self.assertRaisesRegex(lab.Refused, 'Unfinished smoke run'):
            lab.require_no_unfinished(self.project())
        (info,) = lab.inspect_smoke(self.project())
        self.assertEqual((info['run_id'], info['status'], info['last_step']), ('run123', 'running', 'delivery-a'))
        self.assertIn('--cleanup run123', info['next'])

    def test_finished_journal_does_not_block(self):
        journal = self.journal()
        journal.finish('pass', cleanup='cleaned')
        self.assertEqual(lab.unfinished_smoke_journals(self.project()), [])
        lab.require_no_unfinished(self.project())

    def test_corrupt_journal_blocks(self):
        self.journal()
        (self.project().records/'smoke-bad.json').write_text('{nope')
        with self.assertRaisesRegex(lab.Refused, 'Unfinished smoke run'):
            lab.require_no_unfinished(self.project())


class FakeHelloAgent:
    """Synchronous in-memory model of desks/hello/app/hello.hoon."""

    def __init__(self, name, drop_delivery=False, skip_pending=False, accept_remote=False,
                 refuse_allow=False):
        self.name, self.entries, self.inbox, self.sends, self.seq = name, [], [], [], 0
        self.drop_delivery, self.skip_pending, self.accept_remote = drop_delivery, skip_pending, accept_remote
        self.refuse_allow = refuse_allow
        self.allowed, self.followed, self.cache = set(), set(), {}
        self.channels = []

    def snapshot(self, path):
        if path == '/entries':
            return [list(e) for e in self.entries]
        if path == '/inbox':
            return [list(e) for e in self.inbox]
        if path == '/allowed':
            return sorted(self.allowed)
        if path == '/followed':
            return [[bare, [list(e) for e in self.cache.get(bare, [])]]
                    for bare in sorted(self.followed)]
        return [list(e) for e in self.sends]

    def emit(self, path):
        for channel in self.channels:
            channel.note(path, self.snapshot(path))

    def _propagate(self):
        for follower in list(self.world.followers.get(self.name[1:], [])):
            agent = self.world.agents[follower]
            agent.cache[self.name[1:]] = [list(e) for e in self.entries]
            agent.emit('/followed')

    def apply(self, sender, payload):
        text = next(iter(payload.values())) if len(payload) == 1 else None
        key = next(iter(payload))
        if key == 'inbox':
            if sender == self.name:
                return 'err'
            self.inbox = [[sender[1:], text]] + [e for e in self.inbox if e != [sender[1:], text]]
            self.emit('/inbox')
            return 'ok'
        if sender != self.name and not (key == 'add' and self.accept_remote):
            return 'err'
        if key == 'add':
            self.entries = [[text, False, self.name[1:]]] + [e for e in self.entries if e[0] != text]
            self.emit('/entries')
            self._propagate()
        elif key == 'del':
            self.entries = [e for e in self.entries if e[0] != text]
            self.emit('/entries')
            self._propagate()
        elif key == 'send':
            target, text = payload['send']
            if target == self.name:
                self.entries = [[text, False, self.name[1:]]] + [e for e in self.entries if e[0] != text]
                self.emit('/entries')
                return 'ok'
            self.seq += 1
            self.sends.insert(0, [target[1:], text, 'pending'])
            if not self.skip_pending:
                self.emit('/sends')
            if self.drop_delivery:
                self.sends[0][2] = 'fail'
            else:
                world = self.world
                dest = world.agents[target[1:]]
                dest.inbox = [[self.name[1:], text]] + [e for e in dest.inbox if e != [self.name[1:], text]]
                dest.emit('/inbox')
                self.sends[0][2] = 'ok'
            self.emit('/sends')
        elif key == 'accept':
            sender, text = payload['accept']
            sender = sender.removeprefix('~')
            self.entries = [[text, False, sender]] + [e for e in self.entries if e[0] != text]
            self.inbox = [e for e in self.inbox if e != [sender, text]]
            self.emit('/entries')
            self.emit('/inbox')
            self._propagate()
        elif key == 'decline':
            sender, text = payload['decline']
            sender = sender.removeprefix('~')
            self.inbox = [e for e in self.inbox if e != [sender, text]]
            self.emit('/inbox')
        elif key == 'allow':
            if not self.refuse_allow:
                self.allowed.add(payload['allow'].removeprefix('~'))
            self.emit('/allowed')
        elif key == 'unallow':
            target = payload['unallow'].removeprefix('~')
            self.allowed.discard(target)
            for follower in list(self.world.followers.get(self.name[1:], [])):
                agent = self.world.agents[follower]
                agent.followed.discard(self.name[1:])
                agent.cache.pop(self.name[1:], None)
                agent.emit('/followed')
            self.world.followers[self.name[1:]] = set()
            self.emit('/allowed')
        elif key == 'follow':
            target = payload['follow'].removeprefix('~')
            if target not in self.followed:
                dest = self.world.agents.get(target)
                if dest is not None and self.name[1:] in dest.allowed:
                    self.world.followers.setdefault(target, set()).add(self.name[1:])
                    self.followed.add(target)
                    self.cache[target] = [list(e) for e in dest.entries]
            self.emit('/followed')
        elif key == 'unfollow':
            target = payload['unfollow'].removeprefix('~')
            self.followed.discard(target)
            self.cache.pop(target, None)
            self.world.followers.get(target, set()).discard(self.name[1:])
            self.emit('/followed')
        return 'ok'


class FakeHelloChannel:
    """Channel-shaped fake bound to one agent; pokes route by target ship."""

    def __init__(self, world, agent, remote_refused=False):
        self.world, self.agent, self.remote_refused = world, agent, remote_refused
        self._next_id, self._subs, self._responses = 0, {}, {}
        agent.channels.append(self)

    def open(self):
        return self

    def subscribe(self, path):
        self._next_id += 1
        rid = self._next_id
        snap = self.agent.snapshot(path)
        self._subs[rid] = {'path': path, 'latest': snap, 'history': [snap]}
        return rid

    def poke(self, payload, ship=None):
        if self.remote_refused and ship and ship != self.agent.name[1:]:
            raise lab.TransportLost(f'Channel write refused by {self.agent.name}.')
        self._next_id += 1
        rid = self._next_id
        target = self.world.agents[ship or self.agent.name[1:]]
        result = target.apply(self.agent.name, payload)
        self._responses[rid] = {'id': rid, 'response': 'poke',
                                **({'ok': 'ok'} if result == 'ok' else {'err': 'rejected'})}
        return rid

    def wait_watch(self, rid, timeout=None):
        return {'id': rid, 'response': 'watch', 'ok': 'ok'}

    def wait_response(self, rid, timeout=None):
        return self._responses[rid]

    def wait_diff(self, sub, predicate, timeout=None):
        deadline = time.monotonic() + (timeout if timeout is not None else 5)
        while time.monotonic() < deadline:
            if predicate(self._subs[sub]['latest']):
                return self._subs[sub]['latest']
            time.sleep(0.01)
        raise lab.SmokeTimeout('fake: no diff')

    def wait_history(self, sub, predicate, timeout=None):
        deadline = time.monotonic() + (timeout if timeout is not None else 5)
        while time.monotonic() < deadline:
            if predicate(self._subs[sub]['history']):
                return self._subs[sub]['history']
            time.sleep(0.01)
        raise lab.SmokeTimeout('fake: no history')

    def snapshot(self, sub):
        return self._subs[sub]['latest']

    def history(self, sub):
        return list(self._subs[sub]['history'])

    def note(self, path, snap):
        for sub in self._subs.values():
            if sub['path'] == path:
                sub['latest'] = snap
                sub['history'].append(snap)

    def close(self):
        return True


class FakeHelloWorld:
    def __init__(self, remote_refused=False, **agent_kw):
        self.remote_refused = remote_refused
        self.followers = {}
        self.agents = {'zod': FakeHelloAgent('~zod', **agent_kw),
                       'nec': FakeHelloAgent('~nec', **agent_kw)}
        for agent in self.agents.values():
            agent.world = self

    def channel_for(self, ship_name):
        return FakeHelloChannel(self, self.agents[ship_name[1:]],
                                remote_refused=self.remote_refused)


class HelloScenarioTests(SmokeBase):
    def run_smoke(self, world):
        project = self.project()
        evidence = dict(pair=list(lab.SHIPS), source_hash='a' * 64)
        with patch.object(lab, 'eligible', return_value=evidence), \
             patch.object(lab, 'Channel', lambda ship, **kw: world.channel_for(ship.name)), \
             patch.object(lab.Ship, 'fresh_session', lambda self: None):
            return lab.run_smoke(project, 'hello', project.ships(),
                                 step_timeout=2, overall=30)

    def test_happy_path_passes_and_cleans_up(self):
        world = FakeHelloWorld()
        world.agents['zod'].entries = [['keep', False, None]]
        result = self.run_smoke(world)
        self.assertEqual(result['status'], 'pass', result)
        self.assertEqual([s['name'] for s in result['steps']],
                         ['baseline', 'local-control', 'delivery-a', 'remote-restriction',
                          'accept-a', 'delivery-b', 'decline-b', 'follow', 'cleanup'])
        self.assertEqual(world.agents['zod'].entries, [['keep', False, None]])
        self.assertEqual(world.agents['zod'].inbox, [])
        self.assertEqual([s[1] for s in world.agents['nec'].sends[:2]],
                         [result['markers']['decline'], result['markers']['accept']])
        self.assertEqual(result['residue']['sends_retained'], 2)
        journal = json.loads((self.project().records / f'smoke-{result["run_id"]}.json').read_text())
        self.assertEqual((journal['status'], journal['cleanup']), ('pass', 'cleaned'))

    def test_dropped_delivery_fails_at_delivery(self):
        result = self.run_smoke(FakeHelloWorld(drop_delivery=True))
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['first_failure']['step'], 'delivery-a')

    def test_missing_pending_transition_fails(self):
        result = self.run_smoke(FakeHelloWorld(skip_pending=True))
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['first_failure']['step'], 'delivery-a')
        self.assertIn('pending', result['first_failure']['message'])

    def test_remote_add_accepted_fails(self):
        result = self.run_smoke(FakeHelloWorld(accept_remote=True))
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['first_failure']['step'], 'remote-restriction')

    def test_remote_poke_transport_refusal_records_unverified(self):
        result = self.run_smoke(FakeHelloWorld(remote_refused=True))
        self.assertEqual(result['status'], 'pass', result)
        self.assertTrue(any('Remote %add rejection is unverified' in note
                            for note in result['unverified']))

    def test_follow_refused_fails_at_follow(self):
        result = self.run_smoke(FakeHelloWorld(refuse_allow=True))
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['first_failure']['step'], 'follow')

    def test_result_is_json_serializable_and_statuses_agree(self):
        result = self.run_smoke(FakeHelloWorld())
        self.assertEqual(json.loads(json.dumps(result))['status'], 'pass')


class SmokeCliTests(SmokeBase):
    def argv(self, *args):
        return ['lab', '--project', str(self.folder), *args]

    def run_main(self, *args):
        import contextlib
        out = io.StringIO()
        with patch.object(sys, 'argv', self.argv(*args)), \
             contextlib.redirect_stdout(out):
            code = lab.main()
        return code, out.getvalue()

    def test_inspect_lists_unfinished_journal(self):
        lab.SmokeJournal(self.project(), 'run123', dict(pair=list(lab.SHIPS), source_hash='a' * 64),
                         dict(local='x-L', remote='x-R', accept='x-A', decline='x-B'))
        code, out = self.run_main('smoke', '--inspect')
        self.assertEqual(code, 1)
        self.assertIn('run123', out)
        self.assertIn('--cleanup run123', out)

    def test_inspect_empty_is_clean(self):
        code, out = self.run_main('smoke', '--inspect')
        self.assertEqual((code, out.strip()), (0, 'No unfinished smoke runs.'))

    def test_smoke_json_prints_one_object_and_exit_code(self):
        canned = dict(schema_version=1, run_id='r1', project='hello', desk='hello',
                      pair=list(lab.SHIPS), status='pass', steps=[], first_failure=None,
                      cleanup='cleaned', residue=dict(sends_retained=2),
                      unverified=[], markers=None, next_safe_action='No action.')
        with patch.object(lab, 'run_smoke', return_value=canned):
            code, out = self.run_main('smoke', '--json')
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['status'], 'pass')

    def test_smoke_json_failure_exits_nonzero(self):
        canned = dict(schema_version=1, run_id='r2', project='hello', desk='hello',
                      pair=list(lab.SHIPS), status='failed', steps=[],
                      first_failure=dict(step='delivery-a', category='assertion', message='nope'),
                      cleanup='cleaned', residue=None, unverified=[], markers=None,
                      next_safe_action='Fix it.')
        with patch.object(lab, 'run_smoke', return_value=canned):
            code, out = self.run_main('smoke', '--json')
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)['first_failure']['step'], 'delivery-a')

    def test_cleanup_removes_only_journal_markers(self):
        world = FakeHelloWorld()
        world.agents['zod'].entries = [['keep', False, None], ['x-A', False, None], ['x-L', False, None]]
        world.agents['zod'].inbox = [['nec', 'x-B'], ['nec', 'x-A'], ['nec', 'keep-me']]
        journal = lab.SmokeJournal(self.project(), 'run123', dict(pair=list(lab.SHIPS), source_hash='a' * 64),
                                   dict(local='x-L', remote='x-R', accept='x-A', decline='x-B'))
        journal.finish('uncertain', cleanup='uncertain')
        with patch.object(lab, 'eligible', return_value=dict(pair=list(lab.SHIPS), source_hash='a' * 64)), \
             patch.object(lab, 'Channel', lambda ship, **kw: world.channel_for(ship.name)), \
             patch.object(lab.Ship, 'fresh_session', lambda self: None):
            lab.cleanup_smoke(self.project(), 'run123')
        self.assertEqual(world.agents['zod'].entries, [['keep', False, None]])
        self.assertEqual(world.agents['zod'].inbox, [['nec', 'keep-me']])
        data = json.loads(journal.path.read_text())
        self.assertEqual((data['status'], data['cleanup']), ('cleaned', 'cleaned'))

    def test_cleanup_refuses_finished_journal(self):
        journal = lab.SmokeJournal(self.project(), 'run123', dict(pair=list(lab.SHIPS), source_hash='a' * 64),
                                   dict(local='x-L', remote='x-R', accept='x-A', decline='x-B'))
        journal.finish('pass', cleanup='cleaned')
        with self.assertRaisesRegex(lab.Refused, 'already pass'):
            lab.cleanup_smoke(self.project(), 'run123')


if __name__ == '__main__':
    unittest.main()
