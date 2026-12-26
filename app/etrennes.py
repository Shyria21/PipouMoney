"""PipouMoney : suivi des étrennes de calendriers. Point d'entrée de l'application Windows."""
import ctypes
import os
import sys
import traceback
from datetime import date
from pathlib import Path

from donnees import Donnees, Erreur

NOM = "PipouMoney"


def dossier_donnees():
    if os.environ.get("ETRENNES_DOSSIER"):
        return Path(os.environ["ETRENNES_DOSSIER"])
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

    def appel(self, action, args=None):
        try:
            if action not in self._actions:
                raise Erreur("Action inconnue.")
            info = self._actions[action](self, **(args or {}))
            return {"ok": True, "info": info, "etat": None if action == "saisir" else self._d.etat()}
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

    _actions = {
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


def page():
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    return (base / "ui.html").read_text(encoding="utf-8")


def main():
    import webview
    try:
        d = Donnees(dossier_donnees())
        d.sauvegarde_auto()
    except Exception as e:
        ctypes.windll.user32.MessageBoxW(None, f"Impossible d'ouvrir les données :\n{e}", NOM, 0x10)
        return
    api = Api(d)
    api._fenetre = webview.create_window(NOM, html=page(), js_api=api, width=1280, height=820,
                                         min_size=(960, 620), background_color="#fafbfc", text_select=True)
    webview.start(gui="edgechromium")


if __name__ == "__main__":
    main()
