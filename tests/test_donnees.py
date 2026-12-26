"""Tests : python -m unittest discover tests   (EXCEL=chemin du classeur, avec tests/prive.json, pour tester l'import réel)"""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "app"))
import openpyxl
from donnees import Donnees, Erreur
from etrennes import Api


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.d = Donnees(self.dir / "données")
        self.addCleanup(self.tmp.cleanup)

    def cl(self, i):
        return next(c for c in self.d.etat()["clients"] if c["id"] == i)


class Simple(Base):
    def setUp(self):
        super().setUp()
        self.d.saison(2026)
        self.d.saison(2027)
        self.a = self.d.client({"nom": " DUPONT  Jean ", "secteur": "Nord"})
        self.b = self.d.client({"nom": "DUPONT", "secteur": "Nord", "note": "chien"})

    def test_saisie(self):
        self.d.saisir(self.a, 2027, "12,50")
        self.assertEqual(self.cl(self.a)["dons"][2027]["m"], 12.5)
        self.assertEqual(self.cl(self.a)["nom"], "DUPONT Jean")
        self.d.saisir(self.a, 2027, None, "absent")
        self.assertEqual(self.cl(self.a)["dons"][2027]["s"], "absent")
        self.d.saisir(self.a, 2027, "")
        self.assertEqual(self.cl(self.a)["dons"], {})
        for faux in ("abc", "-5", "nan", "inf", "1e9"):
            with self.assertRaises(Erreur, msg=faux):
                self.d.saisir(self.a, 2027, faux)

    def test_fusion(self):
        self.d.saisir(self.a, 2027, 10)
        self.d.saisir(self.b, 2027, 6)
        self.d.saisir(self.b, 2026, 20)
        self.d.fusionner(self.a, self.b)
        c = self.cl(self.a)
        self.assertEqual({a: x["m"] for a, x in c["dons"].items()}, {2026: 20, 2027: 16})
        self.assertEqual(c["note"], "chien")
        self.assertEqual(len(self.d.etat()["clients"]), 1)

    def test_sauvegarde_restauration(self):
        self.d.saisir(self.a, 2027, 10)
        self.d.copier_vers(self.dir / "s.db")
        self.d.supprimer_client(self.a)
        self.d.restaurer(self.dir / "s.db")
        self.assertEqual(self.cl(self.a)["dons"][2027]["m"], 10)
        (self.dir / "faux.db").write_text("bonjour")
        with self.assertRaises(Erreur):
            self.d.restaurer(self.dir / "faux.db")
        self.assertEqual(len(self.d.etat()["clients"]), 2)

    def test_statuts(self):
        self.d.client({"id": self.a, "statut": "hors", "motif": "Déménagé", "depuis": 2027})
        c = self.cl(self.a)
        self.assertEqual((c["nom"], c["secteur"], c["actif"], c["statut"], c["motif"], c["depuis"]),
                         ("DUPONT Jean", "Nord", False, "hors", "Déménagé", 2027))
        self.d.client({"id": self.a, "note": "x"})
        self.assertEqual(self.cl(self.a)["statut"], "hors")
        self.d.client({"id": self.a, "statut": "actif"})
        c = self.cl(self.a)
        self.assertEqual((c["actif"], c["motif"], c["depuis"]), (True, "", None))
        with self.assertRaises(Erreur):
            self.d.client({"id": self.a, "statut": "zzz"})
        self.d.exporter_excel(self.dir / "x.xlsx")

    def test_secteurs(self):
        self.d.client({"id": self.b, "secteur": " nord "})
        self.assertEqual(self.cl(self.b)["secteur"], "Nord")
        self.assertEqual(self.d.deplacer([self.a], "Sud"), "Sud")
        self.assertEqual((self.cl(self.a)["secteur"], self.cl(self.b)["secteur"]), ("Sud", "Nord"))
        self.assertEqual(self.d.renommer_secteur("Sud", "SUD"), "SUD")
        self.assertEqual(self.d.renommer_secteur("SUD", "nord"), "Nord")
        self.assertEqual(self.cl(self.a)["secteur"], "Nord")
        with self.assertRaises(Erreur):
            self.d.renommer_secteur("Nord", " ")

    def ancienne_base(self, chemin):
        with closing(sqlite3.connect(chemin)) as c:
            c.executescript("""CREATE TABLE clients(id INTEGER PRIMARY KEY, nom TEXT NOT NULL, secteur TEXT NOT NULL DEFAULT 'Autre',
              adresse TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', actif INTEGER NOT NULL DEFAULT 1);
              CREATE TABLE saisons(annee INTEGER PRIMARY KEY);
              CREATE TABLE dons(client_id INTEGER, annee INTEGER, montant REAL, statut TEXT, libelle TEXT, modifie TEXT, PRIMARY KEY(client_id, annee));
              CREATE TABLE frais(id INTEGER PRIMARY KEY, annee INTEGER, libelle TEXT, montant REAL);
              INSERT INTO clients(nom,actif) VALUES('A',1),('B',0); INSERT INTO saisons VALUES(2027); INSERT INTO dons VALUES(2,2027,10,NULL,'B',NULL);""")

    def test_mise_a_niveau(self):
        (self.dir / "v1").mkdir()
        self.ancienne_base(self.dir / "v1" / "etrennes.db")
        for _ in range(2):  # la deuxième ouverture ne change rien
            v1 = Donnees(self.dir / "v1")
            self.assertEqual([(c["nom"], c["statut"]) for c in v1.etat()["clients"]], [("A", "actif"), ("B", "ancien")])
        self.assertEqual(v1.etat()["clients"][1]["dons"][2027]["m"], 10)
        self.assertEqual(len(list((self.dir / "v1" / "Sauvegardes").glob("*avant-mise-a-jour*"))), 1)
        self.ancienne_base(self.dir / "vieille.db")
        self.d.restaurer(self.dir / "vieille.db")
        self.assertEqual([c["statut"] for c in self.d.etat()["clients"]], ["actif", "ancien"])

    def test_emplacement(self):
        from etrennes import emplacement
        docs = self.dir / "docs"
        docs.mkdir()
        self.assertEqual(emplacement(docs), docs / "PipouMoney")  # premier lancement
        (docs / "Mes Etrennes" / "Sauvegardes").mkdir(parents=True)
        (docs / "Mes Etrennes" / "etrennes.db").write_bytes(b"x")
        (docs / "PipouMoney").mkdir()
        self.assertEqual(emplacement(docs), docs / "Mes Etrennes")  # renommage impossible : rien n'est perdu
        (docs / "PipouMoney").rmdir()
        self.assertEqual(emplacement(docs), docs / "PipouMoney")
        self.assertEqual((docs / "PipouMoney" / "etrennes.db").read_bytes(), b"x")
        self.assertTrue((docs / "PipouMoney" / "Sauvegardes").is_dir())
        self.assertFalse((docs / "Mes Etrennes").exists())
        self.assertEqual(emplacement(docs), docs / "PipouMoney")

    def test_api(self):
        api = Api(self.d)
        self.assertFalse(api.appel("client", {"nom": " "})["ok"])
        self.assertFalse(api.appel("nimporte")["ok"])
        r = api.appel("frais", {"annee": 2027, "libelle": "Calendriers", "montant": "261"})
        self.assertEqual(r["etat"]["saisons"][1]["frais"][0]["montant"], 261)

    def test_import_invalide_garde_les_donnees(self):
        openpyxl.Workbook().save(self.dir / "vide.xlsx")
        with self.assertRaises(Erreur):
            self.d.importer(self.dir / "vide.xlsx")
        self.assertEqual(len(self.d.etat()["clients"]), 2)


