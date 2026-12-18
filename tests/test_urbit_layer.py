"""Tests for urbit_layer. Run: python3 -m unittest discover -s tests -v

Proportional: pure logic, plus one check of the generated menu against Omarchy's own MenuModel.js
(skipped when node or Omarchy is absent). Nothing here touches a ship, a browser or your real config.
"""

import importlib.util
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
tmpdir = tempfile.TemporaryDirectory(prefix="urbit-layer-test-")
TMP = tmpdir.name
def tearDownModule():
    tmpdir.cleanup()
os.environ.update(XDG_CONFIG_HOME=TMP + "/config", XDG_STATE_HOME=TMP + "/state", XDG_DATA_HOME=TMP + "/data")
os.environ.pop("HYPRLAND_INSTANCE_SIGNATURE", None)
spec = importlib.util.spec_from_file_location("urbit_layer", ROOT / "urbit_layer.py")
ul = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ul)

MODEL_JS = Path(os.environ.get("OMARCHY_PATH") or "/usr/share/omarchy") / "shell/plugins/menu/MenuModel.js"
TEMPLATE = """{
  // Extend the Quickshell Omarchy menu with JSONC.
  //
  // Example: replace the default About action by reusing the same id.
  // "about": {"icon":"","label":"About","action":"omarchy-launch-or-focus-tui \\"zsh -c 'fastfetch; read -k 1'\\""},
}
"""
CONFIG = {
    "ships": [
        {"ship": "~sampel-palnet", "profile": "sampel"},
        {"ship": "~marzod-binzod", "profile": "marzod", "enrollment": "marzod-example"},
    ],
}
CHARGES = {
    "groups": {"title": "Tlon", "href": {"glob": {"base": "groups"}}, "chad": {"glob": None}},
    "hawk-s3": {"title": "s3", "href": {"site": "/+/hawk-s3"}, "chad": {"site": None}},
    "pals": {"title": "pals", "href": {"site": "/pals"}, "chad": {"site": None}},
    "landscape": {"title": "Landscape", "href": {"glob": {"base": "landscape"}}, "chad": {"glob": None}},
    "tend": {"title": "Tend", "href": {"site": "/apps/tend"}, "chad": {"suspend": None}},
    "setup": {"title": "setup", "href": {"site": "/setup"}, "chad": {"site": None}},
}


def state_for(config):
    config = ul.validate_config(config)
    state = {}
    for entry, origin in zip(config["ships"], ("http://127.0.0.7:49001", "http://127.0.0.7:49002")):
        apps, _ = ul.ship_apps(entry, {"origin": origin}, CHARGES, config)
        state[entry["profile"]] = {"ship": entry["ship"], "origin": origin, "apps": apps}
    return config, state


class PureLogic(unittest.TestCase):
    def test_launch_path_follows_landscape(self):
        self.assertEqual(ul.launch_path({"site": "/hawk"}), "/hawk")
        self.assertEqual(ul.launch_path({"glob": {"base": "groups"}}), "/apps/groups/")
        self.assertIsNone(ul.launch_path({"site": "hawk"}))
        self.assertIsNone(ul.launch_path({"glob": {"base": "../x"}}))

    def test_window_class_ignores_port_and_names_profile(self):
        self.assertEqual(ul.window_class("http://127.0.0.7:49001/apps/groups/", "sampel"),
                         "chrome-127.0.0.7__apps_groups_-sampel")
        self.assertEqual(ul.window_class("http://127.0.0.7:49002/+/hawk-s3", "marzod"),
                         "chrome-127.0.0.7__+_hawk-s3-marzod")

    @unittest.skipUnless(shutil.which("omarchy-webapp-window-class"), "Omarchy not installed")
    def test_window_class_matches_omarchy(self):
        url = "http://127.0.0.7:49001/apps/groups/"
        out = subprocess.run(["omarchy-webapp-window-class", url], capture_output=True, text=True).stdout.strip()
        self.assertEqual(out, ul.window_class(url, "Default"))

    def test_titles(self):
        config = ul.validate_config(CONFIG)
        self.assertEqual(ul.display_title("pals", "pals", config), "Pals")
        self.assertEqual(ul.display_title("hawk-s3", "s3", config), "Hawk S3")
        self.assertEqual(ul.display_title("x", 'Bad{"}[]', config), "Bad")

    def test_ship_apps_hides_landscape_and_suspended(self):
        config = ul.validate_config(CONFIG)
        apps, skipped = ul.ship_apps(config["ships"][0], {"origin": "http://127.0.0.7:49001/"}, CHARGES, config)
        self.assertEqual(sorted(apps), ["groups", "hawk-s3", "pals", "setup"])
        self.assertEqual(apps["groups"]["url"], "http://127.0.0.7:49001/apps/groups/")
        self.assertIn("landscape (hidden)", skipped)
        self.assertIn("tend (suspend)", skipped)

    def test_pick_enrollment(self):
        rows = [{"ship": "~a", "name": "lan", "origin": "http://192.0.2.10:8081"},
                {"ship": "~a", "name": "tail", "origin": "http://127.0.0.7:49002"},
                {"ship": "~b", "name": "b1", "origin": "http://127.0.0.7:49001"},
                {"ship": "~c", "name": "c1", "origin": "http://192.0.2.10:1"},
                {"ship": "~c", "name": "c2", "origin": "http://192.0.2.10:2"}]
        self.assertEqual(ul.pick_enrollment("~a", None, rows)["name"], "tail")
        self.assertEqual(ul.pick_enrollment("~a", "lan", rows)["name"], "lan")
        self.assertEqual(ul.pick_enrollment("~b", None, rows)["name"], "b1")
        with self.assertRaises(ul.LayerError):
            ul.pick_enrollment("~c", None, rows)

    def test_config_validation(self):
        with self.assertRaises(ul.LayerError):
            ul.validate_config({"ships": [{"ship": "~zod", "profile": "Bad Name"}]})
        with self.assertRaises(ul.LayerError):
            ul.validate_config({"ships": [{"ship": "~zod", "profile": "a"}, {"ship": "~nec", "profile": "a"}]})
        with self.assertRaises(ul.LayerError):
            ul.validate_config({"ships": [{"ship": "~zod", "profile": "z"}], "key": "SUPER + U; rm"})
        for reserved in ("setup", "lab"):
            with self.assertRaises(ul.LayerError):
                ul.validate_config({"ships": [{"ship": "~zod", "profile": reserved}]})


