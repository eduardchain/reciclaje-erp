#!/bin/bash
# Replica la base de datos de produccion a una BD local de desarrollo (puerto 5434).
#
# Uso:
#   ./scripts/replicate_prod.sh [--base NOMBRE] [--backup-automatico | --archivo RUTA] [--simular]
#
# Sin argumentos hace lo de siempre: pide un backup fresco en el VPS
# (backup-database.sh), lo descarga y lo restaura en reciclaje_db, que se BORRA
# completa antes de restaurar.
#
#   --base NOMBRE        restaura en esa base y SOLO esa se borra (plan del corte de
#                        SAC al 30-nov, pieza A12). Al terminar corre
#                        `alembic upgrade head` contra ella.
#   --backup-automatico  usa el ultimo backup del cron del VPS (cada 6 h) SIN llamar
#                        a backup-database.sh: pedir un backup es escribir en
#                        produccion; con esta opcion la replica solo lee.
#   --archivo RUTA       restaura desde un .sql.gz local. No contacta al VPS (ensayos).
#   --simular            imprime que haria y sale sin tocar nada.
#
# El volcado lleva datos reales de produccion. El trap lo borra en CUALQUIER salida
# (exito, error o Ctrl-C), del Mac y del contenedor: antes solo se borraba si
# todo salia bien (defecto 4 de la decision #112).

set -euo pipefail

VPS="deploy@76.13.118.195"
BACKUP_SCRIPT="/home/deploy/scripts/backup-database.sh"
BACKUPS_GLOB="/var/backups/ecobalance/*.sql.gz"
LOCAL_CONTAINER="reciclaje_dev_db"
LOCAL_USER="admin"
LOCAL_PORT="5434"
LOCAL_PASSWORD="${LOCAL_PG_PASSWORD:-localdev123}"
ALEMBIC="${ALEMBIC:-./venv/bin/alembic}"

BASE="reciclaje_db"
BASE_PEDIDA=0
FUENTE="backup-fresco"      # backup-fresco | backup-automatico | archivo
ARCHIVO=""
SIMULAR=0

uso() { sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
    case "$1" in
        --base) [ $# -ge 2 ] || { echo "ERROR: --base necesita un nombre" >&2; exit 2; }
                BASE="$2"; BASE_PEDIDA=1; shift 2 ;;
        --backup-automatico) [ "$FUENTE" = "backup-fresco" ] || { echo "ERROR: --backup-automatico y --archivo se excluyen" >&2; exit 2; }
                FUENTE="backup-automatico"; shift ;;
        --archivo) [ $# -ge 2 ] || { echo "ERROR: --archivo necesita una ruta" >&2; exit 2; }
                [ "$FUENTE" = "backup-fresco" ] || { echo "ERROR: --backup-automatico y --archivo se excluyen" >&2; exit 2; }
                FUENTE="archivo"; ARCHIVO="$2"; shift 2 ;;
        --simular) SIMULAR=1; shift ;;
        -h|--help) uso; exit 0 ;;
        *) echo "ERROR: argumento desconocido: $1" >&2; uso >&2; exit 2 ;;
    esac
done

# El nombre va dentro de un DROP DATABASE: solo letras minusculas, digitos y _,
# y nunca una base del sistema.
if ! [[ "$BASE" =~ ^[a-z_][a-z0-9_]*$ ]]; then
    echo "ERROR: nombre de base invalido: '$BASE' (solo a-z, 0-9 y _)" >&2; exit 2
fi
case "$BASE" in
    postgres|template0|template1) echo "ERROR: '$BASE' es una base del sistema" >&2; exit 2 ;;
esac
if [ "$FUENTE" = "archivo" ] && [ ! -f "$ARCHIVO" ]; then
    echo "ERROR: no existe el archivo $ARCHIVO" >&2; exit 2
fi

