"""ronda_remota.sh (plan del corte de SAC al 30-nov, A10/C14 y adenda 1).

Corre el script de verdad en una copia, con `venv/bin/python` reemplazado por un
falso que anota cada llamada. No habla con ningun backend.

Lo que se mide:
  - sin --origen-id no arranca y no llama a nada (A10: obligatorio en todas las rondas);
  - el paso 0 revisa el origen POR ID (revisar --org-id), solo lectura;
  - archivar recibe --origen-id siempre, y --archivar-origen solo si se pidio (C14);
  - el clonado (pieza C, adenda 1): --leer en el paso 0 contra el origen POR ID,
    y --aplicar y --comparar contra la org nueva entre la provision y «resto»;
    si --comparar sale con 4, la ronda se detiene sin llegar a «resto» ni a
    conciliar; el manifiesto va despues de conciliar, con el instante del
    archivado (C11) y el id de la org nueva leidos de los logs;
  - sin --evidencia no arranca, y una carpeta con volcado no se reusa;
  - D1 (pasada 2 de QA 2): sin --archivar-origen hace falta
    --origen-archivado-en (con zona), que va al --leer del paso 0 y al
    manifiesto como el instante del origen; el de la archivada de la ronda va
    aparte. Con --archivar-origen se rechaza;
  - los argumentos despues de «--» van al cargador y a nadie mas;
  - si un paso falla, la ronda se detiene ahi (set -e).
"""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "ronda_remota.sh"

#: python falso: anota los argumentos (sin el interprete) y falla si se le pide.
PY_FALSO = r"""#!/bin/bash
echo "$*" >> "$RONDA_LOG"
# Las dos lineas que la ronda lee de los logs (como las imprimen los scripts,
# por logging = stderr).
if [[ "$*" == *"--modo archivar"* ]] && [ -z "${RONDA_SIN_INSTANTE:-}" ]; then
  echo "Archivada: «SAC (archivada 2026-12-14 123331)» id=x, instante 2026-12-14T12:33:31.638677-05:00. Sigue activa y sus usuarios conservan el acceso." >&2
fi
if [[ "$*" == *"--org-vacia"* ]]; then echo "  Org creada id=$NUEVA admin=hugo@sac.com" >&2; fi
if [ -n "${RONDA_FALLA:-}" ] && [[ "$*" == *"$RONDA_FALLA"* ]]; then exit "${RONDA_EXIT:-1}"; fi
exit 0
"""

NUEVA = "aa117981-b456-46eb-9da3-7d72cd706cf6"

ORIGEN = "87e5d751-d242-4aca-98a0-374b23df152b"

#: Instante del archivado del origen (D1): distinto del de la ronda (12:33:31).
ORIGEN_INST = "2026-12-14T12:30:05.123456-05:00"
RONDA_INST = "2026-12-14T12:33:31.638677-05:00"