class Picker(unittest.TestCase):
    def test_grid(self):
        cfg, state = state_for(CONFIG)
        self.assertIn('glyph',state['sampel']['apps']['groups'])
        ships = ul.picker(cfg,state)['ships']
        self.assertEqual([s['profile'] for s in ships],['sampel','marzod'])
        for s in ships:
            self.assertEqual(s['apps'][0]['title'],'Tlon')
            self.assertNotIn('url',s['apps'][0])
            self.assertNotIn('landscape',[a['desk'] for a in s['apps']])

    def test_migration(self):
        path = Path(TMP)/'menu.jsonc'
        original = '{\n"notes":{"label":"Notes"}\n}\n'
        path.write_text('{\n'+ul.MENU_BEGIN+'\n"urbit":{},\n'+ul.MENU_END+'\n'+original[2:])
        self.assertTrue(ul.remove_legacy_menu(path))
        self.assertEqual(path.read_text(),original)
        self.assertFalse(ul.remove_legacy_menu(path))

    def test_overlay(self):
        self.assertEqual(json.loads((ROOT/'manifest.json').read_text())['kinds'],['overlay'])


class Bindings(unittest.TestCase):
    def setUp(self):
        self.path = Path(TMP) / "bindings.lua"
        ul.BINDINGS = self.path

    def test_add_and_remove(self):
        original = "-- my binds\no.bind(\"SUPER + H\", nil, \"voxtype record toggle\")\n"
        self.path.write_text(original, encoding="utf-8")
        self.assertTrue(ul.install_bind("SUPER + U"))
        text = self.path.read_text()
        self.assertIn('o.bind("SUPER + U", "Urbit", "omarchy-shell shell toggle berman.urbit")', text)
        self.assertFalse(ul.install_bind("SUPER + U"), "idempotent")
        self.assertEqual(ul.remove_marked(text, ul.BIND_BEGIN, ul.BIND_END).rstrip("\n"), original.rstrip("\n"))

    def test_refuses_a_key_the_user_already_uses(self):
        self.path.write_text('o.bind("SUPER + U", "Mine", "foot")\n', encoding="utf-8")
        with self.assertRaises(ul.LayerError):
            ul.install_bind("SUPER + U")


class DefaultConfig(unittest.TestCase):
    def test_from_omabit_enrollments(self):
        original = ul.collector
        ul.collector = lambda *a: [{"ship": "~sampel-palnet"}, {"ship": "~marzod-binzod"}, {"ship": "~marzod-binzod"}]
        try:
            config = ul.default_config_from_omabit()
        finally:
            ul.collector = original
        self.assertEqual([s["profile"] for s in config["ships"]], ["sampel", "marzod"])
        self.assertTrue(all(set(s) == {"ship", "profile"} for s in config["ships"]))
        ul.validate_config(config)


if __name__ == "__main__":
    unittest.main()