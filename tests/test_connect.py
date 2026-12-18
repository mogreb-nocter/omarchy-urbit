import unittest
from pathlib import Path


class Setup(unittest.TestCase):
    def test_connect_uses_explicit_helper(self):
        text = (Path(__file__).resolve().parents[1]/'UrbitApps.qml').read_text()
        action = text.split('if (app.desk === "connect") {')[1].split('root.dismiss()')[0]
        self.assertIn('"connect.py"', action)
        self.assertNotIn('omabit.monitor', action)

    def test_one_attempt_and_timeout_readback(self):
        import connect as c
        from unittest.mock import patch
        from subprocess import TimeoutExpired
        from types import SimpleNamespace
        entry = dict(profile='test', ship='~zod')
        row = dict(ship='~zod', origin='http://127.0.0.7:8080', name='test-local', id='a'*32, revision=2)
        with patch.object(c, 'plan', return_value=(row, False)), patch.object(c, 'dialog') as ask, \
                patch.object(c.subprocess, 'run', side_effect=TimeoutExpired('test', 1)) as submit, \
                patch.object(c, 'get', side_effect=ValueError) as read:
            ask.return_value = SimpleNamespace(returncode=1)
            self.assertIsNone(c.connect(entry))
            submit.assert_not_called()
            ask.return_value = SimpleNamespace(returncode=0)
            with self.assertRaisesRegex(RuntimeError, 'Check Omabit'):
                c.connect(entry)
            submit.assert_called_once()
            args = submit.call_args.args[0]
            self.assertEqual(args[1:7], ['app-connect', 'test-local', '--expected-ship-id', 'a'*32, '--expected-ship-revision', '2'])
            read.assert_called_once_with('app-connection', args[args.index('--request-id')+1])

    def test_block_changed_route(self):
        from connect import select
        entry = dict(profile='test', ship='~zod')
        saved = dict(ship='~zod', origin='http://127.0.0.7:49001', connection_id='a'*32)
        row = dict(ship='~zod', name='example', id='a'*32, revision=2, origin=saved['origin'])
        self.assertEqual(select(entry, saved, [row]), row)
        for change in [dict(origin='https://example.org'), dict(id='b'*32), dict(origin='http://127.0.0.7:49002')]:
            with self.assertRaises(ValueError):
                select(entry, saved, [row | change])
        remote = 'http://192.0.2.11:8080'
        with self.assertRaises(ValueError):
            select(entry, saved | dict(origin=remote), [row | dict(origin=remote)])