"""Create, check and run Urbit apps on two disposable ships.

Omabit owns the ships and every write to them. Lab adds a project folder, a
compile check with readable errors, and one short loop for people and agents.
"""
import argparse
import contextlib
import io
import tempfile
import hashlib
import functools
import urllib.parse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import http.cookiejar
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

HOME = Path.home()
NAME = re.compile('[a-z][a-z0-9-]{0,30}')
HEX = re.compile('[0-9a-f]{64}')
FEATURE = 'project-workspace-desks-v1'
SHIPS = ('~zod', '~nec')
LOCATION = re.compile(r'/(\S+?)/(\w+)::?<?\[([\d.]+) ([\d.]+)\]\.\[([\d.]+) ([\d.]+)\]>?')


class Refused(Exception):
    pass


def require(ok, why='Omabit returned something unexpected. Nothing further was done.'):
    if not ok:
        raise Refused(why)


def say(*lines):
    print(*lines, sep='\n', flush=True)


# --- Omabit ------------------------------------------------------------------

@functools.cache
def tools():
    """The active Omabit release. The plugin's own wrapper always runs its pinned one."""
    state = Path(os.getenv('XDG_STATE_HOME') or HOME/'.local/state') / 'omabit/bootstrap/state.json'
    try:
        active = json.loads(state.read_text())['profiles']['default']['active']
    except (OSError, ValueError, KeyError):
        raise Refused('Omabit is not set up on this computer.') from None
    require(isinstance(active, str) and HEX.fullmatch(active), 'Omabit has no active release.')
    return Path(os.getenv('XDG_CACHE_HOME') or HOME/'.cache') / 'omabit/releases' / active / 'bin'


