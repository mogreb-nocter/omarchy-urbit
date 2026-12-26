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
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

HOME = Path.home()
NAME = re.compile('[a-z][a-z0-9-]{0,30}')
HEX = re.compile('[0-9a-f]{64}')
FEATURE = 'project-workspace-desks-v1'
SHIPS = ('~zod', '~nec')
LOCATION = re.compile(r'/(\S+?)/(\w+)::?<?\[([\d.]+) ([\d.]+)\]\.\[([\d.]+) ([\d.]+)\]>?')


# The runner's own words for "I have no such request", and its outright refusals.
MISSING = ('workspace_not_found', 'desk_operation_not_found', 'source_stage_not_found')
ANSWER = re.compile(r'(?:\{"error":\s*")?runner returned HTTP (\d{3}) \(([a-z][a-z0-9_]{0,63})\)')
# Nothing is running in these states. Docker says "exited" when Omabit did not do the stopping,
# such as a computer shutdown; Omabit then wants a Stop before the next Start.
IDLE = {'stopped', 'exited', 'dead', 'absent', 'created', 'uninitialized'}
UNSETTLED = {'exited', 'dead'}
# The file types every new desk starts with.
MARKS = {'noun', 'hoon', 'txt', 'kelvin'}
JOBS = dict(up='Starting ships', stop='Stopping ships', push='Checking', recover='Reading receipt',
            **{'preview-' + s[1:]: 'Opening as ' + s for s in SHIPS})


class Refused(Exception):
    code = None


class Unready(Refused):
    """This computer cannot run Lab's ships yet. The first line is short enough for the menu."""


class Answered(Refused):
    """The runner itself replied with an error. Only its fixed code is kept, never its text."""
    def __init__(self, status, code):
        super().__init__(f'Omabit refused the request ({code}).')
        self.status, self.code = status, code


def require(ok, why='Omabit returned something unexpected. Nothing further was done.'):
    if not ok:
        raise Refused(why)


def say(*lines):
    print(*lines, sep='\n', flush=True)


def write_record(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode='w', delete=False) as tmp:
        json.dump(data, tmp)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def read_record(path):
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


# These locks can be tested without taking them, so looking never gets in a writer's way.
# A child that inherits the file keeps the lock after its parent dies.

OFD_GETLK, OFD_SETLK = 36, 37  # Linux constants. Some Python builds do not name them.


def grab(file):
    try:
        fcntl.fcntl(file, OFD_SETLK, struct.pack('hhqqi4x', fcntl.F_WRLCK, 0, 0, 0, 0))
        return True
    except (BlockingIOError, PermissionError):
        return False


def held(path):
    try:
        with open(path, 'rb') as file:
            reply = fcntl.fcntl(file, OFD_GETLK, struct.pack('hhqqi4x', fcntl.F_WRLCK, 0, 0, 0, 0))
    except FileNotFoundError:
        return False
    return struct.unpack('hhqqi4x', reply)[0] != fcntl.F_UNLCK


def boot():
    return Path('/proc/sys/kernel/random/boot_id').read_text().strip()


# --- Omabit ------------------------------------------------------------------

@functools.cache
def tools():
    """The active Omabit release. The plugin's own wrapper always runs its pinned one."""
    state = Path(os.getenv('XDG_STATE_HOME') or HOME/'.local/state') / 'omabit/bootstrap/state.json'
    try:
        active = json.loads(state.read_text())['profiles']['default']['active']
    except (OSError, ValueError, KeyError):
        raise Unready('Omabit is not set up yet\nFinish Omabit setup on this computer first.') from None
    if not (isinstance(active, str) and HEX.fullmatch(active)):
        raise Unready('Omabit is not set up yet\nIt has no active release.')
    return Path(os.getenv('XDG_CACHE_HOME') or HOME/'.cache') / 'omabit/releases' / active / 'bin'


def run(tool, *args, timeout=60, codes=(0,), evidence=None):
    """Evidence is (stdout path, stderr path, lock): what is left to read if Lab dies mid-request."""
    argv = [str(tools()/tool), *map(str, args)]
    try:
        if evidence:
            out, err, gate = evidence
            with open(out, 'w') as o, open(err, 'w') as e:
                reply = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=o, stderr=e,
                                       pass_fds=(gate,), timeout=timeout)
            reply.stdout, reply.stderr = out.read_text(), err.read_text()
        else:
            reply = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise Unready('Omabit tools are missing\nReload Omabit, then try again.') from None
    if reply.returncode not in codes:
        # Never echo CLI errors: nested workspace records contain credentials.
        answer = ANSWER.match(reply.stderr.strip())
        if answer:
            raise Answered(int(answer[1]), answer[2])
        raise Refused('Omabit unavailable or request refused. Check Setup and saved operations.')
    # Project operations print a progress record per line. The last one is the result.
    text, result = reply.stdout.strip(), None
    while text:
        result, end = json.JSONDecoder().raw_decode(text)
        text = text[end:].lstrip()
    return result


def blocked(state):
    """Omabit refuses Start after an operation that failed part way, until someone acknowledges it."""
    operation = state.get('operation') or {}
    return bool(state.get('recovery_required') or operation.get('status') == 'interrupted'
                or any(m['state'] == 'absent' for m in state['members']))


def trouble(operation):
    """Why a project request failed, in Lab's own words. Omabit's text is matched, never shown."""
    text = str(operation.get('error') or '')
    for sign, words in (('OOM: true', 'A ship ran out of memory'),
                        ('readiness wait ended', 'A ship took too long to start'),
                        ('graceful Stop timed out', 'A ship is still shutting down'),
                        ('cannot be resumed', 'Omabit cannot resume these ships')):
        if sign in text:
            return words
    return {'up': 'The ships did not start', 'stop': 'The ships did not stop'}.get(
        operation['request']['action'], 'Omabit could not clear the last failure')


class Runner:
    """This computer's runner only. Lab never develops on a remote host."""
    def __init__(self):
        rows = [r for r in run('urbit-collector', 'runners') if r['name'] == 'local']
        if len(rows) != 1:
            raise Unready('Omabit has no local runner\nFinish Omabit setup on this computer first.')
        self.id = rows[0]['runner_id']
        hello = run('urbit-collector', '--runner', 'local', '--expected-runner-id', self.id, 'hello')
        require(hello['runner_id'] == self.id)
        if hello['access_role'] != 'operator' or hello['mode'] != 'development-managed':
            raise Unready('Omabit is not set up for development\nLab needs operator access to a development runner.')
        if FEATURE not in hello['features']:
            raise Unready('Lab needs a newer Omabit\nThis version cannot put code on project ships yet '
                          f'({FEATURE}, Omabit PR #30). Agent and Edit still work.')

    def omabit(self, *args, **kw):
        head = 2 if args[0] == 'project' else 1
        return run('omabit', *args[:head], '--runner', 'local', '--expected-runner-id', self.id, *args[head:], **kw)


# --- Project -----------------------------------------------------------------

def lab_home():
    return Path(os.getenv('URBIT_LAB') or HOME/'Work/Urbit')


def records(name):
    return Path(os.getenv('XDG_STATE_HOME') or HOME/'.local/state')/'urbit-lab'/name


def projects():
    return sorted(p.parent for p in lab_home().glob('*/omabit.manifest') if (p.parent/'desks').is_dir())


