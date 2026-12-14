"""
C2 del plan del corte al 30-nov: el superusuario de revision de localhost.

Las guardas (`validar_destino`, `credenciales`, `main` antes de conectar) son
puras. El upsert corre contra la base de test con `db_session`: crea, pone al
dia, y se niega a tocar a un usuario que es miembro de alguna org.
"""
import importlib.util
import pathlib

import pytest
from sqlalchemy import select

from app.core.security import get_password_hash, verify_password
from app.models.user import OrganizationMember, User

_SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "crear_revisor_local.py"
_spec = importlib.util.spec_from_file_location("crear_revisor_local", _SCRIPT)
R = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(R)

OK = "postgresql://admin:localdev123@localhost:5434/reciclaje_coder_1"
ENV = {"SEED_SU_EMAIL": "Revisor.Prueba@Example.com", "SEED_SU_PASSWORD": "revision123"}


class TestGuardaDeDestino:
    @pytest.mark.parametrize("url", [OK, OK.replace("localhost", "127.0.0.1")])
    def test_la_copia_de_las_rondas_pasa(self, url):
        assert R.validar_destino(url).database == "reciclaje_coder_1"

    @pytest.mark.parametrize("url, motivo", [
        (OK.replace("reciclaje_coder_1", "reciclaje_db"), "no está en"),
        (OK.replace("reciclaje_coder_1", "reciclaje_coder_2"), "no está en"),
        (OK.replace("localhost", "76.13.118.195"), "no es local"),
        (OK.replace("localhost", "db.ejemplo.com"), "no es local"),
        ("sqlite:///reciclaje_coder_1", "solo PostgreSQL"),
        ("esto no es una url", "no es una URL"),
    ])
    def test_lo_demas_se_niega(self, url, motivo):
        with pytest.raises(SystemExit, match=motivo):
            R.validar_destino(url)

    def test_el_mensaje_no_muestra_la_clave_de_la_base(self):
        with pytest.raises(SystemExit) as e:
            R.validar_destino(OK.replace("localhost", "76.13.118.195"))
        assert "localdev123" not in str(e.value)


class TestCredenciales:
    def test_salen_del_entorno(self):
        assert R.credenciales(ENV) == ("revisor.prueba@example.com", "revision123")

    @pytest.mark.parametrize("env", [{}, {"SEED_SU_EMAIL": "a@b.co"}, {"SEED_SU_PASSWORD": "revision123"}])
    def test_sin_las_dos_se_niega(self, env):
        with pytest.raises(SystemExit, match="Faltan"):
            R.credenciales(env)

    def test_clave_corta_se_niega_sin_mostrarla(self):
        with pytest.raises(SystemExit) as e:
            R.credenciales({"SEED_SU_EMAIL": "a@b.co", "SEED_SU_PASSWORD": "abc12"})
        assert "abc12" not in str(e.value)


class TestMainNoConectaSiLaGuardaFalla:
    def test_base_ajena_no_llega_a_create_engine(self, monkeypatch):
        llamadas = []
        monkeypatch.setattr(R, "create_engine", lambda *a, **k: llamadas.append(a))
        with pytest.raises(SystemExit, match="no está en"):
            R.main(["--database-url", OK.replace("reciclaje_coder_1", "reciclaje_db")], env=ENV)
        assert llamadas == []

    def test_sin_credenciales_no_llega_a_create_engine(self, monkeypatch):
        llamadas = []
        monkeypatch.setattr(R, "create_engine", lambda *a, **k: llamadas.append(a))
        with pytest.raises(SystemExit, match="Faltan"):
            R.main(["--database-url", OK], env={})
        assert llamadas == []


def _usuario(db, email):
    return db.execute(select(User).where(User.email == email)).scalar_one_or_none()


class TestUpsert:
    def test_crea_un_superusuario_sin_membresias(self, db_session):
        assert R.upsert_revisor(db_session, "revisor.nuevo@example.com", "revision123") == "creado"
        u = _usuario(db_session, "revisor.nuevo@example.com")
        assert u.is_superuser and u.is_active
        assert verify_password("revision123", u.hashed_password)
        n = db_session.execute(select(OrganizationMember).where(OrganizationMember.user_id == u.id)).all()
        assert n == []

    def test_pone_al_dia_al_revisor_que_ya_existe(self, db_session):
        db_session.add(User(email="revisor.viejo@example.com", hashed_password=get_password_hash("otra-clave"),
                            full_name=R.NOMBRE_REVISOR, is_active=False, is_superuser=False))
        db_session.flush()
        assert R.upsert_revisor(db_session, "revisor.viejo@example.com", "revision123") == "actualizado"
        u = _usuario(db_session, "revisor.viejo@example.com")
        assert u.is_superuser and u.is_active
        assert verify_password("revision123", u.hashed_password)
        assert not verify_password("otra-clave", u.hashed_password)

    def test_el_email_se_compara_sin_mayusculas(self, db_session):
        db_session.add(User(email="Revisor.Mixto@Example.com", hashed_password=get_password_hash("x" * 8),
                            full_name=R.NOMBRE_REVISOR))
        db_session.flush()
        assert R.upsert_revisor(db_session, "revisor.mixto@example.com", "revision123") == "actualizado"
        assert len(db_session.execute(select(User).where(User.email.ilike("revisor.mixto@example.com"))).all()) == 1

    def test_un_miembro_de_una_org_no_se_toca(self, db_session, test_user, test_organization):
        # Con el nombre del revisor, para que la que frene sea la guarda de membresias.
        test_user.full_name = R.NOMBRE_REVISOR
        db_session.flush()
        hash_antes = test_user.hashed_password
        with pytest.raises(SystemExit, match="es miembro de 1 org"):
            R.upsert_revisor(db_session, test_user.email.lower(), "revision123")
        db_session.refresh(test_user)
        assert test_user.hashed_password == hash_antes and not test_user.is_superuser

    def test_un_superusuario_de_la_replica_sin_membresias_no_se_toca(self, db_session):
        """C1 de QA 1: el superusuario de prod que trae la replica no es miembro de
        ninguna org; si SEED_SU_EMAIL trajera su email, la guarda del nombre lo frena."""
        hash_antes = get_password_hash("clave-de-prod")
        db_session.add(User(email="su.prod@example.com", hashed_password=hash_antes,
                            full_name="Superusuario Prod", is_active=True, is_superuser=True))
        db_session.flush()
        usuarios_antes = len(db_session.execute(select(User)).all())
        with pytest.raises(SystemExit, match="no lo creó este paso") as exc:
            R.upsert_revisor(db_session, "su.prod@example.com", "revision123")
        # SystemExit con mensaje = el proceso sale con 1 (distinto de 0)
        assert isinstance(exc.value.code, str) and exc.value.code
        assert not db_session.new and not db_session.dirty  # no quedo nada por escribir
        u = _usuario(db_session, "su.prod@example.com")
        db_session.refresh(u)
        assert u.hashed_password == hash_antes and u.full_name == "Superusuario Prod"
        assert len(db_session.execute(select(User)).all()) == usuarios_antes

    def test_sin_nombre_tampoco_se_toca(self, db_session):
        db_session.add(User(email="sin.nombre@example.com", hashed_password=get_password_hash("x" * 8)))
        db_session.flush()
        with pytest.raises(SystemExit, match="no lo creó este paso"):
            R.upsert_revisor(db_session, "sin.nombre@example.com", "revision123")
