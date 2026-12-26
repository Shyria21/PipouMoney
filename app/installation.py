"""PipouMoney est son propre installateur, sans droits administrateur.

Le programme va dans %LOCALAPPDATA%\\Programs\\PipouMoney. Les clients et les montants sont dans Documents\\PipouMoney :
rien ici ne les modifie, même la désinstallation.
"""
import ctypes
import hashlib
import os
import subprocess
import sys
import time
import winreg
from ctypes import wintypes as W
from pathlib import Path

from version import VERSION

NOM, EDITEUR = "PipouMoney", "Shyria"
# Essais : tout est placé dans ce dossier, et le registre dans une clé à part.
ESSAI = os.environ.get("PIPOUMONEY_ESSAI")

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
for _f, _r, _a in (("CreateMutexW", W.HANDLE, [W.LPVOID, W.BOOL, W.LPCWSTR]), ("OpenMutexW", W.HANDLE, [W.DWORD, W.BOOL, W.LPCWSTR]),
                   ("CreateEventW", W.HANDLE, [W.LPVOID, W.BOOL, W.BOOL, W.LPCWSTR]), ("OpenEventW", W.HANDLE, [W.DWORD, W.BOOL, W.LPCWSTR]),
                   ("SetEvent", W.BOOL, [W.HANDLE]), ("CloseHandle", W.BOOL, [W.HANDLE]),
                   ("WaitForSingleObject", W.DWORD, [W.HANDLE, W.DWORD]), ("SetDllDirectoryW", W.BOOL, [W.LPCWSTR])):
    getattr(k32, _f).restype, getattr(k32, _f).argtypes = _r, _a


def _place(csidl, nom):
    if ESSAI:
        return Path(ESSAI) / nom
    t = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, t) or not t.value:
        raise OSError("Dossier Windows introuvable : " + nom)
    return Path(t.value)


def dossier():
    return _place(0x1C, "Local") / "Programs" / NOM


def exe_installe():
    return dossier() / f"{NOM}.exe"


def dossier_maj():
    return dossier() / "MiseAJour"


def _raccourcis():
    return [_place(2, "Menu") / f"{NOM}.lnk", _place(0x10, "Bureau") / f"{NOM}.lnk"]


CLE = rf"Software\{NOM}Essai\Uninstall" if ESSAI else rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{NOM}"


