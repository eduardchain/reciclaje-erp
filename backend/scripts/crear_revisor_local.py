#!/usr/bin/env python
"""
Superusuario de revision de localhost, SOLO en la copia local de las rondas
(C2 del plan del corte al 30-nov, docs/planes/plan-sac-corte-30nov.md §7).

La replica trae los superusuarios de prod con su hash, y una ronda local nunca
se autentica con una clave de prod. Este paso crea (o pone al dia) el usuario de
revision de siempre, como superusuario, para que las rondas corran con el en
`SEED_SU_EMAIL` / `SEED_SU_PASSWORD`. Como es superusuario ve la SAC nueva sin
ser miembro: no se agrega a ninguna org, y por eso queda fuera de `--comparar`,
del clonado y del manifiesto, que toman los miembros de la org.

Doble guarda, antes de abrir una conexion:
- el host de la base es local (localhost, 127.0.0.1 o ::1);
- la base es exactamente una de `BASES_PERMITIDAS` (hoy, `reciclaje_coder_1`).
  `reciclaje_db` (la copia de desarrollo de todos) y cualquier otra se niegan.

Y dos mas, ya conectado: un usuario que ya existe solo se pone al dia si es el
revisor que crea este paso (`full_name` == NOMBRE_REVISOR), y nunca si es
miembro de alguna org. Un superusuario de la replica suele no tener membresias:
si SEED_SU_EMAIL trajera su email por error, sin la guarda del nombre este paso
le reescribiria la clave en la copia (C1 de QA 1).

La clave sale SOLO del entorno, nunca de argv (#137), y no se imprime.

Uso (desde backend/):
    SEED_SU_EMAIL=admin.revision@example.com SEED_SU_PASSWORD=... \\
        ./venv/bin/python scripts/crear_revisor_local.py \\
        --database-url postgresql://admin:localdev123@localhost:5434/reciclaje_coder_1
"""
import argparse
import logging
import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.security import get_password_hash  # noqa: E402
from app.models.user import OrganizationMember, User  # noqa: E402

HOSTS_LOCALES = {"localhost", "127.0.0.1", "::1"}
#: Bases donde este paso puede escribir. Una base nueva se agrega aca a
#: proposito, nunca por un argumento.
BASES_PERMITIDAS = {"reciclaje_coder_1"}
NOMBRE_REVISOR = "Revisión localhost"
CLAVE_MIN = 6  # el minimo de ChangePassword (#85)


def validar_destino(url_texto: str) -> URL:
    """La doble guarda. El mensaje muestra la URL sin la clave."""
    try:
        url = make_url(url_texto)
    except Exception:
        raise SystemExit("--database-url no es una URL de base de datos")
    visible = url.render_as_string(hide_password=True)
    if not url.drivername.startswith("postgresql"):
        raise SystemExit(f"{visible}: solo PostgreSQL")
    if url.host not in HOSTS_LOCALES:
        raise SystemExit(f"{visible}: el host «{url.host}» no es local; este paso es solo local")
    if url.database not in BASES_PERMITIDAS:
        raise SystemExit(
            f"{visible}: la base «{url.database}» no está en {sorted(BASES_PERMITIDAS)}; "
            "este paso escribe solo en la copia de las rondas"
        )
    return url


def credenciales(env) -> tuple[str, str]:
    email = (env.get("SEED_SU_EMAIL") or "").strip().lower()
    clave = env.get("SEED_SU_PASSWORD") or ""
    if not email or not clave:
        raise SystemExit("Faltan SEED_SU_EMAIL y/o SEED_SU_PASSWORD en el entorno")
    if len(clave) < CLAVE_MIN:
        raise SystemExit(f"SEED_SU_PASSWORD tiene menos de {CLAVE_MIN} caracteres")
    return email, clave


def upsert_revisor(db: Session, email: str, clave: str) -> str:
    """Crea o pone al dia el superusuario. Devuelve «creado» o «actualizado».
    No hace commit: lo decide quien llama."""
    user = db.execute(select(User).where(func.lower(User.email) == email)).scalar_one_or_none()
    if user is None:
        db.add(User(email=email, hashed_password=get_password_hash(clave),
                    full_name=NOMBRE_REVISOR, is_active=True, is_superuser=True))
        db.flush()
        return "creado"
    if user.full_name != NOMBRE_REVISOR:
        raise SystemExit(
            f"{email} ya existe y no lo creó este paso (su nombre no es «{NOMBRE_REVISOR}»): "
            "puede ser un usuario de la réplica y su clave no se toca. Use el email del revisor"
        )
    miembro = db.execute(
        select(func.count()).select_from(OrganizationMember).where(OrganizationMember.user_id == user.id)
    ).scalar_one()
    if miembro:
        raise SystemExit(
            f"{email} es miembro de {miembro} org(s): es un usuario de la réplica y su clave no "
            "se toca. Use el usuario de revisión, que no es miembro de ninguna"
        )
    user.hashed_password = get_password_hash(clave)
    user.is_active = True
    user.is_superuser = True
    db.flush()
    return "actualizado"


def main(argv=None, env=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--database-url", required=True,
                    help="base local de las rondas (se valida antes de conectar)")
    args = ap.parse_args(argv)
    url = validar_destino(args.database_url)
    email, clave = credenciales(os.environ if env is None else env)
    engine = create_engine(url)
    try:
        with Session(engine) as db:
            que = upsert_revisor(db, email, clave)
            db.commit()
    finally:
        engine.dispose()
    logging.info(f"Superusuario de revisión {email}: {que} en "
                 f"{url.render_as_string(hide_password=True)} (sin membresías)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
