"""Stockage des données (SQLite), sauvegardes et exports."""
import re
import sqlite3
import threading
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

from import_excel import lire_classeur

SCHEMA = """
CREATE TABLE IF NOT EXISTS clients(
  id INTEGER PRIMARY KEY, nom TEXT NOT NULL, secteur TEXT NOT NULL DEFAULT 'Autre',
  adresse TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', actif INTEGER NOT NULL DEFAULT 1,
  statut TEXT NOT NULL DEFAULT 'actif', motif TEXT NOT NULL DEFAULT '', depuis INTEGER);
CREATE TABLE IF NOT EXISTS saisons(annee INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS dons(
  client_id INTEGER NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
  annee INTEGER NOT NULL REFERENCES saisons(annee),
  montant REAL, statut TEXT, libelle TEXT, modifie TEXT,
  PRIMARY KEY(client_id, annee));
CREATE TABLE IF NOT EXISTS frais(
  id INTEGER PRIMARY KEY, annee INTEGER NOT NULL REFERENCES saisons(annee),
  libelle TEXT NOT NULL, montant REAL NOT NULL);
"""
STATUTS = ("absent", "refus", "repasser")
# Statut du client. La colonne « actif » (0/1) est gardée en accord, pour les anciennes sauvegardes.
STATUTS_CLIENT = ("actif", "ancien", "hors")
TABLES = {"clients", "saisons", "dons", "frais"}


class Erreur(Exception):
    """Erreur à montrer telle quelle à l'utilisateur."""


def nombre(v, negatif=False):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        n = round(float(str(v).replace(",", ".").replace("€", "").replace(" ", "")), 2)
    except ValueError:
        raise Erreur(f"« {v} » n'est pas un montant.")
    if not -100000 < n < 100000 or (n < 0 and not negatif):
        raise Erreur(f"« {v} » n'est pas un montant possible.")
    return n


