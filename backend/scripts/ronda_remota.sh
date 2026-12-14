#!/usr/bin/env bash
# Ronda de carga SIN --reset ni --ensayo: el procedimiento contra un servidor
# remoto (produccion). Tambien corre contra localhost (o el alias 127.1), para
# ensayarlo igual.
#
# Uso:
#   SEED_SU_EMAIL=... SEED_SU_PASSWORD=... scripts/ronda_remota.sh <api-url> <libro.xlsx> <corte> <informe.md> \
#       --origen-id <id> [--archivar-origen] [-- args del cargador]
#
# --origen-id (A10 del plan del corte al 30-nov, obligatorio en TODAS las
# rondas): el id de la SAC de origen. Se lee y se protege por id, nunca por
# nombre: desde la ronda 2 la «SAC» activa es la nueva de la ronda anterior.
# --archivar-origen (C14): solo en la ronda 1 local y en el paso 1 de prod,
# cuando la «SAC» activa ES el origen. Sin ella, archivar el origen se niega;
# con ella y otra «SAC» activa, tambien. Queda escrita en el log.
#
# Lo que va despues de «--» va al cargador en las TRES corridas (saldos, resto
# y conciliar). Ej.: --muestra, que marca los activos de ejemplo; tiene que ir
# en las tres porque el nombre del activo es la llave de la conciliacion.
#
# Orden (§7 del plan del corte al 30-nov, y su adenda 1):
#   0. solo lectura: que existan los usuarios del seeder, que las dos fases del
#      cargador simulen sin errores y lo que la org de origen no hereda
#      (archivar_org_sac.py --modo revisar --org-id <origen>). Si algo falla
#      aca, no se toca nada.
#   1. archiva la org «SAC» activa (la renombra; sus usuarios conservan el acceso)
#   2. crea la «SAC» nueva, vacia, con usuarios y roles
#   3. saldos -> 4. provision del seeder
#   -> el clonado (pieza C). Mientras C no exista, la ronda se DETIENE aca con
#      exit 6 (adenda 1, condicion de QA 1): seguir daria una SAC sin la
#      configuracion de prod que parece terminada, y la conciliacion en 0 no lo
#      delataria.
#   5. resto -> 6. conciliacion
# Se detiene en la primera falla. La org archivada queda ACTIVA: se da de baja
# despues de revisar, con archivar_org_sac.py --modo baja (nunca el origen).
#
# Si falla a mitad:
#   - en el paso 2 sin que la «SAC» nueva llegue a existir (no hay ninguna
#     «SAC» activa): archivar_org_sac.py --modo restaurar --org-id <la archivada>
#     --apply, y volver a correr desde el principio;
#   - en el paso 2 con la nueva ya creada, o del 3 en adelante (incluido el
#     corte del clonado): la «SAC» nueva queda a medio cargar. Se archiva
#     tambien (--modo archivar --apply --origen-id <origen>) y se vuelve a
#     correr; las archivadas de la ronda se dan de baja al final.
set -euo pipefail

uso() {
  echo "Uso: $0 <api-url> <libro.xlsx> <corte YYYY-MM-DD> <informe.md> --origen-id <id> [--archivar-origen] [-- args del cargador]" >&2
  exit 2
}

[ $# -ge 4 ] || uso
API="$1"; LIBRO="$2"; CORTE="$3"; INFORME="$4"
shift 4
ORIGEN=""
ARCHIVAR_ORIGEN=()
while [ $# -gt 0 ]; do
  case "$1" in
    --origen-id) [ $# -ge 2 ] || uso; ORIGEN="$2"; shift 2 ;;
    --archivar-origen) ARCHIVAR_ORIGEN=(--archivar-origen); shift ;;
    --) shift; break ;;
    *) echo "Argumento desconocido: $1 (los del cargador van después de «--»)" >&2; uso ;;
  esac
done
if [ -z "$ORIGEN" ]; then
  echo "Falta --origen-id: es obligatorio en todas las rondas (A10)" >&2
  exit 2
fi
cd "$(dirname "$0")/.."
PY=./venv/bin/python
CARGA=(scripts/load_sac_opening.py --file "$LIBRO" --corte "$CORTE" --api-url "$API" "$@")

echo "Origen: $ORIGEN · --archivar-origen: $([ ${#ARCHIVAR_ORIGEN[@]} -gt 0 ] && echo si || echo no)"

echo "== 0/6 usuarios del seeder, simulacion de las dos fases y revisar el origen (no escribe)"
"$PY" scripts/seed_sac_org.py --verificar-usuarios --api-url "$API"
"$PY" "${CARGA[@]}" --fase saldos
"$PY" "${CARGA[@]}" --fase resto
"$PY" scripts/archivar_org_sac.py --modo revisar --org-id "$ORIGEN" --api-url "$API"

echo "== 1/6 archivar la org SAC activa"
"$PY" scripts/archivar_org_sac.py --modo archivar --apply --origen-id "$ORIGEN" ${ARCHIVAR_ORIGEN[@]+"${ARCHIVAR_ORIGEN[@]}"} --api-url "$API"

echo "== 2/6 org vacia"
"$PY" scripts/seed_sac_org.py --apply --org-vacia --api-url "$API"

echo "== 3/6 saldos"
"$PY" "${CARGA[@]}" --fase saldos --apply

echo "== 4/6 provision del seeder"
"$PY" scripts/seed_sac_org.py --apply --api-url "$API"

echo "== clonado (pieza C)"
echo "ERROR: falta el clonado (pieza C). La ronda se detiene antes de «resto» y de conciliar:" >&2
echo "  sin el clonado, la SAC nueva no tiene la configuración de prod (adenda 1 del plan)." >&2
echo "  Queda como en la rama de falla: archivada la anterior y la nueva a medio cargar." >&2
exit 6

# Cuando exista la pieza C, el clonado reemplaza el corte de arriba y la ronda
# sigue con estos dos pasos.
echo "== 5/6 resto"
"$PY" "${CARGA[@]}" --fase resto --apply

echo "== 6/6 conciliar"
"$PY" "${CARGA[@]}" --conciliar --salida "$INFORME"

echo "Listo. La org archivada sigue activa: darla de baja despues de revisar con"
echo "  scripts/archivar_org_sac.py --modo baja --org-id <id> --origen-id $ORIGEN --apply --api-url $API"