def _meme(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def est_installe():
    return getattr(sys, "frozen", False) and _meme(sys.executable, exe_installe())


def numero(texte):
    """« 1.2.3 » -> (1, 2, 3), ou None."""
    p = str(texte).strip().split(".")
    return tuple(int(x) for x in p) if len(p) == 3 and all(x.isascii() and x.isdigit() and len(x) < 6 for x in p) else None


def version_de(exe):
    """Version d'un exe de PipouMoney, ou None pour un fichier absent, incomplet ou étranger."""
    v = ctypes.windll.version
    taille = v.GetFileVersionInfoSizeW(str(exe), None)
    if not taille:
        return None
    b = ctypes.create_string_buffer(taille)
    if not v.GetFileVersionInfoW(str(exe), 0, taille, b):
        return None

    def lire(champ):
        p, n = ctypes.c_void_p(), W.UINT()
        if not v.VerQueryValueW(b, f"\\StringFileInfo\\040c04b0\\{champ}", ctypes.byref(p), ctypes.byref(n)) or not n.value:
            return ""
        return ctypes.wstring_at(p.value)

    return numero(lire("ProductVersion")) if (lire("ProductName"), lire("CompanyName")) == (NOM, EDITEUR) else None


def version_installee():
    return version_de(exe_installe())


# ---------- installation
def installer():
    """Installe ou met à jour. None si tout va bien, sinon l'explication à afficher."""
    if est_installe():
        return None
    neuf = version_installee() is None
    if not fermer_ouvert():
        return "PipouMoney est encore ouvert. Fermez-le, puis réessayez."
    try:
        _poser()
    except OSError as e:
        return f"Copie impossible : {e.strerror or e}"
    icone = _icone()
    # En mise à jour, un raccourci supprimé par l'utilisateur n'est pas recréé.
    for lien in _raccourcis():
        if neuf or lien.exists():
            try:
                _raccourci(lien, icone)
            except OSError:
                pass
    try:
        _inscrire()
    except OSError:
        pass
    return None


def _poser():
    """Met ce fichier à la place du logiciel installé. En cas d'échec, l'ancien est remis."""
    cible, d = exe_installe(), dossier()
    d.mkdir(parents=True, exist_ok=True)
    neuf = d / f"{NOM}.nouveau.exe"
    # Copie du contenu seul : la marque « vient d'Internet » ne suit pas.
    neuf.write_bytes(Path(sys.executable).read_bytes())
    if version_de(neuf) is None:
        neuf.unlink()
        raise OSError("le fichier est incomplet, téléchargez-le à nouveau.")
    ancien = None
    if cible.exists():
        ancien = d / f"{NOM}.{time.time_ns()}.ancien.exe"
        cible.rename(ancien)
    try:
        neuf.rename(cible)
    except OSError:
        if ancien:
            ancien.rename(cible)
        raise
    if ancien:
        try:
            ancien.unlink()
        except OSError:
            pass  # encore ouvert : effacé au prochain démarrage


def _icone():
    """Windows garde en mémoire l'icône d'un exe remplacé : le nom de ce fichier change donc avec le logo."""
    try:
        b = (Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "icone.ico").read_bytes()
        f = dossier() / f"logo-{hashlib.sha256(b).hexdigest()[:8]}.ico"
        f.write_bytes(b)
        return f
    except OSError:
        return exe_installe()


def _inscrire():
    """Inscrit le logiciel dans Paramètres Windows, Applications installées."""
    exe = exe_installe()
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CLE) as k:
        for n, v in (("DisplayName", NOM), ("DisplayVersion", VERSION), ("Publisher", EDITEUR), ("DisplayIcon", str(exe)),
                     ("InstallLocation", str(dossier())), ("UninstallString", f'"{exe}" --uninstall'),
                     ("QuietUninstallString", f'"{exe}" --uninstall --quiet')):
            winreg.SetValueEx(k, n, 0, winreg.REG_SZ, v)
        for n, v in (("EstimatedSize", exe.stat().st_size // 1024), ("NoModify", 1), ("NoRepair", 1)):
            winreg.SetValueEx(k, n, 0, winreg.REG_DWORD, v)


# ---------- raccourcis (objet Windows IShellLink)
class _Lien:
    def __init__(self):
        self.ole = ctypes.OleDLL("ole32")
        try:
            self.ole.CoInitialize(None)
        except OSError:
            pass  # déjà fait, dans un autre mode
        self.lien, self.fichier = ctypes.c_void_p(), ctypes.c_void_p()
        self.ole.CoCreateInstance(self._id("{00021401-0000-0000-C000-000000000046}"), None, 1,
                                  self._id("{000214F9-0000-0000-C000-000000000046}"), ctypes.byref(self.lien))
        self._appel(self.lien, 0, [ctypes.c_void_p, ctypes.c_void_p],
                    self._id("{0000010B-0000-0000-C000-000000000046}"), ctypes.byref(self.fichier))

    def _id(self, texte):
        b = ctypes.create_string_buffer(16)
        self.ole.CLSIDFromString(ctypes.c_wchar_p(texte), b)
        return b

    def _appel(self, objet, rang, types, *args):
        table = ctypes.cast(objet, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *types)(table[rang])(objet, *args)

    def texte(self, rang, valeur):
        self._appel(self.lien, rang, [W.LPCWSTR], str(valeur))

    def icone(self, chemin):
        self._appel(self.lien, 17, [W.LPCWSTR, ctypes.c_int], str(chemin), 0)

    def ouvrir(self, chemin):
        self._appel(self.fichier, 5, [W.LPCWSTR, W.DWORD], str(chemin), 0)

    def cible(self):
        b = ctypes.create_unicode_buffer(1024)
        self._appel(self.lien, 3, [W.LPWSTR, ctypes.c_int, ctypes.c_void_p, W.DWORD], b, 1024, None, 0)
        return b.value

    def enregistrer(self, chemin):
        self._appel(self.fichier, 6, [W.LPCWSTR, W.BOOL], str(chemin), True)


def cible_raccourci(chemin):
    lien = _Lien()
    lien.ouvrir(chemin)
    return lien.cible()


def _raccourci(chemin, icone):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    # Un raccourci du même nom vers un autre programme n'est pas touché.
    if chemin.exists() and Path(cible_raccourci(chemin)).name.lower() != f"{NOM}.exe".lower():
        return
    lien = _Lien()
    lien.texte(20, exe_installe())
    lien.texte(9, dossier())
    lien.texte(7, "Suivre les étrennes de calendriers")
    lien.icone(icone)
    lien.enregistrer(chemin)
    ctypes.windll.shell32.SHChangeNotify(0x2000, 0x1005, ctypes.c_wchar_p(str(chemin)), None)


# ---------- lancement
def lancer(exe, *args):
    """Ouvre un autre exe de PipouMoney, sans lui transmettre les réglages internes de celui-ci."""
    k32.SetDllDirectoryW(None)
    env = {k: v for k, v in os.environ.items() if not k.startswith("_PYI")}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    try:
        subprocess.Popen([str(exe), *args], env=env, cwd=str(Path(exe).parent), close_fds=True)
        return True
    except OSError:
        return False


_SUFFIXE = ".essai" if ESSAI or os.environ.get("ETRENNES_DOSSIER") else ""
VERROU, QUITTER, MONTRER = (f"{NOM}.{x}{_SUFFIXE}" for x in ("instance", "quitter", "montrer"))
_gardes = []


def premier():
    """Vrai si PipouMoney n'est pas déjà ouvert. Sinon, l'autre est mis devant."""
    h = k32.CreateMutexW(None, False, VERROU)
    if ctypes.get_last_error() == 183:  # existe déjà
        k32.CloseHandle(h)
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
        _signaler(MONTRER)
        return False
    _gardes.append(h)
    return True


def ecouter(nom, action):
    """Appelle action à chaque signal (à lancer dans un fil à part)."""
    h = k32.CreateEventW(None, False, False, nom)
    while h and k32.WaitForSingleObject(h, 0xFFFFFFFF) == 0:
        action()


def _signaler(nom):
    h = k32.OpenEventW(2, False, nom)
    if h:
        k32.SetEvent(h)
        k32.CloseHandle(h)


def fermer_ouvert(secondes=15):
    """Demande au logiciel ouvert de se fermer. Faux s'il est toujours là."""
    fin = time.monotonic() + secondes
    while True:
        h = k32.OpenMutexW(0x00100000, False, VERROU)
        if not h:
            return True
        k32.CloseHandle(h)
        if time.monotonic() > fin:
            return False
        _signaler(QUITTER)
        time.sleep(0.3)


def ranger():
    """À chaque démarrage : efface les restes d'une mise à jour, dont le fichier finit peut-être de se fermer."""
    if not est_installe():
        return
    for _ in range(15):
        restes = [*dossier().glob(f"{NOM}.*.exe"), *dossier_maj().glob(f"{NOM}*")]
        for f in restes:
            try:
                f.unlink()
            except OSError:
                pass
        try:
            dossier_maj().rmdir()
        except OSError:
            pass
        if not any(f.exists() for f in restes):
            return
        time.sleep(1)


# ---------- désinstallation
def _message(texte, style):
    return ctypes.windll.user32.MessageBoxW(None, texte, NOM, style | 0x10000)


def desinstaller(silence):
    if not est_installe():
        return 1
    if not silence and _message("Désinstaller PipouMoney ?\n\nVos clients et vos montants sont gardés dans Documents\\PipouMoney.", 0x124) != 6:
        return 1
    if not fermer_ouvert():
        if not silence:
            _message("PipouMoney est encore ouvert. Fermez-le, puis recommencez.", 0x30)
        return 1
    for lien in _raccourcis():
        try:
            if lien.exists() and _meme(cible_raccourci(lien), exe_installe()):
                lien.unlink()
        except OSError:
            pass
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, CLE)
    except OSError:
        pass
    # Ce programme est encore ouvert : Windows efface nos fichiers juste après, puis les dossiers s'ils sont vides.
    systeme, d = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32", dossier()
    attendre = f'"{systeme / "ping.exe"}" -n 4 127.0.0.1 >nul'
    effacer = (f'del /f /q "{exe_installe()}" "{d / NOM}.*.exe" "{d}\\logo-*.ico" "{dossier_maj() / NOM}*"'
               f' & rd "{dossier_maj()}" & rd "{d}"')
    k32.SetDllDirectoryW(None)
    subprocess.Popen(f'"{systeme / "cmd.exe"}" /d /c "{attendre} & {effacer} & {attendre} & {effacer}"',
                     creationflags=0x08000000, cwd=str(systeme), close_fds=True)
    if not silence:
        _message("PipouMoney est désinstallé. Vos données sont toujours dans Documents\\PipouMoney.", 0x40)
    return 0
