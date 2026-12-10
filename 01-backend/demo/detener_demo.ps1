# Detiene el servidor PostgreSQL del demo (los datos quedan en demo\pgdata para la próxima vez).
# Para empezar de cero, detenlo y borra la carpeta demo\pgdata.
$pg = Get-ChildItem 'C:\Program Files\PostgreSQL' -Directory -ErrorAction SilentlyContinue |
      Sort-Object { [int]$_.Name } -Descending | Select-Object -First 1
& (Join-Path $pg.FullName 'bin\pg_ctl.exe') -D (Join-Path $PSScriptRoot 'pgdata') stop
