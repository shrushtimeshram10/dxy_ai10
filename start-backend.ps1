# Start backend (run this FIRST in Terminal 1)
Set-Location $PSScriptRoot\backend
if (-not (Test-Path .\venv\Scripts\uvicorn.exe)) {
    Write-Host "Creating venv and installing deps..."
    python -m venv venv
    .\venv\Scripts\pip install -r requirements.txt
}
Write-Host "Starting API on http://127.0.0.1:8000"
.\venv\Scripts\uvicorn main:app --host 127.0.0.1 --port 8000 --reload
