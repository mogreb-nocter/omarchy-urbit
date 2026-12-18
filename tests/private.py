"""Run only under tests/private.sh. Synthetic loopback session, no real ships."""
import datetime as dt, http.server, threading, json, os, pathlib, secrets, subprocess, sys
from pathlib import Path
assert os.environ['HOME']==os.environ['TEST_ROOT'] and os.environ['DBUS_SESSION_BUS_ADDRESS'] != os.environ.get('OLD_BUS')
base=Path(__file__).resolve().parents[1]
assert json.loads((base/'manifest.json').read_text())['kinds']==['overlay']
assert (base/'application-connection.json').is_file(), 'no receiver advertised'
secret=secrets.token_hex(24)
seen=threading.Event()
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_GET(self):
        auth=self.headers.get('Cookie')=='urbauth-~zod='+secret
        if self.path=='/apps/demo/' and auth: seen.set()
        ok = auth or (self.path=='/~/host' and not self.headers.get('Cookie'))
        self.send_response(200 if ok else 403); self.send_header('Content-Type','text/html'); self.end_headers(); self.wfile.write(b'~zod' if ok else b'no')
srv=http.server.ThreadingHTTPServer(('127.0.0.1',0), Handler)
threading.Thread(target=srv.serve_forever,daemon=True).start()
origin='http://127.0.0.1:'+str(srv.server_port)
b=dict(version=1,plugin_id='berman.urbit',profile='default',connection_id=secrets.token_hex(16),request_id=secrets.token_hex(16))
s=dict(origin=origin,ship='~zod',cookie_name='urbauth-~zod',cookie_value=secret,expires=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=2)).isoformat())
state=Path(os.environ['XDG_STATE_HOME'])/'urbit-layer'; state.mkdir(parents=True)
(state/'apps.json').write_text(json.dumps(dict(zod=dict(ship='~zod',origin=origin,connection_id=b['connection_id'],apps={'demo':dict(url=origin+'/apps/demo/',**{'class':'unused'})}))))
def call(obj,*args):
    r=subprocess.run(['/usr/bin/python3','-I',base/'receiver.py',*args],input=json.dumps(obj).encode(),capture_output=True,timeout=30)
    assert secret.encode() not in r.stdout+r.stderr
    return json.loads(r.stdout)
assert call(dict(b,session=s,extra=1))['status']=='rejected'
assert call(dict(b,session=dict(s,origin=origin+'/')))['status']=='rejected'
assert call(dict(b,session=dict(s,cookie_value='wrong')))['status']=='rejected'
assert call(dict(b,session=s))==dict(b,status='accepted')
assert call(dict(b,session=s))['status']=='rejected'
print('private keyring acceptance and rejection checks passed',flush=True)
sys.path.insert(0,str(base)); import receiver
assert receiver.lookup('zod',origin,'~zod')==s
assert 'lookup(' in (base/'urbit_layer.py').read_text(), 'launcher ignores approved connection'
import ship_window
os.chdir(os.environ["XDG_RUNTIME_DIR"])
os.environ["XDG_RUNTIME_DIR"]="/proc/self/cwd"
import urbit_layer as ul, argparse
original=ship_window.show
ship_window.show=lambda session,url,profile: original(session,url,profile,test=True)
ul.hypr_clients=lambda: []
assert ul.cmd_open(argparse.Namespace(profile='zod',desk='demo'))==0
assert seen.wait(2), 'no authenticated app request'
assert not list(Path(os.environ['XDG_RUNTIME_DIR']).glob('urbit-window-*'))
print('Chromium received synthetic session; profile cleaned',flush=True)
req=dict(b,action='reconcile',origin=origin,ship='~zod')
for _ in range(2): assert call(req,'--reconcile')==dict(b,status='reconciled',outcome='removed')
assert receiver.lookup('zod',origin,'~zod') is None
assert not any(secret.encode() in f.read_bytes() for f in state.rglob('*') if f.is_file())
print('reconciliation, replay and cleanup passed')