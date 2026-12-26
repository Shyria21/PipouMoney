"""Installation et mises à jour, avec un faux GitHub sur ce PC et un dossier d'essai."""
import hashlib
import json
import re
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "app"))
import installation
from donnees import Donnees
from etrennes import Api, designs, page, ressource
from maj import DEPOT, FichierAbime, MiseAJour, nouveautes


class FauxGitHub(BaseHTTPRequestHandler):
    version, corps, empreinte, adresse = "v1.1.0", b"nouveau programme" * 9000, None, None

    def do_GET(self):
        base = f"http://127.0.0.1:{self.server.server_port}"
        if self.path.endswith("/releases/latest"):
            if not self.version:
                return self.send_error(404)
            b = json.dumps({"tag_name": self.version, "body": "- Un\r\n- Deux\r\ntexte", "published_at": "2027-01-03T10:00:00Z", "assets": [
                {"name": "PipouMoney.exe", "size": len(self.corps), "digest": "sha256:" + (self.empreinte or hashlib.sha256(self.corps).hexdigest()),
                 "browser_download_url": self.adresse or f"{base}/{DEPOT}/releases/download/v1.1.0/PipouMoney.exe"}]}).encode()
        else:
            b = self.corps
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


class Versions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.faux = type("F", (FauxGitHub,), {})
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), self.faux)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.m = MiseAJour("1.0.0", self.dir / "maj", f"http://127.0.0.1:{self.srv.server_port}")

    def test_nouvelle_version(self):
        v = self.m.chercher()
        self.assertEqual((v["version"], v["notes"], v["date"], v["mo"]), ("1.1.0", ["Un", "Deux"], "2027-01-03", 1))
        pct = []
        self.assertEqual(self.m.telecharger(pct.append).read_bytes(), self.faux.corps)
        self.assertEqual(pct[-1], 100)

    def test_rien_de_neuf(self):
        for v in ("v1.0.0", "v0.9.9", None):
            self.faux.version = v
            self.assertIsNone(self.m.chercher())

    def test_ordre_des_versions(self):
        self.faux.version = "v1.10.0"
        self.m.actuelle = (1, 9, 0)
        self.assertEqual(self.m.chercher()["version"], "1.10.0")

    def test_reponses_refusees(self):
        for champ, valeur in (("version", "v2"), ("version", "vabc"), ("adresse", "https://example.com/PipouMoney.exe")):
            avant = getattr(self.faux, champ)
            setattr(self.faux, champ, valeur)
            with self.assertRaises(ValueError, msg=valeur):
                self.m.chercher()
            self.assertIsNone(self.m.dispo)
            setattr(self.faux, champ, avant)

    def test_fichier_abime(self):
        self.faux.empreinte = "0" * 64
        self.m.chercher()
        with self.assertRaises(FichierAbime):
            self.m.telecharger()
        self.assertFalse(self.m.fichier.exists())

    def test_faux_github_seulement_sur_ce_pc(self):
        for essai in ("http://exemple.fr", "http://127.0.0.1.exemple.fr", None):
            self.assertTrue(MiseAJour("1.0.0", self.dir, essai).api.startswith("https://api.github.com/"))

    def test_designs(self):
        api = Api(Donnees(self.dir / "d"))
        self.assertEqual(api._design(), "neon")
        noms = json.loads(re.search(r"^const DESIGNS=(.*);$", ressource("ui.html"), re.M)[1])
        self.assertEqual({n[0] for n in noms}, set(designs()))
        self.assertEqual(len(noms), 12)
        api.appel("maj_auto", {"valeur": False})
        self.assertEqual(api.appel("design", {"valeur": "carnet"})["info"], "carnet")
        self.assertFalse(api._auto())  # un réglage n'efface pas l'autre
        self.assertFalse(api.appel("design", {"valeur": "x\"><script>"})["ok"])
        self.assertIn('<html lang="fr" data-design="carnet">', page(api._design()))
        for abime in ("pas du json", "[]", '{"design": "disparu"}', '{"design": ["x"]}'):
            api._reglages.write_text(abime, encoding="utf-8")
            self.assertEqual(api._design(), "neon", abime)

    def test_api(self):
        api = Api(Donnees(self.dir / "d"))
        api._maj = self.m
        r = api.appel("version")["info"]
        self.assertEqual((r["auto"], r["installe"], r["note"]), (True, False, ""))
        self.assertFalse(api.appel("maj_auto", {"valeur": False})["info"])
        self.assertFalse(api.appel("version")["info"]["auto"])
        self.assertEqual(api.appel("maj_chercher")["info"]["version"], "1.1.0")
        self.srv.shutdown()
        self.srv.server_close()
        r = api.appel("maj_chercher")
        self.assertFalse(r["ok"])
        self.assertIn("connexion", r["erreur"])
        api._note = "faite"
        self.assertTrue(api.appel("version")["info"]["notes"])
        self.assertEqual(api.appel("version")["info"]["note"], "")


class Installation(unittest.TestCase):
    def test_numero(self):
        self.assertEqual(installation.numero("1.2.10"), (1, 2, 10))
        for faux in ("1.2", "1.2.x", "", "1.2.3.4", "-1.2.3"):
            self.assertIsNone(installation.numero(faux), faux)

    def test_version_de(self):
        self.assertIsNone(installation.version_de(sys.executable))
        self.assertIsNone(installation.version_de("absent.exe"))

    def test_raccourci(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "Étrennes.lnk"
            lien = installation._Lien()
            lien.texte(20, sys.executable)
            lien.enregistrer(f)
            self.assertEqual(Path(installation.cible_raccourci(f)).name.lower(), Path(sys.executable).name.lower())

    def test_nouveautes(self):
        self.assertEqual(nouveautes("# T\n- a\n* b\nc"), ["a", "b"])


if __name__ == "__main__":
    unittest.main()
