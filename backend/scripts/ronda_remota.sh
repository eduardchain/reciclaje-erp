#!/usr/bin/env bash
# Ronda de carga SIN --reset ni --ensayo: el procedimiento contra un servidor
# remoto (produccion). Tambien corre contra localhost (o el alias 127.1), para
# ensayarlo igual.
#
# Uso:
#   SEED_SU_EMAIL=... SEED_SU_PASSWORD=... scripts/ronda_remota.sh <api-url> <libro.xlsx> <corte> <informe.md> \
#       --origen-id <id> --evidencia <dir> (--archivar-origen | --origen-archivado-en <ISO>) \
#       [--fundir-duplicados] [--equivalencias <json>] [--distintos <json>] [-- args del cargador]
#
# --origen-id (A10 del plan del corte al 30-nov, obligatorio en TODAS las
# rondas): el id de la SAC de origen. Se lee y se protege por id, nunca por
# nombre: desde la ronda 2 la «SAC» activa es la nueva de la ronda anterior.
# --archivar-origen (C14): solo en la ronda 1 local y en el paso 1 de prod,
# cuando la «SAC» activa ES el origen. Sin ella, archivar el origen se niega;
# con ella y otra «SAC» activa, tambien. Queda escrita en el log.
# --origen-archivado-en (D1 de la pasada 2 de QA 2): obligatoria SIN
# --archivar-origen, y rechazada con ella. Es el instante con zona en que se
# archivo el origen, copiado del archivar.log sellado de la ronda que lo
# archivo. Va al manifiesto como `archivado_en`: el paso 2 mide desde ahi lo
# registrado en la archivada. El instante de la archivada de ESTA ronda (la
# «SAC» de la ronda anterior) va aparte, en `ronda_anterior_archivada_en`.
# El --leer del paso 0 lo compara contra el nombre del origen («SAC
# (archivada AAAA-MM-DD HHMMSS)», hora de Bogota) y corta antes de archivar.
#
# --evidencia (pieza C): carpeta de la ronda, fuera del repo (los archivos
# llevan nombres de terceros). Ahi quedan el volcado de la configuracion del
# origen (volcado.json y su .sha256), el resultado de --comparar
# (comparar.json), el manifiesto (manifiesto.json) y los logs de los que se
# leen el instante del archivado y el id de la org nueva. Una carpeta por
# ronda: el volcado de una ronda no se pisa.
# --fundir-duplicados (pieza C): va a las tres corridas del clonado. Sin ella,
# el clonado se niega si el origen tiene dos terceros ACTIVOS con el mismo
# nombre (en la SAC de prod hay un par): fundirlos es una decision.
# --equivalencias y --distintos (pieza C, adenda 2): van a todas las corridas
# del clonado. El primero suma renombres «nombre en prod -> nombre en el libro»
# a los del codigo; el segundo declara pares {prod, libro} que son terceros
# distintos a proposito (Q-94), para que el cruce de gemelos no los de como falla.
#
# Lo que va despues de «--» va al cargador en las TRES corridas (saldos, resto
# y conciliar). Ej.: --muestra, que marca los activos de ejemplo; tiene que ir
# en las tres porque el nombre del activo es la llave de la conciliacion.
#
# Orden (§7 del plan del corte al 30-nov, y su adenda 1):
#   0. solo lectura: que existan los usuarios del seeder, que las dos fases del
#      cargador simulen sin errores, lo que la org de origen no hereda
#      (archivar_org_sac.py --modo revisar --org-id <origen>) y el volcado de
#      su configuracion (clonar_config_sac.py --leer --org-id <origen>: va
#      ANTES de archivar, §7). Si algo falla aca, no se toca nada.
#   1. archiva la org «SAC» activa (la renombra; sus usuarios conservan el acceso)
#   2. crea la «SAC» nueva, vacia, con usuarios y roles
#   3. saldos -> 4. provision del seeder
#   -> el clonado (pieza C): --aplicar y --comparar contra la org nueva. Si
#      --comparar deja diferencias no declaradas sale con exit 4 y la ronda se
#      DETIENE antes de «resto» (adenda 1): seguir daria una SAC sin la
#      configuracion de prod que parece terminada.
#   5. resto -> 6. conciliacion -> un segundo --comparar (N2 de QA 2: que
#      «resto» no haya movido la configuracion) -> el manifiesto de la ronda
#      (§9.2, con el instante del archivado, C11, y los ids viejos y nuevos, C12c).
# Se detiene en la primera falla. La org archivada queda ACTIVA: se da de baja
# despues de revisar, con archivar_org_sac.py --modo baja (nunca el origen).
#
# Si falla a mitad:
#   - en el paso 2 sin que la «SAC» nueva llegue a existir (no hay ninguna
#     «SAC» activa): archivar_org_sac.py --modo restaurar --org-id <la archivada>
#     --apply, y volver a correr desde el principio;
#   - en el paso 2 con la nueva ya creada, o del 3 en adelante (incluido un
#     clonado que falla o un --comparar con exit 4, N2): la «SAC» nueva queda a
#     medio cargar. Se archiva
#     tambien (--modo archivar --apply --origen-id <origen>) y se vuelve a
#     correr con --origen-archivado-en <el instante del origen, D1>, nunca el
#     de esa archivada; las archivadas de la ronda se dan de baja al final.
set -euo pipefail

