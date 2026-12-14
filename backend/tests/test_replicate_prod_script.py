"""replicate_prod.sh con base destino (plan del corte de SAC al 30-nov, pieza A12).

Corre el script de verdad, con `ssh`, `scp`, `docker` y `alembic` reemplazados por
comandos falsos que anotan como los llamaron. No habla con el VPS ni con Docker.

Lo que se mide:
  - sin argumentos hace lo de siempre: pide el backup fresco y restaura reciclaje_db;
  - con --base, el DROP y el CREATE van SOLO contra esa base, y alembic corre contra ella;
  - --backup-automatico no llama a backup-database.sh (N4 de QA);
  - --archivo no contacta al VPS;
  - el trap borra el volcado del Mac y del contenedor tambien cuando el script falla
    o lo matan (defecto 4 de la #112), y si la base destino ya se habia borrado corta
    las conexiones de ESA base (con Ctrl-C el psql del contenedor seguiria solo);
  - un nombre de base invalido se rechaza antes de tocar nada;
  - C1 de QA: un volcado sin esquema o sin datos no se da por bueno (psql -f devuelve 0
    igual): sale con error antes de alembic;
  - N1: la lista de bases sale antes del DROP; N2: avisa si el backup automatico tiene
    6 h o mas.
"""
from __future__ import annotations

import gzip
import os
import signal
import stat
import subprocess
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "replicate_prod.sh"

SHIM = r"""#!/bin/bash
echo "$(basename "$0") $* | DATABASE_URL=${DATABASE_URL:-}" >> "$SHIM_LOG"
case "$(basename "$0")" in
  ssh)
    case "$*" in
      *backup-database.sh*) echo "✅ Backup listo" ;;
      *"ls -t"*) echo "/var/backups/ecobalance/ecobalance_2026-12-14.sql.gz" ;;
      *stat*) echo "${SHIM_EPOCH:-$(date +%s)} 2026-12-14 12:00:00.000000000 +0000" ;;
    esac ;;
  scp)
    [ -n "${SHIM_DORMIR:-}" ] && sleep "$SHIM_DORMIR"
    dest="${@: -1}"; cp "$SHIM_GZ" "$dest" ;;
  docker)
    case "$1" in
      ps) [ -z "${SHIM_SIN_CONTENEDOR:-}" ] && echo "reciclaje_dev_db" ;;
      cp) [ "${SHIM_FALLA:-}" = "cp" ] && exit 1 ;;
      exec)
        case "$*" in
          *to_regclass*) [ "${SHIM_FALLA:-}" = "verif" ] && exit 1; echo "${SHIM_TABLAS:-true true}" ;;
          *"FROM alembic_version"*) echo "${SHIM_CONTEO:-1 d8f0a2c4e6b9 15}" ;;
          *string_agg*) echo "postgres, reciclaje_coder_1, reciclaje_db" ;;
        esac ;;
    esac ;;
  alembic) : ;;
esac
exit 0
"""


@pytest.fixture
def entorno(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for nombre in ("ssh", "scp", "docker", "alembic"):
        p = bin_dir / nombre
        p.write_text(SHIM)
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
    gz = tmp_path / "volcado.sql.gz"
    with gzip.open(gz, "wt") as f:
        f.write("CREATE TABLE prueba (x int);\n")
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    log = tmp_path / "llamadas.log"
    log.write_text("")
    env = dict(os.environ)
    env.update({
        "PATH": f"{bin_dir}:{env['PATH']}",
        "SHIM_LOG": str(log),
        "SHIM_GZ": str(gz),
        "TMPDIR": str(tmp),
        "ALEMBIC": str(bin_dir / "alembic"),
    })
    for k in ("SHIM_FALLA", "SHIM_SIN_CONTENEDOR", "SHIM_DORMIR", "SHIM_TABLAS", "SHIM_CONTEO",
              "SHIM_EPOCH", "DATABASE_URL"):
        env.pop(k, None)
    return {"env": env, "log": log, "tmp": tmp, "gz": gz}


def correr(entorno, *args, **extra_env):
    env = dict(entorno["env"], **extra_env)
    r = subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=60)
    llamadas = entorno["log"].read_text().splitlines()
    return r, llamadas


