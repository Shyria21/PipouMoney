# Fabrique "dist\PipouMoney.exe"
Set-Location $PSScriptRoot
if (-not (Test-Path .venv)) { python -m venv .venv; .\.venv\Scripts\python.exe -m pip install -r requirements.txt }
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --onefile --windowed --name "PipouMoney" --icon app\icone.ico --add-data "app\ui.html;." --paths app app\etrennes.py
