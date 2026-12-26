"""PipouMoney : suivi des étrennes de calendriers. Point d'entrée de l'application Windows."""
import ctypes
import json
import os
import re
import sys
import threading
import time
import traceback
import webbrowser
from datetime import date
from pathlib import Path

import installation
import maj
from donnees import Donnees, Erreur
from version import VERSION

NOM = "PipouMoney"
DESIGN = "neon"  # celui de base
CREATEUR = "https://discord.com/users/199703695351480320"


def dossier_donnees():
    if os.environ.get("ETRENNES_DOSSIER"):
        return Path(os.environ["ETRENNES_DOSSIER"])
    if installation.ESSAI:
        return emplacement(Path(installation.ESSAI) / "Documents")
    tampon = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, tampon)  # Documents
    return emplacement(Path(tampon.value or Path.home() / "Documents"))


def emplacement(documents):
    """Dossier des données. Celui de l'ancien nom du logiciel est renommé, ou gardé tel quel si c'est impossible."""
    nouveau, ancien = documents / "PipouMoney", documents / "Mes Etrennes"
    if not (nouveau / "etrennes.db").exists() and (ancien / "etrennes.db").exists():
        try:
            ancien.rename(nouveau)
        except OSError:
            return ancien
    return nouveau


class Api:
    """Fonctions appelées par l'interface. Réponse : {ok, etat|erreur|info}."""

    def __init__(self, donnees):
        self._d = donnees
        self._fenetre = None
        self._note = ""  # résultat d'une mise à jour, à dire une fois
        self._maj = maj.MiseAJour(VERSION, installation.dossier_maj())
        self._progres = {"etape": "", "pct": 0, "erreur": ""}
        self._travail = threading.Lock()

    def appel(self, action, args=None):
        try:
            if action not in self._actions:
                raise Erreur("Action inconnue.")
            info = self._actions[action](self, **(args or {}))
            return {"ok": True, "info": info, "etat": None if action in self._sans_etat else self._d.etat()}
        except Erreur as e:
            return {"ok": False, "erreur": str(e)}
        except Exception as e:
            traceback.print_exc()
            return {"ok": False, "erreur": f"Problème inattendu : {e}"}

    def _choisir(self, enregistrer, nom="", types=()):
        import webview
        r = self._fenetre.create_file_dialog(
            webview.FileDialog.SAVE if enregistrer else webview.FileDialog.OPEN,
            save_filename=nom, file_types=types)
        if not r:
            return None
        return r if isinstance(r, str) else r[0]

    def _importer(self, chemin=None):
        chemin = chemin or self._choisir(False, types=("Classeur Excel (*.xlsx;*.xlsm)",))
        return self._d.importer(chemin) if chemin else None

    def _exporter(self, chemin=None):
        chemin = chemin or self._choisir(True, f"Etrennes {date.today():%Y-%m-%d}.xlsx", ("Classeur Excel (*.xlsx)",))
        if chemin:
            self._d.exporter_excel(chemin)
        return chemin

    def _sauver(self, chemin=None):
        chemin = chemin or self._choisir(True, f"Sauvegarde etrennes {date.today():%Y-%m-%d}.db", ("Sauvegarde (*.db)",))
        if chemin:
            if Path(chemin).resolve() == self._d.fichier.resolve():
                raise Erreur("Choisissez un autre emplacement, par exemple votre clé USB.")
            try:
                self._d.copier_vers(chemin)
            except Exception:
                raise Erreur("Impossible d'écrire à cet endroit.")
        return chemin

    def _restaurer(self, chemin=None):
        chemin = chemin or self._choisir(False, types=("Sauvegarde (*.db)",))
        if chemin:
            self._d.restaurer(chemin)
        return chemin

    # ---------- versions
    @property
    def _reglages(self):
        return self._d.dossier / "reglages.json"

    def _reglage(self, cle, defaut, valeur=None):
        """Lit un réglage, ou le change si une valeur est donnée."""
        try:
            r = json.loads(self._reglages.read_text(encoding="utf-8"))
            r = r if isinstance(r, dict) else {}
        except (OSError, ValueError):
            r = {}
        if valeur is not None:
            r[cle] = valeur
            try:
                self._reglages.write_text(json.dumps(r), encoding="utf-8")
            except OSError:
                raise Erreur("Le réglage n'a pas pu être enregistré.")
        return r.get(cle, defaut)

    def _auto(self, valeur=None):
        """Recherche automatique des nouvelles versions."""
        return bool(self._reglage("maj_auto", True, None if valeur is None else bool(valeur)))

    def _design(self, valeur=None):
        if valeur is not None and valeur not in list(designs()):
            raise Erreur("Design inconnu.")
        d = self._reglage("design", DESIGN, valeur)
        return d if d in list(designs()) else DESIGN

    def _version(self):
        note, self._note = self._note, ""
        return {"version": VERSION, "auto": self._auto(), "installe": installation.est_installe(), "note": note,
                "notes": maj.nouveautes(ressource("NOUVEAUTES.md"))}

    def _chercher(self):
        try:
            v = self._maj.chercher()
        except Exception as e:
            print("Recherche de version :", e)
            raise Erreur("GitHub ne répond pas. Vérifiez votre connexion Internet, puis réessayez.")
        return v and {k: v[k] for k in ("version", "notes", "date", "mo")}

    def _installer_maj(self):
        """Sauvegarde, télécharge, vérifie, puis laisse la nouvelle version prendre la place de celle-ci."""
        if not installation.est_installe():
            webbrowser.open(maj.PAGE)  # sans installation, l'utilisateur range son fichier lui-même
            return "page"
        if not self._maj.dispo:
            raise Erreur("Aucune mise à jour.")
        if self._travail.acquire(blocking=False):
            self._progres = {"etape": "sauvegarde", "pct": 0, "erreur": ""}
            threading.Thread(target=self._mettre_a_jour, daemon=True).start()
        return "encours"

    def _mettre_a_jour(self):
        p = self._progres
        try:
            self._d.sauvegarde_auto("avant-mise-a-jour")
            p["etape"] = "telechargement"
            fichier = self._maj.telecharger(lambda pct: p.update(pct=pct))
            p["etape"] = "installation"
            if not installation.lancer(fichier, "--install", "--quiet", "--ouvrir"):
                raise RuntimeError("lancement impossible")
            self._fermer()
        except maj.FichierAbime:
            p["erreur"] = "Le fichier téléchargé est abîmé."
        except Exception as e:
            print("Mise à jour :", e)
            p["erreur"] = "Vérifiez votre connexion Internet et la place sur votre disque." if isinstance(e, OSError) else "Le nouveau programme n'a pas pu démarrer."
        finally:
            self._travail.release()

    def _fermer(self):
        """Enregistre la saisie en cours, puis ferme la fenêtre."""
        f = self._fenetre
        try:
            f.evaluate_js("(async()=>{for(const g of [...enAttente])await g();window.fini=1})();0")
            for _ in range(20):
                if f.evaluate_js("window.fini||0"):
                    break
                time.sleep(0.1)
        except Exception:
            pass
        f.destroy()

    def _montrer(self):
        u, h = ctypes.windll.user32, ctypes.c_void_p(self._fenetre.native.Handle.ToInt64())
        if u.IsIconic(h):
            u.ShowWindow(h, 9)
        u.SetForegroundWindow(h)

    _sans_etat = {"saisir", "version", "discord", "design", "maj_auto", "maj_chercher", "maj_installer", "maj_progres"}
    _actions = {
        "discord": lambda s: webbrowser.open(CREATEUR) and None,
        "design": lambda s, valeur: s._design(valeur),
        "version": _version, "maj_auto": lambda s, valeur: s._auto(valeur), "maj_chercher": _chercher,
        "maj_installer": _installer_maj, "maj_progres": lambda s: dict(s._progres),
        "etat": lambda s: None,
        "saisir": lambda s, **a: s._d.saisir(**a),
        "client": lambda s, **a: s._d.client(a),
        "supprimer_client": lambda s, id: s._d.supprimer_client(id),
        "fusionner": lambda s, **a: s._d.fusionner(**a),
        "deplacer": lambda s, **a: s._d.deplacer(**a),
        "renommer_secteur": lambda s, **a: s._d.renommer_secteur(**a),
        "saison": lambda s, annee: s._d.saison(annee),
        "frais": lambda s, **a: s._d.frais(a),
        "supprimer_frais": lambda s, id: s._d.supprimer_frais(id),
        "importer": _importer, "exporter": _exporter, "sauver": _sauver, "restaurer": _restaurer,
    }