echo "=== Replicar Produccion → Desarrollo ==="
echo "  Base destino: $BASE (contenedor $LOCAL_CONTAINER, puerto $LOCAL_PORT). Solo esta base se borra."
case "$FUENTE" in
    backup-fresco)     echo "  Fuente: backup fresco en el VPS (se llama a backup-database.sh)" ;;
    backup-automatico) echo "  Fuente: ultimo backup automatico del VPS. NO se llama a backup-database.sh" ;;
    archivo)           echo "  Fuente: archivo local $ARCHIVO. No se contacta al VPS" ;;
esac
if [ "$BASE_PEDIDA" = 1 ]; then
    echo "  Al terminar: alembic upgrade head contra $BASE"
fi
if [ "$SIMULAR" = 1 ]; then
    echo "Simulacion: no se toco nada."
    exit 0
fi
echo ""

cd "$(dirname "$0")/.."

TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/ecobalance-replicate.XXXXXX")"
CONTAINER_FILE="/tmp/restore_${BASE}_$$.sql"
BASE_BORRADA=0

limpiar() {
    local rc=$?
    rm -rf "$TMP_DIR"
    # Con Ctrl-C, `docker exec` no le pasa la senal al psql del contenedor: la
    # restauracion seguiria sola (y con el volcado abierto). Si la base destino ya se
    # borro, se cortan sus conexiones; solo las de ESA base.
    if [ "$rc" -ne 0 ] && [ "$BASE_BORRADA" = 1 ]; then
        docker exec "$LOCAL_CONTAINER" psql -U "$LOCAL_USER" -d postgres -Atc \
            "SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity WHERE datname = '$BASE' AND pid <> pg_backend_pid();" \
            >/dev/null 2>&1 || true
        echo "  ATENCION: la replica no termino y $BASE quedo incompleta. Vuelve a correr el script."
    fi
    docker exec "$LOCAL_CONTAINER" rm -f "$CONTAINER_FILE" >/dev/null 2>&1 || true
    echo "  Limpieza: volcado borrado del Mac ($TMP_DIR) y del contenedor ($CONTAINER_FILE)"
    exit "$rc"
}
trap limpiar EXIT
# Una senal termina por `exit`, asi el trap de EXIT corre tambien con Ctrl-C o kill.
trap 'exit 130' INT
trap 'exit 143' TERM

# 1. El contenedor local, antes de bajar nada
echo "[1/5] Verificando BD local..."
if ! docker ps --format '{{.Names}}' | grep -qx "$LOCAL_CONTAINER"; then
    echo "  ERROR: Contenedor $LOCAL_CONTAINER no esta corriendo."
    echo "  Ejecuta: POSTGRES_PASSWORD=localdev123 docker-compose up -d"
    exit 1
fi

# 2. El volcado
echo "[2/5] Obteniendo el volcado..."
case "$FUENTE" in
    backup-fresco)
        echo "  Llamando a backup-database.sh en el VPS"
        ssh "$VPS" "$BACKUP_SCRIPT" 2>&1 | grep -E "✅|Backup"
        LATEST=$(ssh "$VPS" "ls -t $BACKUPS_GLOB | head -1")
        echo "  Backup: $(basename "$LATEST")"
        scp "$VPS:$LATEST" "$TMP_DIR/latest.sql.gz"
        ;;
    backup-automatico)
        LATEST=$(ssh "$VPS" "ls -t $BACKUPS_GLOB | head -1")
        read -r EPOCH FECHA <<< "$(ssh "$VPS" "stat -c '%Y %y' '$LATEST'")"
        echo "  Backup automatico: $(basename "$LATEST") (modificado $FECHA)"
        HORAS=$(( ($(date +%s) - EPOCH) / 3600 ))
        if [ "$HORAS" -ge 6 ]; then
            echo "  AVISO: el backup tiene $HORAS h; el cron corre cada 6 h. Revisa si fallo antes de usarlo."
        fi
        scp "$VPS:$LATEST" "$TMP_DIR/latest.sql.gz"
        ;;
    archivo)
        cp "$ARCHIVO" "$TMP_DIR/latest.sql.gz"
        ;;
esac
gunzip -c "$TMP_DIR/latest.sql.gz" > "$TMP_DIR/latest.sql"

