#!/usr/bin/env python3
"""urbit-layer: your Urbit ships' apps in Omarchy, one key away.

Super+U opens the Urbit picker: an Omarchy shell overlay (UrbitApps.qml) laid out like Omarchy's
own app grid, one tab per ship, with themed app glyphs. Picking an app focuses its window
or opens it in that ship's own Chromium profile.

Commands
  setup [--fleet] [--key "SUPER + U"]   write a config if missing, sync, enable the picker, add the key, install the post-update check
  sync [--notify]             read each ship's apps (%docket /charges through Omabit), write the picker's list
  open PROFILE DESK           focus that app's window, or open it
  doctor [--notify]           check every Omarchy feature this layer relies on (exit 1 if any failed)
  remove [--purge]            take the layer out of Omarchy; --purge also deletes app state and browser profiles

Discovery is read-only. Connecting grants web-owner access. See SECURITY.md.
Never edits /usr/share/omarchy. Python 3 standard library only.
"""

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

HOME = Path.home()
CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
STATE_HOME = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state")
DATA_HOME = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
OMARCHY = Path(os.environ.get("OMARCHY_PATH") or "/usr/share/omarchy")

CONFIG = CONFIG_HOME / "urbit-layer/config.json"
STATE_DIR = STATE_HOME / "urbit-layer"
STATE = STATE_DIR / "apps.json"
UI_FILE = STATE_DIR / "ui.json"          # what the picker (UrbitApps.qml) shows
BACKUPS = STATE_DIR / "backups"
CHROMIUM_DIR = DATA_HOME / "urbit-layer/chromium"
MENU_FILE = CONFIG_HOME / "omarchy/extensions/omarchy-menu.jsonc"  # only to remove the 0.1 text menu
BINDINGS = CONFIG_HOME / "hypr/bindings.lua"
HOOK_FILE = CONFIG_HOME / "omarchy/hooks/post-update.d/urbit-layer"
COLLECTOR = CONFIG_HOME / "omarchy/plugins/thelifeandtimes.omabit/native/bin/urbit-collector"
SELF = Path(__file__).resolve()
PLUGIN_ID = "berman.urbit"

MENU_BEGIN = "// >>> urbit-layer"
MENU_END = "// <<< urbit-layer"
BIND_BEGIN = "-- >>> urbit-layer"
BIND_END = "-- <<< urbit-layer"

SHIP_RE = re.compile(r"~[a-z]{3,6}(-[a-z]{6}){0,7}")
PROFILE_RE = re.compile(r"[a-z][a-z0-9-]{0,31}")
DESK_RE = re.compile(r"[a-z][a-z0-9-]{0,63}")
KEY_RE = re.compile(r"[A-Z0-9_]+( \+ [A-Z0-9_]+)*")
LAUNCHABLE = {"glob", "site"}

# Nerd Font Material Design glyphs (names from ryanoasis/nerd-fonts glyphnames.json), drawn on an
# app's tile when its docket has no image.
DEFAULT_GLYPH = "\U000F08C6"        # md-application
DESK_GLYPHS = {
    "groups": "\U000F0369",         # md-message_text
    "hawk": "\U000F15C6",           # md-bird
    "hawk-s3": "\U000F1417",        # md-pail
    "pals": "\U000F000E",           # md-account_multiple
    "trunk": "\U000F03F6",          # md-phone_in_talk
    "glurff": "\U000F0968",         # md-folder_search
    "noltbook": "\U000F0EBF",       # md-notebook_outline
    "grubbery": "\U000F0645",       # md-file_tree
    "webterm": "\U000F018D",        # md-console
    "planet-picker": "\U000F0984",  # md-map_search
}
RESERVED_PROFILES = {"setup", "lab"}  # kept for the layer itself ("lab": future dev tools)

DEFAULT_CONFIG = {
    "version": 1,
    "ships": [],              # [{"ship": "~sampel-palnet", "profile": "sampel", "enrollment"?: NAME, "label"?: TEXT}]
    "hide": ["landscape"],    # desks never shown
    "titles": {"hawk-s3": "Hawk S3"},
    "first": ["groups"],      # desks listed first, in this order; the rest alphabetical
    "icons": {},              # desk -> glyph used when the docket has no image
    "key": "SUPER + U",
}