class Donnees:
    def __init__(self, dossier):
        self.dossier = Path(dossier)
        self.dossier.mkdir(parents=True, exist_ok=True)
        self.fichier = self.dossier / "etrennes.db"
        self.verrou = threading.RLock()
        with self.cx() as c:
            c.executescript(SCHEMA)
        self.mettre_a_niveau()

    def mettre_a_niveau(self):
        """Ajoute les statuts à une base (ou une sauvegarde) d'une version précédente, après copie."""
        with self.cx() as c:
            colonnes = {r["name"] for r in c.execute("PRAGMA table_info(clients)")}
        if "statut" not in colonnes:
            self.sauvegarde_auto("avant-mise-a-jour")
        with self.cx() as c:
            for nom, typ in (("statut", "TEXT NOT NULL DEFAULT 'actif'"), ("motif", "TEXT NOT NULL DEFAULT ''"), ("depuis", "INTEGER")):
                if nom not in colonnes:
                    c.execute(f"ALTER TABLE clients ADD COLUMN {nom} {typ}")
            c.execute("UPDATE clients SET statut='ancien' WHERE actif=0 AND statut='actif'")
            c.execute("UPDATE clients SET statut='actif', motif='', depuis=NULL WHERE actif=1 AND statut<>'actif'")

    def cx(self):
        """Connexion validée si tout va bien, annulée sinon, puis fermée."""
        return _Connexion(self.fichier, self.verrou)

    # ---------- lecture
    def etat(self):
        with self.cx() as c:
            clients = {r["id"]: dict(r, actif=bool(r["actif"]), dons={})
                       for r in c.execute("SELECT * FROM clients ORDER BY nom COLLATE NOCASE")}
            for r in c.execute("SELECT * FROM dons"):
                clients[r["client_id"]]["dons"][r["annee"]] = {
                    "m": r["montant"], "s": r["statut"], "l": r["libelle"]}
            saisons = [{"annee": r["annee"], "frais": []} for r in c.execute("SELECT annee FROM saisons ORDER BY annee")]
            par_an = {s["annee"]: s for s in saisons}
            for r in c.execute("SELECT * FROM frais ORDER BY id"):
                par_an[r["annee"]]["frais"].append(dict(r))
        return {"clients": list(clients.values()), "saisons": saisons, "dossier": str(self.dossier)}

    # ---------- écriture
    def saisir(self, client_id, annee, montant=None, statut=None):
        montant = nombre(montant)
        if statut not in STATUTS:
            statut = None
        with self.cx() as c:
            cl = c.execute("SELECT nom, actif FROM clients WHERE id=?", (client_id,)).fetchone()
            if not cl:
                raise Erreur("Ce client n'existe plus.")
            if montant is None and statut is None:
                c.execute("DELETE FROM dons WHERE client_id=? AND annee=?", (client_id, annee))
            else:
                c.execute("""INSERT INTO dons VALUES(?,?,?,?,?,?) ON CONFLICT(client_id, annee)
                             DO UPDATE SET montant=excluded.montant, statut=excluded.statut, modifie=excluded.modifie""",
                          (client_id, annee, montant, statut, cl["nom"], datetime.now().isoformat(timespec="seconds")))

    @staticmethod
    def _secteur(c, nom):
        """Nom de secteur nettoyé ; reprend l'écriture existante (« nord » -> « Nord »)."""
        nom = re.sub(r"\s+", " ", str(nom or "")).strip() or "Autre"
        for r in c.execute("SELECT DISTINCT secteur FROM clients"):
            if r["secteur"].casefold() == nom.casefold():
                return r["secteur"]
        return nom

    def client(self, d):
        """Crée (sans id) ou modifie un client ; les champs absents ne changent pas."""
        with self.cx() as c:
            v = {"nom": "", "secteur": "Autre", "adresse": "", "note": "", "statut": "actif", "motif": "", "depuis": None}
            if d.get("id"):
                r = c.execute("SELECT * FROM clients WHERE id=?", (d["id"],)).fetchone()
                if not r:
                    raise Erreur("Ce client n'existe plus.")
                v = {k: r[k] for k in v}
            v.update({k: d[k] for k in v if k in d})
            for k in ("nom", "adresse", "note", "motif"):
                v[k] = re.sub(r"\s+", " ", str(v[k] or "")).strip()
            if not v["nom"]:
                raise Erreur("Il faut un nom.")
            if v["statut"] not in STATUTS_CLIENT:
                raise Erreur("Statut inconnu.")
            v["secteur"] = self._secteur(c, v["secteur"])
            if v["statut"] == "hors":
                v["depuis"] = int(v["depuis"]) if v["depuis"] else None
            else:
                v["motif"], v["depuis"] = "", None
            v["actif"] = int(v["statut"] == "actif")
            if d.get("id"):
                c.execute(f"UPDATE clients SET {','.join(k + '=?' for k in v)} WHERE id=?", (*v.values(), d["id"]))
                return d["id"]
            return c.execute(f"INSERT INTO clients({','.join(v)}) VALUES({','.join('?' * len(v))})", tuple(v.values())).lastrowid

    def deplacer(self, ids, secteur):
        """Change le secteur de plusieurs clients."""
        if not ids or not str(secteur or "").strip():
            raise Erreur("Choisissez des clients et un secteur.")
        self.sauvegarde_auto("avant-changement-secteur")
        with self.cx() as c:
            secteur = self._secteur(c, secteur)
            c.executemany("UPDATE clients SET secteur=? WHERE id=?", [(secteur, i) for i in ids])
        return secteur

    def renommer_secteur(self, ancien, nouveau):
        """Renomme un secteur ; si le nouveau nom existe déjà, les deux sont réunis."""
        nouveau = re.sub(r"\s+", " ", str(nouveau or "")).strip()
        if not nouveau:
            raise Erreur("Il faut un nom de secteur.")
        self.sauvegarde_auto("avant-changement-secteur")
        with self.cx() as c:
            if ancien.casefold() != nouveau.casefold():
                nouveau = self._secteur(c, nouveau)
            c.execute("UPDATE clients SET secteur=? WHERE secteur=?", (nouveau, ancien))
        return nouveau

    def supprimer_client(self, client_id):
        self.sauvegarde_auto("avant-suppression")
        with self.cx() as c:
            c.execute("DELETE FROM clients WHERE id=?", (client_id,))

    def fusionner(self, garder, absorber):
        """Ajoute l'historique de « absorber » à « garder » ; la même année, les montants s'additionnent."""
        if garder == absorber:
            raise Erreur("Choisissez deux clients différents.")
        self.sauvegarde_auto("avant-fusion")
        with self.cx() as c:
            a = c.execute("SELECT * FROM clients WHERE id=?", (garder,)).fetchone()
            b = c.execute("SELECT * FROM clients WHERE id=?", (absorber,)).fetchone()
            if not a or not b:
                raise Erreur("Ce client n'existe plus.")
            for d in c.execute("SELECT * FROM dons WHERE client_id=?", (absorber,)).fetchall():
                e = c.execute("SELECT * FROM dons WHERE client_id=? AND annee=?", (garder, d["annee"])).fetchone()
                if not e:
                    c.execute("UPDATE dons SET client_id=? WHERE client_id=? AND annee=?", (garder, absorber, d["annee"]))
                    continue
                montants = [x for x in (e["montant"], d["montant"]) if x is not None]
                total = sum(montants) if montants else None
                statut = None if total else (e["statut"] or d["statut"])
                noms = " + ".join(dict.fromkeys(x for x in (e["libelle"], d["libelle"]) if x))
                c.execute("UPDATE dons SET montant=?, statut=?, libelle=? WHERE client_id=? AND annee=?",
                          (total, statut, noms, garder, d["annee"]))
            s = b if b["actif"] else a
            c.execute("UPDATE clients SET adresse=?, note=?, actif=?, statut=?, motif=?, depuis=? WHERE id=?",
                      (a["adresse"] or b["adresse"], " / ".join(x for x in (a["note"], b["note"]) if x),
                       s["actif"], s["statut"], s["motif"], s["depuis"], garder))
            c.execute("DELETE FROM clients WHERE id=?", (absorber,))

    def saison(self, annee):
        try:
            annee = int(annee)
        except (TypeError, ValueError):
            raise Erreur("Année incorrecte.")
        if not 2000 <= annee <= 2100:
            raise Erreur("Année incorrecte.")
        with self.cx() as c:
            c.execute("INSERT OR IGNORE INTO saisons VALUES(?)", (annee,))

    def frais(self, d):
        lib = str(d.get("libelle") or "").strip()
        m = nombre(d.get("montant"), negatif=True)
        if not lib or m is None:
            raise Erreur("Il faut un libellé et un montant.")
        with self.cx() as c:
            if d.get("id"):
                c.execute("UPDATE frais SET libelle=?, montant=? WHERE id=?", (lib, m, d["id"]))
            else:
                c.execute("INSERT INTO frais(annee,libelle,montant) VALUES(?,?,?)", (d["annee"], lib, m))

    def supprimer_frais(self, frais_id):
        with self.cx() as c:
            c.execute("DELETE FROM frais WHERE id=?", (frais_id,))

    # ---------- import / sauvegarde / export
    def importer(self, chemin):
        """Remplace tout le contenu par celui du classeur Excel."""
        try:
            r = lire_classeur(chemin)
        except ValueError as e:
            raise Erreur(str(e))
        except Exception as e:
            raise Erreur(f"Impossible de lire ce fichier Excel ({e}).")
        self.sauvegarde_auto("avant-import")
        derniere = max(r["annees"])
        with self.cx() as c:
            for t in ("dons", "frais", "clients", "saisons"):
                c.execute(f"DELETE FROM {t}")
            c.executemany("INSERT INTO saisons VALUES(?)", [(a,) for a in sorted(r["annees"])])
            for a, v in sorted(r["annees"].items()):
                c.executemany("INSERT INTO frais(annee,libelle,montant) VALUES(?,?,?)", [(a, l, m) for l, m in v["frais"]])
            for cl in r["clients"]:
                i = c.execute("INSERT INTO clients(nom,secteur,actif,statut) VALUES(?,?,?,?)",
                              (cl["nom"], cl["secteur"], int(cl["actif"]), "actif" if cl["actif"] else "ancien")).lastrowid
                for a, d in cl["dons"].items():
                    m, s = d["montant"], None
                    if m is None:  # nom inscrit sans montant
                        m, s = (None, "repasser") if a == derniere else (0, None)
                    c.execute("INSERT INTO dons VALUES(?,?,?,?,?,NULL)", (i, a, m, s, d["libelle"]))
        return {"clients": len(r["clients"]), "annees": len(r["annees"]),
                "ecarts": [a for a, v in r["annees"].items()
                           if v["total_ecrit"] is not None and abs(v["total_ecrit"] - v["total"]) > 0.005]}

    def copier_vers(self, chemin):
        with self.verrou, closing(sqlite3.connect(self.fichier)) as src, closing(sqlite3.connect(chemin)) as dst:
            src.backup(dst)

    def sauvegarde_auto(self, motif=None):
        """Une copie par jour (30 gardées), ou une copie datée avant une opération importante."""
        with self.cx() as c:
            if not c.execute("SELECT 1 FROM clients LIMIT 1").fetchone():
                return
        d = self.dossier / "Sauvegardes"
        d.mkdir(exist_ok=True)
        if motif:
            self.copier_vers(d / f"etrennes-{datetime.now():%Y-%m-%d-%H%M%S}-{motif}.db")
        else:
            f = d / f"etrennes-{date.today():%Y-%m-%d}.db"
            if not f.exists():
                self.copier_vers(f)
        for modele in ("etrennes-????-??-??.db", "etrennes-*-avant-*.db"):
            for vieux in sorted(d.glob(modele))[:-30]:
                vieux.unlink()

    def restaurer(self, chemin):
        try:
            with closing(sqlite3.connect(f"file:{Path(chemin).as_posix()}?mode=ro", uri=True)) as src:
                noms = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if not TABLES <= noms:
                    raise Erreur("Ce fichier n'est pas une sauvegarde de PipouMoney.")
                self.sauvegarde_auto("avant-restauration")
                with self.verrou, closing(sqlite3.connect(self.fichier)) as dst:
                    src.backup(dst)
            self.mettre_a_niveau()
        except sqlite3.Error:
            raise Erreur("Ce fichier n'est pas une sauvegarde de PipouMoney.")

    def exporter_excel(self, chemin):
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        from openpyxl.utils import get_column_letter
        gras, fond = Font(bold=True), PatternFill("solid", fgColor="FFE9A8")
        e = self.etat()
        annees = [s["annee"] for s in e["saisons"]]

        def texte(v):  # un nom commençant par « = » ne doit pas devenir une formule
            return "'" + v if v[:1] in "=+@" else v

        def entete(ws, titres, largeurs):
            ws.append(titres)
            for c in ws[1]:
                c.font, c.fill = gras, fond
            for i, l in enumerate(largeurs, 1):
                ws.column_dimensions[get_column_letter(i)].width = l
            ws.freeze_panes = "A2"

        wb = Workbook()
        ws = wb.active
        ws.title = "Comparatif"
        entete(ws, ["Client", "Secteur", "Statut"] + annees, [30, 14, 26] + [9] * len(annees))
        libelles = {"actif": "Sur ma tournée", "ancien": "Radin", "hors": "Hors tournée"}
        for cl in e["clients"]:
            detail = " ".join(str(x) for x in (cl["motif"], f"({cl['depuis']})" if cl["depuis"] else "") if x)
            ws.append([texte(cl["nom"]), texte(cl["secteur"]), libelles[cl["statut"]] + (f" : {detail}" if detail else "")] + [cl["dons"].get(a, {}).get("m") for a in annees])
        n = ws.max_row
        ws.append(["TOTAL", "", ""] + [f"=SUM({get_column_letter(i)}2:{get_column_letter(i)}{max(n, 2)})" for i in range(4, 4 + len(annees))])
        for c in ws[ws.max_row]:
            c.font = gras
        for s in reversed(e["saisons"]):
            a = s["annee"]
            ws = wb.create_sheet(str(a))
            entete(ws, ["Secteur", "Client", "Montant", "Statut"], [14, 30, 11, 12])
            for cl in e["clients"]:
                d = cl["dons"].get(a)
                if d:
                    ws.append([texte(cl["secteur"]), texte(cl["nom"]), d["m"], d["s"]])
            fin = ws.max_row
            ws.append([None, "TOTAL", f"=SUM(C2:C{max(fin, 2)})"])
            t = ws.max_row
            for f in s["frais"]:
                ws.append([None, texte(f["libelle"]), -f["montant"]])
            ws.append([None, "NET", f"=SUM(C{t}:C{ws.max_row})"])
            for i in (t, ws.max_row):
                for c in ws[i]:
                    c.font = gras
        try:
            wb.save(chemin)
        except PermissionError:
            raise Erreur("Ce fichier est ouvert dans Excel. Fermez-le puis recommencez.")


class _Connexion:
    def __init__(self, fichier, verrou):
        self.fichier, self.verrou = fichier, verrou

    def __enter__(self):
        self.verrou.acquire()
        try:
            self.c = sqlite3.connect(self.fichier, timeout=10)
            self.c.row_factory = sqlite3.Row
            self.c.execute("PRAGMA foreign_keys=ON")
        except BaseException:
            self.verrou.release()
            raise
        return self.c

    def __exit__(self, typ, *_):
        try:
            if typ:
                self.c.rollback()
            else:
                self.c.commit()
        finally:
            self.c.close()
            self.verrou.release()
