"""ronda_remota.sh (plan del corte de SAC al 30-nov, A10/C14 y adenda 1).

Corre el script de verdad en una copia, con `venv/bin/python` reemplazado por un
falso que anota cada llamada. No habla con ningun backend.

Lo que se mide:
  - sin --origen-id no arranca y no llama a nada (A10: obligatorio en todas las rondas);
  - el paso 0 revisa el origen POR ID (revisar --org-id), solo lectura;
  - archivar recibe --origen-id siempre, y --archivar-origen solo si se pidio (C14);
  - el corte duro del clonado (adenda 1, condicion de QA 1): corren saldos y la
    provision, y la ronda sale con exit 6 sin llegar a «resto» ni a conciliar;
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
if [ -n "${RONDA_FALLA:-}" ] && [[ "$*" == *"$RONDA_FALLA"* ]]; then exit 1; fi
exit 0
"""

ORIGEN = "87e5d751-d242-4aca-98a0-374b23df152b"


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

    def correr(*args, falla=None):
        env = dict(os.environ, RONDA_LOG=str(log))
        if falla:
            env["RONDA_FALLA"] = falla
        r = subprocess.run(["bash", str(raiz / "scripts" / "ronda_remota.sh"),
                            "http://127.1:8011", "libro.xlsx", "2026-11-30", "informe.md", *args],
                           capture_output=True, text=True, env=env)
        return r, [ln for ln in log.read_text().splitlines() if ln]
    return correr


def test_sin_origen_id_no_arranca_ni_llama_a_nada(ronda):
    r, llamadas = ronda()
    assert r.returncode == 2 and "Falta --origen-id" in r.stderr
    assert llamadas == []


def test_un_argumento_suelto_antes_del_separador_se_rechaza(ronda):
    r, llamadas = ronda("--origen-id", ORIGEN, "--muestra")
    assert r.returncode == 2 and "Argumento desconocido: --muestra" in r.stderr
    assert llamadas == []


def test_el_orden_y_el_corte_duro_del_clonado(ronda):
    r, llamadas = ronda("--origen-id", ORIGEN, "--", "--muestra")
    assert r.returncode == 6, r.stderr
    assert "falta el clonado (pieza C)" in r.stderr
    carga = "scripts/load_sac_opening.py --file libro.xlsx --corte 2026-11-30 --api-url http://127.1:8011 --muestra"
    assert llamadas == [
        "scripts/seed_sac_org.py --verificar-usuarios --api-url http://127.1:8011",
        f"{carga} --fase saldos",
        f"{carga} --fase resto",
        f"scripts/archivar_org_sac.py --modo revisar --org-id {ORIGEN} --api-url http://127.1:8011",
        f"scripts/archivar_org_sac.py --modo archivar --apply --origen-id {ORIGEN} --api-url http://127.1:8011",
        "scripts/seed_sac_org.py --apply --org-vacia --api-url http://127.1:8011",
        f"{carga} --fase saldos --apply",
        "scripts/seed_sac_org.py --apply --api-url http://127.1:8011",
    ]
    # Nunca sigue a «resto» con --apply ni a conciliar.
    assert not any("--fase resto --apply" in ln or "--conciliar" in ln for ln in llamadas)
    assert "== 4/6 provision del seeder" in r.stdout and "5/6" not in r.stdout


def test_archivar_origen_va_solo_a_archivar_y_queda_en_el_log(ronda):
    r, llamadas = ronda("--origen-id", ORIGEN, "--archivar-origen")
    assert r.returncode == 6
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
