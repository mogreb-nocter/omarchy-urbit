"""Two pretend ships on the sandbox's own loopback."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import threading
import time

SESSION = '0v5.fakes.ession'


def serve(port, name):
    class Ship(BaseHTTPRequestHandler):
        def reply(self, body, code=200, **headers):
            self.send_response(code)
            for key, value in headers.items():
                self.send_header(key.replace('_', '-'), value)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            page = self.path.startswith('/apps/')
            if page and f'urbauth-{name}={SESSION}' not in self.headers.get('Cookie', ''):
                return self.reply(b'', 307, Location='/~/login?redirect=' + self.path)
            if page and Path('/tmp/fake/old' + name).exists():
                return self.reply(b'an older page')
            self.reply(Path('/tmp/lab/hello/desks/hello/app/hello/index.html').read_bytes() if page else name.encode())

        def do_POST(self):
            sent = self.rfile.read(int(self.headers.get('Content-Length', 0)))
            if self.path == '/~/login' and sent != b'password=SECRET-code':
                return self.reply(b'', 400)
            if self.path == '/~/login':
                return self.reply(b'', Set_Cookie=f'urbauth-{name}={SESSION}; Path=/; Max-Age=604800')
            time.sleep(float(os.getenv('COMPILE', '0.1')))
            # A real ship answers with what the thread returned. Neither word is an error to its caller.
            self.reply(b'"compiled"')

        def log_message(self, *_):
            pass
    ThreadingHTTPServer(('127.0.0.1', port), Ship).serve_forever()


threading.Thread(target=serve, args=(9001, '~zod'), daemon=True).start()
serve(9002, '~nec')
