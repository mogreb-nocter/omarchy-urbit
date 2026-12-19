"""Private Omabit v1 receiver. One journal per user; no standalone cookie files."""
import contextlib, datetime, fcntl, hashlib, http.client, ipaddress, json, os, re
import signal, subprocess, sys, tempfile, urllib.parse
from pathlib import Path

ROOT = Path(os.getenv('XDG_STATE_HOME') or Path.home()/'.local/state')/'urbit-layer'
DIR = ROOT/'connections'
BOOK = DIR/'receipts.json'
ID = 'berman.urbit'
FIELDS = {'version','plugin_id','profile','request_id','connection_id'}


def require(value):
    if not value:
        raise ValueError('invalid')


def unique(pairs):
    require(len(pairs) == len(dict(pairs)))
    return dict(pairs)


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',',':')).encode()


def digest(s):
    return hashlib.sha256(encode(s)).hexdigest()


@contextlib.contextmanager
def locked():
    DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (DIR/'lock').open('a') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield json.loads(BOOK.read_bytes()) if BOOK.exists() else {}


def save(book):
    with tempfile.NamedTemporaryFile(dir=DIR,delete=False) as f:
        f.write(encode(book)); f.flush(); os.fsync(f.fileno())
    os.replace(f.name,BOOK)
    for path in (DIR,ROOT):
        fd=os.open(path,os.O_DIRECTORY)
        try: os.fsync(fd)
        finally: os.close(fd)


def command(argv, data=b''):
    return subprocess.run(argv,input=data,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          timeout=5,check=True).stdout


def key(rid,action='lookup',data=b''):
    attrs=['application',ID,'attempt',rid]
    if action=='lookup':
        result=json.loads(command(['/usr/bin/busctl','--user','--json=short','call',
            'org.freedesktop.secrets','/org/freedesktop/secrets','org.freedesktop.Secret.Service',
            'SearchItems','a{ss}','2',*attrs]))
        require(result['type']=='aoao')
        found,blocked=result['data']
        require(not blocked and len(found)<=1)
        if not found: return None
    label=['--label=Urbit launcher (Omabit)'] if action=='store' else []
    raw=command(['/usr/bin/secret-tool',action,*label,*attrs],data)
    if action=='lookup': return json.loads(raw,object_pairs_hook=unique)


def parse_origin(origin):
    u = urllib.parse.urlsplit(origin)
    if u.scheme == 'http':
        require(ipaddress.IPv4Address(u.hostname).is_loopback and u.port and u.port != 80)
        require(origin == f'http://{u.hostname}:{u.port}')
    else:
        # Fleet HTTPS: canonical DNS names only. No userinfo, path or ambient proxy.
        require(u.scheme == 'https' and u.hostname and len(u.hostname) <= 253)
        require(re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]*', u.hostname))
        require(not u.hostname.endswith('.localhost') and u.port not in (0, 443))
        require(origin == 'https://' + u.hostname + (f':{u.port}' if u.port else ''))
    return u


def connection(u):
    client = http.client.HTTPSConnection if u.scheme == 'https' else http.client.HTTPConnection
    return client(u.hostname, u.port, timeout=4)


