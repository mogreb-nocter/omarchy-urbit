"""Two pretend ships on the sandbox's own loopback."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import threading
import time


def serve(port, name):
    class Ship(BaseHTTPRequestHandler):
        def reply(self, body, code=200):
            self.send_response(code)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            page = self.path.startswith('/apps/')
            self.reply(Path('/tmp/lab/hello/desks/hello/app/hello/index.html').read_bytes() if page else name.encode())

        def do_POST(self):
            self.rfile.read(int(self.headers.get('Content-Length', 0)))
            if self.path != '/~/login':
                time.sleep(float(os.getenv('COMPILE', '0.1')))
            # A real ship answers with what the thread returned. Neither word is an error to its caller.
            self.reply(b'' if self.path == '/~/login' else b'"compiled"')

        def log_message(self, *_):
            pass
    ThreadingHTTPServer(('127.0.0.1', port), Ship).serve_forever()


threading.Thread(target=serve, args=(9001, '~zod'), daemon=True).start()
serve(9002, '~nec')
