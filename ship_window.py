"""Authenticated app windows: isolated runtime directory, private Chromium pipe."""
import json, os, re, select, signal, tempfile, time, urllib.parse
from pathlib import Path


def show(session,url,profile,test=False):
    origin=session['origin']
    if not url.startswith(origin+'/') or '\\' in url or not re.fullmatch('[a-z0-9-]+',profile):
        raise ValueError('target')
    runtime=Path(os.environ['XDG_RUNTIME_DIR'])
    if runtime.stat().st_uid!=os.getuid() or runtime.stat().st_mode & 0o077:
        raise ValueError('runtime')
    with tempfile.TemporaryDirectory(prefix='urbit-window-',dir=runtime) as tmp:
        exe='/usr/lib/chromium/chromium'
        argv=[exe,'--user-data-dir='+tmp,'--profile-directory='+profile,'--remote-debugging-pipe',
              '--no-first-run','--no-default-browser-check','--no-proxy-server','--disable-extensions',
              '--disable-background-networking','--disable-sync','--disable-breakpad','--disable-crash-reporter',
              '--password-store=basic','--app='+origin+'/~/host']
        if test: argv+=['--headless=new','--disable-gpu']
        rx,tx=os.pipe(); rd,wr=os.pipe()
        env={k:os.environ[k] for k in ('HOME','USER','LANG','XDG_RUNTIME_DIR','WAYLAND_DISPLAY','DISPLAY',
             'DBUS_SESSION_BUS_ADDRESS','XDG_SESSION_TYPE','XDG_CURRENT_DESKTOP','XAUTHORITY') if k in os.environ}
        env.update(PATH='/usr/bin',XDG_CACHE_HOME=tmp+'/cache',TMPDIR=tmp)
        if test: env["DBUS_SESSION_BUS_ADDRESS"]="unix:path=/nonexistent"
        actions: list[tuple] = [(os.POSIX_SPAWN_OPEN,i,'/dev/null',os.O_RDWR,0) for i in range(3)]
        actions.extend([(os.POSIX_SPAWN_DUP2,rx,3),(os.POSIX_SPAWN_DUP2,wr,4)])
        try: pid=os.posix_spawn(exe,argv,env,file_actions=actions)
        finally: os.close(rx); os.close(wr)
        buf=bytearray(); nonce=0
        def rpc(method,params=None,**extra):
            nonlocal nonce
            nonce+=1
            msg=json.dumps(dict(id=nonce,method=method,params=params or {},**extra)).encode()+b'\0'
            while msg: msg=msg[os.write(tx,msg):]
            deadline=time.monotonic()+12
            while True:
                while 0 not in buf:
                    if len(buf)>2000000 or not select.select([rd],[],[],max(0,deadline-time.monotonic()))[0]:
                        raise TimeoutError(method)
                    chunk=os.read(rd,65536)
                    if not chunk: raise EOFError(method)
                    buf.extend(chunk)
                pos=buf.index(0); reply=json.loads(buf[:pos]); del buf[:pos+1]
                if reply.get('id')==nonce:
                    if 'error' in reply: raise RuntimeError(method)
                    return reply['result']
        finished=False
        try:
            for _ in range(60):
                pages=[t for t in rpc('Target.getTargets')['targetInfos'] if t['type']=='page' and t['url']==origin+'/~/host']
                if pages: break
                time.sleep(.1)
            if len(pages)!=1: raise RuntimeError('page')
            sid=rpc('Target.attachToTarget',dict(targetId=pages[0]['targetId'],flatten=True))['sessionId']
            cookie=dict(name=session['cookie_name'],value=session['cookie_value'],url=origin+'/',path='/',sameSite='Strict')
            if origin.startswith('https://'):
                cookie['secure'] = True
            if not rpc('Network.setCookie',cookie,sessionId=sid).get('success'): raise RuntimeError('cookie')
            if 'errorText' in rpc('Page.navigate',dict(url=url),sessionId=sid): raise RuntimeError('navigate')
            rpc('Target.detachFromTarget',dict(sessionId=sid))
            if test:
                time.sleep(.6); rpc('Browser.close')
            else:
                import datetime
                expiry=datetime.datetime.fromisoformat(session['expires']).timestamp()
                while time.time()<expiry:
                    if os.waitpid(pid,os.WNOHANG)[0]:
                        finished=True; return
                    if select.select([rd],[],[],1)[0] and not os.read(rd,65536): break
        finally:
            os.close(tx); os.close(rd)
            if not finished:
                for _ in range(30):
                    if os.waitpid(pid,os.WNOHANG)[0]: break
                    time.sleep(.1)
                else:
                    os.kill(pid,signal.SIGTERM); os.waitpid(pid,0)