@unittest.skipUnless(os.environ.get("EXCEL"), "EXCEL non défini")
class ImportReel(Base):
    def test_import_puis_export(self):
        # totaux attendus : fichier personnel, jamais mis en ligne ({"tot": {année: €}, "net": {année: €}})
        prive = json.loads((Path(__file__).parent / "prive.json").read_text(encoding="utf-8"))
        attendu = {k: {int(a): m for a, m in v.items()} for k, v in prive.items()}
        r = self.d.importer(os.environ["EXCEL"])
        self.assertEqual(r["ecarts"], [])
        e = self.d.etat()
        tot = {s["annee"]: round(sum(c["dons"].get(s["annee"], {}).get("m") or 0 for c in e["clients"]), 2) for s in e["saisons"]}
        self.assertEqual(tot, attendu["tot"])
        net = {s["annee"]: round(tot[s["annee"]] - sum(f["montant"] for f in s["frais"]), 2) for s in e["saisons"]}
        self.assertEqual(net, attendu["net"])
        self.d.exporter_excel(self.dir / "x.xlsx")
        ws = openpyxl.load_workbook(self.dir / "x.xlsx")["2027"]
        self.assertEqual(sum(l[2] for l in ws.iter_rows(min_row=2, values_only=True) if l[0] and l[2]), attendu["tot"][2027])


if __name__ == "__main__":
    unittest.main()