class LayerError(Exception):
    pass


# ---------------------------------------------------------------- small helpers

def atomic_write(path, text, mode=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if mode is None:
        mode = (path.stat().st_mode & 0o777) if path.exists() else 0o644
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="." + path.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def backup(path):
    """Keep a timestamped copy of a user file before we change it."""
    if path.exists():
        BACKUPS.mkdir(parents=True, exist_ok=True)
        target = BACKUPS / f"{path.name}.{time.strftime('%Y%m%d-%H%M%S')}"
        shutil.copy2(path, target)
        return target
    return None


def run(argv, timeout=30, stdin=None):
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, input=stdin)
    except (OSError, subprocess.TimeoutExpired) as error:
        return subprocess.CompletedProcess(argv, 127, "", str(error))


def notify(title, body):
    sender = shutil.which("notify-send")
    if sender:
        run([sender, "-a", "Urbit", title, body], timeout=5)


def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except ValueError as error:
        raise LayerError(f"{path} is not valid JSON: {error}") from None


# ---------------------------------------------------------------- the 0.1 text menu (removal only)

def omarchy_parse(text):
    """Parse a menu file the way Omarchy 4.6's MenuModel.js stripJsonc/readMenuJsonc does."""
    stripped = re.sub(r"(?m)^\s*//[^\n]*(\n|$)", "", text)
    stripped = re.sub(r",(\s*[}\]])", r"\1", stripped)
    if not stripped.strip():
        return {}
    parsed = json.loads(stripped)
    if not isinstance(parsed, dict):
        raise ValueError("menu file is not an object")
    if isinstance(parsed.get("items"), dict):
        return parsed["items"]
    return parsed


def _marker_lines(lines, begin, end):
    starts = [i for i, line in enumerate(lines) if line.strip().startswith(begin)]
    stops = [i for i, line in enumerate(lines) if line.strip().startswith(end)]
    if not starts and not stops:
        return None
    if len(starts) != 1 or len(stops) != 1 or stops[0] < starts[0]:
        raise LayerError("the urbit-layer markers are damaged; fix or delete them by hand")
    return starts[0], stops[0]


def remove_marked(text, begin, end):
    lines = text.splitlines(keepends=True)
    found = _marker_lines(lines, begin, end)
    if not found:
        return text
    start, stop = found
    return "".join(lines[:start] + lines[stop + 1:])


def remove_legacy_menu(path=None):
    """0.1 wrote its rows into Omarchy's menu file; the picker replaces them. Remove only our block."""
    path = path or MENU_FILE
    if not path.exists():
        return False
    before = path.read_text(encoding="utf-8")
    after = remove_marked(before, MENU_BEGIN, MENU_END)
    if after == before:
        return False
    old_items = omarchy_parse(before)
    new_items = omarchy_parse(after)
    mine = lambda key: key == "urbit" or key.startswith("urbit.")
    if {k: v for k, v in old_items.items() if not mine(k)} != new_items:
        raise LayerError(f"refusing to edit {path}: removing our block would change other rows")
    backup(path)
    atomic_write(path, after)
    return True


# ---------------------------------------------------------------- app icons

# Keep the launcher offline: no remote images or third-party SVG in the shell.
def collector(*args):
    if not COLLECTOR.exists():
        raise LayerError("Omabit's urbit-collector was not found; is the Omabit plugin installed?")
    result = run([str(COLLECTOR), *args], timeout=60)
    try:
        data = json.loads(result.stdout)
    except ValueError:
        data = None
    partial = (args == ('inventory',) and result.returncode == 1 and isinstance(data, dict)
               and data.get('complete') is False and isinstance(data.get('connections'), list))
    if data is None or (result.returncode and not partial):
        raise LayerError(f"urbit-collector {args[0]} failed (exit {result.returncode})")
    return data


def pick_enrollment(ship, name, rows):
    rows = [r for r in rows if isinstance(r, dict) and r.get("ship") == ship]
    if name:
        rows = [r for r in rows if r.get("name") == name]
    if len(rows) > 1:
        loopback = [r for r in rows if re.match(r"http://(127\.|\[::1\])", str(r.get("origin", "")))]
        rows = loopback if len(loopback) == 1 else rows
    if len(rows) != 1:
        raise LayerError(f"{ship}: need exactly one Omabit enrollment (found {len(rows)}); set \"enrollment\" in the config")
    return rows[0]