def ressource(nom):
    """Fichier livré avec le logiciel (rangé à côté du code, ou à la racine du projet pour NOUVEAUTES.md)."""
    ici = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    f = ici / nom
    return (f if f.exists() else ici.parent / nom).read_text(encoding="utf-8")


def designs():
    """{nom: couleur de fond}, d'après les styles de l'interface."""
    return {n: f for n, f in re.findall(r'^\[data-design="(\w+)"\]\{.*?--bg:(.*?);', ressource("ui.html"), re.M)}


def page(design=DESIGN):
    return ressource("ui.html").replace(f'data-design="{DESIGN}">', f'data-design="{design}">', 1)


class Accueil:
    """Fenêtre du premier lancement : installer, ou mettre à jour la version installée."""

    def __init__(self, installee):
        self._fenetre, self._choix, self._occupe = None, "fermer", False
        self._textes = {"maj": installee is not None, "de": ".".join(map(str, installee or ())), "a": VERSION}

    def textes(self):
        return self._textes

    def installer(self):
        self._occupe = True
        try:
            erreur = installation.installer()
        except Exception as e:
            traceback.print_exc()
            erreur = f"Problème inattendu : {e}"
        self._occupe = False
        if not erreur:
            self._finir("fait")
        return erreur

    def plus_tard(self):
        self._finir("plus tard")

    def _finir(self, choix):
        self._choix = choix
        threading.Timer(0.1, self._fenetre.destroy).start()  # laisse d'abord la page recevoir sa réponse

    def ouvrir(self, cache=False):
        import webview
        self._fenetre = webview.create_window("Installer PipouMoney", html=ressource("installation.html"), js_api=self, width=480, height=580,
                                              resizable=False, background_color="#090b14", hidden=cache)
        self._fenetre.events.closing += lambda: not self._occupe  # pas de fermeture en pleine copie
        webview.start(gui="edgechromium")
        return self._choix