def new(name):
    require(NAME.fullmatch(name), 'Use a short lowercase name that starts with a letter.')
    require(not name.endswith('-check'), 'Names ending in -check are reserved for the check desk.')
    folder = lab_home()/name
    require(not folder.exists(), f'{folder} already exists.')
    Runner()  # Refuse here, before anything is created, if this Omabit cannot run the result.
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
        self.records = records(self.name)
        self.records.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.binding = self.records/'binding.json'
        self.pending = self.records/'pending.json'
        self.progress = self.records/'push.json'
        # What the last request's Omabit command printed, and a lock it holds while it runs.
        self.sent, self.reply, self.cli = (self.records/n for n in ('request.out', 'request.err', 'request.lock'))
        self.state = None

    def source(self, desk):
        return self.folder/'desks'/desk

    def record(self, path, data):
        write_record(path, data)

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
        # No st_dev: a remount / device renumber must not brick every Lab action
        # (folder + inode + workspace + generation + runner already pin it).
        return state, dict(folder=str(self.folder), inode=info.st_ino, runner=self.runner.id,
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
        saved = json.loads(self.binding.read_text())
        saved.pop('device', None)  # bindings written before st_dev was dropped
        require(identity == saved, 'Workspace changed. Review ./lab adopt first.')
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
            require(grab(f), 'Another Lab command is using this project.')
            require(recovery or not self.pending.exists(), 'Interrupted operation. Run ./lab recover; do not retry.')
            key = json.loads(self.binding.read_text())['workspace'] if self.binding.exists() else self.name
            scope = hashlib.sha256(f'{self.runner.id}:{key}'.encode()).hexdigest()
            with open(self.records.parent/(scope+'.lock'), 'a') as workspace:
                require(grab(workspace), 'Another Lab command holds this workspace.')
                yield

    def save(self, name, data):
        """Keep every plan before it is submitted."""
        path = self.records/f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S%f}-{name}.json"
        self.record(path, data)
        return path

    def begin(self, kind, operation, **details):
        require(not self.pending.exists(), 'Interrupted. Run ./lab recover.')
        self.record(self.pending, dict(kind=kind, id=operation, runner=self.runner.id,
                                      folder=str(self.folder), phase='ready', **details))

    def submit(self, *args, timeout=60):
        """Send the pending request once, leaving evidence of how far it got."""
        with open(self.cli, 'a') as gate:
            require(grab(gate), 'An earlier Omabit command is still finishing.')
            self.sent.unlink(missing_ok=True)
            self.reply.unlink(missing_ok=True)
            self.record(self.pending, dict(json.loads(self.pending.read_text()), phase='sent', boot=boot()))
            return self.runner.omabit(*args, timeout=timeout, evidence=(self.sent, self.reply, gate.fileno()))

    def finish(self, result):
        self.save('receipt', dict(request=json.loads(self.pending.read_text()), result=result))
        self.pending.unlink()
        self.sent.unlink(missing_ok=True)
        self.reply.unlink(missing_ok=True)

    def lookup(self, p):
        """The runner's own record of a request. None only when the runner says it has none."""
        try:
            if p['kind'] == 'project':
                op = self.runner.omabit('project', 'operation', '--project', self.name, '--request-id', p['id'])
                req = op['request']
                require(req['request_id'] == p['id'] and req['project'] == self.name and req['action'] == p['action'])
                return op
            command = 'desk-stage-status' if p['kind'] == 'stage' else 'desk-operation'
            receipt = self.runner.omabit(command, '--id', p['id'])['receipt']
            require(receipt['intent']['id'] == p['id'] and receipt['intent']['target'] == p['target'])
            return receipt
        except Answered as e:
            if e.status == 404 and e.code in MISSING:
                return None
            raise

    def never(self, p):
        """Why a request the runner has no record of cannot arrive later either, or None if it might."""
        if p.get('phase') == 'ready':
            return 'The request was never sent.'
        if p.get('phase') != 'sent':
            return None
        # Omabit prints "submitting" before it sends a project request.
        if not self.sent.exists() or (p['kind'] == 'project' and
                                      not re.search(r'"status":\s*"submitting"', self.sent.read_text())):
            return 'The request was never sent.'
        reply = self.reply.read_text().strip() if self.reply.exists() else ''
        answer = ANSWER.match(reply)
        if answer and answer[1] in ('400', '403', '404', '409'):
            return f'Omabit refused the request ({answer[2]}).'
        # A failed write says "outcome uncertain" instead, so this was a read before it.
        if p['kind'] != 'project' and re.match(r'(\{"error":\s*")?send runner request: ', reply):
            return 'The request was never sent.'
        if p['boot'] != boot():
            return 'The computer restarted before Omabit accepted the request.'
        if p['kind'] == 'project' and 'revision' in p:
            try:
                revision = self.runner.omabit('project', 'status', '--project', self.name)['revision']
            except Answered:
                return None
            # Omabit only accepts a request made for the current revision. Look again after reading it.
            if revision > p['revision'] and self.lookup(p) is None:
                return 'The project has changed since, so Omabit can no longer accept the request.'
        return None

    def discard(self, p):
        """Clear a request the runner has no record of, but only if it cannot still arrive."""
        why = self.never(p)
        require(why, 'Omabit has no record of this yet\nIt may still arrive, so Lab stays blocked. '
                     'See "If Recover stays blocked" in docs/lab.md.')
        self.finish('not accepted')
        return why

    def recover(self):
        """Read what became of the pending request. Never sends it again."""
        require(self.pending.exists(), 'Nothing to recover.')
        p = json.loads(self.pending.read_text())
        require(p['runner'] == self.runner.id and p['folder'] == str(self.folder))
        if p['kind'] != 'project':
            self.refresh()
            require(self.state and p['target']['project_id'] == self.state['id']
                    and p['target']['generation'] == self.state['generation'])
        working = held(self.cli)  # Before the lookup: a command that ends later may have been accepted.
        found = self.lookup(p)
        if found is None:
            require(not working, 'Omabit is still working on it\nRecover again when it finishes.')
            why = self.discard(p)
            return 'not accepted', why + ' Nothing was changed.'
        if p['kind'] == 'project':
            result = found['status']
            require(result in ('succeeded', 'failed', 'interrupted'),
                    'Omabit is still working on it\nRecover again when it finishes.')
            if p['first']:
                # Ours either way: a first start that failed can then be tried again.
                try:
                    state, identity = self.observe()
                    require(state['operation']['request']['request_id'] == p['id'], 'First-start identity unknown.')
                    self.record(self.binding, identity)
                except (Refused, OSError, ValueError, KeyError, TypeError):
                    if result == 'succeeded':
                        raise
            why = 'Omabit finished it.' if result == 'succeeded' else trouble(found) + ' · see ./lab status'
        else:
            result = 'uploaded' if p['kind'] == 'stage' else found['steps'][-1]['state']
            require(result != 'uncertain', 'Outcome still unknown · do not retry\n'
                    'Omabit cannot tell whether this reached the ship. See "When a desk is stuck" in docs/lab.md.')
            why = dict(uploaded='The files were uploaded.', observed='The ship has this change.',
                       blocked='Omabit blocked it before the ship.', rejected='The ship rejected it.',
                       interrupted='It never reached the ship.').get(result)
            require(why, 'Omabit is still working on it\nRecover again when it finishes.')
        self.finish(result)
        return result, why

    def power(self, action, acknowledge=False):
        state = self.refresh()
        if not state:
            manifest = json.loads((self.folder/'omabit.manifest').read_text())
            require(manifest['project'] == self.name and len(manifest['ships']) == 2
                    and {(m['id'], m['ship']) for m in manifest['ships']} == {('zod','~zod'), ('nec','~nec')},
                    'First start requires exactly zod and nec.')
        args = ['--project', self.name] if state else ['--manifest', self.folder/'omabit.manifest']
        require(state or action == 'up', f'{self.name} has no ships yet. Run: ./lab up')
        if state and action == 'up':
            states = {m['state'] for m in state['members']}
            if blocked(state) or states & UNSETTLED:
                require(states <= IDLE, 'Stop the ships first, then start them')
            if blocked(state):
                require(acknowledge, 'The last start or stop did not finish\nOmabit wants that acknowledged first. '
                                     'It checks both ships and deletes no ship data. Run: ./lab up --acknowledge')
                self.ask('reconcile', state, args, '--acknowledge')
                state = self.refresh()
            elif states & UNSETTLED:
                self.ask('stop', state, args)
                state = self.refresh()
        if not state:
            say('First start: Omabit downloads and boots two ships. This can take a while.')
        self.ask(action, state, args)
        self.refresh()
        wanted = {'running'} if action == 'up' else IDLE
        require(all(m['state'] in wanted for m in self.state['members']),
                'Omabit finished, but the ships are not all ' + ('running.' if action == 'up' else 'stopped.'))
        say(f"{self.name}: ships {'running' if action == 'up' else 'stopped'}.")

    def ask(self, action, state, args, *flags):
        """Send one project request, then go by Omabit's own record of it."""
        request = f'lab-{action}-{secrets.token_hex(12)}'
        revision = state['revision'] if state else 0
        self.save(action, dict(request_id=request, project=self.name))
        self.begin('project', request, action=action, first=not state, revision=revision)
        try:
            self.submit('project', action, *args, *flags, '--revision', str(revision), '--request-id', request,
                        timeout=1800)
        except Refused:
            pass  # The receipt decides, not the command's exit.
        result, why = self.recover()
        require(result == 'succeeded', why)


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

    def origin(self, state=None):
        """Observe again before acting. Display alone may pass the observation it already has."""
        state = state or self.project.refresh()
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

    def handoff(self):
        """The session an app window needs. The login code itself never leaves this process."""
        jars = [h.cookiejar for h in self.session().handlers if isinstance(h, urllib.request.HTTPCookieProcessor)]
        cookie = next((c for jar in jars for c in jar if c.name == 'urbauth-' + self.name), None)
        require(cookie and re.fullmatch('[a-zA-Z0-9._~-]{1,4096}', cookie.value or ''), 'Sign-in refused.')
        ends = datetime.fromtimestamp(cookie.expires or time.time() + 86400, timezone.utc)
        return dict(origin=self.url, cookie_name=cookie.name, cookie_value=cookie.value, expires=ends.isoformat())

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

    def send(self, *args):
        """Submit the prepared request once. If the reply was lost, use the runner's record of it."""
        try:
            return self.project.submit(*args)
        except Refused as e:
            pending = json.loads(self.project.pending.read_text())
            found = self.project.lookup(pending)
            if found is not None:
                return dict(receipt=found)
            why = self.project.discard(pending)
            if e.code == 'desk_outcome_unresolved':
                raise Stuck(self, pending['target']['desk']) from None
            raise Refused(f'{self.name}: {why} Nothing was changed.') from None

    def follow(self, plan, desk):
        intent = plan['intent']
        operation = intent.get('intent', intent)['id']
        final = ('observed', 'blocked', 'rejected', 'interrupted')
        for _ in range(180):
            receipt = self.omabit('desk-operation', '--id', operation)['receipt']
            require(receipt['intent']['id'] == operation)
            self.target(receipt['intent']['target'], desk)
            state = receipt['steps'][-1]['state']
            if state in (*final, 'uncertain'):
                break
            time.sleep(1)
        if state in final:
            self.project.finish(state)
        if state != 'observed':
            self.project.save('receipt', dict(operation=operation, ship=self.name, desk=desk, state=state))
        if state == 'uncertain':
            raise Stuck(self, desk)
        require(state in final, f'{self.name} is still applying %{desk}. Recover when it finishes; do not push again.')
        require(state == 'observed', f'{self.name} did not get the change to %{desk} ({state}).')

    def create(self, desk):
        if self.desk(desk)[0]['exists']:
            return
        plan = self.omabit('desk-plan-create', '--instance', self.instance, '--desk', desk)
        self.project.save('create', plan)
        self.prepare(plan, desk)
        self.send('desk-create', '--plan-json', json.dumps(plan))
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
        stage = self.send('desk-stage', '--plan-json', json.dumps(plan), *where)['receipt']['intent']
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
            self.send('desk-commit', '--plan-file', path)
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
                if e.code != 'source_stage_not_found':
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
            path = self.project.save('activate', plan)
            self.prepare(plan, desk)
            self.send('desk-release', '--plan-file', path)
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

    def live_revision(self, desk):
        seen = self.desk(desk)[0]
        require(seen.get('exists'), f'%{desk} is not on {self.name}.')
        require(type(seen.get('revision')) is int, f'%{desk} revision unknown on {self.name}.')
        return seen['revision']

    def fresh_session(self):
        """Drop the cached opener so the next call re-observes the origin first."""
        self.web = None
        return self.session()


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