def find_charges(payload):
    if isinstance(payload, dict):
        if isinstance(payload.get("initial"), dict):
            return payload["initial"]
        for value in payload.values():
            found = find_charges(value)
            if found is not None:
                return found
    return None


def launch_path(href):
    """Landscape's getAppHref: a site path, else /apps/<glob base>/."""
    site = href.get("site") if isinstance(href, dict) else None
    if isinstance(site, str) and site.startswith("/") and "\n" not in site:
        return site
    glob = href.get("glob") if isinstance(href, dict) else None
    base = glob.get("base") if isinstance(glob, dict) else None
    if isinstance(base, str) and DESK_RE.fullmatch(base):
        return f"/apps/{base}/"
    return None


def window_class(url, profile):
    """Chromium's --app window class: chrome-<host>_<path, / -> _>-<profile dir>. Port ignored."""
    address = url.split("://", 1)[1].split("?", 1)[0].split("#", 1)[0]
    host, _, path = address.partition("/")
    host = host.rsplit("@", 1)[-1].split(":", 1)[0].lower()
    return ("chrome-" + host + "_/" + path + "-" + profile).replace("/", "_")


def display_title(desk, raw, config):
    if desk in config.get("titles", {}):
        return str(config["titles"][desk])[:40]
    title = "".join(c for c in str(raw or desk) if c.isprintable() and c not in '{}[]\\"').strip() or desk
    if title == title.lower():
        title = title[:1].upper() + title[1:]
    return title[:40]


def ship_apps(entry, enrollment, charges, config):
    origin = str(enrollment["origin"]).rstrip("/")
    hidden = set(config.get("hide", []))
    apps, skipped = {}, []
    for desk, charge in sorted(charges.items()):
        if not isinstance(charge, dict) or not DESK_RE.fullmatch(desk):
            continue
        state = next(iter(charge.get("chad") or {}), "")
        path = launch_path(charge.get("href") or {})
        if desk in hidden:
            skipped.append(f"{desk} (hidden)")
        elif state not in LAUNCHABLE:
            skipped.append(f"{desk} ({state or 'unknown'})")
        elif not path:
            skipped.append(f"{desk} (no launch path)")
        else:
            url = origin + path
            apps[desk] = {"title": display_title(desk, charge.get("title"), config), "url": url,
                          "class": window_class(url, entry["profile"]),
                          "glyph": config.get("icons", {}).get(desk) or DESK_GLYPHS.get(desk, DEFAULT_GLYPH)}
    return apps, skipped


def validate_config(config):
    config = {**DEFAULT_CONFIG, **(config or {})}
    ships = config.get("ships")
    if not isinstance(ships, list) or (not ships and config.get('fleet') is not True):
        raise LayerError(f"no ships in {CONFIG}")
    seen = set()
    for entry in ships:
        if not SHIP_RE.fullmatch(str(entry.get("ship", ""))):
            raise LayerError(f"invalid ship name in config: {entry.get('ship')!r}")
        if not PROFILE_RE.fullmatch(str(entry.get("profile", ""))) or entry["profile"] in seen:
            raise LayerError(f"each ship needs a unique short lowercase profile (got {entry.get('profile')!r})")
        if entry["profile"] in RESERVED_PROFILES:
            raise LayerError(f"profile name {entry['profile']!r} is reserved")
        seen.add(entry["profile"])
    if not KEY_RE.fullmatch(str(config.get("key", "SUPER + U"))):
        raise LayerError("key must look like \"SUPER + U\"")
    return config


# ---------------------------------------------------------------- menu generation