def validate(s):
    require(type(s) is dict and set(s)=={'origin','ship','cookie_name','cookie_value','expires'})
    require(all(type(v) is str for v in s.values()))
    require(4 <= len(s['ship']) <= 128 and re.fullmatch(r'~[a-z]+(?:--?[a-z]+)*', s['ship']))
    require(s['cookie_name']=='urbauth-'+s['ship'] and re.fullmatch(r'[a-zA-Z0-9._~-]{1,4096}',s['cookie_value']))
    require(re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?(?:Z|[+-]\d\d:\d\d)',s['expires']))
    expires=datetime.datetime.fromisoformat(s['expires'])
    now=datetime.datetime.now(datetime.timezone.utc)
    require(now < expires <= now+datetime.timedelta(days=30))
    return parse_origin(s['origin'])


def verify(s):
    u=validate(s)
    for path in ('/~/host','/~/name'):
        conn=connection(u)
        try:
            headers={'Accept':'text/plain'}
            if path=='/~/name': headers['Cookie']=s['cookie_name']+'='+s['cookie_value']
            conn.request('GET',path,headers=headers)
            response=conn.getresponse()
            require(response.status==200 and response.read(257).strip()==s['ship'].encode())
        finally: conn.close()


def matches(row,origin,ship):
    return row['origin']==origin and row['ship']==ship


def accepts(record, session, connection_id):
    if record.get('connection_id') != connection_id or record['ship'] != session['ship']:
        return False
    if 'binding' in record:
        return session['origin'] in record['origins']
    return session['origin'].startswith('http://') and record['origin'] == session['origin']


def handle(raw,reconcile):
    require(len(raw)<=16384)
    obj=json.loads(raw.decode(),object_pairs_hook=unique)
    require(set(obj)==FIELDS|({'ship','origin','action'} if reconcile else {'session'}))
    binding={k:obj[k] for k in FIELDS}
    require(type(obj['version']) is int and obj['version']==1 and obj['plugin_id']==ID and obj['profile']=='default')
    rid=obj['request_id']
    require(all(re.fullmatch('[a-f0-9]{32}',v) for v in (rid,obj['connection_id'])))
    with locked() as book:
        if reconcile:
            require(obj['action']=='reconcile' and all(type(obj[k]) is str for k in ('origin','ship')))
            expected=binding|{'ship':obj['ship'],'origin':obj['origin']}
            row=book.get(rid)
            if row is None:
                book[rid]=row=expected|{'outcome':'absent'}
                save(book)
            require(all(row[k]==v for k,v in expected.items()))
            if 'outcome' not in row:
                current=key(rid)
                outcome='absent'
                if current is not None:
                    if digest(current)!=row['hash']: outcome='superseded'
                    else:
                        key(rid,'clear'); require(key(rid) is None); outcome='removed'
                row['outcome']=outcome; save(book)
            return binding|dict(status='reconciled',outcome=row['outcome'])
        s=obj['session']; validate(s)
        entries=json.loads((ROOT/'apps.json').read_bytes())
        names=[k for k,v in entries.items() if accepts(v, s, obj['connection_id'])]
        require(len(names)==1 and rid not in book and len(book)<4096)
        require(not any('outcome' not in x and (x['origin']==s['origin'] or x.get('local')==names[0]) for x in book.values()))
        verify(s); require(key(rid) is None)
        book[rid]=binding|dict(local=names[0],origin=s['origin'],ship=s['ship'],hash=digest(s),ready=False)
        save(book); key(rid,'store',encode(s)); require(key(rid)==s)
        book[rid]['ready']=True; save(book)
        return binding|dict(status='accepted')


def lookup(profile,origin,ship,request_id=None,connection_id=None):
    with locked() as book:
        for rid,row in book.items():
            if 'outcome' in row or row['local']!=profile: continue
            require(row['ready'] and matches(row,origin,ship) and re.fullmatch('[a-f0-9]{32}',rid))
            if request_id is not None:
                require(rid == request_id and row['connection_id'] == connection_id)
            else:
                require(json.loads((ROOT/'apps.json').read_bytes())[profile]['connection_id']==row['connection_id'])
            s=key(rid); require(digest(s)==row['hash'] and matches(s,origin,ship)); verify(s)
            return s


if __name__=='__main__':
    def timeout(*args): raise TimeoutError()
    signal.signal(signal.SIGALRM,timeout); signal.alarm(25)
    try:
        require(sys.argv[1:] in ([],['--reconcile']))
        result=handle(sys.stdin.buffer.read(16385),bool(sys.argv[1:]))
    except Exception:
        result=dict(version=1,status='rejected',code='invalid')
    signal.alarm(0); print(encode(result).decode(),flush=True)
    sys.exit(int(result['status']=='rejected'))