def stage(*words):
    """Say which step this is. A menu job also keeps it where a reopened menu can read it."""
    print(*words, file=sys.stderr, flush=True)
    if stage.job:
        path, note = stage.job
        write_record(path, dict(note, stage=' '.join(words)))


stage.job = None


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
        for path in sorted(root.rglob('*')):
            # A ship cannot store a file whose type it does not know. The update would crash part way
            # and leave the desk stuck, so refuse before anything is sent.
            mark = path.suffix[1:]
            known = mark in MARKS or any((root/'mar'/f'{m}.hoon').is_file() for m in (mark, mark.replace('-', '/')))
            require(path.is_dir() or known, f'{path.relative_to(root)} needs mar/{mark}.hoon · nothing was sent')
        yield root


def source_hash(root):
    """Hash of every frozen file, in sorted order. The same scheme at push and
    smoke time; never the runner's stage digest or a Clay revision."""
    h = hashlib.sha256()
    for path in sorted(p for p in root.rglob('*') if p.is_file()):
        h.update(str(path.relative_to(root)).encode())
        h.update(b'\0')
        h.update(path.read_bytes())
        h.update(b'\0')
    return h.hexdigest()


def progress_entry(record, ship):
    value = record.get(ship) if isinstance(record, dict) else None
    if isinstance(value, str):
        return {'outcome': value}
    return value if isinstance(value, dict) else None


def progress_outcome(record, ship):
    entry = progress_entry(record, ship)
    return entry.get('outcome') if entry else None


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
    stage('Compiling')
    digest = compile_snapshot(desk, ships[0], root)
    stage('Rehearsing')
    for ship in ships[1:]:
        # Each ship has its own saved data, so each upgrade is rehearsed where it will happen.
        ship.create(desk + '-check')
        ship.commit(desk + '-check', root, digest)
        rehearse(ship, desk, root)
    outcomes = {s.name: {'outcome': 'not attempted'} for s in ships}
    local_hash = source_hash(root)
    for ship in ships:
        stage('Updating', ship.name)
        outcomes[ship.name] = {'outcome': 'unverified'}
        project.record(project.progress, outcomes)
        ship.create(desk)
        pushed, changed = ship.commit(desk, root, digest)
        require(pushed == digest, 'Files changed during the push. Run ./lab push again.')
        ship.activate(desk)
        stage('Verifying', ship.name)
        require(ship.answers(desk, root), f'%{desk} is running on {ship.name}, but {ship.url}/apps/{desk} does not answer.')
        outcomes[ship.name] = {'outcome': 'verified', 'source_hash': local_hash,
                               'stage_digest': pushed, 'revision': ship.live_revision(desk)}
        project.record(project.progress, outcomes)
        say(f'{ship.name}  {"updated" if changed else "already current"}  {ship.url}/apps/{desk}')


