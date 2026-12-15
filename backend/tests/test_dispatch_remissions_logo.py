"""Remisiones, entrega C: direccion y logo de la empresa que factura (punto 2 de Gustavo).

Plan: docs/planes/plan-remisiones-cierre-gustavo.md §4. Matriz:
docs/planes/matriz-plantado-remisiones-logo.md (T1–T9, T3b de C6, T6b de L2).
El logo vive en UPLOAD_DIR/remission-logos/{org}/{uuid}.{ext}; la respuesta solo dice `has_logo`.
"""
import io
import os

import pytest

from app.core.config import settings
from app.models.dispatch_remission import BillingCompany
from app.services.dispatch_remission import LOGO_MAX_BYTES
from tests.test_dispatch_remissions import URL, _member

COMPANIES = f"{URL}/billing-companies"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


@pytest.fixture(autouse=True)
def _flags(db_session, test_organization):
    test_organization.settings = {"remissions_enabled": True}
    db_session.commit()


@pytest.fixture(autouse=True)
def uploads(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture
def company(client, org_headers):
    r = client.post(COMPANIES, headers=org_headers, json={"name": "ADEVOLVER", "nit": "901.132.602-9"})
    assert r.status_code == 201, r.text
    return r.json()


def _put(client, headers, cid, name, content, expect=200):
    r = client.put(f"{COMPANIES}/{cid}/logo", headers=headers,
                   files={"file": (name, io.BytesIO(content), "application/octet-stream")})
    assert r.status_code == expect, r.text
    return r.json()


def _files(uploads):
    return sorted(str(p.relative_to(uploads)) for p in uploads.rglob("*") if p.is_file())


def _row(db_session, cid):
    db_session.expire_all()
    return db_session.get(BillingCompany, cid)


class TestDireccion:
    def test_t1_direccion_en_crear_editar_y_borrar(self, client, org_headers):
        r = client.post(COMPANIES, headers=org_headers, json={"name": "COREMUNDO", "address": " CLL 90B #10 SUR 245 "})
        assert r.status_code == 201, r.text
        c = r.json()
        assert c["address"] == "CLL 90B #10 SUR 245"
        r = client.patch(f"{COMPANIES}/{c['id']}", headers=org_headers, json={"address": "CALLE 39 N°27 100 BG 03"})
        assert r.json()["address"] == "CALLE 39 N°27 100 BG 03"
        r = client.patch(f"{COMPANIES}/{c['id']}", headers=org_headers, json={"address": None})
        assert r.json()["address"] is None


class TestLogo:
    def test_t2_png_jpg_y_jpeg_suben_y_se_bajan_iguales(self, client, org_headers, company, uploads):
        for name, content in (("logo.png", PNG), ("logo.JPG", JPG), ("foto.jpeg", JPG + b"jpeg")):
            got = _put(client, org_headers, company["id"], name, content)
            assert got["has_logo"] is True and got["logo_updated_at"]
            r = client.get(f"{COMPANIES}/{company['id']}/logo", headers=org_headers)
            assert r.status_code == 200 and r.content == content
        assert len(_files(uploads)) == 1  # cada reemplazo borro el anterior

    def test_t3_reemplazar_borra_el_anterior_despues_del_commit(
        self, client, org_headers, company, uploads, db_session,
    ):
        _put(client, org_headers, company["id"], "a.png", PNG)
        (old,) = _files(uploads)
        _put(client, org_headers, company["id"], "b.jpg", JPG)
        (new,) = _files(uploads)
        assert new != old and new.endswith(".jpg")
        assert _row(db_session, company["id"]).logo_path == new
        assert new.startswith(f"remission-logos/{_row(db_session, company['id']).organization_id}/")

    def test_t3b_si_el_commit_falla_queda_el_anterior(
        self, client, org_headers, company, uploads, db_session, monkeypatch,
    ):
        _put(client, org_headers, company["id"], "a.png", PNG)
        (old,) = _files(uploads)
        from sqlalchemy.orm import Session

        real_commit = Session.commit

        def boom(self):
            raise RuntimeError("commit caido")

        monkeypatch.setattr(Session, "commit", boom)
        r = client.put(f"{COMPANIES}/{company['id']}/logo", headers=org_headers,
                       files={"file": ("b.jpg", io.BytesIO(JPG), "image/jpeg")})
        monkeypatch.setattr(Session, "commit", real_commit)
        assert r.status_code == 500, r.text
        assert _files(uploads) == [old]  # el anterior sigue y el nuevo no quedo huerfano
        assert _row(db_session, company["id"]).logo_path == old

    @pytest.mark.parametrize("name,content", [
        ("logo.png", b"%PDF-1.4 esto es un pdf"),
        ("logo.png", b"hola, soy un texto"),
        ("logo.gif", PNG),
        ("logo", PNG),
        ("logo.jpg", PNG),
    ])
    def test_t4_tipo_invalido_da_422_y_nada_en_disco(self, client, org_headers, company, uploads, name, content):
        _put(client, org_headers, company["id"], name, content, expect=422)
        assert _files(uploads) == []

    def test_t5_tope_de_1_mb(self, client, org_headers, company, uploads):
        _put(client, org_headers, company["id"], "grande.png", PNG + b"\x00" * (LOGO_MAX_BYTES - len(PNG) + 1), expect=422)
        assert _files(uploads) == []
        _put(client, org_headers, company["id"], "justo.png", PNG + b"\x00" * (LOGO_MAX_BYTES - len(PNG)))
        assert len(_files(uploads)) == 1

    def test_t6_quitar(self, client, org_headers, company, uploads):
        _put(client, org_headers, company["id"], "a.png", PNG)
        r = client.delete(f"{COMPANIES}/{company['id']}/logo", headers=org_headers)
        assert r.status_code == 200 and r.json()["has_logo"] is False and r.json()["logo_updated_at"] is None
        assert _files(uploads) == []
        assert client.get(f"{COMPANIES}/{company['id']}/logo", headers=org_headers).status_code == 404

    def test_t6b_archivo_que_falta_en_disco_da_404(self, client, org_headers, company, uploads):
        _put(client, org_headers, company["id"], "a.png", PNG)
        (rel,) = _files(uploads)
        os.remove(uploads / rel)
        r = client.get(f"{COMPANIES}/{company['id']}/logo", headers=org_headers)
        assert r.status_code == 404, r.text
        listed = client.get(COMPANIES, headers=org_headers).json()
        assert next(c for c in listed if c["id"] == company["id"])["has_logo"] is True

    def test_t7_otra_organizacion_da_404(self, client, org_headers, company, db_session, test_organization2, uploads):
        test_organization2.settings = {"remissions_enabled": True}
        db_session.commit()
        otra = _member(db_session, test_organization2.id, "otra", [
            "dispatch_remissions.view", "dispatch_remissions.configure"])
        _put(client, org_headers, company["id"], "a.png", PNG)
        cid = company["id"]
        assert client.get(f"{COMPANIES}/{cid}/logo", headers=otra).status_code == 404
        assert client.put(f"{COMPANIES}/{cid}/logo", headers=otra,
                          files={"file": ("b.png", io.BytesIO(PNG), "image/png")}).status_code == 404
        assert client.delete(f"{COMPANIES}/{cid}/logo", headers=otra).status_code == 404
        assert len(_files(uploads)) == 1
        assert client.get(f"{COMPANIES}/{cid}/logo", headers=org_headers).status_code == 200

    def test_t8_permisos_con_control_positivo(self, client, org_headers, company, db_session, test_organization):
        _put(client, org_headers, company["id"], "a.png", PNG)
        cid = company["id"]
        sin = _member(db_session, test_organization.id, "sinvista", ["sales.view"])
        vista = _member(db_session, test_organization.id, "convista", ["dispatch_remissions.view"])
        conf = _member(db_session, test_organization.id, "conconf", [
            "dispatch_remissions.view", "dispatch_remissions.configure"])
        assert client.get(f"{COMPANIES}/{cid}/logo", headers=sin).status_code == 403
        assert client.get(f"{COMPANIES}/{cid}/logo", headers=vista).status_code == 200
        assert client.put(f"{COMPANIES}/{cid}/logo", headers=vista,
                          files={"file": ("b.png", io.BytesIO(PNG), "image/png")}).status_code == 403
        assert client.delete(f"{COMPANIES}/{cid}/logo", headers=vista).status_code == 403
        assert client.put(f"{COMPANIES}/{cid}/logo", headers=conf,
                          files={"file": ("b.png", io.BytesIO(PNG), "image/png")}).status_code == 200
        assert client.delete(f"{COMPANIES}/{cid}/logo", headers=conf).status_code == 200

    def test_t9_ninguna_respuesta_trae_la_ruta(self, client, org_headers, company):
        bodies = [_put(client, org_headers, company["id"], "a.png", PNG)]
        bodies.append(client.get(COMPANIES, headers=org_headers, params={"include_inactive": True}).json())
        bodies.append(client.patch(f"{COMPANIES}/{company['id']}", headers=org_headers, json={"site": "X"}).json())
        r = client.post(COMPANIES, headers=org_headers, json={"name": "OTRA"})
        bodies.append(r.json())
        for body in bodies:
            text = str(body)
            assert "logo_path" not in text and "remission-logos" not in text, text
