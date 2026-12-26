"""Nouvelles versions publiées sur GitHub.

La recherche ne lit que le numéro et les nouveautés. Le fichier n'est téléchargé que si l'utilisateur
le demande, puis vérifié avec l'empreinte donnée par GitHub avant d'être ouvert.
"""
import hashlib
import json
import math
import os
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from installation import ESSAI, numero

DEPOT, FICHIER = "Shyria21/PipouMoney", "PipouMoney.exe"
PAGE = f"https://github.com/{DEPOT}/releases/latest"


class FichierAbime(Exception):
    pass


def nouveautes(texte):
    return [l.strip()[2:].strip() for l in (texte or "").splitlines() if l.strip()[:2] in ("- ", "* ")][:12]


class MiseAJour:
    def __init__(self, version, dossier, essai=os.environ.get("PIPOUMONEY_MAJ_ESSAI") if ESSAI else None):
        """essai : faux GitHub, accepté seulement sur ce PC."""
        local = bool(essai) and urlsplit(essai).hostname == "127.0.0.1"
        self.actuelle, self.dossier, self.dispo = numero(version), Path(dossier), None
        self.api = (essai if local else "https://api.github.com") + f"/repos/{DEPOT}/releases/latest"
        self.debut = (essai if local else "https://github.com") + f"/{DEPOT}/releases/download/"

    @property
    def fichier(self):
        return self.dossier / FICHIER

    @staticmethod
    def _ouvrir(url):
        return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "PipouMoney"}), timeout=20)

    def chercher(self):
        """La version plus récente, ou None. Lève une exception si GitHub ne répond pas ou répond mal."""
        self.dispo = None
        try:
            with self._ouvrir(self.api) as r:
                d = json.loads(r.read(2_000_000))
        except urllib.error.HTTPError as e:
            if e.code == 404:  # rien de publié
                return None
            raise
        v = numero(d["tag_name"].removeprefix("v"))
        if v is None:
            raise ValueError("Numéro de version illisible.")
        if v <= self.actuelle:
            return None
        f = next((x for x in d["assets"] if x["name"] == FICHIER), None)
        if not f or not f["browser_download_url"].startswith(self.debut) or not str(f.get("digest")).startswith("sha256:"):
            raise ValueError("Version incomplète ou adresse inattendue.")
        self.dispo = {"version": ".".join(map(str, v)), "notes": nouveautes(d.get("body")), "date": str(d.get("published_at") or "")[:10],
                      "mo": math.ceil(f["size"] / 1048576), "taille": f["size"], "url": f["browser_download_url"], "empreinte": f["digest"][7:].lower()}
        return self.dispo

    def telecharger(self, progres=lambda pct: None):
        """Télécharge et vérifie la version trouvée. Renvoie le chemin du fichier, prêt à être ouvert."""
        v = self.dispo
        self.dossier.mkdir(parents=True, exist_ok=True)
        h, recu = hashlib.sha256(), 0
        with self._ouvrir(v["url"]) as r, open(self.fichier, "wb") as f:
            while bloc := r.read(1 << 17):
                recu += len(bloc)
                if recu > v["taille"]:
                    break  # plus gros qu'annoncé : refusé juste après
                h.update(bloc)
                f.write(bloc)
                progres(recu * 100 // v["taille"])
        if recu != v["taille"] or h.hexdigest() != v["empreinte"]:
            self.fichier.unlink(missing_ok=True)
            raise FichierAbime
        return self.fichier