def picker(config, state):
    ships = []
    for entry in config['ships']:
        profile = entry['profile']
        record = state.get(profile, {})
        apps = record.get('apps', {}) if record.get('ship') == entry['ship'] else {}
        order = list(dict.fromkeys(config['first']))
        desks = sorted(apps, key=lambda d: (order.index(d) if d in order else len(order), apps[d]['title'].casefold()))
        ships.append(dict(profile=profile, ship=entry['ship'], label=entry.get('label') or entry['ship'],
                          apps=[dict(desk=d, title=apps[d]['title'],
                                     glyph=apps[d].get('glyph') or DESK_GLYPHS.get(d, DEFAULT_GLYPH))
                                for d in desks if d != 'landscape' and d not in config['hide']]))
        if 'status' in record:
            ships[-1]['status'] = record['status']
    return {'ships': ships, 'fleet': config.get('fleet') is True,
            'desktop': any('status' not in tab for tab in ships)}


def cmd_sync(args):
    config = validate_config(load_json(CONFIG, None) or {})
    previous = load_json(STATE, {})
    state, report, failures = {}, [], []
    try:
        rows = collector("ships") if config["ships"] else []
    except LayerError as error:
        rows, failures = [], [str(error)]
    for entry in config["ships"]:
        try:
            if failures and not rows:
                raise LayerError(failures[0])
            enrollment = pick_enrollment(entry["ship"], entry.get("enrollment"), rows)
            charges = find_charges(collector("ship-scry", enrollment["name"], "--app", "docket", "--path",
                                             "/charges", "--expected-ship-id", enrollment["id"]))
            if charges is None:
                raise LayerError("the ship answered but sent no app list")
            apps, skipped = ship_apps(entry, enrollment, charges, config)
            state[entry["profile"]] = {"ship": entry["ship"], "origin": enrollment["origin"],
                                       "connection_id": enrollment["id"], "synced": int(time.time()), "apps": apps}
            report.append(f"{entry['ship']}: {len(apps)} apps" + (f" (skipped {', '.join(skipped)})" if skipped else ""))
        except LayerError as error:
            old = previous.get(entry["profile"], {})
            if old.get('ship') == entry['ship'] and 'status' not in old:
                state[entry["profile"]] = old  # keep only a desktop list
            failures.append(f"{entry['ship']}: {error}")
    if config.get('fleet') is True:
        import fleet
        try:
            entries, problems = fleet.records(collector, LayerError)
        except (LayerError, KeyError, ValueError, TypeError, AttributeError):
            entries, problems = [], ['Cannot read Omabit fleet inventory']
        failures.extend(problems)
        profiles = {s['profile'] for s in config['ships']}
        try:
            attempts = collector('app-connections') if entries else []
            if not isinstance(attempts, list):
                raise LayerError('Invalid application list')
        except LayerError:
            attempts = None
            failures.append('Cannot read Omabit Application Connections')
        for entry in entries:
            profile = entry['profile']
            if profile in profiles:
                raise LayerError('Fleet profile collides with an existing profile')
            profiles.add(profile)
            state[profile] = entry
            if not entry.get('origins'):
                continue
            if attempts is None:
                entry['status'] = 'error'
                continue
            try:
                payload = fleet.docket(collector, entry, attempts)
                if payload is None:
                    continue
                charges = find_charges(payload)
                if charges is None:
                    raise LayerError('missing charges')
                apps, _ = ship_apps(entry, entry, charges, config)
                entry.update(apps=apps, status='ready', synced=int(time.time()))
            except Exception:
                # Do not print HTTP bodies, credentials or errors from Secret Service.
                entry['status'] = 'error'
                failures.append(f"{entry['label']}: check Application Connections and sync again")
        config = dict(config, ships=config['ships'] + entries)
        report.append(f'Fleet: {len(entries)} ships')
    STATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    if STATE_DIR.is_symlink():
        raise LayerError('Use a private directory for launcher state, not a symbolic link')
    STATE_DIR.chmod(0o700)
    atomic_write(STATE, json.dumps(state, indent=1) + "\n", 0o600)
    atomic_write(UI_FILE, json.dumps(picker(config, state), ensure_ascii=False), 0o600)
    for line in report + [f"FAILED {line}" for line in failures]:
        print(line)
    print(f"Picker: {UI_FILE}")
    if args.notify:
        notify("Urbit apps synced" if not failures else "Urbit sync had problems",
               "; ".join(report + failures)[:400])
    return 1 if failures else 0


def hypr_clients():
    result = run(["hyprctl", "clients", "-j"], timeout=5)
    try:
        clients = json.loads(result.stdout or "[]")
        return clients if isinstance(clients, list) else []
    except ValueError:
        return []


