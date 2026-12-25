"""The real UrbitApps.qml and lab.py together, closed and reopened around a fake Omabit.

Runs in a bubblewrap sandbox: no network, real home, session bus or Wayland socket.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
PLUG = Path(os.getenv('LAB_PLUGIN', ROOT))  # point at another checkout to compare
SHELL = Path('/usr/share/omarchy/shell')
CHROMIUM = Path('/usr/lib/chromium/chromium')
HELLO = [('lab', 0), ('tool', 'hello'), ('click', 'hello')]
STOP = [('tool', 'Stop ships'), ('click', 'Stop ships'), ('sleep', 700), ('click', 'Stop both ships')]
PREVIEW = [('click', 'Preview'), ('click', 'Preview ~zod')]


@unittest.skipUnless(shutil.which('bwrap') and shutil.which('quickshell') and SHELL.is_dir(),
                     'Needs bubblewrap, Quickshell and Omarchy')
class Launcher(unittest.TestCase):
    def run_menu(self, *steps, **env):
        command = ['bwrap', '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin', '--symlink', 'usr/lib', '/lib',
                   '--symlink', 'usr/lib', '/lib64', '--ro-bind', '/etc', '/etc', '--proc', '/proc', '--dev', '/dev',
                   '--ro-bind', str(ROOT/'tests/launcher/meminfo'), '/proc/meminfo',  # not this computer's load
                   '--size', str(64 << 30), '--tmpfs', '/tmp', '--ro-bind', str(PLUG), '/plug', '--ro-bind', str(ROOT/'tests/launcher'), '/fixture',
                   '--ro-bind', str(SHELL), '/shell', '--unshare-all', '--die-with-parent', '--new-session', '--clearenv']
        env = dict(PATH='/tmp/stub:/usr/bin', HOME='/tmp/h', XDG_RUNTIME_DIR='/tmp/run', XDG_STATE_HOME='/tmp/state',
                   XDG_CACHE_HOME='/tmp/cache', URBIT_LAB='/tmp/lab', QT_QPA_PLATFORM='offscreen',
                   QT_QUICK_BACKEND='software', STEPS=json.dumps(steps), **env)
        if CHROMIUM.exists():
            command += ['--ro-bind', str(ROOT/'tests/launcher/chromium'), str(CHROMIUM)]
        for key, value in env.items():
            command += ['--setenv', key, str(value)]
        reply = subprocess.run([*command, '--chdir', '/tmp', 'bash', '/fixture/inside.sh'],
                               capture_output=True, text=True, timeout=120)
        log, _, files = reply.stdout.partition('FILES')
        self.assertTrue(files.strip(), reply.stderr[-2000:])
        self.steps = [json.loads(line[5:]) for line in log.splitlines() if line.startswith('STEP ')]
        self.files = json.loads(files)
        story = '\n'.join(f"{s['kind']} {s['value']}  {'LATE' if s.get('late') else ''}{s.get('error', '')}  "
                          + str({k: v for k, v in s.get('view', {}).items() if k in ('bench', 'caption', 'chosen', 'tools')})
                          for s in self.steps) + '\n' + json.dumps(self.files, indent=1)
        self.assertEqual(len(self.steps), len(steps), story)
        self.assertFalse([s for s in self.steps if s.get('late') or s.get('error')], story)
        self.assertEqual((self.files['warnings'], self.files['leaked']), ([], []), story)
        self.story = story
        return self.steps[-1]['view']

    def sent(self, *names):
        return [line for line in self.files['submitted'] if line.split()[0] in names]

    # Closing the launcher

    def test_stop_survives_closing_and_is_reported_on_reopen(self):
        for close in ([('unload', 0)], [('key', 'Escape'), ('key', 'Escape'), ('gone', 0)],
                      [('click', 'Agent'), ('gone', 0)], [('click', 'Edit'), ('gone', 0)]):
            for moment in ([('sleep', 80)], [('wait', 'Stopping'), ('sleep', 700)]):
                with self.subTest(close=close, moment=moment):
                    view = self.run_menu(*HELLO, *STOP, *moment, *close, ('sleep', 300), ('reopen', 0), *HELLO,
                                         ('wait', 'Stopped'), ('tool', 'Start ships'))
                    self.assertEqual(len(self.sent('stop')), 1, self.story)
                    self.assertEqual(self.files['results'], ['succeeded'], self.story)
                    self.assertFalse(self.files['pending'], self.story)
                    self.assertIn('Start ships', view['tools'])

    def test_start_survives_closing(self):
        self.run_menu(*HELLO, ('tool', 'Start ships'), ('click', 'Start ships'), ('wait', 'Starting'), ('unload', 0),
                      ('sleep', 200), ('reopen', 0), *HELLO, ('wait', 'reachable'), POWER='stopped')
        self.assertEqual(len(self.sent('up')), 1, self.story)
        self.assertEqual((self.files['results'], self.files['pending']), (['succeeded'], False), self.story)

    def test_push_survives_closing_at_every_stage(self):
        for stage in ('Checking', 'Compiling', 'Rehearsing', 'Updating ~zod', 'Verifying ~zod', 'Updating ~nec'):
            with self.subTest(stage=stage):
                # The menu looks once a second, so follow the stage where the helper writes it.
                self.run_menu(*HELLO, ('tool', 'Push'), ('click', 'Push'), ('sleep', 12000), ('gone', 0), ('reopen', 0),
                              *HELLO, ('wait', 'reachable'), BEFORE_SHELL=CLOSE_AT % stage, COMPILE='0.05')
                sent = [tuple(line.split()[:2]) for line in self.files['submitted'] if line.split()[0] != 'desk-stage']
                self.assertEqual(len(sent), len(set(sent)), self.story)
                self.assertEqual(len([s for s in sent if s[0] == 'desk-commit']), 4, self.story)
                self.assertFalse(self.files['pending'], self.story)

    def test_back_shows_the_running_job_and_other_projects_still_open(self):
        self.run_menu(*HELLO, *STOP, ('wait', 'Stopping'), ('sleep', 500), ('key', 'Escape'), ('wait', 'hello · Stopping ships'),
                      ('tool', 'other'), ('click', 'other'), ('sleep', 100), ('key', 'Escape'), ('click', 'hello'),
                      ('wait', 'Stopping'), ('wait', 'Stopped'), TAKES='6')
        opened = [s['view']['bench'] for s in self.steps if s['kind'] == 'click']
        self.assertEqual(opened[-2:], ['other', 'hello'], self.story)
        self.assertEqual(len(self.sent('stop')), 1, self.story)

    def test_review_opens_a_terminal_during_slow_status(self):
        self.run_menu(*HELLO, ('sleep', 200), ('click', 'Review'), ('gone', 0), DELAY='8', AFTER='0.6')
        self.assertEqual(len(self.files['launched']), 1, self.story)
        self.assertRegex(self.files['launched'][0], r'^omarchy-launch-terminal --dir=/tmp/lab/hello -- .*review-start$')

    # Input during slow status

    def test_repeated_enter_during_slow_status_never_stops_ships(self):
        reach = [('key', 'Right')] * 5
        enters = [step for _ in range(24) for step in (('key', 'Return'), ('sleep', 500))]
        for delay in ('8', '1.5'):  # The status arrives between presses either way.
            with self.subTest(delay=delay):
                view = self.run_menu(*HELLO, ('sleep', 200), *reach, *enters, DELAY=delay)
                self.assertEqual(self.files['submitted'], [], self.story)
                self.assertTrue(view['open'], self.story)

    def test_presses_during_slow_status_are_unavailable_not_queued(self):
        self.run_menu(*HELLO, ('sleep', 300), ('click', 'Push'), ('click', 'Preview'), ('click', 'Stop ships'),
                      ('wait', 'reachable'), ('sleep', 1500), DELAY='3')
        early = next(s for s in self.steps if s['value'] == 'Push')['view']
        self.assertEqual(early['tools'][:6], ['Agent', 'Edit', 'Review', '-Push', '-Preview', '-Stop ships'], self.story)
        self.assertEqual((self.files['submitted'], self.files['launched']), ([], []), self.story)
        self.assertEqual(self.files['observed'], 1, self.story)

    def test_agent_works_during_slow_status(self):
        self.run_menu(*HELLO, ('sleep', 200), ('click', 'Agent'), ('gone', 0), DELAY='8', AFTER='0.6')
        self.assertIn('agent-start', ''.join(self.files['launched']), self.story)

    def test_stale_status_never_reaches_another_project(self):
        self.run_menu(*HELLO, ('sleep', 300), ('key', 'Escape'), ('click', 'other'), ('sleep', 4000), DELAY='2')
        view = self.steps[-1]['view']
        self.assertEqual(view['bench'], 'other')
        self.assertNotIn('reachable', view['caption'], self.story)
        self.assertNotIn('Stop ships', view['tools'], self.story)

    def test_double_click_and_enter_cannot_confirm_stop(self):
        self.run_menu(*HELLO, ('tool', 'Stop ships'), ('click', 'Stop ships'), ('click', 'Stop both ships'), ('sleep', 700),
                      ('key', 'Return'), ('sleep', 1200))
        self.assertEqual(self.files['submitted'], [], self.story)
        self.assertEqual(self.steps[-1]['view']['chosen'], 'Stop ships', self.story)

    # Recovery

    def test_interrupted_stop_recovers_from_the_menu_with_one_submission(self):
        view = self.run_menu(*HELLO, *STOP, ('wait', 'Stopping'), ('sleep', 900), ('wait', 'Interrupted'),
                             ('tool', 'Recover'), ('sleep', 1500), ('click', 'Recover'), ('wait', 'Stopped'),
                             BEFORE_SHELL=KILL_HELPER, TAKES='2')
        self.assertEqual(len(self.sent('stop')), 1, self.story)
        self.assertEqual((self.files['results'], self.files['pending']), (['succeeded'], False), self.story)
        self.assertIn('Start ships', view['tools'], self.story)

    def test_refused_stop_is_reported_and_clears(self):
        view = self.run_menu(*HELLO, *STOP, ('wait', 'refused'), ('tool', 'Stop ships'), MODE='refuse')
        self.assertIn('workspace_error', view['caption'], self.story)
        self.assertEqual((self.files['results'], self.files['pending']), (['not accepted'], False), self.story)

    # Ships that did not stop through Lab

    def test_start_works_after_the_computer_shut_down(self):
        view = self.run_menu(*HELLO, ('tool', 'Start ships'), ('click', 'Start ships'), ('wait', 'reachable'),
                             ('tool', 'Push'), ('tool', 'Preview'), POWER='exited', TAKES='0.5')
        self.assertEqual([line.split()[0] for line in self.files['submitted']], ['stop', 'up'], self.story)
        self.assertEqual(self.files['results'], ['succeeded', 'succeeded'], self.story)
        self.assertIn('Stop ships', view['tools'], self.story)

    def test_start_works_after_a_failed_start(self):
        self.run_menu(*HELLO, ('wait', 'did not finish'), ('tool', 'Start ships'), ('click', 'Start ships'),
                      ('wait', 'reachable'), POWER='exited', BLOCKED='1', TAKES='0.5')
        self.assertEqual([line.split()[0] for line in self.files['submitted']], ['reconcile', 'up'], self.story)

    def test_one_ship_down_can_be_stopped_and_started(self):
        for blocked in ('0', '1'):
            with self.subTest(blocked=blocked):
                self.run_menu(*HELLO, ('wait', 'Only one ship'), *STOP, ('tool', 'Start ships'), ('click', 'Start ships'),
                              ('wait', 'reachable'), POWER='running,exited', BLOCKED=blocked, TAKES='0.5')
                early = next(s for s in self.steps if s['value'] == 'Only one ship')['view']
                self.assertEqual(early['tools'][3:6], ['-Push', '-Preview', 'Stop ships'], self.story)

    def test_every_button_after_a_restart(self):
        self.run_menu(*HELLO, ('tool', 'Start ships'), ('click', 'Start ships'), ('wait', 'reachable'),
                      ('click', 'Push'), ('wait', 'Ready'), ('tool', 'Preview'), *PREVIEW, ('gone', 0), ('reopen', 0),
                      *HELLO, *STOP, ('tool', 'Start ships'), POWER='exited', TAKES='0.5', COMPILE='0.05', AFTER='0.6')
        self.assertEqual([l.split()[0] for l in self.files['launched']], ['chromium'], self.story)
        self.assertFalse(self.files['pending'], self.story)

    # Opening the app

    @unittest.skipUnless(CHROMIUM.exists(), 'Needs Chromium')
    def test_preview_is_signed_in_as_the_chosen_ship_and_shows_no_secret(self):
        for ship, port in (('~zod', 9001), ('~nec', 9002)):
            with self.subTest(ship=ship):
                self.run_menu(*HELLO, ('wait', 'reachable'), ('click', 'Preview'), ('click', 'Preview ' + ship),
                              ('gone', 0), AFTER='1.5')
                self.assertEqual([l.split()[0] for l in self.files['launched']], ['chromium'], self.story)
                self.assertEqual(json.loads(self.files['launched'][0].partition(' ')[2]),
                                 dict(url=f'http://127.0.0.1:{port}/apps/hello', sees='app', gpu=False,
                                      session_shown=False, code_shown=False), self.story)

    def test_preview_can_be_left_without_opening_anything(self):
        view = self.run_menu(*HELLO, ('wait', 'reachable'), ('click', 'Preview'), ('tool', 'Preview ~nec'),
                             ('key', 'Escape'), ('tool', 'Stop ships'), AFTER='0.6')
        self.assertEqual((view['bench'], view['chosen']), ('hello', 'Preview'), self.story)
        self.assertEqual(self.files['launched'], [], self.story)

    def test_preview_says_to_push_when_a_ship_has_an_older_page(self):
        view = self.run_menu(*HELLO, ('wait', 'reachable'), ('click', 'Preview'), ('click', 'Preview ~nec'),
                             ('wait', 'Push first'), ('tool', 'Push'), BEFORE_SHELL='touch /tmp/fake/old~nec')
        self.assertIn('~nec', view['caption'], self.story)
        self.assertEqual(self.files['launched'], [], self.story)

    @unittest.skipUnless(CHROMIUM.exists(), 'Needs Chromium')
    def test_a_window_that_cannot_open_says_so(self):
        self.run_menu(*HELLO, ('wait', 'reachable'), *PREVIEW, ('gone', 0), AFTER='1.5',
                      BEFORE_SHELL='touch /tmp/fake/no-window')
        self.assertEqual(self.files['launched'], ['notify-send Urbit Lab Could not open hello as ~zod.'], self.story)

    # Computers that cannot run Lab's ships

    def test_stock_or_missing_omabit_explains_and_creates_nothing(self):
        for mode, reason in (('stock', 'needs a newer Omabit'), ('none', 'not set up')):
            with self.subTest(mode=mode):
                self.run_menu(('lab', 0), ('wait', reason), ('tool', 'hello'), ('click', 'New app'), ('sleep', 600),
                              ('click', 'hello'), ('wait', reason), ('click', 'Edit'), ('gone', 0), ('reopen', 0),
                              ('sleep', 300), AFTER='0.6', MODE=mode)
                self.assertEqual(self.files['projects'], ['hello', 'other'], self.story)
                self.assertEqual([l.split()[0] for l in self.files['launched']], ['omarchy-launch-editor'], self.story)


# Unload the launcher as soon as the helper records a stage; the menu itself only looks once a second.
CLOSE_AT = """(for i in $(seq 1 2000); do grep -q '"stage": "%s"' /tmp/state/urbit-lab/hello/job.json 2>/dev/null && { touch /tmp/fake/close; break; }; sleep 0.005; done) &"""
KILL_HELPER = """(for i in $(seq 1 400); do [ -s /tmp/fake/submitted ] && { sleep 0.3; pkill -9 -f 'menu stop hello'; break; }; sleep 0.05; done) &"""


if __name__ == '__main__':
    unittest.main()