def eligible(project, desk, ships):
    """Refuse a smoke run unless a complete, current push is proven on both
    members. Reads only; performs no application action. Caller holds the lock."""
    require(desk == 'hello', 'Smoke tests are bound to %hello in this pilot.')
    require(not project.pending.exists(), 'Interrupted operation. Run ./lab recover first.')
    require(project.binding.exists(), 'Workspace not adopted. Run ./lab adopt first.')
    require([s.name for s in ships] == list(SHIPS), 'Smoke needs exactly ~zod and ~nec, in order.')
    try:
        record = json.loads(project.progress.read_text())
    except (OSError, ValueError):
        raise Refused('No push evidence. Push %hello first with ./lab push.') from None
    require(isinstance(record, dict), 'No push evidence. Push %hello first with ./lab push.')
    evidence = {}
    for ship in ships:
        entry = progress_entry(record, ship.name)
        require(entry and entry.get('outcome') == 'verified',
                f'Push is not complete on {ship.name}. Push %hello first with ./lab push.')
        require(entry.get('source_hash') and entry.get('stage_digest')
                and type(entry.get('revision')) is int,
                f'Push evidence for {ship.name} has no digest evidence. Push %hello again first.')
        evidence[ship.name] = entry
    hashes = {entry['source_hash'] for entry in evidence.values()}
    require(len(hashes) == 1, 'Push evidence disagrees between members.')
    for ship in ships:  # Revalidate origins before any application action.
        ship.origin(project.state)
    with frozen(project, desk) as root:
        require(source_hash(root) == evidence[ships[0].name]['source_hash'],
                'Source changed since the last push. Run ./lab check, then ./lab push.')
        for ship in ships:
            require(ship.live_revision(desk) == evidence[ship.name]['revision'],
                    f'%{desk} revision changed on {ship.name}. Push %hello again first.')
            require(ship.answers(desk, root),
                    f'%{desk} does not answer on {ship.name}. Push %hello again first.')
    return dict(desk=desk, source_hash=hashes.pop(), pair=list(SHIPS),
                revisions={s.name: evidence[s.name]['revision'] for s in ships},
                stage_digests={s.name: evidence[s.name]['stage_digest'] for s in ships})


class SmokeTimeout(Refused):
    pass


class TransportLost(Refused):
    pass


class SSEParser:
    """Accumulates partial lines and emits only complete blank-line events."""

    def __init__(self):
        self.buf = ''

    def feed(self, chunk):
        self.buf += chunk.replace('\r\n', '\n')
        events = []
        while '\n\n' in self.buf:
            block, self.buf = self.buf.split('\n\n', 1)
            event_id, data = None, []
            for line in block.split('\n'):
                if line.startswith('id:'):
                    event_id = line[3:].strip()
                elif line.startswith('data:'):
                    data.append(line[5:].lstrip())
            if data:
                events.append((event_id, json.loads('\n'.join(data))))
        return events


class Channel:
    """One isolated authenticated Eyre channel per member. A reader thread
    drains the SSE stream continuously; waits poll validated snapshots, so an
    early event is never lost while waiting for the other ship."""

    def __init__(self, ship, app='hello', step_timeout=30, idle_timeout=35, history_cap=50):
        self.ship, self.app = ship, app
        self.step_timeout, self.idle_timeout, self.history_cap = step_timeout, idle_timeout, history_cap
        self.url = ship.url + '/~/channel/' + f'{int(time.time())}-{secrets.token_hex(8)}'
        self._next_id, self._subs, self._responses, self._events = 0, {}, {}, []
        self._lock, self._io_lock = threading.Lock(), threading.Lock()
        self._stop, self._thread, self._dead, self._closed = threading.Event(), None, None, False
        self._reply = None

    def _id(self):
        with self._lock:
            self._next_id += 1
            return self._next_id

    def _put(self, messages):
        with self._io_lock:
            request = urllib.request.Request(self.url, json.dumps(messages).encode(),
                                             {'Content-Type': 'application/json'}, method='PUT')
            try:
                with self.ship.session().open(request, timeout=10) as reply:
                    reply.read()
            except urllib.error.HTTPError as e:
                e.close()
                raise TransportLost(f'Channel write refused by {self.ship.name}.') from None
            except Exception:
                raise TransportLost(f'Channel unreachable on {self.ship.name}.') from None

    def open(self):
        if not self._thread:
            self._thread = threading.Thread(target=self._read, daemon=True)
            self._thread.start()
        return self

    def _read(self):
        try:
            while not self._stop.is_set():
                try:
                    reply = self.ship.session().open(self.url, timeout=self.idle_timeout)
                    break
                except urllib.error.HTTPError as e:
                    e.close()
                    if e.code != 404:
                        raise
                    # The channel is created by the first PUT; retry until one lands.
                    time.sleep(0.1)
            else:
                return
            with reply:
                self._reply = reply
                try:
                    parser = SSEParser()
                    while not self._stop.is_set():
                        line = reply.readline()
                        if not line:
                            break
                        for event_id, data in parser.feed(line.decode('utf-8', 'replace')):
                            self._handle(event_id, data)
                finally:
                    self._reply = None
        except Exception:
            if not self._stop.is_set():
                self._dead = 'stream'
        finally:
            self._thread = None

    def _handle(self, event_id, data):
        with self._lock:
            self._events.append(data)
            del self._events[:-200]
            if data.get('response') in ('poke', 'subscribe', 'watch') and 'id' in data:
                self._responses[data['id']] = data
            if data.get('response') == 'diff' and data.get('id') in self._subs:
                sub = self._subs[data['id']]
                sub['latest'] = data.get('json')
                sub['history'].append(data.get('json'))
                del sub['history'][:-self.history_cap]
        if event_id is not None:
            try:
                self._put([{'id': self._id(), 'action': 'ack',
                            'event-id': int(event_id) if event_id.isdigit() else event_id}])
            except TransportLost:
                self._dead = 'ack'

    def subscribe(self, path):
        rid = self._id()
        with self._lock:
            self._subs[rid] = {'path': path, 'latest': None, 'history': []}
        self._put([{'id': rid, 'ship': self.ship.name[1:], 'app': self.app,
                    'action': 'subscribe', 'path': path}])
        return rid

    def poke(self, payload, ship=None):
        rid = self._id()
        self._put([{'id': rid, 'ship': ship or self.ship.name[1:], 'app': self.app,
                    'action': 'poke', 'mark': self.app + '-action', 'json': payload}])
        return rid

    def _wait(self, timeout, probe, what):
        deadline = time.monotonic() + (self.step_timeout if timeout is None else timeout)
        while True:
            found = probe()
            if found is not _MISSING:
                return found
            if self._dead:
                raise TransportLost(f'Channel stream lost on {self.ship.name} while waiting for {what}.')
            if time.monotonic() >= deadline:
                raise SmokeTimeout(f'Timed out waiting for {what} on {self.ship.name}.')
            time.sleep(0.02)

    def wait_response(self, rid, timeout=None):
        return self._wait(timeout, lambda: self._responses.get(rid, _MISSING),
                          f'poke response {rid}')

    def wait_watch(self, rid, timeout=None):
        event = self._wait(timeout, lambda: self._responses.get(rid, _MISSING),
                           f'watch acknowledgement {rid}')
        require('err' not in event, f'Watch was rejected on {self.ship.name}.')
        return event

    def wait_diff(self, sub, predicate, timeout=None):
        return self._wait(timeout,
                          lambda: self._subs[sub]['latest']
                          if sub in self._subs and predicate(self._subs[sub]['latest']) else _MISSING,
                          f'update on {self._subs.get(sub, {}).get("path", sub)}')

    def wait_history(self, sub, predicate, timeout=None):
        return self._wait(timeout,
                          lambda: self._subs[sub]['history']
                          if sub in self._subs and predicate(self._subs[sub]['history']) else _MISSING,
                          f'update history on {self._subs.get(sub, {}).get("path", sub)}')

    def snapshot(self, sub):
        return self._subs[sub]['latest'] if sub in self._subs else None

    def history(self, sub):
        return list(self._subs[sub]['history']) if sub in self._subs else []

    def close(self):
        if self._closed:
            return self._teardown_ok
        self._closed = True
        self._stop.set()
        try:
            self._put([{'id': self._id(), 'action': 'delete'}])
        except TransportLost:
            self._teardown_ok = False
            return False
        thread = self._thread
        if thread:
            if self._reply is not None:
                try:
                    self._reply.close()  # Unblock readline; the delete above ends the stream.
                except Exception:
                    pass
            thread.join(timeout=5)
        self._teardown_ok = thread is None or not thread.is_alive()
        return self._teardown_ok