def focus(address):
    first = run(["hyprctl", "dispatch", f'hl.dsp.focus({{ window = "address:{address}" }})'], timeout=5)
    if first.returncode != 0 or first.stdout.strip().lower() not in ("", "ok"):
        run(["hyprctl", "dispatch", "focuswindow", f"address:{address}"], timeout=5)


def cmd_open(args):
    if not PROFILE_RE.fullmatch(args.profile) or not DESK_RE.fullmatch(args.desk):
        raise LayerError("invalid profile or desk")
    record = load_json(STATE, {}).get(args.profile, {})
    app = record.get("apps", {}).get(args.desk)
    if not app:
        raise LayerError(f"{args.desk} is not in the synced app list for {args.profile}; run Setup › Sync apps")
    import receiver, ship_window, hashlib
    try:
        if 'binding' in record:
            import fleet
            if record['profile'] != args.profile:
                raise LayerError('Fleet profile changed')
            session = fleet.session(collector, record)
        else:
            session = receiver.lookup(args.profile, record['origin'], record['ship'])
    except Exception:
        raise LayerError('Cannot verify Omabit sign-in. Check the keyring, ship and connection.') from None
    identity = ':'.join((args.profile, args.desk, record['origin']))
    if 'binding' in record:
        identity += ':' + record['request_id']
    profile = 'urbit-' + hashlib.sha256(identity.encode()).hexdigest()[:20]
    expected = window_class(record['origin']+'/~/host',profile) if session else app['class']
    for window in hypr_clients():
        address = str(window.get("address", ""))
        if window.get("class") == expected and re.fullmatch(r"0x[0-9a-fA-F]+", address):
            focus(address)
            return 0
    if session:
        try:
            ship_window.show(session,app['url'],profile)
        except Exception:
            raise LayerError('Could not open an isolated authenticated Chromium window.') from None
        return 0
    browser = shutil.which("chromium")
    if not browser:
        raise LayerError("chromium was not found (the Urbit layer needs a Chromium browser)")
    CHROMIUM_DIR.mkdir(parents=True, exist_ok=True)
    argv = [browser, f"--user-data-dir={CHROMIUM_DIR}", f"--profile-directory={args.profile}",
            "--no-first-run", "--no-default-browser-check", f"--app={app['url']}"]
    launcher = shutil.which("uwsm-app")
    if launcher:
        argv = [launcher, "--"] + argv
    subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    return 0


def bind_block(key):
    return f'{BIND_BEGIN}\no.bind("{key}", "Urbit", "omarchy-shell shell toggle berman.urbit")\n{BIND_END}\n'


def hypr_errors():
    if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return None
    result = run(["hyprctl", "configerrors"], timeout=5)
    text = result.stdout.strip()
    return "" if text in ("", "no errors") else text


def install_bind(key):
    before = BINDINGS.read_text(encoding="utf-8") if BINDINGS.exists() else ""
    stripped = remove_marked(before, BIND_BEGIN, BIND_END)
    others = [line for line in stripped.splitlines()
              if not line.lstrip().startswith("--") and f'"{key}"' in line.replace("  ", " ")]
    if others:
        raise LayerError(f"{BINDINGS} already binds {key}: {others[0].strip()}")
    after = stripped.rstrip("\n") + ("\n\n" if stripped.strip() else "") + bind_block(key)
    if after == before:
        return False
    errors_before = hypr_errors()
    backup(BINDINGS)
    atomic_write(BINDINGS, after)
    time.sleep(1.5)  # Hyprland reloads on save
    errors_after = hypr_errors()
    if errors_after and errors_after != errors_before:
        atomic_write(BINDINGS, before)
        raise LayerError(f"Hyprland rejected the key binding, so it was taken out again: {errors_after[:300]}")
    return True


def install_hook():
    text = ("#!/bin/bash\n# urbit-layer: after an Omarchy update, check the features the Urbit menu relies on.\n"
            f"exec python3 {shlex.quote(str(SELF))} doctor --notify\n")
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "urbit-layer"
        source.write_text(text, encoding="utf-8")
        omarchy = shutil.which("omarchy-hook-install")
        if omarchy:
            result = run([omarchy, "post-update", str(source)], timeout=15)
            if result.returncode != 0:
                raise LayerError("omarchy hook install failed: " + (result.stderr or result.stdout).strip()[:200])
        else:
            HOOK_FILE.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(source, HOOK_FILE)
            HOOK_FILE.chmod(0o755)