# 3. Borrar y recrear SOLO la base destino
echo "[3/5] Restaurando en $BASE (esto borra todos los datos de esa base)..."
echo "  Bases en $LOCAL_CONTAINER: $(docker exec "$LOCAL_CONTAINER" psql -U "$LOCAL_USER" -d postgres -Atc "SELECT string_agg(datname, ', ' ORDER BY datname) FROM pg_database WHERE NOT datistemplate;")"
docker exec "$LOCAL_CONTAINER" psql -U "$LOCAL_USER" -d postgres -c "DROP DATABASE IF EXISTS \"$BASE\" WITH (FORCE);" 2>/dev/null
BASE_BORRADA=1
docker exec "$LOCAL_CONTAINER" psql -U "$LOCAL_USER" -d postgres -c "CREATE DATABASE \"$BASE\" OWNER $LOCAL_USER;"
docker cp "$TMP_DIR/latest.sql" "$LOCAL_CONTAINER:$CONTAINER_FILE"
docker exec "$LOCAL_CONTAINER" psql -U "$LOCAL_USER" -d "$BASE" -f "$CONTAINER_FILE" -q 2>/dev/null

# psql -f sin ON_ERROR_STOP devuelve 0 aunque el volcado venga vacio o cortado (el de
# prod trae errores inocuos de OWNER/ROLE, por eso no se usa ON_ERROR_STOP). Sin esta
# verificacion, alembic crearia las tablas desde cero y la base quedaria vacia con el
# mensaje de exito.
falla_c1() { echo "  ERROR: $1"; exit 1; }
psql_base() { docker exec "$LOCAL_CONTAINER" psql -U "$LOCAL_USER" -d "$BASE" -Atc "$1" 2>/dev/null; }
TABLAS=$(psql_base "SELECT (to_regclass('public.alembic_version') IS NOT NULL)::text || ' ' || (to_regclass('public.organizations') IS NOT NULL)::text;") \
    || falla_c1 "no se pudo consultar $BASE despues de restaurar."
read -r HAY_ALEMBIC HAY_ORGS <<< "$TABLAS"
[ "$HAY_ALEMBIC" = true ] || falla_c1 "no hay alembic_version: la restauracion no trajo el esquema."
[ "$HAY_ORGS" = true ] || falla_c1 "no hay organizations: la restauracion no trajo el esquema."
CONTEO=$(psql_base "SELECT count(*) || ' ' || coalesce(min(version_num), '-') || ' ' || (SELECT count(*) FROM organizations) FROM alembic_version;") \
    || falla_c1 "no se pudo contar alembic_version ni organizations en $BASE."
read -r N_ALEMBIC REVISION N_ORGS <<< "$CONTEO"
echo "  Restaurado: alembic_version=$REVISION (filas: $N_ALEMBIC), organizations=$N_ORGS"
[ "$N_ALEMBIC" = 1 ] || falla_c1 "alembic_version tiene $N_ALEMBIC filas y se espera 1: el volcado viene incompleto."
[ "$N_ORGS" -ge 1 ] || falla_c1 "organizations no tiene filas: el volcado no trajo datos."

# 4. Migraciones locales que prod todavia no tiene (CLAUDE.md: despues de una
#    replica, SIEMPRE alembic upgrade head)
if [ "$BASE_PEDIDA" = 1 ]; then
    echo "[4/5] alembic upgrade head contra $BASE..."
    DATABASE_URL="postgresql://$LOCAL_USER:$LOCAL_PASSWORD@localhost:$LOCAL_PORT/$BASE" "$ALEMBIC" upgrade head
else
    echo "[4/5] Sin --base: corre './venv/bin/alembic upgrade head' si hay migraciones locales que prod no tiene."
fi

# 5. La limpieza la hace el trap
echo "[5/5] Limpiando archivos temporales..."
echo ""
echo "✅ Replicacion completada. $BASE ahora tiene los datos de produccion."
echo "   Conectar: postgresql://$LOCAL_USER:<clave>@localhost:$LOCAL_PORT/$BASE"