def principal(d):
    import webview
    api = Api(d)
    api._note = "faite" if "--maj-faite" in sys.argv else "ratee" if "--maj-ratee" in sys.argv else ""
    design = api._design()
    fond = designs()[design]  # couleur montrée le temps que la page s'affiche
    api._fenetre = webview.create_window(NOM, html=page(design), js_api=api, width=1280, height=820, min_size=(960, 620),
                                         background_color=fond if re.fullmatch("#[0-9a-f]{6}", fond) else "#ffffff", text_select=True)

    def en_fond():
        for nom, action in ((installation.QUITTER, api._fermer), (installation.MONTRER, api._montrer)):
            threading.Thread(target=installation.ecouter, args=(nom, action), daemon=True).start()
        installation.ranger()

    webview.start(en_fond, gui="edgechromium")


def main(args):
    silence = "--quiet" in args
    if "--uninstall" in args:
        return installation.desinstaller(silence)
    if "--install" in args and silence:
        erreur = installation.installer()
        # Mise à jour demandée depuis le logiciel : il est rouvert, même si elle a échoué.
        if "--ouvrir" in args:
            installation.lancer(installation.exe_installe(), "--maj-ratee" if erreur else "--maj-faite")
        return 1 if erreur else 0
    if getattr(sys, "frozen", False) and not installation.est_installe() and "--portable" not in args and not os.environ.get("ETRENNES_DOSSIER"):
        la = installation.version_installee()
        if la is None or la < installation.numero(VERSION):
            choix = Accueil(la).ouvrir()
            if choix == "fermer":
                return 0
            if choix == "plus tard" and la is None:
                return 0 if installation.lancer(sys.executable, "--portable") else 1
        return 0 if installation.lancer(installation.exe_installe()) else 1
    if not installation.premier():
        return 0  # déjà ouvert : l'autre fenêtre passe devant
    try:
        d = Donnees(dossier_donnees())
        d.sauvegarde_auto()
    except Exception as e:
        ctypes.windll.user32.MessageBoxW(None, f"Impossible d'ouvrir les données :\n{e}", NOM, 0x10)
        return 1
    principal(d)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