def default_config_from_omabit():
    rows = collector("ships")
    seen, ships = set(), []
    for row in rows:
        ship = row.get("ship")
        if not isinstance(ship, str) or not SHIP_RE.fullmatch(ship) or ship in seen:
            continue
        seen.add(ship)
        profile = ship.lstrip("~").split("-")[0][:31]
        if profile in RESERVED_PROFILES:
            profile = "ship-" + profile
        ships.append({"ship": ship, "profile": profile})
    return {**DEFAULT_CONFIG, "ships": ships}


def cmd_setup(args):
    if not CONFIG.exists() or args.fleet:
        if args.fleet:
            config = validate_config(dict(load_json(CONFIG, {}), fleet=True))
        else:
            config = default_config_from_omabit()
        atomic_write(CONFIG, json.dumps(config, indent=2, ensure_ascii=False) + "\n")
        print(f"wrote {CONFIG}; edit it to rename, reorder or remove ships, then run sync")
    config = validate_config(load_json(CONFIG, {}))
    if args.key:
        config["key"] = args.key
        validate_config(config)
        atomic_write(CONFIG, json.dumps(config, indent=2, ensure_ascii=False) + "\n")
    status = cmd_sync(argparse.Namespace(notify=False))
    tabs = load_json(UI_FILE, {})['ships']
    if not any(s['apps'] or s.get('status') for s in tabs):
        if config.get('fleet'):
            raise LayerError('No fleet tabs available. Check runner access, start an eligible '
                             'instance in Omabit and rerun setup --fleet. Shortcut unchanged.')
        raise LayerError('No apps available; keeping existing shortcut')
    if run(['omarchy', 'plugin', 'enable', PLUGIN_ID]).returncode:
        raise LayerError('Cannot enable Urbit picker')
    print("key binding " + ("added" if install_bind(config.get("key", "SUPER + U")) else "already present")
          + f": {config.get('key', 'SUPER + U')} -> Urbit menu")
    remove_legacy_menu()
    install_hook()
    print(f"post-update check installed: {HOOK_FILE}")
    return status


def cmd_remove(args):
    run(["omarchy", "plugin", "disable", PLUGIN_ID])
    for path, begin, end in ((MENU_FILE, MENU_BEGIN, MENU_END), (BINDINGS, BIND_BEGIN, BIND_END)):
        if path.exists():
            before = path.read_text(encoding="utf-8")
            after = remove_marked(before, begin, end)
            if after != before:
                backup(path)
                atomic_write(path, after.rstrip("\n") + "\n")
                print(f"removed our block from {path}")
    if HOOK_FILE.exists():
        HOOK_FILE.unlink()
        print(f"removed {HOOK_FILE}")
    if args.purge:
        for path in (STATE, UI_FILE, CHROMIUM_DIR.parent):
            if path.is_dir():
                shutil.rmtree(path)
            elif path.exists():
                path.unlink()
            print(f"deleted {path}")
    print(f"kept: {CONFIG} and backups in {BACKUPS}" + ("" if args.purge else f", browser profiles in {CHROMIUM_DIR}"))
    return 0


# ---------------------------------------------------------------- doctor

def _contains(path, *needles):
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return all(n in text for n in needles)


