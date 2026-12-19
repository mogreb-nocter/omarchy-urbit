"""Offline fleet fixtures. No desktop services, live grants or private inventory."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import urbit_layer as layer


class Fleet(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.enterContext(patch.multiple(layer, CONFIG=base/'config.json', STATE_DIR=base,
                                        STATE=base/'apps.json', UI_FILE=base/'ui.json'))
        layer.CONFIG.write_text(json.dumps({'ships': [], 'fleet': True}))
        self.original_collector = layer.collector
        self.calls = []
        self.runners = [{'name': 'east', 'runner_id': 'r1', 'transport': 'ssh'},
                        {'name': 'west', 'runner_id': 'r2', 'transport': 'unix'}]
        self.rows = [dict(r, status='available', snapshot=dict(runner_id=r['runner_id'], instances=[
            dict(id='demo', ship='~zod', observed_state='running', endpoint='http://127.0.0.1:8123'),
            dict(id='off', ship='~nec', observed_state='stopped')])) for r in self.runners]
        self.rows.append(dict(name='down', runner_id='r3', status='unavailable'))
        self.attempts = []
        self.enterContext(patch.object(layer, 'collector', self.collect))

    def collect(self, *args):
        self.calls.append(args)
        if args == ('inventory',):
            return dict(complete=False, connections=self.rows)
        if args == ('runners',):
            return self.runners
        if args == ('app-connections',):
            if isinstance(self.attempts, Exception):
                raise self.attempts
            return self.attempts
        if args[0] == 'app-fleet-health':
            self.assertEqual(args[1:], ('b'*32, '--expected-revision', '3'))
            return dict(code='ok', health=self.health, connection=self.attempts[0])
        if args[0] == '--runner':
            runner = next(r for r in self.runners if r['name'] == args[1])
            rid = runner['runner_id']
            self.assertEqual(args[2:], ('--expected-runner-id', rid, 'app-ship-review', '--instance', 'demo'))
            binding = dict(runner_id=rid, target=dict(instance_id='demo'), ship='~zod', continuity='a'*64)
            routes = [dict(network='local', enabled=True, scope=rid,
                           origin=getattr(self, 'origin', 'http://127.0.0.1:8123'))]
            return dict(routes=dict(runner_id=rid, record=dict(binding=binding),
                                    registry=dict(binding=binding, routes=routes)))
        self.fail(f'Unexpected collector operation: {args}')

    def sync(self):
        with contextlib.redirect_stdout(io.StringIO()):
            layer.cmd_sync(argparse.Namespace(notify=False))
        return json.loads(layer.STATE.read_text()), json.loads(layer.UI_FILE.read_text())['ships']

    def test_upgrade_tightens_cached_metadata(self):
        layer.STATE_DIR.chmod(0o755)
        for p in (layer.STATE, layer.UI_FILE):
            p.write_text('{}')
            p.chmod(0o644)
        self.sync()
        self.assertEqual([p.stat().st_mode & 0o777 for p in
                          (layer.STATE_DIR, layer.STATE, layer.UI_FILE)], [0o700, 0o600, 0o600])

    def test_empty_fleet_setup_gives_recovery_steps(self):
        layer.CONFIG.unlink()
        self.rows.clear()
        with contextlib.redirect_stdout(io.StringIO()), patch.object(layer, 'install_bind') as bind:
            with self.assertRaisesRegex(layer.LayerError, 'setup --fleet'):
                layer.cmd_setup(argparse.Namespace(fleet=True, key=None))
            bind.assert_not_called()

    def test_installer_stops_before_replacing_existing_receiver(self):
        import os
        import subprocess
        dest = layer.STATE_DIR / 'omarchy/plugins/berman.urbit'
        dest.mkdir(parents=True)
        old = dest / 'receiver.py'
        old.write_text('previous generation')
        script = Path(__file__).resolve().parents[1] / 'dev-install.sh'
        result = subprocess.run(['bash', str(script)], capture_output=True, text=True,
                                env=dict(os.environ, XDG_CONFIG_HOME=str(layer.STATE_DIR)))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('disconnect', result.stderr)
        self.assertEqual(list(dest.iterdir()), [old])
        self.assertEqual(old.read_text(), 'previous generation')

    def test_fleet_handoff_to_loopback_docket_and_launch(self):
        import datetime as dt
        import http.server
        import secrets
        import threading
        import receiver
        import ship_window

        base = layer.STATE_DIR
        self.enterContext(patch.multiple(receiver, ROOT=base, DIR=base/'connections',
                                         BOOK=base/'connections/receipts.json'))
        vault = {}

        def key(rid, action='lookup', data=b''):
            if action == 'store':
                vault[rid] = json.loads(data)
            elif action == 'clear':
                vault.pop(rid, None)
            else:
                return vault.get(rid)

        self.enterContext(patch.object(receiver, 'key', key))
        value = secrets.token_hex(16)
        charge = dict(title='Demo', href=dict(site='/demo/'), chad=dict(site=None))

        class Peer(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                cookie = self.headers.get('Cookie')
                if self.path == '/~/host' and not cookie:
                    body = b'~zod'
                elif cookie != 'urbauth-~zod=' + value:
                    return self.send_error(403)
                elif self.path == '/~/name':
                    body = b'~zod'
                elif self.path == '/~/scry/docket/charges.json':
                    body = json.dumps(dict(initial=dict(demo=charge))).encode()
                else:
                    return self.send_error(404)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)

        server = self.enterContext(http.server.HTTPServer(('127.0.0.1', 0), Peer))
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        origin = f'http://127.0.0.1:{server.server_port}'
        self.origin = origin
        records, tabs = self.sync()
        profile = tabs[1]['profile']
        record = records[profile]
        expires = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)
        session = dict(ship='~zod', origin=origin, cookie_name='urbauth-~zod',
                       cookie_value=value, expires=expires.isoformat())
        target = dict(plugin_id='berman.urbit', profile='default')
        ids = dict(request_id='b'*32, connection_id=record['connection_id'])
        offer = dict(version=1, **target, **ids)
        result = receiver.handle(receiver.encode(dict(offer, session=session)), False)
        self.assertEqual(result['status'], 'accepted')
        self.health = 'healthy'
        self.attempts = [dict(**ids, target=target, phase='connected', archived=False,
                              origin=origin, ship='~zod', revision=3,
                              fleet=dict(version=1, request=dict(binding=record['binding'])))]
        self.assertEqual(self.sync()[1][1]['status'], 'ready')
        args = argparse.Namespace(profile=profile, desk='demo')
        with patch.object(layer, 'hypr_clients', return_value=[]), patch.object(ship_window, 'show') as show:
            layer.cmd_open(args)
            self.assertEqual(show.call_args.args[:2], (session, origin + '/demo/'))
            cleanup = dict(offer, ship='~zod', origin=origin, action='reconcile')
            self.assertEqual(receiver.handle(receiver.encode(cleanup), True)['outcome'], 'removed')
            self.assertFalse(vault)
            with self.assertRaises(layer.LayerError):
                layer.cmd_open(args)
            show.assert_called_once()
        for path in (layer.STATE, layer.UI_FILE, receiver.BOOK):
            self.assertNotIn(value, path.read_text())

    def test_reviewed_receiver_pin_matches_sources(self):
        import connect
        import hashlib
        root = Path(__file__).resolve().parents[1]
        manifest = json.loads((root / 'application-connection.json').read_bytes())
        digest = hashlib.sha256(b'omabit-python-receiver-v1\0' + manifest['entry'].encode() + b'\0')
        for name in sorted(manifest['files']):
            file_hash = hashlib.sha256((root / name).read_bytes()).hexdigest()
            digest.update(name.encode() + b'\0' + file_hash.encode() + b'\0')
        self.assertEqual(digest.hexdigest(), connect.TARGET['artifact_sha256'])

    def test_partial_inventory_never_adopts_ssh_localhost(self):
        self.assertTrue(layer.validate_config({'ships': [{'ship': '~zod', 'profile': 'zod'}]})['ships'])
        try:
            records, tabs = self.sync()
        except layer.LayerError as exc:
            self.fail(f'Fleet-only config needs no desktop enrollments: {exc}')
        self.assertEqual(len(tabs), 2)
        self.assertEqual(len({t['profile'] for t in tabs}), 2)
        self.assertEqual(len({t['label'] for t in tabs}), 2)
        self.assertNotIn('127.0.0.1', json.dumps(tabs))
        self.assertEqual([records[t['profile']]['origins'] for t in tabs], [[], ['http://127.0.0.1:8123']])
        self.assertEqual([t['status'] for t in tabs], ['route', 'connect'])
        self.assertNotIn(('ships',), self.calls)
        self.rows.reverse()
        self.assertEqual(records.keys(), self.sync()[0].keys())

    def test_unreadable_connections_never_offer_connect(self):
        for result in (layer.LayerError('unavailable'), {}):
            with self.subTest(result=result), patch.object(self, 'attempts', result):
                _, tabs = self.sync()
                self.assertEqual([t['status'] for t in tabs], ['route', 'error'])

    def test_only_outstanding_exact_binding_or_desktop_blocks_connect(self):
        records, tabs = self.sync()
        east, west = (records[t['profile']] for t in tabs)
        target = dict(plugin_id='berman.urbit', profile='default')
        desktop = dict(target=target, phase='connected', ship='~zod', origin='http://127.0.0.1:9000')

        def attempt(record):
            return dict(desktop, phase='pending', connection_id=record['connection_id'],
                        fleet=dict(version=1, request=dict(binding=record['binding'])))

        same_origin = dict(desktop, ship='~nec', origin=west['origins'][0])
        for row in (attempt(west), desktop, same_origin):
            for change in ({}, dict(phase='closed', receiver_reconciliation=True)):
                with self.subTest(row=row, change=change):
                    self.attempts = [row | change]
                    self.assertEqual(self.sync()[1][1]['status'], 'error')
        self.attempts = [attempt(east), dict(desktop, phase='closed', receiver_reconciliation=False),
                         dict(attempt(west), phase='closed', receiver_reconciliation=False),
                         dict(desktop, target=dict(target, profile='other')), dict(desktop, ship='~nec')]
        self.assertEqual(self.sync()[1][1]['status'], 'connect')

    def test_desktop_plan_rejects_fleet_by_ship_or_origin_before_approval(self):
        import connect
        entry = dict(profile='saved', ship='~zod')
        row = dict(ship='~zod', origin='http://127.0.0.1:9000', id='a'*32, name='local')
        layer.STATE.write_text(json.dumps({'saved': dict(row, connection_id=row['id'])}))
        grant = dict(target=connect.TARGET, ship='~zod', origin='https://ship.example.org',
                     phase='connected', fleet=dict(version=1), request_id='b'*32)
        replies = {'ships': [row], 'app-plugins': [dict(target=connect.TARGET, status='available')],
                   'ship-status': dict(row, status='authenticated')}
        self.enterContext(patch.object(connect, 'get', side_effect=lambda cmd, *args: replies[cmd]))
        confirm = self.enterContext(patch.object(connect, 'confirmed'))
        ask = self.enterContext(patch.object(connect, 'dialog'))
        http = self.enterContext(patch.object(connect.http.client, 'HTTPConnection'))
        response = http.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'~zod'
        for change in ({}, dict(ship='~nec', origin=row['origin']),
                       dict(phase='closed', receiver_reconciliation=True)):
            with self.subTest(change=change):
                replies['app-connections'] = [grant | change]
                with self.assertRaisesRegex(RuntimeError, 'fleet.*Omabit Application Connections'):
                    connect.connect(entry)
        confirm.assert_not_called()
        ask.assert_not_called()
        http.assert_not_called()
        replies['app-connections'] = [dict(grant, phase='closed'), dict(grant, ship='~nec'),
                                      dict(grant, target=dict(connect.TARGET, profile='other'))]
        self.assertEqual(connect.plan(entry), (row, False))

    def test_receiver_requires_exact_fleet_id_and_registered_origin(self):
        import datetime
        import receiver
        base = layer.STATE_DIR
        self.enterContext(patch.multiple(receiver, ROOT=base, DIR=base/'connections',
                                         BOOK=base/'connections/receipts.json'))
        records, tabs = self.sync()
        profile = tabs[1]['profile']
        record = records[profile]
        self.assertEqual(record['connection_id'], '994c70ab04d7b2c621ffe2d9acd6e0d9')
        record['origins'] = ['https://ship.example.org']
        layer.STATE.write_text(json.dumps(records))
        now = datetime.datetime.now(datetime.timezone.utc)
        session = dict(ship='~zod', origin=record['origins'][0], cookie_name='urbauth-~zod',
                       cookie_value='fixture', expires=(now+datetime.timedelta(hours=1)).isoformat())
        offer = dict(version=1, plugin_id='berman.urbit', profile='default', request_id='b'*32,
                     connection_id=record['connection_id'], session=session)
        with patch.object(receiver, 'verify') as verify, patch.object(receiver, 'key') as key:
            for origin in ['http://ship.example.org', 'https://other.example.org',
                           'https://ship.example.org/', 'http://127.0.0.1:8123']:
                with self.assertRaises(ValueError):
                    receiver.handle(json.dumps(dict(offer, session=dict(session, origin=origin))).encode(), False)
            with self.assertRaises(ValueError):
                receiver.handle(json.dumps(dict(offer, connection_id='c'*32)).encode(), False)
            verify.assert_not_called()
            key.assert_not_called()
            key.side_effect = [None, None, session]
            result = receiver.handle(json.dumps(offer).encode(), False)
            self.assertEqual(result['status'], 'accepted')
            self.assertNotIn('fixture', receiver.BOOK.read_text())
            with self.assertRaises(ValueError):
                receiver.lookup(profile, session['origin'], '~zod', 'd'*32, record['connection_id'])
            with self.assertRaises(ValueError):
                receiver.lookup(profile, session['origin'], '~zod', 'b'*32, 'd'*32)

    def test_only_healthy_exact_attempt_can_sync_and_open(self):
        import receiver
        import ship_window
        records, tabs = self.sync()
        profile = tabs[1]['profile']
        record = records[profile]
        origin = record['origins'][0]
        attempt = dict(phase='connected', request_id='b'*32, revision=3, archived=False,
                       ship='~zod', origin=origin, connection_id=record['connection_id'],
                       target=dict(plugin_id='berman.urbit', profile='default'),
                       fleet=dict(version=1, request=dict(binding=record['binding'])))
        session = dict(ship='~zod', origin=origin, cookie_name='urbauth-~zod', cookie_value='fixture')
        charge = dict(title='Demo', href=dict(site='/demo/'), chad=dict(site=None))
        self.health = 'healthy'
        self.attempts = [attempt]
        lookup = self.enterContext(patch.object(receiver, 'lookup', return_value=session))
        request = self.enterContext(patch.object(receiver, 'connection')).return_value
        response = request.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps(dict(initial=dict(demo=charge))).encode()
        state, tabs = self.sync()
        self.assertEqual([t['status'] for t in tabs], ['route', 'ready'])
        lookup.assert_called_once_with(profile, origin, '~zod', 'b'*32, record['connection_id'])
        request.request.assert_called_once_with('GET', '/~/scry/docket/charges.json',
                                               headers={'Cookie': 'urbauth-~zod=fixture'})
        self.assertNotIn('fixture', json.dumps([state, tabs]))
        args = argparse.Namespace(profile=profile, desk='demo')
        with patch.object(layer, 'hypr_clients', return_value=[]), patch.object(ship_window, 'show') as show:
            self.assertEqual(layer.cmd_open(args), 0)
            self.assertEqual(show.call_args.args[:2], (session, origin+'/demo/'))
            self.health = 'route-unavailable'
            with self.assertRaises(layer.LayerError):
                layer.cmd_open(args)
            self.health = 'healthy'
            lookup.return_value = None
            with self.assertRaises(layer.LayerError):
                layer.cmd_open(args)
            show.assert_called_once()
        lookup.reset_mock()
        for change in (dict(phase='closed'), dict(target={'plugin_id': 'another'}),
                       dict(origin='https://other.example.org'), dict(connection_id='f'*32),
                       dict(fleet={'version': 1, 'request': {'binding': {}}})):
            self.attempts = [dict(attempt, **change)]
            state, tabs = self.sync()
            self.assertEqual(state[profile]['apps'], {})
        lookup.assert_not_called()

    def test_fleet_window_follows_request_but_desktop_hash_is_unchanged(self):
        import fleet
        import receiver
        import ship_window
        origin = 'http://127.0.0.1:8123'
        args = argparse.Namespace(profile='saved', desk='demo')
        record = dict(ship='~zod', origin=origin, apps=dict(demo=dict(url=origin+'/demo/')))

        def launch():
            layer.STATE.write_text(json.dumps({args.profile: record}))
            layer.cmd_open(args)
            return show.call_args.args[2]

        with patch.object(layer, 'hypr_clients', return_value=[]) as clients, patch.object(layer, 'focus') as focus, \
                patch.object(receiver, 'lookup'), patch.object(fleet, 'session'), patch.object(ship_window, 'show') as show:
            self.assertEqual(launch(), 'urbit-5b142773c7a46adb03d8')
            args.profile = 'fleet-demo'
            record.update(profile=args.profile, binding={}, request_id='b'*32)
            previous = launch()
            clients.return_value = [{'class': layer.window_class(origin+'/~/host', previous), 'address': '0x123'}]
            record['request_id'] = 'c'*32
            self.assertNotEqual(launch(), previous)
            focus.assert_not_called()

    def test_unresolved_instance_remains_visible_but_cannot_connect(self):
        def missing(*args):
            if args[:2] == ('--runner', 'east'):
                raise layer.LayerError('unresolved')
            return self.collect(*args)
        with patch.object(layer, 'collector', missing):
            records, tabs = self.sync()
        self.assertEqual([t['status'] for t in tabs], ['unverified', 'connect'])
        self.assertFalse(records[tabs[0]['profile']].get('connection_id'))
        self.assertFalse(tabs[0]['apps'])

    def test_fleet_setup_without_an_enrollment_or_grant(self):
        layer.CONFIG.unlink()
        self.rows.pop()
        with patch.object(layer, 'run') as invoke, patch.object(layer, 'install_hook'), \
                patch.object(layer, 'install_bind'), patch.object(layer, 'remove_legacy_menu'), \
                contextlib.redirect_stdout(io.StringIO()):
            invoke.return_value.returncode = 0
            try:
                layer.main(['setup', '--fleet'])
            except SystemExit:
                self.fail('setup should support fleet discovery')
            invoke.assert_called_once_with(['omarchy', 'plugin', 'enable', 'berman.urbit'])
        self.assertTrue(json.loads(layer.CONFIG.read_text())['fleet'])
        self.assertFalse(json.loads(layer.CONFIG.read_text())['ships'])
        self.assertNotIn(('ships',), self.calls)

    def test_only_enabled_https_dns_routes_for_remote_ships(self):
        import fleet
        runner = self.runners[0]
        public = dict(network='public', enabled=True, origin='https://ship.example.org')
        self.assertTrue(fleet.eligible(public, runner))
        self.assertTrue(fleet.eligible(dict(public, network='tailnet', origin='https://ship.example.ts.net'), runner))
        for change in [dict(enabled=False), dict(network='lan'), dict(origin='http://ship.example.org'),
                       dict(origin='https://bad@ship.example.org'), dict(origin='https://127.0.0.1'),
                       dict(origin='https://ship.example.org/path'), dict(origin='https://ship.example.org?')]:
            self.assertFalse(fleet.eligible(dict(public, **change), runner))

    def test_fleet_and_desktop_do_not_share_cached_apps(self):
        layer.CONFIG.write_text(json.dumps({'fleet': True, 'ships': [{'ship': '~zod', 'profile': 'saved'}]}))
        def combined(*args):
            if args == ('ships',):
                return [dict(ship='~zod', id='a'*32, name='local', origin='http://127.0.0.1:9000')]
            if args[0] == 'ship-scry':
                return dict(initial={'chat': dict(href=dict(site='/chat'), chad=dict(site=None))})
            return self.collect(*args)
        with patch.object(layer, 'collector', combined):
            state, tabs = self.sync()
        self.assertEqual([len(t['apps']) for t in tabs], [1, 0, 0])
        self.assertNotIn('binding', state['saved'])
        self.assertTrue(json.loads(layer.UI_FILE.read_text())['desktop'])

    def test_failed_collector_response_is_not_health_evidence(self):
        from subprocess import CompletedProcess
        with patch.object(layer, 'COLLECTOR', layer.CONFIG), patch.object(layer, 'run') as invoke:
            invoke.return_value = CompletedProcess([], 1, '{"health":"healthy"}', '')
            with self.assertRaises(layer.LayerError):
                self.original_collector('app-fleet-health', 'a'*32, '--expected-revision', '1')
            invoke.return_value = CompletedProcess([], 1, '{"complete":false,"connections":[]}', '')
            self.assertFalse(self.original_collector('inventory')['complete'])