def con(llamadas, texto):
    return [ln for ln in llamadas if texto in ln]


def drops(llamadas):
    return con(llamadas, "DROP DATABASE")


# --- sin argumentos: lo de siempre -------------------------------------------------

def test_sin_argumentos_pide_backup_fresco_y_restaura_reciclaje_db(entorno):
    r, llamadas = correr(entorno)
    assert r.returncode == 0, r.stderr
    assert len(con(llamadas, "backup-database.sh")) == 1
    assert len(drops(llamadas)) == 1 and '"reciclaje_db"' in drops(llamadas)[0]
    assert con(llamadas, 'CREATE DATABASE "reciclaje_db"')
    # sin --base no corre alembic (lo de hoy): solo lo recuerda
    assert not [ln for ln in llamadas if ln.startswith("alembic ")]
    assert "alembic upgrade head" in r.stdout


def test_simular_no_toca_nada_y_dice_el_destino(entorno):
    r, llamadas = correr(entorno, "--simular")
    assert r.returncode == 0, r.stderr
    assert llamadas == []
    assert "Base destino: reciclaje_db" in r.stdout
    assert "se llama a backup-database.sh" in r.stdout


# --- --base: solo esa base ---------------------------------------------------------

def test_base_borra_y_crea_solo_la_pedida_y_corre_alembic_contra_ella(entorno):
    r, llamadas = correr(entorno, "--base", "reciclaje_coder_1", "--backup-automatico")
    assert r.returncode == 0, r.stderr
    assert len(drops(llamadas)) == 1 and '"reciclaje_coder_1"' in drops(llamadas)[0]
    assert not con(llamadas, "reciclaje_db")
    creates = con(llamadas, "CREATE DATABASE")
    assert len(creates) == 1 and '"reciclaje_coder_1"' in creates[0]
    restaura = con(llamadas, "-d reciclaje_coder_1 -f")
    assert len(restaura) == 1
    alembic = con(llamadas, "alembic upgrade head")
    assert len(alembic) == 1 and alembic[0].endswith("@localhost:5434/reciclaje_coder_1")


def test_backup_automatico_no_llama_a_backup_database(entorno):
    """N4 de QA: con la opcion, la replica solo lee produccion."""
    r, llamadas = correr(entorno, "--base", "reciclaje_coder_1", "--backup-automatico")
    assert r.returncode == 0, r.stderr
    assert con(llamadas, "ssh") and con(llamadas, "scp")  # control positivo: si leyo el VPS
    assert not con(llamadas, "backup-database.sh")
    assert "NO se llama a backup-database.sh" in r.stdout
    assert "Backup automatico: ecobalance_2026-12-14.sql.gz" in r.stdout


def test_archivo_no_contacta_al_vps(entorno):
    r, llamadas = correr(entorno, "--base", "reciclaje_ensayo", "--archivo", str(entorno["gz"]))
    assert r.returncode == 0, r.stderr
    assert not con(llamadas, "ssh ") and not con(llamadas, "scp ")
    assert len(drops(llamadas)) == 1 and '"reciclaje_ensayo"' in drops(llamadas)[0]


# --- el trap -----------------------------------------------------------------------

def test_exito_no_deja_volcado(entorno):
    r, llamadas = correr(entorno, "--base", "reciclaje_ensayo", "--archivo", str(entorno["gz"]))
    assert r.returncode == 0
    assert list(entorno["tmp"].iterdir()) == []
    assert con(llamadas, "docker exec reciclaje_dev_db rm -f /tmp/restore_reciclaje_ensayo_")
    assert not con(llamadas, "pg_terminate_backend")
    assert "ATENCION" not in r.stdout