@pytest.fixture
def ronda(tmp_path):
    raiz = tmp_path / "backend"
    (raiz / "scripts").mkdir(parents=True)
    (raiz / "venv" / "bin").mkdir(parents=True)
    shutil.copy(SCRIPT, raiz / "scripts" / "ronda_remota.sh")
    py = raiz / "venv" / "bin" / "python"
    py.write_text(PY_FALSO)
    py.chmod(py.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "llamadas.log"
    log.write_text("")

    evid = tmp_path / "ronda1"

    def correr(*args, falla=None, codigo=1, sin_instante=False, evidencia=True, instante_origen=True):
        env = dict(os.environ, RONDA_LOG=str(log), NUEVA=NUEVA, RONDA_EXIT=str(codigo))
        if falla:
            env["RONDA_FALLA"] = falla
        if sin_instante:
            env["RONDA_SIN_INSTANTE"] = "1"
        if evidencia and "--origen-id" in args:
            i = args.index("--origen-id") + 2
            args = (*args[:i], "--evidencia", str(evid), *args[i:])
        if instante_origen and "--origen-id" in args and "--archivar-origen" not in args:
            i = args.index("--origen-id") + 2
            args = (*args[:i], "--origen-archivado-en", ORIGEN_INST, *args[i:])
        r = subprocess.run(["bash", str(raiz / "scripts" / "ronda_remota.sh"),
                            "http://127.1:8011", "libro.xlsx", "2026-11-30", "informe.md", *args],
                           capture_output=True, text=True, env=env)
        return r, [ln for ln in log.read_text().splitlines() if ln]
    correr.evid = evid
    return correr


def test_sin_origen_id_no_arranca_ni_llama_a_nada(ronda):
    r, llamadas = ronda()
    assert r.returncode == 2 and "Falta --origen-id" in r.stderr
    assert llamadas == []


def test_un_argumento_suelto_antes_del_separador_se_rechaza(ronda):
    r, llamadas = ronda("--origen-id", ORIGEN, "--muestra")
    assert r.returncode == 2 and "Argumento desconocido: --muestra" in r.stderr
    assert llamadas == []


def _clonar(evid, api="http://127.1:8011", fundir=""):
    return f"scripts/clonar_config_sac.py --json {evid}/volcado.json --api-url {api}{fundir}"


def test_el_orden_con_el_clonado_y_el_manifiesto(ronda):
    r, llamadas = ronda("--origen-id", ORIGEN, "--", "--muestra")
    assert r.returncode == 0, r.stderr
    evid = ronda.evid
    carga = "scripts/load_sac_opening.py --file libro.xlsx --corte 2026-11-30 --api-url http://127.1:8011 --muestra"
    clonar = _clonar(evid)
    assert llamadas == [
        "scripts/seed_sac_org.py --verificar-usuarios --api-url http://127.1:8011",
        f"{carga} --fase saldos",
        f"{carga} --fase resto",
        f"scripts/archivar_org_sac.py --modo revisar --org-id {ORIGEN} --api-url http://127.1:8011",
        f"{clonar} --leer --org-id {ORIGEN} --archivado-en {ORIGEN_INST}",
        f"scripts/archivar_org_sac.py --modo archivar --apply --origen-id {ORIGEN} --api-url http://127.1:8011",
        "scripts/seed_sac_org.py --apply --org-vacia --api-url http://127.1:8011",
        f"{carga} --fase saldos --apply",
        "scripts/seed_sac_org.py --apply --api-url http://127.1:8011",
        f"{clonar} --aplicar --org-id {NUEVA}",
        f"{clonar} --comparar --org-id {NUEVA} --informe {evid}/comparar.json",
        f"{carga} --fase resto --apply",
        f"{carga} --conciliar --salida informe.md",
        f"{clonar} --comparar --org-id {NUEVA} --informe {evid}/comparar_final.json",
        f"{clonar} --manifiesto --org-id {NUEVA} --libro libro.xlsx --corte 2026-11-30 "
        f"--archivado-en {ORIGEN_INST} --ronda-anterior-archivada-en {RONDA_INST} --salida {evid}/manifiesto.json",
    ]
    assert f"Instante del archivado del origen (dado): {ORIGEN_INST}" in r.stdout
    assert f"Instante del archivado de esta ronda: {RONDA_INST}" in r.stdout
    assert (evid / "archivar.log").exists() and (evid / "org_vacia.log").exists()


def test_comparar_con_diferencias_detiene_antes_de_resto(ronda):
    """El corte duro de la adenda 1 sigue en pie, ahora con la causa real:
    --comparar sale con 4 y nunca se llega a «resto» ni a conciliar."""
    r, llamadas = ronda("--origen-id", ORIGEN, falla="--comparar", codigo=4)
    assert r.returncode == 4
    assert "--comparar" in llamadas[-1]
    assert not any("--fase resto --apply" in ln or "--conciliar" in ln or "--manifiesto" in ln
                   for ln in llamadas)


def test_aplicar_que_falla_detiene_sin_comparar(ronda):
    r, llamadas = ronda("--origen-id", ORIGEN, falla="--aplicar")
    assert r.returncode == 1 and "--aplicar" in llamadas[-1]


def test_sin_el_instante_del_archivado_no_sigue(ronda):
    r, llamadas = ronda("--origen-id", ORIGEN, sin_instante=True)
    assert r.returncode == 1 and "instante (C11)" in r.stderr
    assert "--modo archivar" in llamadas[-1]


def test_sin_evidencia_no_arranca(ronda):
    r, llamadas = ronda("--origen-id", ORIGEN, evidencia=False)
    assert r.returncode == 2 and "Falta --evidencia" in r.stderr
    assert llamadas == []


def test_una_carpeta_con_volcado_no_se_reusa(ronda):
    ronda.evid.mkdir()
    (ronda.evid / "volcado.json").write_text("{}")
    r, llamadas = ronda("--origen-id", ORIGEN)
    assert r.returncode == 2 and "cada ronda va en su propia carpeta" in r.stderr
    assert llamadas == []


def test_fundir_duplicados_va_solo_al_clonado(ronda):
    r, llamadas = ronda("--origen-id", ORIGEN, "--fundir-duplicados")
    assert r.returncode == 0, r.stderr
    con = [ln for ln in llamadas if "--fundir-duplicados" in ln]
    assert len(con) == 5 and all(ln.startswith("scripts/clonar_config_sac.py") for ln in con)


def test_equivalencias_y_distintos_van_al_clonado_con_ruta_absoluta(ronda, tmp_path):
    eq, dist = tmp_path / "eq.json", tmp_path / "dist.json"
    eq.write_text("{}"), dist.write_text("{}")
    rel_eq = os.path.relpath(eq)
    r, llamadas = ronda("--origen-id", ORIGEN, "--equivalencias", rel_eq, "--distintos", str(dist))
    assert r.returncode == 0, r.stderr
    con = [ln for ln in llamadas if f"--equivalencias {eq} --distintos {dist}" in ln]
    assert len(con) == 5 and all(ln.startswith("scripts/clonar_config_sac.py") for ln in con)
    assert not any("--equivalencias" in ln for ln in llamadas if not ln.startswith("scripts/clonar"))


def test_equivalencias_inexistente_no_arranca(ronda, tmp_path):
    r, llamadas = ronda("--origen-id", ORIGEN, "--equivalencias", str(tmp_path / "no.json"))
    assert r.returncode == 2 and "No existe el archivo" in r.stderr
    assert llamadas == []


def test_segundo_comparar_que_falla_no_escribe_el_manifiesto(ronda):
    r, llamadas = ronda("--origen-id", ORIGEN, falla="/comparar_final.json", codigo=4)
    assert r.returncode == 4 and "comparar_final.json" in llamadas[-1]
    assert not any("--manifiesto" in ln for ln in llamadas)


def test_archivar_origen_va_solo_a_archivar_y_queda_en_el_log(ronda):
    r, llamadas = ronda("--origen-id", ORIGEN, "--archivar-origen")
    assert r.returncode == 0
    assert f"Origen: {ORIGEN} · --archivar-origen: si" in r.stdout
    con_bandera = [ln for ln in llamadas if "--archivar-origen" in ln]
    assert con_bandera == [
        f"scripts/archivar_org_sac.py --modo archivar --apply --origen-id {ORIGEN} --archivar-origen "
        "--api-url http://127.1:8011"
    ]


def test_sin_la_bandera_el_log_lo_dice(ronda):
    r, _ = ronda("--origen-id", ORIGEN)
    assert f"Origen: {ORIGEN} · --archivar-origen: no" in r.stdout


@pytest.mark.parametrize("falla, ultima", [
    ("--modo revisar", "--modo revisar"),
    ("--modo archivar", "--modo archivar"),
    ("--fase saldos --apply", "--fase saldos --apply"),
])
def test_si_un_paso_falla_la_ronda_se_detiene_ahi(ronda, falla, ultima):
    r, llamadas = ronda("--origen-id", ORIGEN, falla=falla)
    assert r.returncode == 1
    assert ultima in llamadas[-1]


# ============================================================================
# D1 (pasada 2 de QA 2): el instante del ORIGEN, no el de la ronda
# ============================================================================


def test_sin_archivar_origen_falta_el_instante_del_origen_y_no_llama_a_nada(ronda):
    r, llamadas = ronda("--origen-id", ORIGEN, instante_origen=False)
    assert r.returncode == 2 and "Falta --origen-archivado-en" in r.stderr
    assert llamadas == []


def test_instante_del_origen_con_archivar_origen_se_rechaza(ronda):
    r, llamadas = ronda("--origen-id", ORIGEN, "--archivar-origen", "--origen-archivado-en", ORIGEN_INST)
    assert r.returncode == 2 and "no va con --archivar-origen" in r.stderr
    assert llamadas == []


@pytest.mark.parametrize("valor", ["2026-12-14T12:30:05", "2026-12-14 12:30:05-05:00", "ayer", ""])
def test_instante_del_origen_sin_zona_o_mal_formado_no_arranca(ronda, valor):
    r, llamadas = ronda("--origen-id", ORIGEN, "--origen-archivado-en", valor, instante_origen=False)
    assert r.returncode == 2
    assert llamadas == []


def test_con_archivar_origen_el_manifiesto_lleva_el_instante_de_la_ronda(ronda):
    """La ronda que archiva el origen: su instante ES el del origen, y no hay
    ronda anterior. El --leer va sin --archivado-en (el origen aun es «SAC»)."""
    r, llamadas = ronda("--origen-id", ORIGEN, "--archivar-origen")
    assert r.returncode == 0, r.stderr
    leer = [ln for ln in llamadas if " --leer " in ln]
    assert leer == [f"{_clonar(ronda.evid)} --leer --org-id {ORIGEN}"]
    man = [ln for ln in llamadas if "--manifiesto" in ln]
    assert len(man) == 1 and f"--archivado-en {RONDA_INST} --salida" in man[0]
    assert "--ronda-anterior-archivada-en" not in man[0]
    assert "Instante del archivado del origen (dado)" not in r.stdout


def test_leer_que_rechaza_el_instante_corta_antes_de_archivar(ronda):
    """Si el --leer del paso 0 sale con 2 (el instante no es el del origen), la
    ronda no llega a archivar ni a crear nada."""
    r, llamadas = ronda("--origen-id", ORIGEN, falla=" --leer ", codigo=2)
    assert r.returncode == 2 and " --leer " in llamadas[-1]
    assert not any("--modo archivar" in ln or "--org-vacia" in ln for ln in llamadas)
