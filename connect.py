"""Interactive Setup only. No credentials, automatic retries or receiver changes."""
import fcntl
import http.client
import ipaddress
import json
from pathlib import Path
import secrets
import subprocess
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fleet
import urbit_layer as layer

# Update only after reviewing a new receiver generation in Hunk.
TARGET = dict(plugin_id='berman.urbit', profile='default',
              artifact_sha256='b885bbaaf6508b7da21b8e6774c6f43ec55c3e5a398ddbf612979d61e80643e2')


def require(ok):
    if not ok:
        raise ValueError('binding mismatch')


def select(entry, synced, rows):
    row = layer.pick_enrollment(entry['ship'], entry.get('enrollment'), rows)
    u = urlsplit(row['origin'])
    require(u.port and u.port != 80 and ipaddress.IPv4Address(u.hostname).is_loopback
            and row['origin'] == synced['origin'] == f'http://{u.hostname}:{u.port}'
            and row['ship'] == synced['ship'] and row['id'] == synced['connection_id'])
    return row


def get(*args):
    return json.loads(subprocess.run([layer.COLLECTOR, *args], capture_output=True,
                                     check=True, timeout=20).stdout)


def receipts():
    path = layer.STATE_DIR / 'connections/receipts.json'
    return json.loads(path.read_bytes()) if path.exists() else {}


def confirmed(x, row, profile, rid):
    local = receipts()[rid]
    require(x['target'] == TARGET and x['phase'] == 'connected' and local['ready'] is True
            and 'outcome' not in local and local['local'] == profile
            and x['request_id'] == local['request_id'] == rid
            and x['connection_id'] == local['connection_id'] == row['id']
            and all(x[k] == local[k] == row[k] for k in ('ship', 'origin')))


def plan(entry):
    profile = entry['profile']
    row = select(entry, json.loads(layer.STATE.read_bytes())[profile], get('ships'))
    require(any(p['target'] == TARGET and p['status'] == 'available' for p in get('app-plugins')))
    active = []
    for x in get('app-connections'):
        if not fleet.outstanding(x):
            continue
        if x.get('fleet') is not None:
            if x['ship'] == row['ship'] or x.get('origin') == row['origin']:
                raise RuntimeError('Resolve the conflicting fleet session in Omabit Application Connections first.')
        elif x['ship'] == row['ship'] and x['phase'] != 'closed':
            active.append(x)
    if active:
        x, = active
        confirmed(x, row, profile, x['request_id'])
        return row, True
    require(not any('outcome' not in r and (r.get('local') == profile or r['origin'] == row['origin'])
                    for r in receipts().values()))
    u = urlsplit(row['origin'])
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=4)
    try:
        conn.request('GET', '/~/host')
        response = conn.getresponse()
        require(response.status == 200 and response.read(257).strip() == row['ship'].encode())
    finally:
        conn.close()
    status = get('ship-status', row['name'])
    require(status['status'] == 'authenticated' and all(status[k] == row[k] for k in ('ship', 'origin')))
    return row, False


def dialog(*args):
    return subprocess.run(['/usr/bin/zenity', '--title=Urbit Launcher', *args],
                          capture_output=True, text=True)


def connect(entry):
    row, existing = plan(entry)
    if existing:
        return f"Omabit already lists {row['ship']} as connected. No new session requested."
    prompt = (f"Connect Urbit Launcher to {row['ship']}?\n{row['origin']}\n\n"
              'Allow one independent owner session with access to all web apps on this planet. '
              'Disconnect in Omabit.')
    if dialog('--question', '--no-markup', '--default-cancel', '--ok-label=Connect', '--text='+prompt).returncode:
        return None
    require(plan(entry) == (row, False))
    rid = secrets.token_hex(16)
    try:
        subprocess.run([layer.COLLECTOR, 'app-connect', row['name'], '--expected-ship-id', row['id'],
                        '--expected-ship-revision', str(row['revision']), '--plugin-id', TARGET['plugin_id'],
                        '--profile', TARGET['profile'], '--artifact-sha256', TARGET['artifact_sha256'],
                        '--request-id', rid, '--approve-owner-session'], capture_output=True, timeout=95)
    except subprocess.TimeoutExpired:
        pass  # Read the durable result; never replay.
    try:
        confirmed(get('app-connection', rid), row, entry['profile'], rid)
    except Exception:
        raise RuntimeError(f'Check Omabit Application Connections before retrying. Request: {rid}') from None
    return f"Connected {row['ship']}. Close any old sign-in window and reopen the app."


def main():
    ships = layer.validate_config(json.loads(layer.CONFIG.read_bytes()))['ships']
    if sys.argv[1:] == ['--check']:
        for entry in ships:
            row, existing = plan(entry)
            print(row['ship'], row['origin'], 'connected receipt' if existing else 'ready to request')
        return
    require(len(sys.argv) == 1)
    choice = dialog('--list', '--text=Connect via Omabit', '--column=Planet', *[s['ship'] for s in ships])
    if choice.returncode:
        return
    entry, = [s for s in ships if s['ship'] == choice.stdout.strip()]
    with (layer.STATE_DIR / 'setup.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = connect(entry)
    if result:
        dialog('--info', '--no-markup', '--text='+result)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        if sys.argv[1:]:
            sys.exit('Check failed: verify enrollment, tunnel, helper and Omabit connections.')
        message = str(exc) if type(exc) is RuntimeError else 'Check the local tunnel, synced apps and existing Omabit connections. No automatic retry.'
        dialog('--error', '--no-markup', '--text='+message)
        sys.exit(1)
