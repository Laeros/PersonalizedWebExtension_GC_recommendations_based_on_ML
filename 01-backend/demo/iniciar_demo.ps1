# Inicia el demo ejecutable de la ruta por temas (Windows, PowerShell).
#
# 1. Crea (solo la primera vez) un servidor PostgreSQL propio del demo en demo\pgdata, puerto 5433,
#    que solo escucha en localhost. No toca tu PostgreSQL ni pide credenciales.
# 2. Carga el contenido generado (demo\semilla) y arranca el backend en http://localhost:8000.
# 3. Después: carga 02-extension-frontend\dist-demo en chrome://extensions (modo desarrollador, "Cargar descomprimida")
#    y abre http://localhost:8000/demo-classroom/
#
# Uso (desde 01-backend):  powershell -ExecutionPolicy Bypass -File demo\iniciar_demo.ps1
$ErrorActionPreference = 'Stop'
$demo = $PSScriptRoot
$backend = Split-Path $demo -Parent
$puerto = 5433

$pg = Get-ChildItem 'C:\Program Files\PostgreSQL' -Directory -ErrorAction SilentlyContinue |
      Sort-Object { [int]$_.Name } -Descending | Select-Object -First 1
if (-not $pg) { throw 'No se encontró PostgreSQL en C:\Program Files\PostgreSQL. Instálalo (versión 15 o superior).' }
$bin = Join-Path $pg.FullName 'bin'
$datos = Join-Path $demo 'pgdata'

if (-not (Test-Path (Join-Path $datos 'PG_VERSION'))) {
    Write-Host 'Creando el servidor PostgreSQL del demo (solo la primera vez)...'
    & "$bin\initdb.exe" -D $datos -U demo -A trust -E UTF8 --locale=C | Out-Null
}
& "$bin\pg_ctl.exe" -D $datos status *> $null
if ($LASTEXITCODE -ne 0) {
    # PostgreSQL arranca en su propia consola oculta: si heredara esta y se cerrara, sus procesos hijos
    # fallarían al iniciar (0xC0000142). Se espera solo a pg_ctl, no al servidor.
    $arranque = Start-Process -FilePath "$bin\pg_ctl.exe" -WindowStyle Hidden -PassThru -ArgumentList @(
        '-D', "`"$datos`"", '-l', "`"$(Join-Path $demo 'postgres.log')`"",
        '-o', "`"-p $puerto -c listen_addresses=localhost`"", '-w', 'start')
    $arranque.WaitForExit()
}
& "$bin\psql.exe" -h localhost -p $puerto -U demo -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='ruta_demo'" | Set-Variable existe
if ($existe -ne '1') { & "$bin\createdb.exe" -h localhost -p $puerto -U demo ruta_demo }

# Sal del seudonimizador propia del demo (se genera una vez y no sale de esta carpeta).
$salArchivo = Join-Path $demo '.sal_demo'
if (-not (Test-Path $salArchivo)) {
    -join ((1..32) | ForEach-Object { '{0:x2}' -f (Get-Random -Maximum 256) }) | Set-Content -NoNewline -Encoding ascii $salArchivo
}
$env:SECRET_SALT = (Get-Content $salArchivo -Raw).Trim()
$env:DATABASE_URL = "postgresql+asyncpg://demo@localhost:$puerto/ruta_demo"
$env:ENVIRONMENT = 'development'

Set-Location $backend
$python = Join-Path $backend '.venv\Scripts\python.exe'
& $python -m scripts.cargar_semilla_demo
Write-Host ''
Write-Host 'Backend en http://localhost:8000  (Ctrl+C para detenerlo)'
Write-Host 'Maqueta de Classroom: http://localhost:8000/demo-classroom/'
Write-Host 'Extension: chrome://extensions -> Modo desarrollador -> Cargar descomprimida -> 02-extension-frontend\dist-demo'
& $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