def test_falla_a_mitad_borra_el_volcado_del_mac_y_del_contenedor(entorno):
    r, llamadas = correr(entorno, "--base", "reciclaje_ensayo", "--archivo", str(entorno["gz"]), SHIM_FALLA="cp")
    assert r.returncode != 0
    # control positivo: llego a crear el volcado (gunzip) y a intentar copiarlo
    assert con(llamadas, "docker cp")
    assert list(entorno["tmp"].iterdir()) == []
    assert con(llamadas, "docker exec reciclaje_dev_db rm -f /tmp/restore_reciclaje_ensayo_")
    assert "Limpieza: volcado borrado" in r.stdout
    # la base destino ya se borro: el trap corta sus conexiones, solo las de esa base
    cortes = con(llamadas, "pg_terminate_backend")
    assert len(cortes) == 1 and "datname = 'reciclaje_ensayo'" in cortes[0]
    assert "reciclaje_ensayo quedo incompleta" in r.stdout


def test_sin_contenedor_sale_antes_de_bajar_y_sin_dejar_nada(entorno):
    r, llamadas = correr(entorno, "--base", "reciclaje_ensayo", "--backup-automatico", SHIM_SIN_CONTENEDOR="1")
    assert r.returncode == 1
    assert not con(llamadas, "scp")
    assert list(entorno["tmp"].iterdir()) == []
    assert not drops(llamadas) and not con(llamadas, "pg_terminate_backend")


