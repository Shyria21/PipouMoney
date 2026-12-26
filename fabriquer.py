"""Fabrique dist\\PipouMoney.exe (ou dans le dossier donné). Lancé par fabriquer.ps1."""
import sys
from pathlib import Path

import PyInstaller.__main__

R = Path(__file__).parent
sys.path.insert(0, str(R / "app"))
from version import VERSION

travail = R / "build"
travail.mkdir(exist_ok=True)
v = tuple(map(int, VERSION.split("."))) + (0,)
champs = {"CompanyName": "Shyria", "ProductName": "PipouMoney", "FileDescription": "PipouMoney", "ProductVersion": VERSION,
          "FileVersion": VERSION, "OriginalFilename": "PipouMoney.exe"}
(travail / "infos.txt").write_text(f"""VSVersionInfo(ffi=FixedFileInfo(filevers={v}, prodvers={v}),
kids=[StringFileInfo([StringTable("040c04b0", [{", ".join(f"StringStruct({k!r}, {x!r})" for k, x in champs.items())}])]),
VarFileInfo([VarStruct("Translation", [1036, 1200])])])""", encoding="utf-8")
PyInstaller.__main__.run([
    "--noconfirm", "--onefile", "--windowed", "--name", "PipouMoney", "--icon", str(R / "app/icone.ico"),
    "--version-file", str(travail / "infos.txt"), "--paths", str(R / "app"),
    *(x for f in ("app/ui.html", "app/installation.html", "app/icone.ico", "NOUVEAUTES.md") for x in ("--add-data", f"{R / f};.")),
    "--distpath", sys.argv[1] if len(sys.argv) > 1 else str(R / "dist"), "--workpath", str(travail), "--specpath", str(travail),
    str(R / "app/etrennes.py")])