def run(tool, *args, timeout=60, codes=(0,)):
    try:
        reply = subprocess.run([str(tools()/tool), *map(str, args)], stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise Refused('The active Omabit release is missing its tools. Reload Omabit.') from None
    if reply.returncode not in codes:
        # Never echo CLI errors: nested workspace records contain credentials.
        if 'desk_outcome_unresolved' in reply.stdout + reply.stderr:
            raise Refused('desk_outcome_unresolved')
        raise Refused('Omabit unavailable or request refused. Check Setup and saved operations.')
    # Project operations print a progress record per line. The last one is the result.
    text, result = reply.stdout.strip(), None
    while text:
        result, end = json.JSONDecoder().raw_decode(text)
        text = text[end:].lstrip()
    return result


class Runner:
    """This computer's runner only. Lab never develops on a remote host."""
    def __init__(self):
        rows = [r for r in run('urbit-collector', 'runners') if r['name'] == 'local']
        require(len(rows) == 1, 'No local Omabit runner. Finish Omabit setup on this computer first.')
        self.id = rows[0]['runner_id']
        hello = run('urbit-collector', '--runner', 'local', '--expected-runner-id', self.id, 'hello')
        require(hello['runner_id'] == self.id and hello['access_role'] == 'operator'
                and hello['mode'] == 'development-managed', 'Lab needs operator access to a development runner.')
        require(FEATURE in hello['features'],
                'This Omabit cannot put code on project ships yet (needs ' + FEATURE + ', Omabit PR #30).')

    def omabit(self, *args, **kw):
        head = 2 if args[0] == 'project' else 1
        return run('omabit', *args[:head], '--runner', 'local', '--expected-runner-id', self.id, *args[head:], **kw)


# --- Project -----------------------------------------------------------------

def lab_home():
    return Path(os.getenv('URBIT_LAB') or HOME/'Work/Urbit')


def projects():
    return sorted(p.parent for p in lab_home().glob('*/omabit.manifest') if (p.parent/'desks').is_dir())


def new(name):
    require(NAME.fullmatch(name), 'Use a short lowercase name that starts with a letter.')
    require(not name.endswith('-check'), 'Names ending in -check are reserved for the check desk.')
    folder = lab_home()/name
    require(not folder.exists(), f'{folder} already exists.')
    draft = folder.with_name(f'.{name}-{secrets.token_hex(4)}')
    draft.mkdir(parents=True, mode=0o700)
    try:
        run('omabit', 'project', 'init', '--project', name, '--manifest', draft/'omabit.manifest')
        (draft/'omabit.manifest').chmod(0o600)
        manifest = json.loads((draft/'omabit.manifest').read_text())
        manifest['description'] = f'Development ships for %{name}'
        manifest['budgets'] = dict(memory_gib=8, cpu_cores=4, disk_gib=40)
        manifest['defaults']['native_control'] = False
        manifest['ships'] = [dict(s, http_port=0) for s in manifest['ships'] if s['ship'] in SHIPS]
        require([s['ship'] for s in manifest['ships']] == list(SHIPS))
        (draft/'omabit.manifest').write_text(json.dumps(manifest, indent=2) + '\n')
        scaffold(draft, name)
        for args in (['init', '-q'], ['add', '-A'],
                     ['-c', 'commit.gpgsign=false', 'commit', '-qm', f'New Urbit app: {name}']):
            reply = subprocess.run(['git', *args], cwd=draft, capture_output=True, text=True)
            require(reply.returncode == 0, 'git: ' + reply.stderr.strip()[:200])
        draft.rename(folder)
    except BaseException:
        shutil.rmtree(draft, ignore_errors=True)
        raise
    return folder


def scaffold(folder, name):
    template = Path(__file__).resolve().parent/'template'
    for source in sorted(p for p in template.rglob('*') if p.is_file()):
        relative = str(source.relative_to(template)).replace('__NAME__', name)
        target = folder/('.gitignore' if relative == 'gitignore' else relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source.read_text().replace('__NAME__', name))
    entry = folder/'lab'
    entry.write_text('#!/bin/sh\n# Runs Lab for this project, wherever you call it from.\n'
                     'lab="${XDG_CONFIG_HOME:-$HOME/.config}/omarchy/plugins/berman.urbit/lab.py"\n'
                     'exec python3 -IB "${URBIT_LAB_TOOL:-$lab}" --project "$(dirname "$(realpath "$0")")" "$@"\n')
    entry.chmod(0o755)


class Project:
    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        try:
            self.name = json.loads((self.folder/'omabit.manifest').read_text())['project']
        except (OSError, ValueError, KeyError):
            raise Refused(f'{self.folder} is not a Lab project.') from None
        require(isinstance(self.name, str) and NAME.fullmatch(self.name)
                and self.folder == lab_home().resolve()/self.name
                and not (self.folder/'omabit.manifest').is_symlink(), 'Unexpected project folder or name.')
        self.desks = sorted(p.name for p in (self.folder/'desks').glob('*') if p.is_dir())
        require(self.desks and all(NAME.fullmatch(d) and not d.endswith('-check') for d in self.desks),
                'Expected at least one app folder in desks/.')
        self.runner = Runner()
        self.records = Path(os.getenv('XDG_STATE_HOME') or HOME/'.local/state')/'urbit-lab'/self.name
        self.records.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.binding = self.records/'binding.json'
        self.pending = self.records/'pending.json'
        self.progress = self.records/'push.json'
        self.state = None

    def source(self, desk):
        return self.folder/'desks'/desk

    def record(self, path, data):
        with tempfile.NamedTemporaryFile(dir=self.records, mode='w', delete=False) as tmp:
            json.dump(data, tmp)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
        fd = os.open(self.records, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def observe(self):
        state = self.runner.omabit('project', 'observe', '--project', self.name)['state']
        local = json.loads((self.folder/'omabit.manifest').read_text())
        def pair(rows):
            ids = {s['ship']: s['id'] for s in rows}
            require(len(rows) == len(ids) == len(set(ids.values())) == 2 and set(ids) == set(SHIPS),
                    'Expected exactly two distinct project members.')
            return ids
        ids = pair(local['ships'])
        require(state['runner_id'] == self.runner.id and state['manifest']['project'] == local['project'] == self.name
                and re.fullmatch('[a-f0-9]{32}', state['id']) and state['generation'] > 0
                and pair([m['config'] for m in state['members']]) == ids, 'Workspace identity mismatch.')
        info = self.folder.stat()
        return state, dict(folder=str(self.folder), inode=info.st_ino, device=info.st_dev, runner=self.runner.id,
                           workspace=state['id'], generation=state['generation'], members=ids)

    def adopt(self, confirmation):
        state, identity = self.observe()
        token = f"{self.runner.id}:{state['id']}:{state['generation']}"
        require(confirmation == token, f'Confirm {self.folder} and {identity["members"]}. Run: ./lab adopt {token}')
        self.record(self.binding, identity)

    def refresh(self):
        if not self.binding.exists():
            saved = self.runner.omabit('project', 'list') or []
            require(not any(p['manifest']['project'] == self.name for p in saved),
                    'Existing workspace. Review it with ./lab adopt before use.')
            self.state = None
            return None
        state, identity = self.observe()
        require(identity == json.loads(self.binding.read_text()), 'Workspace changed. Review ./lab adopt first.')
        self.state = state
        return state

    def ships(self):
        """Running members by ship name, in a fixed order."""
        state = self.refresh()
        require(state, f'{self.name} has no ships yet. Run: ./lab up')
        members = {m['config']['ship']: m for m in state['members'] if m['config']['ship'] in SHIPS}
        require(set(members) == set(SHIPS), 'Lab needs exactly one ~zod and one ~nec in this project.')
        require(all(m['state'] == 'running' for m in members.values()), 'The ships are not running. Run: ./lab up')
        return [Ship(self, members[s]) for s in SHIPS]

    @contextmanager
    def lock(self, recovery=False):
        """One writer per project, so a person and an agent cannot push at once."""
        self.records.mkdir(mode=0o700, exist_ok=True)
        with open(self.records/'lock', 'a') as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Refused('Another Lab command is using this project.') from None
            require(recovery or not self.pending.exists(), 'Interrupted operation. Run ./lab recover; do not retry.')
            key = json.loads(self.binding.read_text())['workspace'] if self.binding.exists() else self.name
            scope = hashlib.sha256(f'{self.runner.id}:{key}'.encode()).hexdigest()
            with open(self.records.parent/(scope+'.lock'), 'a') as workspace:
                try:
                    fcntl.flock(workspace, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise Refused('Another Lab command holds this workspace.') from None
                yield

    def save(self, name, data):
        """Keep every plan before it is submitted."""
        path = self.records/f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S%f}-{name}.json"
        self.record(path, data)
        return path

    def begin(self, kind, operation, **details):
        require(not self.pending.exists(), 'Interrupted. Run ./lab recover.')
        self.record(self.pending, dict(kind=kind, id=operation, runner=self.runner.id,
                                      folder=str(self.folder), **details))

    def finish(self, result):
        self.save('receipt', dict(request=json.loads(self.pending.read_text()), result=result))
        self.pending.unlink()

    def recover(self):
        require(self.pending.exists(), 'No pending operation.')
        p = json.loads(self.pending.read_text())
        require(p['runner'] == self.runner.id and p['folder'] == str(self.folder))
        if p['kind'] == 'project':
            op = self.runner.omabit('project', 'operation', '--project', self.name, '--request-id', p['id'])
            req = op['request']
            require(req['request_id'] == p['id'] and req['project'] == self.name and req['action'] == p['action'])
            require(op['status'] in ('succeeded', 'failed', 'interrupted'), 'Project still pending.')
            if op['status'] == 'succeeded' and p['first']:
                state, identity = self.observe()
                require(state['operation']['request']['request_id'] == p['id'], 'First-start identity unknown.')
                self.record(self.binding, identity)
            self.finish(op['status'])
            require(op['status'] == 'succeeded', 'Project operation failed or interrupted. Inspect Omabit.')
        else:
            self.refresh()
            require(p['target']['project_id'] == self.state['id'] and p['target']['generation'] == self.state['generation'])
            command = 'desk-stage-status' if p['kind'] == 'stage' else 'desk-operation'
            receipt = self.runner.omabit(command, '--id', p['id'])['receipt']
            require(receipt['intent']['id'] == p['id'] and receipt['intent']['target'] == p['target'])
            result = 'uploaded' if p['kind'] == 'stage' else receipt['steps'][-1]['state']
            require(result in ('uploaded', 'observed', 'blocked', 'rejected'), 'Still unresolved. Do not retry.')
            self.finish(result)
            say(result)

    def power(self, action):
        state = self.refresh()
        if not state:
            manifest = json.loads((self.folder/'omabit.manifest').read_text())
            require(manifest['project'] == self.name and len(manifest['ships']) == 2
                    and {(m['id'], m['ship']) for m in manifest['ships']} == {('zod','~zod'), ('nec','~nec')},
                    'First start requires exactly zod and nec.')
        args = ['--project', self.name] if state else ['--manifest', self.folder/'omabit.manifest']
        require(state or action == 'up', f'{self.name} has no ships yet. Run: ./lab up')
        request = f'lab-{action}-{secrets.token_hex(12)}'
        self.save(action, dict(request_id=request, project=self.name))
        if not state:
            say('First start: Omabit downloads and boots two ships. This can take a while.')
        self.begin('project', request, action=action, first=not state)
        self.runner.omabit('project', action, *args, '--revision', str(state['revision'] if state else 0), '--request-id', request, timeout=1800)
        self.recover()
        self.refresh()
        wanted = 'running' if action == 'up' else 'stopped'
        require(all(m['state'] in ((wanted,) if action == 'up' else ('stopped', 'exited'))
                    for m in self.state['members']), 'Omabit finished, but the ships are not all ' + wanted + '.')
        say(f'{self.name}: ships {wanted}.')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Ship:
    def __init__(self, project, member):
        self.project, self.member = project, member
        self.name = member['config']['ship']
        self.instance = f"ws-{project.state['id'][:12]}-{member['config']['id']}"
        self.url = f"http://127.0.0.1:{member['published_http_port']}"
        self.runtime = member.get('container_id')
        self.web = None

    # Reads

    def omabit(self, command, *args, **kw):
        return self.project.runner.omabit(command, *args, **kw)

    def target(self, target, desk):
        require(target == dict(project_id=self.project.state['id'], instance_id=self.instance,
                               generation=self.project.state['generation'], creator='manifest-workspace', desk=desk),
                'Desk target changed.')

    def desk(self, desk):
        reply = self.omabit('desk-inspect', '--instance', self.instance, '--desk', desk)
        seen = reply['observation']
        self.target(seen['selection']['target'], desk)
        gates = reply['permissions']
        missing = [label for key, label in (('create_desk', 'Create new desks'), ('commit', 'Commit to Clay'))
                   if gates[key]['value'] != 'allow']
        return seen['observation'], missing

    def allowed(self, desk):
        missing = self.desk(desk)[1]
        if missing:
            raise Refused(f'{self.name} needs your permission first: {" and ".join(missing)}.\n'
                          'Omabit → Setup → App development and publishing\n'
                          f'Choose {self.project.name} / {self.member["config"]["id"]}, allow both, leave Publish '
                          'blocked, then Save permissions.')

    def origin(self):
        state = self.project.refresh()
        m = next(m for m in state['members'] if m['config']['ship'] == self.name)
        port = m.get('published_http_port')
        require(type(port) is int and 0 < port <= 65535 and self.url == f'http://127.0.0.1:{port}'
                and self.runtime and self.runtime == m.get('container_id') and m['state'] == 'running',
                'Member origin changed. Reopen the project.')
        web = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(),
                                          urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        with web.open(self.url + '/~/host', timeout=4) as reply:
            require(reply.read(128).decode().strip() == self.name, 'Wrong ship origin.')
        return web

    def session(self):
        if self.web:
            return self.web
        web = self.origin()
        code = self.member['config'].get('login_code')
        require(code, 'Missing development login.')
        try:
            web.open(self.url + '/~/login', urllib.parse.urlencode({'password': code}).encode(), timeout=10).close()
        except urllib.error.HTTPError as e:
            e.close()
            require(e.code in (302, 303, 307), 'Sign-in refused.')
        with web.open(self.url + '/~/name', timeout=5) as reply:
            require(reply.read(128).decode().strip() == self.name, 'Authenticated identity mismatch.')
        self.web = web
        return web

    def thread(self, hoon):
        request = urllib.request.Request(self.url + '/spider/base/ted-eval/khan-eval/json',
                                         jam(int.from_bytes(hoon.encode(), 'little')),
                                         {'Content-Type': 'application/x-urb-jam', 'Accept': 'application/json'})
        try:
            with self.session().open(request, timeout=300) as reply:
                return json.load(reply)
        except urllib.error.HTTPError as e:
            e.close()
            raise Refused(f'{self.name} could not run the compile check (HTTP {e.code}).') from None

    def log(self, since):
        host = f'unix:///run/user/{os.getuid()}/urbit-docker.sock'
        reply = subprocess.run(['docker', '-H', host, 'logs', '--tail', '100', '--since', since, self.member['container_id']],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', timeout=30)
        return re.sub(r'\x1b\[[0-9;?]*[A-Za-z]|\r', '', reply.stdout[-12000:]) if reply.returncode == 0 else ''

    # Writes. Each is one saved Omabit plan, submitted once and followed to its receipt.

    def prepare(self, plan, desk, kind='desk'):
        outer = plan['intent']
        intent = outer.get('intent', outer)
        self.target(intent['target'], desk)
        if kind == 'desk':
            require(intent['runtime_id'] == self.member['container_id'], 'Container changed.')
        self.project.begin(kind, intent['id'], target=intent['target'])

    def follow(self, plan, desk):
        intent = plan['intent']
        operation = intent.get('intent', intent)['id']
        for _ in range(180):
            receipt = self.omabit('desk-operation', '--id', operation)['receipt']
            require(receipt['intent']['id'] == operation)
            self.target(receipt['intent']['target'], desk)
            steps = receipt['steps']
            if steps[-1]['state'] in ('observed', 'uncertain', 'blocked', 'rejected', 'interrupted'):
                break
            time.sleep(1)
        state = steps[-1]['state']
        if state in ('observed', 'blocked', 'rejected'):
            self.project.finish(state)
        if state != 'observed':
            self.project.save('receipt', dict(operation=operation, ship=self.name, desk=desk, state=state))
        if state == 'uncertain':
            raise Stuck(self, desk)
        require(state == 'observed', f'{self.name} did not accept the change to %{desk} ({state}).')

    def create(self, desk):
        if self.desk(desk)[0]['exists']:
            return
        plan = self.omabit('desk-plan-create', '--instance', self.instance, '--desk', desk)
        self.project.save('create', plan)
        self.prepare(plan, desk)
        self.omabit('desk-create', '--plan-json', json.dumps(plan))
        self.follow(plan, desk)

    def commit(self, desk, source, expected=None):
        """Returns the digest of what is now on the desk and how many files changed."""
        self.sweep()
        where = ['--source-dir', source]
        plan = self.omabit('desk-plan-stage', '--instance', self.instance, '--desk', desk, *where)
        upload = plan['intent']
        self.target(upload['target'], desk)
        require(expected is None or upload['source_digest'] == expected, 'Checked digest changed before upload.')
        # The runner keeps at most 16 uploaded copies for everyone, so remember and discard ours.
        note = self.project.records/f"stage-{plan['intent']['id']}.json"
        self.project.record(note, dict(id=upload['id'], digest=upload['source_digest'], target=upload['target']))
        self.project.save('upload', plan)
        self.prepare(plan, desk, 'stage')
        stage = self.omabit('desk-stage', '--plan-json', json.dumps(plan), *where)['receipt']['intent']
        require(stage == upload, 'Stage receipt or digest changed.')
        self.project.finish('uploaded')
        plan = self.omabit('desk-plan-commit', '--stage-id', stage['id'])
        if plan['review']['change_count']:
            intent = plan['intent']['intent']
            self.target(intent['target'], desk)
            require(intent['source_digest'] == stage['source_digest'], 'Commit digest mismatch.')
        review = plan['review']
        if review['conflict_count']:
            self.sweep()
            raise Refused(f'%{desk} on {self.name} was changed outside Lab. Review it in Omabit before continuing.')
        if review['change_count']:
            path = self.project.save('commit', plan)
            self.prepare(plan, desk)
            try:
                self.omabit('desk-commit', '--plan-file', path)
            except Refused as e:
                if 'desk_outcome_unresolved' in str(e):
                    raise Stuck(self, desk) from None
                raise
            self.follow(plan, desk)
        self.sweep()
        return stage['source_digest'], review['change_count']

    def sweep(self):
        """Discard uploaded copies this project no longer needs. Omabit refuses any still in use."""
        for note in self.project.records.glob('stage-*.json'):
            stage = json.loads(note.read_text())
            if stage['target']['project_id'] != self.project.state['id'] or stage['target']['generation'] != self.project.state['generation']:
                continue
            try:
                self.omabit('desk-stage-discard', '--id', stage['id'], '--source-digest', stage['digest'])
            except Refused as e:
                if 'not_found' not in str(e):
                    continue
            note.unlink()

    def activate(self, desk):
        """Start the agents once. Later commits reload them."""
        def missing():
            app = self.omabit('desk-app-status', '--instance', self.instance, '--desk', desk)['observation']['application']
            live = [a['name'] for a in app['agents'] if a['live']]
            require(desk in app['expected_agents'], 'Missing expected agent.')
            return [a for a in app['expected_agents'] if a not in live]
        if missing():
            plan = self.omabit('desk-plan-release', '--instance', self.instance, '--desk', desk, '--action', 'activate-local')
            self.prepare(plan, desk)
            self.omabit('desk-release', '--plan-file', self.project.save('activate', plan))
            self.follow(plan, desk)
        require(not missing(), f'%{desk} is on {self.name}, but its agent is not running.')

    def answers(self, desk, root=None):
        self.web = None
        page = (root or self.project.source(desk))/'app'/desk/'index.html'
        try:
            with self.session().open(self.url + '/apps/' + desk, timeout=20) as reply:
                return reply.status == 200 and page.is_file() and reply.read(33554433) == page.read_bytes()
        except urllib.error.HTTPError as e:
            e.close()
            return False


class Stuck(Refused):
    def __init__(self, ship, desk):
        super().__init__(f'%{desk} on {ship.name} is stuck: the ship refused an update and Omabit cannot tell '
                         'whether it landed.\nDo not retry. Live version unknown. '
                         'See "When a desk is stuck" in docs/lab.md.')


def jam(atom):
    """Serialize one atom."""
    if atom == 0:
        return b'\x02'
    width = atom.bit_length()
    size = width.bit_length()
    value = 1 << size | (width & (1 << size-1) - 1) << size+1 | atom << 2*size
    value <<= 1
    return value.to_bytes((value.bit_length() + 7) // 8, 'little')


# --- Check and push ----------------------------------------------------------

def explain(log, root):
    """Reduce a Clay build failure to the place it points at and what the ship said."""
    if 'build failed' not in log:
        return None, []
    lines = log[log.rindex('build failed'):].splitlines()[1:]
    place, words = None, []
    for line in map(str.strip, lines):
        match = LOCATION.search(line)
        if match:
            path = root/f'{match[1]}.{match[2]}'
            if path.resolve().is_relative_to(root) and path.is_file():
                place = path, *(int(n.replace('.', '')) for n in match.groups()[2:])
        elif line and not re.match(r'(bail|clay|kiln|eyre|gall|spider|ames|thread-fail|cancelled|! )', line):
            words.append(line[:200])
    return place, words[:12]


def compile_file(ship, desk, root, file):
    since = datetime.now(timezone.utc).isoformat()
    beam = '/' + '/'.join([*file.relative_to(root).with_suffix('').parts, 'hoon'])
    result = ship.thread('=/  m  (strand ,vase)  ;<  =bowl:spider  bind:m  get-bowl  '
                         f';<  r=(unit vase)  bind:m  (build-file [our.bowl %{desk} da+now.bowl] {beam})  '
                         "(pure:m !>(`json`[%s ?~(r 'failed' 'compiled')]))")
    if result == 'compiled':
        return True
    require(result == 'failed')
    time.sleep(0.5)
    place, words = explain(ship.log(since), root)
    if place:
        path, line, column, end_line, end_column = place
        say(f'\n  {path.relative_to(root)}:{line}:{column}')
        text = path.read_text().splitlines()
        if line <= len(text):
            width = max(1, (end_column if end_line == line else len(text[line-1])+1) - column)
            say('    ' + text[line-1], '    ' + ' '*(column-1) + '^'*width)
    else:
        say(f'\n  {file.relative_to(root)}')
    say(*('    ' + w for w in words or ['The ship gave no further detail.']))
    return False


def rehearse(ship, desk, root):
    """Give the new code a copy of the running app's saved state, and throw the result away.

    Code that compiles can still crash here, and a crash during a real update leaves the desk stuck.
    """
    seen, _ = ship.desk(desk)
    if not seen['exists']:
        return
    app = ship.omabit('desk-app-status', '--instance', ship.instance, '--desk', desk)['observation']['application']
    for agent in [a['name'] for a in app['agents'] if a['live']]:
        file = root/'app'/f'{agent}.hoon'
        if not file.is_file():
            continue
        if 'agent:dbug' not in file.read_text():
            say(f'{ship.name}  %{agent} does not use dbug, so its upgrade could not be rehearsed.')
            continue
        result = ship.thread(
            '=/  m  (strand ,vase)  ;<  =bowl:spider  bind:m  get-bowl  '
            f';<  new=(unit vase)  bind:m  (build-file [our.bowl %{desk}-check da+now.bowl] /app/{agent}/hoon)  '
            f'=/  old  .^(vase %gx /(scot %p our.bowl)/{agent}/(scot %da now.bowl)/dbug/state/noun)  '
            '=|  gol=bowl:gall  '
            f'=.  gol  gol(our our.bowl, src our.bowl, dap %{agent}, now now.bowl, eny eny.bowl)  '
            '=/  try  (mule |.((~(on-load !<(agent:gall (need new)) gol) old)))  '
            "(pure:m !>(`json`[%s ?:(?=(%& -.try) 'loaded' "
            '(crip (zing (turn (scag 40 `tang`p.try) |=(t=tank (weld ~(ram re t) "\\0a"))))))]))')
        if result == 'loaded':
            continue
        words = [w for w in map(str.strip, str(result).splitlines()) if w and not LOCATION.search(w)]
        raise Refused(f"\n  app/{agent}.hoon  +on-load crashes on {ship.name}'s saved data\n"
                      + ''.join(f'    {w[:200]}\n' for w in words[:8])
                      + f'\n%{desk} was not updated, and its data is unchanged.\n'
                      'Keep the old state type, add a new version beside it, and convert in +on-load.')


@contextmanager
def frozen(project, desk):
    source = project.source(desk)
    require(source.resolve() == source, 'Linked desk refused.')
    with tempfile.TemporaryDirectory(dir=project.records) as tmp:
        root = Path(tmp)/desk
        total = 0
        for path in source.rglob('*'):
            rel = path.relative_to(source)
            require(not path.is_symlink() and re.fullmatch('[a-z0-9./-]+', str(rel)), 'Unsafe source path.')
            if path.is_dir():
                continue
            total += path.stat().st_size
            require(path.is_file() and total <= 32*1024**2, 'Expected regular files under 32 MiB.')
            target = root/rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target, follow_symlinks=False)
            require(not target.is_symlink())
            target.chmod(0o400)
        require((root/'app'/f'{desk}.hoon').is_file(), 'Missing main agent.')
        yield root


def check(project, desk, ships):
    with frozen(project, desk) as root:
        return compile_snapshot(desk, ships[0], root)


def compile_snapshot(desk, ship, root):
    trial = desk + '-check'
    ship.allowed(trial)
    ship.create(trial)
    digest, _ = ship.commit(trial, root)
    files = sorted(root.rglob('*.hoon'), key=lambda p: (['sur', 'lib', 'mar', 'app'].index(p.relative_to(root).parts[0])
                   if p.relative_to(root).parts[0] in ('sur', 'lib', 'mar', 'app') else 9, p))
    for file in files:
        if not compile_file(ship, trial, root, file):
            raise Refused(f'\n%{desk} does not compile. The running app was not touched.')
    rehearse(ship, desk, root)
    say(f'%{desk} compiles ({len(files)} files).')
    return digest


def push(project, desk, ships):
    for ship in ships:
        ship.allowed(desk)
    with frozen(project, desk) as root:
        deploy(project, desk, ships, root)


def deploy(project, desk, ships, root):
    print('Compiling', file=sys.stderr, flush=True)
    digest = compile_snapshot(desk, ships[0], root)
    print('Rehearsing', file=sys.stderr, flush=True)
    for ship in ships[1:]:
        # Each ship has its own saved data, so each upgrade is rehearsed where it will happen.
        ship.create(desk + '-check')
        ship.commit(desk + '-check', root, digest)
        rehearse(ship, desk, root)
    outcomes = {s.name: 'not attempted' for s in ships}
    for ship in ships:
        print('Updating', ship.name, file=sys.stderr, flush=True)
        outcomes[ship.name] = 'unverified'
        project.record(project.progress, outcomes)
        ship.create(desk)
        pushed, changed = ship.commit(desk, root, digest)
        require(pushed == digest, 'Files changed during the push. Run ./lab push again.')
        ship.activate(desk)
        print('Verifying', ship.name, file=sys.stderr, flush=True)
        require(ship.answers(desk, root), f'%{desk} is running on {ship.name}, but {ship.url}/apps/{desk} does not answer.')
        outcomes[ship.name] = 'verified'
        project.record(project.progress, outcomes)
        say(f'{ship.name}  {"updated" if changed else "already current"}  {ship.url}/apps/{desk}')


def status(project):
    if project.pending.exists():
        say('Interrupted · ./lab recover')
    if project.progress.exists():
        say('Last push:', json.dumps(json.loads(project.progress.read_text())))
    state = project.refresh()
    say(f'{project.name}  {project.folder}')
    if not state:
        return say('  No ships yet. Run: ./lab up')
    for member in state['members']:
        ship = Ship(project, member)
        say(f"  {ship.name}  {member['state']}  {ship.url if member['state'] == 'running' else ''}")
        if member['state'] != 'running':
            continue
        try:
            ship.origin()
            say('    Ship identity verified')
        except (OSError, Refused):
            say('    Reachability or identity unknown')
            continue
        for desk in project.desks:
            seen, missing = ship.desk(desk)
            say(f"    %{desk}  " + (f"revision {seen['revision']}" if seen['exists'] else 'not on this ship yet')
                + ('  needs permission' if missing else ''))
            if seen['exists']:
                try:
                    ready = ship.answers(desk)
                except (Refused, OSError):
                    ready = False
                say('    App page verified' if ready else '    App readiness unknown')


def pressure():
    available = next(int(line.split()[1]) for line in Path('/proc/meminfo').read_text().splitlines()
                     if line.startswith('MemAvailable:'))
    return available < 8*1024**2 or shutil.disk_usage(lab_home()).free < 40*1024**3


def summary(project):
    state = project.refresh()
    if project.pending.exists():
        return dict(message='Interrupted · ./lab recover')
    states = {m['state'] for m in state['members']} if state else set()
    if states <= {'stopped', 'exited'}:
        return dict(power='up', message='Low memory or disk' if pressure() else 'Stopped' if state else 'Not started')
    if states != {'running'}:
        return dict(message='Partial · check Omabit')
    if project.progress.exists():
        result = json.loads(project.progress.read_text())
        if not all(result.get(s) == 'verified' for s in SHIPS):
            return dict(power='stop', message='Partial · ' + ' / '.join(s + ' ' + result[s] for s in SHIPS))
    try:
        for ship in project.ships():
            ship.origin()
    except (Refused, OSError):
        return dict(power='stop', message='Running · identity unknown')
    return dict(power='stop', message='~zod ~nec reachable')


def launch(argv, folder):
    subprocess.Popen(argv, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
    return dict(launched=True, message='Opening')


def agent_notice(text):
    try:
        return subprocess.run(['notify-send', 'Urbit Lab', text], timeout=2,
                              stderr=subprocess.DEVNULL).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def agent_start():
    # Read the selection, not Omarchy's automatic tool-approval flags.
    try:
        agent = subprocess.check_output(['omarchy-default-agent'], text=True, timeout=3).strip()
    except (OSError, subprocess.SubprocessError):
        agent = ''
    commands = {
        'hermes': ['hermes', 'chat', '--tui'],
        'local': ['omarchy-agent', '--inline', '--agent', 'local'],
        'ori': ['ori', 'code'],
        'openclaw': ['omarchy-launch-openclaw', '--tui'],
    }
    direct = ('claude', 'pi', 'codex', 'opencode', 'omp', 'agy', 'grok', 'copilot', 'crush',
              'cursor-agent', 'muse', 'kimi', 'qwen', 'dsh', 'mcode', 'freebuff', 'kilo', 'devin', 'amp')
    argv = [agent] if agent in direct else commands.get(agent)
    if not argv or not shutil.which(argv[0]) or (agent == 'local' and not shutil.which('pi')):
        agent_notice('Choose an installed default agent in Omarchy first.')
        return 1
    marker = Path(os.getenv('XDG_STATE_HOME') or HOME/'.local/state')/'urbit-lab'/'.agent-notified'
    try:
        if not marker.exists() and agent_notice('Agent opens your Omarchy default in this project. '
                                                'Model and privacy settings come from your agent.'):
            marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            marker.touch(mode=0o600, exist_ok=False)
    except OSError:
        pass  # Desktop notifications and writable state are optional.
    os.execvp(argv[0], argv)
    return 0


def menu(action, name):
    folders = {p.name: p for p in projects() if NAME.fullmatch(p.name) and p.resolve() == lab_home().resolve()/p.name}
    if action == 'names':
        return dict(names=list(folders))
    require(name in folders, 'Project unavailable')
    folder = folders[name]
    if action == 'edit':
        return launch(['omarchy-launch-editor', str(folder)], folder)
    if action == 'agent':
        return launch(['omarchy-launch-terminal', '--dir='+str(folder), '--', '/usr/bin/python3', '-IB', str(Path(__file__).resolve()), 'agent-start'], folder)
    project = Project(folder)
    if action == 'summary':
        return summary(project)
    with project.lock():
        if action in ('up', 'stop'):
            if action == 'up':
                require(not pressure(), 'Low memory or disk · review ./lab up')
            project.power(action)
        elif action == 'push':
            require(name in project.desks)
            print('Checking', file=sys.stderr, flush=True)
            push(project, name, project.ships())
            return dict(message='Ready · ~zod ~nec', power='stop')
        elif action == 'open':
            ship = project.ships()[0]
            require(ship.answers(name), 'App readiness unknown')
            ship.origin()
            # Never share a desktop session across reused loopback ports.
            profile = tempfile.mkdtemp(prefix='browser-', dir=project.records)
            return launch(['chromium', '--disable-gpu', '--no-first-run', '--incognito',
                           '--user-data-dir='+profile, '--app='+ship.url+'/apps/'+name], folder)
        else:
            raise Refused('Unsupported action')
    return summary(project)


def menu_main(args):
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            data = menu(args.name, args.app)
    except (Refused, OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as exc:
        message = 'Unavailable'
        if isinstance(exc, Refused) and args.name != 'summary':
            message = str(exc).splitlines()[0][:90] or 'Check failed · see ./lab status'
        if isinstance(exc, Refused) and 'needs your permission first' in str(exc):
            message = str(exc).split()[0] + ' · Omabit setup'
        if isinstance(exc, Refused) and 'adopt' in str(exc):
            message = 'Review ./lab adopt'
        if args.app and NAME.fullmatch(args.app):
            record = Path(os.getenv('XDG_STATE_HOME') or HOME/'.local/state')/'urbit-lab'/args.app
            if (record/'pending.json').exists():
                message = 'Interrupted · ./lab recover'
            elif args.name == 'push' and (record/'push.json').exists():
                result = json.loads((record/'push.json').read_text())
                if any(v != 'verified' for v in result.values()):
                    message = 'Partial · ./lab status'
        data = dict(message=message)
    print(json.dumps(data))
    return 0


def main():
    parser = argparse.ArgumentParser(prog='lab', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--project', help='project folder (default: the current folder)')
    parser.add_argument('action', choices=['menu', 'agent-start', 'create', 'new', 'list', 'recover', 'adopt', 'up', 'stop', 'status', 'check', 'push'])
    parser.add_argument('name', nargs='?', help='app name')
    parser.add_argument('app', nargs='?')
    args = parser.parse_args()
    os.umask(0o077)
    if args.action == 'menu':
        return menu_main(args)
    try:
        if args.action == 'agent-start':
            return agent_start()
        if args.action == 'create':
            folder = new(input('App name: ').strip())
            say(f'Created {folder}')
            if pressure():
                say('Low memory or disk; consider stopping other projects first.')
            if input('Start two disposable ships? [y/N] ').lower() == 'y':
                project = Project(folder)
                with project.lock():
                    project.power('up')
            return 0
        if args.action == 'new':
            folder = new(args.name or '')
            say(f'Created {folder}', 'Next: ./lab up')
            return 0
        if args.action == 'list':
            say(*map(str, projects()))
            return 0
        project = Project(args.project or Path.cwd())
        if args.action == 'status':
            status(project)
            return 0
        with project.lock(recovery=args.action == 'recover'):
            if args.action == 'recover':
                project.recover()
                return 0
            if args.action == 'adopt':
                project.adopt(args.name)
                return 0
            if args.action in ('up', 'stop'):
                project.power(args.action)
                return 0
            desks = [args.name] if args.name else project.desks
            require(set(desks) <= set(project.desks), f'No app named {args.name} in desks/.')
            ships = project.ships()
            for desk in desks:
                (check if args.action == 'check' else push)(project, desk, ships)
        return 0
    except Refused as e:
        say(str(e))
        if args.action == 'create' and sys.stdin.isatty():
            input('Enter to close')
    except subprocess.TimeoutExpired:
        say('Omabit is still working. Do not repeat the command. See: ./lab status')
    except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
        say(f'Lab stopped: {type(e).__name__}. Check ./lab status.')
    except KeyboardInterrupt:
        say('\nStopped waiting. A submitted change may still finish. See: ./lab status')
    return 1


if __name__ == '__main__':
    sys.exit(main())