def test_matarlo_con_sigterm_tambien_limpia(entorno):
    env = dict(entorno["env"], SHIM_DORMIR="2")
    p = subprocess.Popen(["bash", str(SCRIPT), "--base", "reciclaje_ensayo", "--backup-automatico"],
                         env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    limite = time.time() + 20
    while not con(entorno["log"].read_text().splitlines(), "scp") and time.time() < limite:
        time.sleep(0.05)
    # control positivo: el script ya creo su directorio temporal
    assert list(entorno["tmp"].iterdir()) != []
    p.send_signal(signal.SIGTERM)
    salida, _ = p.communicate(timeout=30)
    assert p.returncode == 143
    assert list(entorno["tmp"].iterdir()) == []
    assert "Limpieza: volcado borrado" in salida


def test_volcado_corrupto_no_borra_la_base(entorno, tmp_path):
    """El volcado se descomprime ANTES del DROP: un .gz corrupto no deja la base destino
    borrada (P9 de la matriz de plantado)."""
    malo = tmp_path / "corrupto.sql.gz"
    malo.write_bytes(os.urandom(4096))
    r, llamadas = correr(entorno, "--base", "reciclaje_ensayo", "--archivo", str(malo))
    assert r.returncode != 0
    assert not drops(llamadas) and not con(llamadas, "CREATE DATABASE")
    assert not con(llamadas, "pg_terminate_backend")  # la base no se toco
    assert "quedo incompleta" not in r.stdout
    assert "completada" not in r.stdout
    assert list(entorno["tmp"].iterdir()) == []


# --- argumentos ----------------------------------------------------------------------

@pytest.mark.parametrize("base", ["Reciclaje", "x;drop", "1abc", "", "postgres", "template1"])
def test_base_invalida_se_rechaza_sin_tocar_nada(entorno, base):
    r, llamadas = correr(entorno, "--base", base)
    assert r.returncode == 2
    assert llamadas == []


def test_backup_automatico_y_archivo_se_excluyen(entorno):
    r, llamadas = correr(entorno, "--backup-automatico", "--archivo", str(entorno["gz"]))
    assert r.returncode == 2 and llamadas == []


def test_archivo_inexistente_se_rechaza(entorno):
    r, llamadas = correr(entorno, "--archivo", "/no/existe.sql.gz")
    assert r.returncode == 2 and llamadas == []


def test_argumento_desconocido_se_rechaza(entorno):
    r, llamadas = correr(entorno, "--reset")
    assert r.returncode == 2 and llamadas == []


# --- C1 de QA: la restauracion se verifica antes de alembic ----------------------------

def test_exito_imprime_revision_y_organizaciones(entorno):
    r, llamadas = correr(entorno, "--base", "reciclaje_ensayo", "--archivo", str(entorno["gz"]))
    assert r.returncode == 0, r.stderr
    assert "Restaurado: alembic_version=d8f0a2c4e6b9 (filas: 1), organizations=15" in r.stdout
    i_verif = llamadas.index(con(llamadas, "to_regclass")[0])
    i_alembic = llamadas.index(con(llamadas, "alembic upgrade head")[0])
    assert llamadas.index(con(llamadas, "-d reciclaje_ensayo -f")[0]) < i_verif < i_alembic


@pytest.mark.parametrize("extra, mensaje", [
    ({"SHIM_TABLAS": "false false"}, "no hay alembic_version: la restauracion no trajo el esquema."),
    ({"SHIM_TABLAS": "true false"}, "no hay organizations: la restauracion no trajo el esquema."),
    ({"SHIM_CONTEO": "0 - 3"}, "alembic_version tiene 0 filas y se espera 1"),
    ({"SHIM_CONTEO": "2 abc 3"}, "alembic_version tiene 2 filas y se espera 1"),
    ({"SHIM_CONTEO": "1 d8f0a2c4e6b9 0"}, "organizations no tiene filas: el volcado no trajo datos."),
    ({"SHIM_FALLA": "verif"}, "no se pudo consultar reciclaje_ensayo despues de restaurar."),
], ids=["sin-esquema", "sin-organizations", "alembic-vacia", "alembic-doble", "orgs-vacia", "consulta-falla"])
def test_restauracion_invalida_corta_antes_de_alembic(entorno, extra, mensaje):
    r, llamadas = correr(entorno, "--base", "reciclaje_ensayo", "--archivo", str(entorno["gz"]), **extra)
    assert r.returncode == 1
    assert "ERROR: " + mensaje in r.stdout
    assert not con(llamadas, "alembic upgrade head")
    assert "completada" not in r.stdout
    # la base ya se borro: el trap corta sus conexiones y avisa
    assert con(llamadas, "pg_terminate_backend")
    assert "reciclaje_ensayo quedo incompleta" in r.stdout
    assert list(entorno["tmp"].iterdir()) == []


def test_sin_base_tambien_verifica(entorno):
    """El camino de siempre (reciclaje_db, sin alembic) tambien corta si no vino nada."""
    r, _ = correr(entorno, "--archivo", str(entorno["gz"]), SHIM_TABLAS="false false")
    assert r.returncode == 1
    assert "no hay alembic_version" in r.stdout and "completada" not in r.stdout


# --- N1 y N2 -------------------------------------------------------------------------

def test_lista_las_bases_antes_del_drop(entorno):
    r, llamadas = correr(entorno, "--base", "reciclaje_ensayo", "--archivo", str(entorno["gz"]))
    assert r.returncode == 0
    assert "Bases en reciclaje_dev_db: postgres, reciclaje_coder_1, reciclaje_db" in r.stdout
    assert llamadas.index(con(llamadas, "string_agg")[0]) < llamadas.index(drops(llamadas)[0])


def test_backup_automatico_viejo_avisa(entorno):
    viejo = str(int(time.time()) - 7 * 3600)
    r, _ = correr(entorno, "--base", "reciclaje_ensayo", "--backup-automatico", SHIM_EPOCH=viejo)
    assert r.returncode == 0, r.stderr
    assert "AVISO: el backup tiene 7 h" in r.stdout


def test_backup_automatico_reciente_no_avisa(entorno):
    r, _ = correr(entorno, "--base", "reciclaje_ensayo", "--backup-automatico")
    assert r.returncode == 0, r.stderr
    assert "AVISO" not in r.stdout
