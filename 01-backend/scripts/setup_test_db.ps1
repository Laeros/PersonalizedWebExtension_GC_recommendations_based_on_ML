# Configura el acceso local de PostgreSQL para la suite de pruebas.
# Crea (o actualiza) el rol de pruebas con CREATEDB, crea la BD de pruebas
# y deja TEST_DATABASE_URL configurada para el usuario de Windows.
#
# Uso (desde 01-backend):  powershell -ExecutionPolicy Bypass -File scripts\setup_test_db.ps1
# Pedira la contrasena del superusuario "postgres" (la que se definio al instalar PostgreSQL).

$ErrorActionPreference = "Stop"

$PgBin    = "C:\Program Files\PostgreSQL\18\bin"
$PgHost   = "localhost"
$PgPort   = 5432
$TestUser = "elearning_test"
$TestPass = "elearning_test_2026"
$TestDb   = "elearning_telemetry_test"

$psql = Join-Path $PgBin "psql.exe"
if (-not (Test-Path $psql)) { throw "No se encontro psql en $PgBin" }

$secure = Read-Host "Contrasena del superusuario postgres" -AsSecureString
$env:PGPASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
    [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))

try {
    # 1) Rol de pruebas con permiso para crear bases de datos
    $roleSql = @"
DO `$`$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$TestUser') THEN
    CREATE ROLE $TestUser LOGIN CREATEDB PASSWORD '$TestPass';
  ELSE
    ALTER ROLE $TestUser WITH LOGIN CREATEDB PASSWORD '$TestPass';
  END IF;
END
`$`$;
"@
    & $psql -h $PgHost -p $PgPort -U postgres -d postgres -w -v ON_ERROR_STOP=1 -c $roleSql
    if ($LASTEXITCODE -ne 0) { throw "Fallo al crear/actualizar el rol $TestUser" }

    # 2) BD de pruebas propiedad del rol (asi puede crear/eliminar tablas)
    $exists = & $psql -h $PgHost -p $PgPort -U postgres -d postgres -w -tAc "SELECT 1 FROM pg_database WHERE datname = '$TestDb'"
    if ($exists -ne "1") {
        & $psql -h $PgHost -p $PgPort -U postgres -d postgres -w -v ON_ERROR_STOP=1 -c "CREATE DATABASE $TestDb OWNER $TestUser;"
    } else {
        & $psql -h $PgHost -p $PgPort -U postgres -d postgres -w -v ON_ERROR_STOP=1 -c "ALTER DATABASE $TestDb OWNER TO $TestUser;"
    }
    if ($LASTEXITCODE -ne 0) { throw "Fallo al crear/ajustar la BD $TestDb" }

    # Esquema public propiedad del rol (PostgreSQL 15+ restringe CREATE en public)
    & $psql -h $PgHost -p $PgPort -U postgres -d $TestDb -w -v ON_ERROR_STOP=1 -c "ALTER SCHEMA public OWNER TO $TestUser;"
    if ($LASTEXITCODE -ne 0) { throw "Fallo al ajustar el esquema public" }
}
finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
}

# 3) Verificacion con el propio rol de pruebas
$env:PGPASSWORD = $TestPass
& $psql -h $PgHost -p $PgPort -U $TestUser -d $TestDb -w -tAc "SELECT current_user, rolcreatedb FROM pg_roles WHERE rolname = current_user"
$ok = $LASTEXITCODE -eq 0
Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
if (-not $ok) { throw "El rol $TestUser no pudo conectarse a $TestDb" }

# 4) URL de pruebas (persistente para el usuario de Windows + sesion actual)
$url = "postgresql+asyncpg://${TestUser}:${TestPass}@${PgHost}:${PgPort}/${TestDb}"
[Environment]::SetEnvironmentVariable("TEST_DATABASE_URL", $url, "User")
[Environment]::SetEnvironmentVariable("E2E_DATABASE_URL",  $url, "User")
$env:TEST_DATABASE_URL = $url
$env:E2E_DATABASE_URL  = $url

Write-Host ""
Write-Host "Listo. TEST_DATABASE_URL = $url"
Write-Host "Abre una terminal nueva (o reinicia VS Code) y ejecuta: pytest"
