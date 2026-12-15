#!/usr/bin/env python3
"""
Carga de destinos de las remisiones de despacho desde la hoja TERCEROS del Excel
de remisiones de Costa (columnas SIGLA, NIT, DV, CLIENTE, DIRECCION, CIUDAD).

Solo CREA destinos, por la API. No edita ni desactiva ninguno: si la sigla ya
existe (sin mirar mayusculas, tildes ni espacios), la salta. Correrlo dos veces
no duplica nada. El Excel solo se lee (openpyxl, sin ejecutar macros); es un
archivo del cliente y no se commitea.

Requisitos: la organizacion con `remissions_enabled` encendido.

La clave del superusuario sale SOLO del entorno (SEED_SU_PASSWORD; por argumento
se rechaza, #137) y el email, de SEED_SU_EMAIL o de --superuser-email.

Uso (desde backend/):
  # Sin red: lee el Excel y muestra lo que cargaria
  ./venv/bin/python scripts/load_costa_destinations.py --xlsx "<ruta.xlsm>"
  # Aplicar
  SEED_SU_EMAIL=... SEED_SU_PASSWORD=... ./venv/bin/python scripts/load_costa_destinations.py \\
      --xlsx "<ruta.xlsm>" --api-url https://... --org-id <uuid> --apply
"""
import argparse
import os
import sys
from pathlib import Path

import openpyxl
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import seed_sac_org as seed  # noqa: E402
from app.services.retention_entities import normalize_entity_name  # noqa: E402

SHEET = "TERCEROS"
HEADERS = ("SIGLA", "NIT", "DV", "CLIENTE", "DIRECCION", "CIUDAD")
FIELDS = ("short_name", "nit", "dv", "legal_name", "address", "city")


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value).split())


def read_destinations(path: str) -> list[dict]:
    """Las filas de la hoja TERCEROS con sigla. Falla si cambiaron las columnas."""
    book = openpyxl.load_workbook(path, read_only=True, data_only=True, keep_vba=False)
    rows = book[SHEET].iter_rows(min_row=2, max_col=7, values_only=True)
    header = tuple(_text(v).upper() for v in next(rows))[1:7]
    if header != HEADERS:
        raise SystemExit(f"La hoja {SHEET} no tiene las columnas esperadas: {header}")
    destinations = []
    for row in rows:
        data = {field: _text(value) for field, value in zip(FIELDS, row[1:7])}
        if not data["short_name"]:
            continue
        data["legal_name"] = data["legal_name"] or data["short_name"]
        destinations.append({k: (v or None) for k, v in data.items()})
    return destinations


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--xlsx", required=True)
    parser.add_argument("--api-url")
    parser.add_argument("--org-id")
    parser.add_argument("--apply", action="store_true", help="Sin esto no escribe nada")
    parser.add_argument("--superuser-email", default=os.environ.get("SEED_SU_EMAIL"))
    parser.add_argument("--superuser-password", default=None, help=argparse.SUPPRESS)
    args = parser.parse_args()
    seed.rechazar_clave_en_argv(args)

    destinations = read_destinations(args.xlsx)
    names = [normalize_entity_name(d["short_name"]) for d in destinations]
    repeated = sorted({d["short_name"] for d, n in zip(destinations, names) if names.count(n) > 1})
    print(f"Excel: {len(destinations)} destinos" + (f" · siglas repetidas: {repeated}" if repeated else ""))
    if not args.apply:
        for d in destinations:
            print(f"  {d['short_name']:<24} NIT {d['nit'] or '-'}-{d['dv'] or '-'} · {d['legal_name']} · {d['city'] or '-'}")
        print("Simulacion: no se escribio nada (falta --apply).")
        return

    password = os.environ.get("SEED_SU_PASSWORD")
    if not (args.api_url and args.org_id and args.superuser_email and password):
        raise SystemExit("Faltan --api-url, --org-id y SEED_SU_EMAIL/SEED_SU_PASSWORD en el entorno.")
    base = args.api_url.rstrip("/") + seed.API_PREFIX
    session = requests.Session()
    login = session.post(f"{base}/auth/login/json", json={"email": args.superuser_email, "password": password})
    if login.status_code != 200:
        raise SystemExit(f"Login fallo [{login.status_code}]")
    session.headers.update({
        "Authorization": f"Bearer {login.json()['access_token']}",
        "X-Organization-ID": args.org_id,
    })
    url = f"{base}/dispatch-remissions/destinations"
    current = session.get(url, params={"include_inactive": True})
    if current.status_code != 200:
        raise SystemExit(f"No se pudieron leer los destinos [{current.status_code}]: {current.text[:300]}")
    known = {normalize_entity_name(d["short_name"]) for d in current.json()}

    created = skipped = failed = 0
    for destination, name in zip(destinations, names):
        if name in known:
            skipped += 1
            continue
        known.add(name)
        response = session.post(url, json=destination)
        if response.status_code == 201:
            created += 1
        else:
            failed += 1
            print(f"  ERROR {destination['short_name']}: [{response.status_code}] {response.text[:200]}")
    total = len(session.get(url, params={"include_inactive": True}).json())
    print(f"Creados {created} · ya existian {skipped} · errores {failed} · destinos en la organizacion {total}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