uso() {
  echo "Uso: $0 <api-url> <libro.xlsx> <corte YYYY-MM-DD> <informe.md> --origen-id <id> --evidencia <dir> (--archivar-origen | --origen-archivado-en <ISO con zona>) [--fundir-duplicados] [--equivalencias <json>] [--distintos <json>] [-- args del cargador]" >&2
  exit 2
}

[ $# -ge 4 ] || uso
API="$1"; LIBRO="$2"; CORTE="$3"; INFORME="$4"
shift 4
ORIGEN=""
EVID=""
ARCHIVAR_ORIGEN=()
ORIGEN_ARCHIVADO_EN=""
FUNDIR=()
OPC_CLONAR=()
absoluto() {
  [ -f "$1" ] || { echo "No existe el archivo $1" >&2; exit 2; }
  echo "$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
}
while [ $# -gt 0 ]; do
  case "$1" in
    --origen-id) [ $# -ge 2 ] || uso; ORIGEN="$2"; shift 2 ;;
    --archivar-origen) ARCHIVAR_ORIGEN=(--archivar-origen); shift ;;
    --origen-archivado-en) [ $# -ge 2 ] || uso; ORIGEN_ARCHIVADO_EN="$2"; shift 2 ;;
    --evidencia) [ $# -ge 2 ] || uso; EVID="$2"; shift 2 ;;
    --fundir-duplicados) FUNDIR=(--fundir-duplicados); shift ;;
    --equivalencias|--distintos) [ $# -ge 2 ] || uso; OPC_CLONAR+=("$1" "$(absoluto "$2")"); shift 2 ;;
    --) shift; break ;;
    *) echo "Argumento desconocido: $1 (los del cargador van después de «--»)" >&2; uso ;;
  esac
done
if [ -z "$ORIGEN" ]; then
  echo "Falta --origen-id: es obligatorio en todas las rondas (A10)" >&2
  exit 2
fi
if [ -z "$EVID" ]; then
  echo "Falta --evidencia: la carpeta de la ronda para el volcado y el manifiesto (pieza C)" >&2
  exit 2
