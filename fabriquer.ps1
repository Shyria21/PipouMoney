# Prépare Python si besoin, puis fabrique "dist\PipouMoney.exe"
Set-Location $PSScriptRoot
if (-not (Test-Path .venv)) {
  python -m venv .venv
  .\.venv\Scripts\python.exe -m pip install -r requirements.txt
  if ($LASTEXITCODE -ne 0) { exit 1 }
}
.\.venv\Scripts\python.exe fabriquer.py
exit $LASTEXITCODE