def doctor_checks():
    checks = []

    def check(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    version = run(["omarchy", "version"], timeout=10).stdout.strip()
    check("Omarchy version", True, version or "unknown")
    check('shell IPC', shutil.which('omarchy-shell'))
    check('overlay', _contains(SELF.parent / 'UrbitApps.qml', 'OverlayWindow', 'GridView'))
    check('picker data', load_json(UI_FILE, {}).get('ships'))
    check('panel binding', _contains(BINDINGS, 'omarchy-shell shell toggle berman.urbit'))
    try:
        plugins = json.loads(run(['omarchy','plugin','list','--json']).stdout)
    except ValueError:
        plugins = []
    check('picker enabled', any(x['id'] == PLUGIN_ID and x['enabled'] and 'overlay' in x['kinds'] for x in plugins))
    config = validate_config(load_json(CONFIG, {})) if CONFIG.exists() else dict(DEFAULT_CONFIG)
    key = config.get("key", "SUPER + U")
    check("our key binding", _contains(BINDINGS, BIND_BEGIN, f'"{key}"'), f"{key} in {BINDINGS}")
    defaults = list((OMARCHY / "default/hypr/bindings").glob("*.lua"))
    taken = [p.name for p in defaults if _contains(p, f'"{key}"')]
    check("Omarchy defaults leave the key free", not taken, ", ".join(taken))
    errors = hypr_errors()
    check("Hyprland config has no errors", errors in ("", None), "not in a Hyprland session" if errors is None else errors[:200])
    clients = hypr_clients()
    check("Hyprland window list has class and address",
          not clients or all(k in clients[0] for k in ("class", "address")), f"{len(clients)} windows")
    sample = "http://127.0.0.7:49001/apps/groups/"
    omarchy_class = run(["omarchy-webapp-window-class", sample], timeout=5).stdout.strip()
    check("window naming matches Omarchy's rule", omarchy_class == window_class(sample, "Default"),
          f"omarchy={omarchy_class!r} ours={window_class(sample, 'Default')!r}")
    focus_app = shutil.which("omarchy-hyprland-focus-app") or str(OMARCHY / "bin/omarchy-hyprland-focus-app")
    check("Omarchy focus command still uses this dispatch", _contains(focus_app, "hl.dsp.focus"), focus_app)
    check("Chromium available", shutil.which("chromium"))
    try:
        enrolled = {r.get("ship") for r in collector("ships")} if config.get('ships') else set()
        missing = [s["ship"] for s in config.get("ships", []) if s.get("ship") not in enrolled]
        check("Omabit knows the configured ships", not missing, ", ".join(missing))
    except LayerError as error:
        check("Omabit knows the configured ships", False, str(error))
    state = load_json(STATE, {})
    if config.get('fleet') is True:
        discovered = [v for v in state.values() if 'status' in v]
        check('fleet inventory', discovered, f'{len(discovered)} found; '
              f"{sum(v['status'] == 'ready' for v in discovered)} synced")
    age = min((v['synced'] for v in state.values() if 'synced' in v), default=0)
    check("app list synced", age, f"oldest sync {time.strftime('%Y-%m-%d %H:%M', time.localtime(age))}" if age else "never")
    if SELF.parent.parent.name == "plugins":
        result = run(["omarchy", "plugin", "validate", str(SELF.parent)], timeout=15)
        check("plugin folder valid", result.returncode == 0, (result.stderr or "").strip()[:200])
    return checks


def cmd_doctor(args):
    checks = doctor_checks()
    for name, ok, detail in checks:
        print(("ok    " if ok else "FAIL  ") + name + (f"  ({detail})" if detail else ""))
    failed = [name for name, ok, _ in checks if not ok]
    if failed and args.notify:
        notify("Urbit menu needs attention", f"{len(failed)} check(s) failed: {'; '.join(failed)[:300]}. "
               "Run: urbit-layer doctor")
    return 1 if failed else 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="urbit-layer", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("setup")
    p.add_argument("--key")
    p.add_argument("--fleet", action="store_true", help="include running Omabit fleet ships on each sync")
    p = sub.add_parser("sync")
    p.add_argument("--notify", action="store_true")
    p = sub.add_parser("open")
    p.add_argument("profile")
    p.add_argument("desk")
    p = sub.add_parser("doctor")
    p.add_argument("--notify", action="store_true")
    p = sub.add_parser("remove")
    p.add_argument("--purge", action="store_true")
    args = parser.parse_args(argv)
    handler = {"setup": cmd_setup, "sync": cmd_sync, "open": cmd_open, "doctor": cmd_doctor, "remove": cmd_remove}
    try:
        return handler[args.command](args)
    except LayerError as error:
        print("urbit-layer: " + str(error), file=sys.stderr)
        if getattr(args, "notify", False) or args.command == "open":
            notify("Urbit", str(error)[:300])
        return 1


if __name__ == "__main__":
    sys.exit(main())