fi
# D1: el instante del origen. Con --archivar-origen sale del archivado de esta
# misma ronda; sin ella, se copia del log sellado de la ronda que lo archivo.
if [ ${#ARCHIVAR_ORIGEN[@]} -gt 0 ] && [ -n "$ORIGEN_ARCHIVADO_EN" ]; then
  echo "--origen-archivado-en no va con --archivar-origen: esta ronda archiva el origen y su instante sale de su propio log" >&2
  exit 2
fi
if [ ${#ARCHIVAR_ORIGEN[@]} -eq 0 ]; then
  if [ -z "$ORIGEN_ARCHIVADO_EN" ]; then
    echo "Falta --origen-archivado-en: sin --archivar-origen, el instante del archivado del origen se copia del archivar.log sellado de la ronda que lo archivo (D1)" >&2
    exit 2
  fi
  if ! [[ "$ORIGEN_ARCHIVADO_EN" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?([+-][0-9]{2}:[0-9]{2}|Z)$ ]]; then
    echo "--origen-archivado-en necesita un instante ISO con zona horaria (por ejemplo 2026-12-14T13:16:47.582485-05:00)" >&2
    exit 2
  fi
fi
mkdir -p "$EVID"
EVID="$(cd "$EVID" && pwd)"
if [ -e "$EVID/volcado.json" ]; then
  echo "$EVID ya tiene un volcado: cada ronda va en su propia carpeta" >&2
  exit 2
fi
cd "$(dirname "$0")/.."
PY=./venv/bin/python
CLONAR=(scripts/clonar_config_sac.py --json "$EVID/volcado.json" --api-url "$API" ${FUNDIR[@]+"${FUNDIR[@]}"} ${OPC_CLONAR[@]+"${OPC_CLONAR[@]}"})
CARGA=(scripts/load_sac_opening.py --file "$LIBRO" --corte "$CORTE" --api-url "$API" "$@")

echo "Origen: $ORIGEN · --archivar-origen: $([ ${#ARCHIVAR_ORIGEN[@]} -gt 0 ] && echo si || echo no)"
LEER_INSTANTE=()
if [ -n "$ORIGEN_ARCHIVADO_EN" ]; then
  echo "Instante del archivado del origen (dado): $ORIGEN_ARCHIVADO_EN"
  LEER_INSTANTE=(--archivado-en "$ORIGEN_ARCHIVADO_EN")
fi

echo "== 0/6 usuarios del seeder, simulacion de las dos fases y revisar el origen (no escribe)"
"$PY" scripts/seed_sac_org.py --verificar-usuarios --api-url "$API"
"$PY" "${CARGA[@]}" --fase saldos
"$PY" "${CARGA[@]}" --fase resto
"$PY" scripts/archivar_org_sac.py --modo revisar --org-id "$ORIGEN" --api-url "$API"
"$PY" "${CLONAR[@]}" --leer --org-id "$ORIGEN" ${LEER_INSTANTE[@]+"${LEER_INSTANTE[@]}"}

echo "== 1/6 archivar la org SAC activa"
"$PY" scripts/archivar_org_sac.py --modo archivar --apply --origen-id "$ORIGEN" ${ARCHIVAR_ORIGEN[@]+"${ARCHIVAR_ORIGEN[@]}"} --api-url "$API" 2>&1 | tee "$EVID/archivar.log"
# C11: el instante del archivado, tal como lo escribio archivar_org_sac.py.
ARCHIVADO_EN="$(sed -n 's/.*, instante \([^ ]*\)\. .*/\1/p' "$EVID/archivar.log" | tail -1)"
if [ -z "$ARCHIVADO_EN" ]; then
  echo "ERROR: el log del archivado no trae el instante (C11). No se sigue." >&2
  exit 1
fi
echo "Instante del archivado de esta ronda: $ARCHIVADO_EN"
if [ ${#ARCHIVAR_ORIGEN[@]} -gt 0 ]; then
  MANIFIESTO_INSTANTE=(--archivado-en "$ARCHIVADO_EN")
else
  MANIFIESTO_INSTANTE=(--archivado-en "$ORIGEN_ARCHIVADO_EN" --ronda-anterior-archivada-en "$ARCHIVADO_EN")
fi

echo "== 2/6 org vacia"
"$PY" scripts/seed_sac_org.py --apply --org-vacia --api-url "$API" 2>&1 | tee "$EVID/org_vacia.log"
NUEVA="$(sed -n 's/.*Org creada id=\([^ ]*\) .*/\1/p' "$EVID/org_vacia.log" | tail -1)"
if [ -z "$NUEVA" ]; then
  echo "ERROR: el seeder no dijo el id de la org nueva. No se sigue." >&2
  exit 1
fi
echo "Org nueva: $NUEVA"

echo "== 3/6 saldos"
"$PY" "${CARGA[@]}" --fase saldos --apply

echo "== 4/6 provision del seeder"
"$PY" scripts/seed_sac_org.py --apply --api-url "$API"

echo "== clonado (pieza C)"
# --aplicar se niega si el destino es el origen (A10); --comparar sale con
# exit 4 si queda una diferencia no declarada, y la ronda se detiene antes de
# «resto» (adenda 1): la SAC nueva queda como en la rama de falla.
"$PY" "${CLONAR[@]}" --aplicar --org-id "$NUEVA"
"$PY" "${CLONAR[@]}" --comparar --org-id "$NUEVA" --informe "$EVID/comparar.json"

echo "== 5/6 resto"
"$PY" "${CARGA[@]}" --fase resto --apply

echo "== 6/6 conciliar"
"$PY" "${CARGA[@]}" --conciliar --salida "$INFORME"

echo "== --comparar despues de conciliar (N2)"
"$PY" "${CLONAR[@]}" --comparar --org-id "$NUEVA" --informe "$EVID/comparar_final.json"

echo "== manifiesto (§9.2)"
"$PY" "${CLONAR[@]}" --manifiesto --org-id "$NUEVA" --libro "$LIBRO" --corte "$CORTE" \
  "${MANIFIESTO_INSTANTE[@]}" --salida "$EVID/manifiesto.json"

echo "Listo. La org archivada sigue activa: darla de baja despues de revisar con"
echo "  scripts/archivar_org_sac.py --modo baja --org-id <id> --origen-id $ORIGEN --apply --api-url $API"
