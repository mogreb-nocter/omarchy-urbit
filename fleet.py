"""Read-only Omabit fleet discovery. Never turn a snapshot endpoint into a URL."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import re

import receiver

ID = re.compile(r'[A-Za-z0-9_-]{1,64}')
SHIP = re.compile(r'~[a-z]+(?:--?[a-z]+)*')


def connection_id(binding):
    # Omabit 0.6 collection.FleetConnectionID: Go struct order, not sorted JSON.
    # Only standalone instance targets are supported. All fields are ASCII IDs.
    payload = {k: binding[k] for k in ('runner_id', 'target', 'ship', 'continuity')}
    if payload != binding or not re.fullmatch('[0-9a-f]{64}', binding['continuity']):
        raise ValueError('unsupported binding')
    data = json.dumps(payload, separators=(',', ':')).encode()
    return hashlib.sha256(b'omabit-fleet-connection-v1\0' + data).hexdigest()[:32]


def eligible(route, runner):
    if route.get('enabled') is not True:
        return False
    origin = route['origin']
    try:
        u = receiver.parse_origin(origin)
    except (ValueError, TypeError):
        return False
    if route['network'] == 'local':
        return (runner['transport'] == 'unix' and route['scope'] == runner['runner_id']
                and u.scheme == 'http')
    # Omabit selects and verifies a reachable route. Never guess a LAN scope.
    return route['network'] in ('public', 'tailnet') and u.scheme == 'https'


def review(collect, runner, instance, ship):
    rid, name = runner['runner_id'], runner['name']
    result = collect('--runner', name, '--expected-runner-id', rid,
                     'app-ship-review', '--instance', instance)
    routes = result['routes']
    binding = routes['record']['binding']
    registry = routes['registry']
    if (routes['runner_id'] != rid or binding['runner_id'] != rid or binding['ship'] != ship
            or binding['target'] != {'instance_id': instance} or registry['binding'] != binding):
        raise ValueError('fleet selection changed')
    cid = connection_id(binding)
    origins = [r['origin'] for r in registry['routes'] if eligible(r, runner)]
    return dict(ship=ship, profile='fleet-' + cid[:26], label=f'{ship} · {name}/{instance}',
                binding=binding, connection_id=cid, origins=origins, apps={},
                status='connect' if origins else 'route')


def discover(collect):
    inventory = collect('inventory')  # partial inventory can have a nonzero exit
    runners = {(r['name'], r['runner_id']): r for r in collect('runners')}
    candidates = {}
    for row in inventory['connections']:
        if row.get('status') != 'available':
            continue
        key = row['name'], row['runner_id']
        snapshot = row.get('snapshot') or {}
        if (key not in runners or not all(ID.fullmatch(k) for k in key)
                or snapshot.get('runner_id') != key[1]):
            continue
        for item in snapshot.get('instances') or []:
            ship = item.get('ship') or ''
            instance = item.get('id') or ''
            if (item.get('observed_state') == 'running' and not item.get('identity_pending')
                    and ID.fullmatch(instance) and 4 <= len(ship) <= 128 and SHIP.fullmatch(ship)):
                candidates.setdefault((key[1], instance), (runners[key], instance, ship))
    return candidates.values(), inventory.get('complete') is True


def records(collect, error_type):
    candidates, complete = discover(collect)
    problems = [] if complete else ['Partial Omabit inventory; some runners may be missing']
    entries = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [(r, i, s, pool.submit(review, collect, r, i, s)) for r, i, s in candidates]
        for runner, instance, ship, job in jobs:
            try:
                entries.append(job.result())
            except (error_type, ValueError, KeyError, TypeError, AttributeError):
                name = runner['name']
                problems.append(f'{name}/{instance}: cannot verify Ship URLs')
                key = f"{runner['runner_id']}:{instance}:{ship}".encode()
                entries.append(dict(ship=ship, label=f'{ship} · {name}/{instance}',
                                    profile='pending-' + hashlib.sha256(key).hexdigest()[:24],
                                    status='unverified', apps={}))
    return entries, problems


def outstanding(row):
    target = row.get('target') or {}
    return (target.get('plugin_id') == receiver.ID and target.get('profile') == 'default'
            and (row['phase'] != 'closed' or row.get('receiver_reconciliation') is True))


def connected(row, record):
    fleet = row.get('fleet') or {}
    return (row.get('phase') == 'connected' and row.get('archived') is False and outstanding(row)
            and fleet.get('version') == 1 and fleet['request']['binding'] == record['binding']
            and row['connection_id'] == record['connection_id'] and row['ship'] == record['ship']
            and row['origin'] in record['origins'])


def session(collect, record):
    # Omabit checks the installed digest, standing grant, live pier and network
    # eligibility before checking its own copy of the session. Never reconnect.
    rid, revision = record['request_id'], record['revision']
    result = collect('app-fleet-health', rid, '--expected-revision', str(revision))
    row = result.get('connection') or {}
    if not (result.get('code') == 'ok' and result.get('health') == 'healthy'
            and connected(row, record) and row['request_id'] == rid
            and row['revision'] == revision and row['origin'] == record['origin']):
        raise ValueError('fleet session not healthy')
    saved = receiver.lookup(record['profile'], row['origin'], row['ship'], rid, row['connection_id'])
    if not saved:
        raise ValueError('missing fleet receipt')
    return saved


def docket(collect, record, attempts):
    active = [a for a in attempts if outstanding(a)]
    matches = [a for a in active if (
        a['fleet']['request']['binding'] == record['binding'] if a.get('fleet') is not None
        else a['ship'] == record['ship'])]
    if not matches:
        if not set(record['origins']).difference(a['origin'] for a in active):
            raise ValueError('all routes already in use')
        return None
    attempt, = matches
    if not connected(attempt, record):
        raise ValueError('outstanding application connection')
    record.update(origin=attempt['origin'], request_id=attempt['request_id'], revision=attempt['revision'])
    saved = session(collect, record)
    conn = receiver.connection(receiver.parse_origin(saved['origin']))
    try:
        cookie = saved['cookie_name'] + '=' + saved['cookie_value']
        conn.request('GET', '/~/scry/docket/charges.json', headers={'Cookie': cookie})
        response = conn.getresponse()
        limit = 4 * 1024 * 1024
        if response.status != 200:
            raise ValueError('docket unavailable')
        raw = response.read(limit + 1)
        if len(raw) > limit:
            raise ValueError('docket too large')
        return json.loads(raw)
    finally:
        conn.close()
