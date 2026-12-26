"""Ouvre l'interface dans un navigateur pour la tester : http://127.0.0.1:8765/#dev
Utilise le dossier ETRENNES_DOSSIER (obligatoire, pour ne jamais toucher aux vraies données)."""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "app"))
from donnees import Donnees
from etrennes import Api, page

api = Api(Donnees(os.environ["ETRENNES_DOSSIER"]))


class H(BaseHTTPRequestHandler):
    def rep(self, corps, typ):
        self.send_response(200)
        self.send_header("Content-Type", typ + "; charset=utf-8")
        self.end_headers()
        self.wfile.write(corps.encode())

    def do_GET(self):
        self.rep(page(api._design()), "text/html")

    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.rep(json.dumps(api.appel(q["action"], q["args"])), "application/json")

    def log_message(self, *a):
        pass


ThreadingHTTPServer(("127.0.0.1", 8765), H).serve_forever()