_MISSING = object()


SMOKE_OPEN = ('running', 'failed', 'uncertain')


def smoke_journal_path(project, run_id):
    return project.records / f'smoke-{run_id}.json'


class SmokeJournal:
    """Private, atomic record of one smoke run. Intent is written before each
    dispatch; outcomes follow. No codes, cookies, raw facts or user text."""

    def __init__(self, project, run_id, evidence, markers):
        self.path = smoke_journal_path(project, run_id)
        self.data = dict(schema_version=1, run_id=run_id, project=project.name, desk='hello',
                         pair=evidence['pair'], source_hash=evidence['source_hash'],
                         markers=markers, status='running', steps={}, cleanup='not-started',
                         started=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
        self.save()

    def save(self):
        write_record(self.path, self.data)

    def intent(self, step, **info):
        self.data['steps'][step] = dict(status='submitted', **info)
        self.save()

    def outcome(self, step, status, **info):
        current = self.data['steps'].get(step, {})
        self.data['steps'][step] = dict(current, status=status, **info)
        self.save()

    def finish(self, status, cleanup='not-started'):
        self.data['status'] = status
        self.data['cleanup'] = cleanup
        self.save()


def unfinished_smoke_journals(project):
    found = []
    for path in sorted(project.records.glob('smoke-*.json')):
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            found.append(dict(run_id=path.stem[6:], status='unreadable', steps={}, cleanup='unknown'))
            continue
        if data.get('status') in SMOKE_OPEN:
            found.append(data)
    return found


def require_no_unfinished(project):
    open_ = unfinished_smoke_journals(project)
    if open_:
        raise Refused(f'Unfinished smoke run {open_[0]["run_id"]} ({open_[0].get("status")}). '
                      'Inspect with ./lab smoke --inspect.')


def inspect_smoke(project):
    """Read-only view of unfinished runs for a fresh agent."""
    out = []
    for data in unfinished_smoke_journals(project):
        steps = data.get('steps') or {}
        last = next(reversed(steps), None) if steps else None
        out.append(dict(run_id=data['run_id'], status=data['status'], last_step=last,
                        last_step_status=(steps.get(last) or {}).get('status'),
                        cleanup=data.get('cleanup'),
                        next=f'Run ./lab smoke --cleanup {data["run_id"]} only with explicit approval; re-observe first.'))
    return out


class StepFailure(Refused):
    """A scenario assertion failed. category: assertion|interference|inconclusive."""

    def __init__(self, step, category, message):
        super().__init__(message)
        self.step, self.category, self.message = step, category, message


class HelloSmoke:
    """The Hello pilot scenario (design §3). Lab owns transport and the
    journal; this adapter owns payloads, predicates and cleanup."""

    def __init__(self, project, ships, evidence, journal, step_timeout=30, overall=180):
        self.project, self.ships, self.evidence, self.journal = project, ships, evidence, journal
        self.step_timeout, self.overall = step_timeout, overall
        self.started = time.monotonic()
        self.markers = journal.data['markers']
        self.steps, self.first_failure = [], None
        self.status, self.cleanup, self.residue = 'pass', 'not-started', None
        self.unverified = ['Exact compiled agent revision is not proven by source, page or behavior alone.']
        self.zod = self.nec = None
        self.z_entries = self.z_inbox = self.n_sends = None
        self.baselines = {}

    def _step(self, name, fn):
        if time.monotonic() - self.started > self.overall:
            raise StepFailure(name, 'inconclusive', 'Overall smoke deadline exceeded.')
        started = time.monotonic()
        try:
            fn()
        except StepFailure:
            self.steps.append(dict(name=name, status='failed',
                                   elapsed=round(time.monotonic() - started, 2)))
            raise
        self.journal.outcome(name, 'passed')
        self.steps.append(dict(name=name, status='passed',
                               elapsed=round(time.monotonic() - started, 2)))

    def _poke_ok(self, channel, payload, ship=None):
        rid = channel.poke(payload, ship=ship)
        self.journal.intent(self._current, request_id=rid)
        event = channel.wait_response(rid)
        if 'err' in event:
            raise StepFailure(self._current, 'assertion', f'Poke {payload} was rejected.')
        return event

    def _channels(self):
        self.ships[0].fresh_session()
        self.ships[1].fresh_session()
        self.zod = Channel(self.ships[0], app='hello', step_timeout=self.step_timeout).open()
        self.nec = Channel(self.ships[1], app='hello', step_timeout=self.step_timeout).open()

    def _baseline(self):
        self._current = 'baseline'
        self.journal.intent('baseline')
        self.z_entries = self.zod.subscribe('/entries')
        self.zod.wait_watch(self.z_entries)
        self.zod.wait_diff(self.z_entries, lambda latest: latest is not None)
        self.z_inbox = self.zod.subscribe('/inbox')
        self.zod.wait_watch(self.z_inbox)
        self.zod.wait_diff(self.z_inbox, lambda latest: latest is not None)
        self.n_sends = self.nec.subscribe('/sends')
        self.nec.wait_watch(self.n_sends)
        self.nec.wait_diff(self.n_sends, lambda latest: latest is not None)
        self.baselines = dict(entries=self.zod.snapshot(self.z_entries),
                              inbox=self.zod.snapshot(self.z_inbox),
                              sends=self.nec.snapshot(self.n_sends))
        for marker in self.markers.values():
            if any(marker == row[0] for row in self.baselines['entries']) \
                    or any(marker == row[1] for row in self.baselines['inbox']) \
                    or any(marker == row[1] for row in self.baselines['sends']):
                raise StepFailure('baseline', 'interference', 'Marker already present before the run.')

    def _local_control(self):
        self._current = 'local-control'
        self.journal.intent('local-control')
        marker = self.markers['local']
        self._poke_ok(self.zod, {'add': marker})
        self.zod.wait_diff(self.z_entries,
                           lambda latest: latest is not None and latest == [[marker, False, 'zod']] + self.baselines['entries'])
        self._poke_ok(self.zod, {'del': marker})
        self.zod.wait_diff(self.z_entries, lambda latest: latest == self.baselines['entries'])

    def _delivery(self, which, step_name):
        self._current = step_name
        marker = self.markers[which]
        self.journal.intent(self._current)
        before = len(self.nec.history(self.n_sends))
        entries_before = self.zod.snapshot(self.z_entries)
        self._poke_ok(self.nec, {'send': ['~zod', marker]})
        def transition(history):
            seen_pending = False
            for snap in history[before:]:
                for row in snap:
                    if row[0] == 'zod' and row[1] == marker:
                        if row[2] == 'pending':
                            seen_pending = True
                        elif row[2] == 'ok' and seen_pending:
                            return True
            return False
        try:
            self.nec.wait_history(self.n_sends, transition)
        except SmokeTimeout:
            if any(row[2] == 'fail' for snap in self.nec.history(self.n_sends)[before:]
                   for row in snap if row[1] == marker):
                raise StepFailure(self._current, 'assertion', 'Send reported failure.')
            raise StepFailure(self._current, 'assertion',
                              'No pending to ok transition observed for the marker.')
        self.zod.wait_diff(self.z_inbox,
                           lambda latest: latest is not None
                           and sum(1 for row in latest if row == ['nec', marker]) == 1
                           and latest == [['nec', marker]] + self.baselines['inbox'])
        if self.zod.snapshot(self.z_entries) != entries_before:
            raise StepFailure(self._current, 'interference', 'Entries changed before acceptance.')

    def _remote_restriction(self):
        self._current = 'remote-restriction'
        self.journal.intent('remote-restriction')
        try:
            rid = self.nec.poke({'add': self.markers['remote']}, ship='zod')
        except TransportLost:
            # Eyre channels are single-ship: a cross-ship poke PUT is refused
            # (HTTP 500) before the agent ever sees it, so the guard itself
            # cannot be exercised through this transport. Prove only that the
            # marker was not applied, and record the guard as unverified.
            fresh = self.zod.subscribe('/entries')
            self.zod.wait_watch(fresh)
            self.zod.wait_diff(fresh, lambda latest: latest == self.baselines['entries'])
            self.unverified.append('Remote %add rejection is unverified: Eyre channels '
                                   'are single-ship, so a cross-ship poke never reaches the agent.')
            return
        self.journal.intent(self._current, request_id=rid)
        try:
            event = self.nec.wait_response(rid)
        except SmokeTimeout:
            raise StepFailure(self._current, 'inconclusive',
                              'Remote targeting could not be qualified; check blocked.')
        if 'err' not in event:
            raise StepFailure(self._current, 'assertion', 'Remote add was accepted.')
        self.unverified.append('Guard attribution for the remote rejection is unverified.')
        fresh = self.zod.subscribe('/entries')
        self.zod.wait_watch(fresh)
        self.zod.wait_diff(fresh, lambda latest: latest == self.baselines['entries'])

    def _accept_a(self):
        self._current = 'accept-a'
        self.journal.intent('accept-a')
        self._poke_ok(self.zod, {'accept': ['~nec', self.markers['accept']]})
        self.zod.wait_diff(self.z_entries,
                           lambda latest: latest == [[self.markers['accept'], False, 'nec']] + self.baselines['entries'])
        self.zod.wait_diff(self.z_inbox, lambda latest: latest == self.baselines['inbox'])

    def _decline_b(self):
        self._current = 'decline-b'
        self.journal.intent('decline-b')
        self._poke_ok(self.zod, {'decline': ['~nec', self.markers['decline']]})
        self.zod.wait_diff(self.z_inbox, lambda latest: latest == self.baselines['inbox'])
        self.zod.wait_diff(self.z_entries,
                           lambda latest: latest == [[self.markers['accept'], False, 'nec']] + self.baselines['entries'])

    def _follow(self):
        self._current = 'follow'
        self.journal.intent('follow')
        try:
            self._follow_inner()
        except SmokeTimeout:
            raise StepFailure('follow', 'assertion',
                              'Follow did not produce the expected /followed update.')

    def _follow_inner(self):
        n_followed = self.nec.subscribe('/followed')
        self.nec.wait_watch(n_followed)
        self.nec.wait_diff(n_followed, lambda latest: latest is not None)
        self._poke_ok(self.zod, {'allow': '~nec'})
        self._poke_ok(self.nec, {'follow': '~zod'})
        def row(latest, ship):
            for entry in (latest or []):
                if entry[0] == ship:
                    return entry[1]
            return None
        # Initial fact: the followed ship's current entries arrive.
        self.nec.wait_diff(n_followed, lambda latest: row(latest, 'zod') is not None)
        # Live update: a new entry on ~zod reaches ~nec's cache.
        self._poke_ok(self.zod, {'add': self.markers['follow']})
        self.nec.wait_diff(n_followed, lambda latest:
                           [self.markers['follow'], False, 'zod'] in (row(latest, 'zod') or []))
        # Removal: unallow kicks ~nec, the re-watch is refused, and the
        # follow is dropped (watch-ack nack).
        self._poke_ok(self.zod, {'unallow': '~nec'})
        self.nec.wait_diff(n_followed, lambda latest: latest == [])
        # No further updates after removal.
        self._poke_ok(self.zod, {'add': self.markers['follow2']})
        self.zod.wait_diff(self.z_entries, lambda latest:
                           any(r[0] == self.markers['follow2'] for r in (latest or [])))
        if self.nec.snapshot(n_followed) != []:
            raise StepFailure('follow', 'assertion', 'Followed updates continued after unallow.')

    def _final_cleanup(self):
        self._current = 'cleanup'
        self.journal.intent('cleanup')
        for key in ('accept', 'follow', 'follow2'):
            self._poke_ok(self.zod, {'del': self.markers[key]})
        self.zod.wait_diff(self.z_entries, lambda latest: latest == self.baselines['entries'])
        self.zod.wait_diff(self.z_inbox, lambda latest: latest == self.baselines['inbox'])
        sends = self.nec.snapshot(self.n_sends)
        expected = [['zod', self.markers['decline'], 'ok'], ['zod', self.markers['accept'], 'ok']]
        if sends[:2] != expected or sends[2:] != self.baselines['sends']:
            raise StepFailure('cleanup', 'assertion', 'Send history does not match the expected residue.')
        self.residue = dict(sends_retained=2, sequence_advancement='inferred from source')
        self.cleanup = 'cleaned'

    def _cleanup_after_failure(self):
        """Best-effort: touch only exact baseline-absent run markers."""
        if not self.zod or self._dead_channels():
            self.cleanup = 'uncertain'
            return
        try:
            entries = self.zod.snapshot(self.z_entries) or []
            for key in ('local', 'accept', 'follow', 'follow2'):
                if any(row[0] == self.markers[key] for row in entries):
                    self.zod.poke({'del': self.markers[key]})
            inbox = self.zod.snapshot(self.z_inbox) or []
            for key in ('accept', 'decline'):
                if any(row == ['nec', self.markers[key]] for row in inbox):
                    self.zod.poke({'decline': ['~nec', self.markers[key]]})
            self.zod.poke({'unallow': '~nec'})
            self.nec.poke({'unfollow': '~zod'})
            self.zod.wait_diff(self.z_entries, lambda latest: latest == self.baselines['entries'])
            self.zod.wait_diff(self.z_inbox, lambda latest: latest == self.baselines['inbox'])
            self.cleanup = 'cleaned'
        except Exception:
            self.cleanup = 'uncertain'

    def _dead_channels(self):
        return bool((self.zod and getattr(self.zod, '_dead', None))
                    or (self.nec and getattr(self.nec, '_dead', None)))

    def run(self):
        try:
            self._channels()
            self._step('baseline', self._baseline)
            self._step('local-control', self._local_control)
            self._step('delivery-a', lambda: self._delivery('accept', 'delivery-a'))
            self._step('remote-restriction', self._remote_restriction)
            self._step('accept-a', self._accept_a)
            self._step('delivery-b', lambda: self._delivery('decline', 'delivery-b'))
            self._step('decline-b', self._decline_b)
            self._step('follow', self._follow)
            self._step('cleanup', self._final_cleanup)
        except StepFailure as e:
            self.status = 'inconclusive' if e.category == 'inconclusive' else 'failed'
            self.first_failure = dict(step=e.step, category=e.category, message=e.message)
            self._cleanup_after_failure()
        except TransportLost as e:
            self.status = 'uncertain'
            self.first_failure = dict(step=getattr(self, '_current', 'run'),
                                      category='transport', message=str(e))
            self._cleanup_after_failure()
        except SmokeTimeout as e:
            self.status = 'uncertain'
            self.first_failure = dict(step=getattr(self, '_current', 'run'),
                                      category='uncertain', message=str(e))
            self._cleanup_after_failure()
        except Exception as e:
            self.status = 'uncertain'
            self.first_failure = dict(step=getattr(self, '_current', 'run'),
                                      category='uncertain', message='Unexpected smoke error.')
            self._cleanup_after_failure()
        teardown = True
        for channel in (self.zod, self.nec):
            if channel:
                teardown = channel.close() and teardown
        if not teardown and self.status == 'pass':
            self.status = 'uncertain'
            self.first_failure = dict(step='teardown', category='uncertain',
                                      message='Channel teardown was not confirmed.')
        self.journal.finish(self.status, cleanup=self.cleanup)
        return self.result()

    def result(self):
        next_action = {
            'pass': 'No action. Preview each ship separately for UI review.',
            'failed': 'Fix the first failing step, then re-run ./lab check and ./lab push before smoke.',
            'inconclusive': 'Do not retry blindly. Inspect the journal with ./lab smoke --inspect.',
            'uncertain': 'Inspect the journal with ./lab smoke --inspect; clean up only with explicit approval.',
            'refused': 'Resolve the preflight refusal first.',
        }[self.status]
        return dict(schema_version=1, run_id=self.journal.data['run_id'], project=self.project.name,
                    desk='hello', pair=self.evidence['pair'], source_hash=self.evidence['source_hash'],
                    markers=self.markers, status=self.status, steps=self.steps,
                    first_failure=self.first_failure, cleanup=self.cleanup, residue=self.residue,
                    unverified=self.unverified, next_safe_action=next_action)


def run_smoke(project, desk, ships, step_timeout=30, overall=180):
    try:
        require_no_unfinished(project)
        evidence = eligible(project, desk, ships)
    except Refused as e:
        return dict(schema_version=1, project=project.name, desk=desk, pair=list(SHIPS),
                    status='refused', steps=[], first_failure=dict(step='preflight', category='refused',
                                                                   message=str(e)),
                    cleanup='not-started', residue=None, markers=None,
                    unverified=['No application action was taken.'],
                    next_safe_action='Resolve the preflight refusal, then re-run ./lab smoke.')
    run_id = secrets.token_hex(8)
    prefix = f'smoke-{run_id[:8]}-'
    markers = dict(local=prefix + 'L', remote=prefix + 'R', accept=prefix + 'A',
                   decline=prefix + 'B', follow=prefix + 'F', follow2=prefix + 'G')
    journal = SmokeJournal(project, run_id, evidence, markers)
    return HelloSmoke(project, ships, evidence, journal, step_timeout, overall).run()


def cleanup_smoke(project, run_id):
    """Explicit, owner-approved cleanup of one interrupted run. Touches only
    that run's exact markers; re-observes live state first. Caller holds the lock."""
    path = smoke_journal_path(project, run_id)
    require(path.is_file(), f'No smoke journal for {run_id}. Run ./lab smoke --inspect.')
    data = json.loads(path.read_text())
    require(data.get('status') in SMOKE_OPEN, f'Smoke run {run_id} is already {data.get("status")}.')
    markers = data.get('markers') or {}
    require(markers, 'Journal has no markers.')
    ships = project.ships()
    eligible(project, 'hello', ships)
    ships[0].fresh_session()
    channel = Channel(ships[0], app='hello', step_timeout=30).open()
    try:
        entries_sub = channel.subscribe('/entries')
        channel.wait_watch(entries_sub)
        channel.wait_diff(entries_sub, lambda latest: latest is not None)
        inbox_sub = channel.subscribe('/inbox')
        channel.wait_watch(inbox_sub)
        channel.wait_diff(inbox_sub, lambda latest: latest is not None)
        for key in ('local', 'accept'):
            if any(row[0] == markers[key] for row in channel.snapshot(entries_sub) or []):
                require('err' not in channel.wait_response(channel.poke({'del': markers[key]})),
                        'Cleanup delete was rejected.')
        for key in ('accept', 'decline'):
            if any(row == ['nec', markers[key]] for row in channel.snapshot(inbox_sub) or []):
                require('err' not in channel.wait_response(channel.poke({'decline': ['~nec', markers[key]]})),
                        'Cleanup decline was rejected.')
        channel.wait_diff(entries_sub,
                          lambda latest: latest is not None
                          and not any(row[0] in (markers['local'], markers['accept']) for row in latest))
        channel.wait_diff(inbox_sub,
                          lambda latest: latest is not None
                          and not any(row[1] in (markers['accept'], markers['decline']) for row in latest))
    finally:
        channel.close()
    data['previous_status'] = data['status']
    data['status'] = 'cleaned'
    data['cleanup'] = 'cleaned'
    write_record(path, data)


def print_smoke(result, as_json=False):
    if as_json:
        print(json.dumps(result))
        return
    say(f"Smoke {result['status']}  run {result.get('run_id', '—')}")
    for step in result['steps']:
        say(f"  {step['name']}: {step['status']} ({step['elapsed']}s)")
    if result.get('first_failure'):
        f = result['first_failure']
        say(f"  First failure: {f['step']} ({f['category']}): {f['message']}")
    say(f"  Cleanup: {result['cleanup']}")
    if result.get('residue'):
        say(f"  Residue: {result['residue']['sends_retained']} send records retained")
    for note in result.get('unverified', []):
        say(f"  Unverified: {note}")
    say(f"  Next: {result['next_safe_action']}")


def status(project):
    now = activity(project.name)
    if now['busy']:
        say('Working · another Lab command is using this project')
    elif now['interrupted']:
        say('Interrupted · ./lab recover')
    if project.progress.exists():
        say('Last push:', json.dumps(json.loads(project.progress.read_text())))
    state = project.refresh()
    say(f'{project.name}  {project.folder}')
    if not state:
        return say('  No ships yet. Run: ./lab up')
    if blocked(state):
        say('  The last start or stop did not finish: ' + trouble(state.get('operation') or dict(request=dict(action='')))
            + '. Stop any running ship, then: ./lab up --acknowledge')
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


def activity(name):
    """What Lab is doing with a project, from local files alone."""
    base = records(name)
    pending = (base/'pending.json').exists()
    while True:
        # A job writes its result before it lets go. Unfinished, free and unchanged means it died.
        job, running = read_record(base/'job.json'), held(base/'job.lock')
        if running or read_record(base/'job.json') == job:
            break
    busy = running or held(base/'lock')
    # A marker belongs to whoever holds the lock. Look again in case they just finished.
    interrupted = pending and not busy and (base/'pending.json').exists()
    now = dict(id=job.get('id'), busy=busy, job=running, interrupted=interrupted)
    if busy:
        now['stage'] = job.get('stage', 'Working') if running and job.get('status') == 'working' else 'Working'
    elif job.get('status') == 'working':
        now['result'] = dict(ok=False, message='Interrupted · choose Recover' if interrupted
                             else 'Stopped early · check status')
    elif job.get('status') == 'done':
        now['result'] = {k: job[k] for k in ('ok', 'message', 'power', 'partial', 'launched') if k in job}
    if 'result' in now:
        now['recent'] = 0 <= time.time() - job.get('at', 0) < 600
    return now


def summary(project):
    """One observation of the pair, for display. Actions observe again for themselves."""
    if project.pending.exists() and activity(project.name)['interrupted']:
        return dict(message='Interrupted · choose Recover')
    state = project.refresh()
    states = {m['state'] for m in state['members']} if state else set()
    if states <= IDLE:
        return dict(power='up', message='Low memory or disk' if pressure() else 'Not started' if not state else
                    'Stopped · last attempt did not finish' if blocked(state) else 'Stopped')
    if 'unknown' in states:
        return dict(message='Cannot see the ships · check Omabit')
    # Stop is the way out of anything half running. Push and Preview would only fail.
    if states != {'running'}:
        return dict(power='stop', partial=True, message='Only one ship is running · stop, then start')
    if blocked(state):
        return dict(power='stop', partial=True, message='Last attempt did not finish · stop, then start')
    if project.progress.exists():
        result = json.loads(project.progress.read_text())
        if not all(progress_outcome(result, s) == 'verified' for s in SHIPS):
            return dict(power='stop', message='Partial · ' + ' / '.join(
                f'{s} {progress_outcome(result, s)}' for s in SHIPS))
    try:
        for member in state['members']:
            Ship(project, member).origin(state)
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


def review_start():
    """Open Hunk on everything since the last commit, or on that commit when nothing has changed since."""
    if not shutil.which('hunk'):
        agent_notice('Review needs Hunk. Install it first.')
        return 1
    # An older project may have its login codes in Git. They stay off the screen.
    paths = ['--', '.', ':(exclude,glob)**/omabit.manifest']
    try:
        subprocess.run(['git', 'rev-parse', '-q', '--verify', 'HEAD'], check=True, timeout=10, capture_output=True)
        changed = subprocess.run(['git', 'status', '--porcelain', *paths], check=True, timeout=30, capture_output=True).stdout
    except (OSError, subprocess.SubprocessError):
        agent_notice('Review needs a Git project with at least one commit.')
        return 1
    # HEAD, because a plain diff leaves out work the agent has already staged.
    os.execvp('hunk', ['hunk', *(['diff', 'HEAD', '--watch'] if changed else ['show']), *paths])
    return 0


def menu(action, name):
    folders = {p.name: p for p in projects() if NAME.fullmatch(p.name) and p.resolve() == lab_home().resolve()/p.name}
    if action == 'names':
        return dict(names=list(folders))
    if action == 'ready':
        Runner()
        return dict(ready=True)
    if action == 'peek':
        now = {n: activity(n) for n in folders}
        return dict(working={n: a['stage'] for n, a in now.items() if a['busy']}, name=name, **now.get(name, {}))
    require(name in folders, 'Project unavailable')
    folder = folders[name]
    if action == 'edit':
        return launch(['omarchy-launch-editor', str(folder)], folder)
    if action in ('agent', 'review'):
        return launch(['omarchy-launch-terminal', '--dir='+str(folder), '--', '/usr/bin/python3', '-IB', str(Path(__file__).resolve()), action + '-start'], folder)
    project = Project(folder)
    if action == 'summary':
        return summary(project)
    with project.lock(recovery=action == 'recover'):
        if action == 'recover':
            result, why = project.recover()
            try:
                now = summary(project)
            except (Refused, OSError):
                now = {}
            if result in ('succeeded', 'observed', 'uploaded'):
                return now or dict(message=why)
            return dict(now, message=why, ok=False)
        if action in ('up', 'stop'):
            if action == 'up':
                require(not pressure(), 'Low memory or disk · review ./lab up')
            # Pressing Start is the acknowledgement; the menu has said the last attempt did not finish.
            project.power(action, acknowledge=True)
        elif action == 'push':
            require(name in project.desks)
            stage('Checking')
            push(project, name, project.ships())
            return dict(message='Ready · ~zod ~nec', power='stop')
        elif action.startswith('preview-'):
            ship = next(s for s in project.ships() if s.name == '~' + action[8:])
            require(ship.answers(name), f'Push first · {ship.name} does not have this version')
            ship.origin()
            session = json.dumps(ship.handoff())
            # The window outlives this process. The session goes through a private pipe, so it is
            # never in an argument, a file or a log.
            shown = subprocess.Popen(['/usr/bin/python3', '-IB', str(Path(__file__).resolve()), 'window', name],
                                     cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, start_new_session=True)
            with shown.stdin as pipe:
                pipe.write(session.encode())
            return dict(launched=True, message='Opening')
        else:
            raise Refused('Unsupported action')
    return summary(project)


def window(name):
    """Hold one signed-in app window until it closes, in the same private Chromium that real ships get here.

    Its profile is temporary, so nothing about the sign-in stays on disk, and a loopback port that
    Omabit gives to another ship later starts clean.
    """
    require(NAME.fullmatch(name or ''), 'Unsafe app name.')
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    ship = ''
    try:
        import launch as software
        import ship_window
        session = json.loads(sys.stdin.read(65536))
        os.posix_spawn = software.spawn  # adds --disable-gpu
        ship = session['cookie_name'].removeprefix('urbauth-')
        ship_window.show(session, f"{session['origin']}/apps/{name}", f'lab-{name}-{ship[1:]}')
        return 0
    except Exception:
        agent_notice(f'Could not open {name}' + (f' as {ship}.' if ship else '.'))
        return 1


def attempt(action, name):
    """Run a menu action. Every failure becomes one short line without raw Omabit output."""
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            return dict(dict(ok=True), **menu(action, name))
    except (Refused, OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as exc:
        message = 'Unavailable'
        if isinstance(exc, Unready) or isinstance(exc, Refused) and action != 'summary':
            message = next((line.strip()[:90] for line in str(exc).splitlines() if line.strip()),
                           'Check failed · see ./lab status')
        if isinstance(exc, Refused) and 'needs your permission first' in str(exc):
            message = str(exc).split()[0] + ' · Omabit setup'
        if isinstance(exc, Refused) and 'adopt' in str(exc):
            message = 'Review ./lab adopt'
        if action == 'push' and name and NAME.fullmatch(name):
            result = read_record(records(name)/'push.json')
            if any(progress_outcome(result, s) == 'unverified' for s in SHIPS) and not isinstance(exc, Unready):
                message = 'Partial · ./lab status'
        return dict(ok=False, message=message)


def job(action, name, token):
    """Finish a menu action whether or not the menu stays open, and leave the result for it."""
    require(NAME.fullmatch(name or '') and name in [p.name for p in projects()], 'Project unavailable')
    base = records(name)
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(base/'job.lock', 'a') as gate:
        if not grab(gate):
            return  # One at a time. A press during another job is dropped, never queued.
        note = dict(id=token, action=action, status='working', stage=JOBS[action])
        write_record(base/'job.json', note)
        stage.job = base/'job.json', note
        data = attempt(action, name)
        stage.job = None
        write_record(base/'job.json', {**note, **data, 'status': 'done', 'at': time.time()})


def menu_main(args):
    if args.name in JOBS and args.token:
        job(args.name, args.app, args.token)
    else:
        print(json.dumps(attempt(args.name, args.app)))
    return 0


def main():
    parser = argparse.ArgumentParser(prog='lab', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--project', help='project folder (default: the current folder)')
    parser.add_argument('action', choices=['menu', 'window', 'agent-start', 'review-start', 'create', 'new', 'list', 'recover', 'adopt', 'up', 'stop', 'status', 'check', 'push', 'smoke'])
    parser.add_argument('name', nargs='?', help='app name')
    parser.add_argument('app', nargs='?')
    parser.add_argument('token', nargs='?', help=argparse.SUPPRESS)
    parser.add_argument('--acknowledge', action='store_true', help='with up: the last start or stop failed; carry on')
    parser.add_argument('--json', action='store_true', help='with smoke: print one JSON result object')
    parser.add_argument('--inspect', action='store_true', help='with smoke: read-only list of unfinished runs')
    parser.add_argument('--cleanup', metavar='RUN_ID', help='with smoke: clean up one interrupted run (explicit approval)')
    args = parser.parse_args()
    os.umask(0o077)
    if args.action == 'menu':
        return menu_main(args)
    try:
        if args.action == 'agent-start':
            return agent_start()
        if args.action == 'review-start':
            return review_start()
        if args.action == 'window':
            return window(args.name)
        if args.action == 'create':
            Runner()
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
        if args.action == 'smoke':
            if args.inspect:
                found = inspect_smoke(project)
                if not found:
                    say('No unfinished smoke runs.')
                for info in found:
                    say(f"{info['run_id']}  {info['status']}  last step: {info['last_step']} "
                        f"({info['last_step_status']})  cleanup: {info['cleanup']}")
                    say(f"  Next: {info['next']}")
                return 1 if found else 0
            desk = args.name or 'hello'
            require(desk in project.desks, f'No app named {desk} in desks/.')
            with project.lock():
                if args.cleanup:
                    cleanup_smoke(project, args.cleanup)
                    say(f'{args.cleanup}  cleaned')
                    return 0
                result = run_smoke(project, desk, project.ships())
            print_smoke(result, args.json)
            return 0 if result['status'] == 'pass' else 1
        with project.lock(recovery=args.action == 'recover'):
            if args.action == 'recover':
                result, why = project.recover()
                say(why)
                return 0 if result in ('succeeded', 'observed', 'uploaded') else 1
            if args.action == 'adopt':
                project.adopt(args.name)
                return 0
            if args.action in ('up', 'stop'):
                project.power(args.action, args.acknowledge)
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
