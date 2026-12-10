"""
Aviso de pasa mano repetido (plan-aviso-pasamano-parecido.md).

Caso real: el mismo viaje capturado dos veces como doble partida, las dos liquidadas. El
sistema avisa (en la respuesta HTTP y antes de guardar) y NUNCA bloquea.

Los avisos se leen siempre de la respuesta HTTP, no del retorno del servicio.
"""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.security import create_access_token, get_password_hash
from app.models import BusinessUnit, DoubleEntry, DoubleEntryLine, Material, MaterialCategory, ThirdParty
from app.models.permission import Permission
from app.models.role import Role, RolePermission
from app.models.user import OrganizationMember, User
from app.utils.dates import business_today
from tests.conftest import create_third_party_with_category

URL = "/api/v1/double-entries"
CHECK = f"{URL}/check-similar"
DAY = business_today() - timedelta(days=30)


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------

def _third(db, org_id, name, behavior):
    tp = create_third_party_with_category(db, org_id, name, behavior)
    db.commit()
    return tp


@pytest.fixture
def world(db_session, test_organization):
    """Proveedor y cliente (dos de cada uno) y tres materiales (dos en kg, uno por unidad)."""
    org = test_organization.id
    category = MaterialCategory(id=uuid4(), name="Chatarra", organization_id=org, is_active=True)
    unit = BusinessUnit(id=uuid4(), name="Unidad Principal", organization_id=org, is_active=True)
    db_session.add_all([category, unit])
    db_session.commit()

    def material(code, default_unit):
        m = Material(
            id=uuid4(), code=code, name=code, default_unit=default_unit, current_stock=Decimal("0"),
            current_average_cost=Decimal("900"), category_id=category.id, business_unit_id=unit.id,
            organization_id=org, is_active=True,
        )
        db_session.add(m)
        db_session.commit()
        return m.id

    return {
        "org": org,
        "supplier": _third(db_session, org, "Proveedor Uno", "material_supplier").id,
        "supplier2": _third(db_session, org, "Proveedor Dos", "material_supplier").id,
        "customer": _third(db_session, org, "Cliente Uno", "customer").id,
        "customer2": _third(db_session, org, "Cliente Dos", "customer").id,
        "chatarra": material("FR001", "kg"),
        "cobre": material("CU001", "kg"),
        "bateria": material("BAT001", "unidad"),
    }


def _line(material_id, quantity, buy=900, sell=970):
    return {"material_id": str(material_id), "quantity": quantity,
            "purchase_unit_price": buy, "sale_unit_price": sell}


def _body(world, *, plate="SWN 565", invoice=None, quantity=23380, day=DAY, supplier="supplier",
          customer="customer", material="chatarra", lines=None, notes=None, **extra):
    return {
        "supplier_id": str(world[supplier]),
        "customer_id": str(world[customer]),
        "date": day.isoformat(),
        "vehicle_plate": plate,
        "invoice_number": invoice,
        "notes": notes,
        "lines": lines or [_line(world[material], quantity)],
        "commissions": [],
        **extra,
    }


def _create(client, headers, world, **kwargs):
    response = client.post(URL, json=_body(world, **kwargs), headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _edit(client, headers, de, body):
    response = client.patch(f"{URL}/{de['id']}", json=body, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _check(client, headers, world, **kwargs):
    body = _body(world, **kwargs)
    payload = {k: body[k] for k in ("supplier_id", "customer_id", "date", "vehicle_plate", "invoice_number")}
    payload["lines"] = [{"material_id": l["material_id"], "quantity": l["quantity"]} for l in body["lines"]]
    if "exclude_id" in body:
        payload["exclude_id"] = body["exclude_id"]
    return client.post(CHECK, json=payload, headers=headers)


def _named(warnings):
    """Numeros de doble partida nombrados en los avisos."""
    return [int(w.split("#")[1].split(" ")[0]) for w in warnings if "#" in w]


# ---------------------------------------------------------------------------
# Crear
# ---------------------------------------------------------------------------

class TestCrear:
    def test_t1_el_mismo_viaje_dos_veces_avisa_y_no_bloquea(self, client, org_headers, world):
        first = _create(client, org_headers, world)
        second = _create(client, org_headers, world)

        assert second["warnings"] == [
            f"Se parece a la doble partida #{first['double_entry_number']} ({DAY:%d/%m/%Y}, SWN 565, "
            f"23380 kg, registrada). Revise que no sea la misma operación."
        ]
        assert second["double_entry_number"] != first["double_entry_number"]

    def test_t2_la_primera_y_otra_placa_no_avisan(self, client, org_headers, world):
        assert _create(client, org_headers, world)["warnings"] == []
        assert _create(client, org_headers, world, plate="XVW 130")["warnings"] == []

    def test_t3_la_placa_se_compara_normalizada(self, client, org_headers, world):
        first = _create(client, org_headers, world, plate="SWN-565")
        second = _create(client, org_headers, world, plate="swn 565 ")
        assert _named(second["warnings"]) == [first["double_entry_number"]]

    def test_t3_la_placa_de_una_en_la_factura_de_la_otra(self, client, org_headers, world):
        first = _create(client, org_headers, world, plate="SWN 565", invoice=None)
        second = _create(client, org_headers, world, plate=None, invoice="SWN565")
        assert _named(second["warnings"]) == [first["double_entry_number"]]

        third = _create(client, org_headers, world, plate="N/A", invoice="SWN565", day=DAY + timedelta(days=1))
        assert _named(third["warnings"]) == [second["double_entry_number"], first["double_entry_number"]]
        assert "SWN 565" in third["warnings"][1]
        assert "SWN565" in third["warnings"][0]

    def test_t3_una_placa_de_relleno_no_se_muestra(self, client, org_headers, world):
        """La anterior tiene «N/A» de placa y el dato util en la factura: el aviso muestra la factura."""
        first = _create(client, org_headers, world, plate="N/A", invoice="SWN565")
        warnings = _create(client, org_headers, world)["warnings"]
        assert _named(warnings) == [first["double_entry_number"]]
        assert "SWN565" in warnings[0]
        assert "N/A" not in warnings[0]

    @pytest.mark.parametrize("cambio", [
        {"supplier": "supplier2"},
        {"customer": "customer2"},
        {"material": "cobre"},
        {"day": DAY + timedelta(days=4)},
        {"day": DAY - timedelta(days=4)},
    ])
    def test_t4_cambiar_una_sola_cosa_quita_el_aviso(self, client, org_headers, world, cambio):
        _create(client, org_headers, world)
        assert _create(client, org_headers, world, **cambio)["warnings"] == []

    @pytest.mark.parametrize("primera,segunda,avisa", [
        (23010, 22549.8, True),     # 2 % exacto sobre la mayor (en float daria fuera)
        (22549.8, 23010, True),     # y en el otro orden: la tolerancia es sobre la mayor
        (23010, 22549.799, False),
        (22549.799, 23010, False),
    ])
    def test_t4_borde_de_cantidad(self, client, org_headers, world, primera, segunda, avisa):
        _create(client, org_headers, world, quantity=primera)
        second = _create(client, org_headers, world, quantity=segunda)
        assert bool(second["warnings"]) is avisa

    @pytest.mark.parametrize("dias", [3, -3])
    def test_t4_borde_de_fecha(self, client, org_headers, world, dias):
        first = _create(client, org_headers, world)
        second = _create(client, org_headers, world, day=DAY + timedelta(days=dias))
        assert _named(second["warnings"]) == [first["double_entry_number"]]

    def test_t4_materiales_de_mas_o_de_menos(self, client, org_headers, world):
        dos = [_line(world["chatarra"], 23380), _line(world["cobre"], 10)]
        _create(client, org_headers, world)
        assert _create(client, org_headers, world, lines=dos)["warnings"] == []

    def test_t4_cada_material_dentro_de_la_tolerancia(self, client, org_headers, world):
        _create(client, org_headers, world, lines=[_line(world["chatarra"], 23380), _line(world["cobre"], 100)])
        lejos = [_line(world["chatarra"], 23380), _line(world["cobre"], 105)]
        assert _create(client, org_headers, world, lines=lejos)["warnings"] == []

    def test_t5_una_cancelada_no_cuenta(self, client, org_headers, world):
        first = _create(client, org_headers, world)
        assert client.patch(f"{URL}/{first['id']}/cancel", headers=org_headers).status_code == 200
        assert _create(client, org_headers, world)["warnings"] == []

    @pytest.mark.parametrize("relleno", [None, "", "N/a", "-", "0000", "S/P", "No aplica", "La Union", "12"])
    def test_t6_sin_referencia_util_no_hay_aviso(self, client, org_headers, world, relleno):
        _create(client, org_headers, world, plate=relleno, invoice=relleno)
        assert _create(client, org_headers, world, plate=relleno, invoice=relleno)["warnings"] == []

    def test_t9_con_liquidacion_inmediata_avisa_y_liquida(self, client, org_headers, world, db_session):
        first = _create(client, org_headers, world, auto_liquidate=True)
        second = _create(client, org_headers, world, auto_liquidate=True)

        assert second["status"] == "liquidated"
        assert _named(second["warnings"]) == [first["double_entry_number"]]
        assert ", liquidada)" in second["warnings"][0]
        supplier = db_session.get(ThirdParty, world["supplier"])
        db_session.refresh(supplier)
        assert supplier.current_balance == Decimal("-42084000.00")  # 2 x 23.380 x 900

    def test_t10_mas_de_tres_se_resumen(self, client, org_headers, world):
        numbers = [_create(client, org_headers, world)["double_entry_number"] for _ in range(5)]
        warnings = _create(client, org_headers, world)["warnings"]
        assert _named(warnings) == sorted(numbers, reverse=True)[:3]
        assert warnings[3:] == ["Y 2 más parecidas."]


# ---------------------------------------------------------------------------
# Cantidades y unidades
# ---------------------------------------------------------------------------

class TestCantidades:
    def _con_dos_lineas_del_mismo_material(self, client, headers, world, db_session):
        """La API no deja repetir material (V-DP-02): la segunda linea entra por fuera."""
        first = _create(client, headers, world, quantity=10000)
        db_session.add(DoubleEntryLine(
            double_entry_id=first["id"], material_id=world["chatarra"], quantity=Decimal("13380"),
            purchase_unit_price=Decimal("900"), sale_unit_price=Decimal("970"),
        ))
        db_session.commit()
        return first

    def test_t12_se_suma_por_material(self, client, org_headers, world, db_session):
        first = self._con_dos_lineas_del_mismo_material(client, org_headers, world, db_session)
        second = _create(client, org_headers, world, quantity=23380)
        assert _named(second["warnings"]) == [first["double_entry_number"]]
        assert "23380 kg" in second["warnings"][0]

    def test_t12_otra_suma_no_avisa(self, client, org_headers, world, db_session):
        self._con_dos_lineas_del_mismo_material(client, org_headers, world, db_session)
        for quantity in (10000, 13380, 24500):
            assert _check(client, org_headers, world, quantity=quantity).json()["matches"] == []

    def test_t12_la_api_no_deja_repetir_material(self, client, org_headers, world):
        repetidas = [_line(world["chatarra"], 10000), _line(world["chatarra"], 13380)]
        assert client.post(URL, json=_body(world, lines=repetidas), headers=org_headers).status_code == 422

    def test_t13_no_se_mezclan_unidades(self, client, org_headers, world):
        mixta = [_line(world["bateria"], 5), _line(world["chatarra"], 100)]
        _create(client, org_headers, world, lines=mixta)

        warnings = _create(client, org_headers, world, lines=mixta)["warnings"]
        assert "100 kg + 5 unidad," in warnings[0]

        matches = _check(client, org_headers, world, lines=mixta).json()["matches"]
        assert matches[0]["quantities"] == [{"unit": "kg", "quantity": 100.0}, {"unit": "unidad", "quantity": 5.0}]


# ---------------------------------------------------------------------------
# Editar
# ---------------------------------------------------------------------------

class TestEditar:
    """El cuerpo es el que arma la pantalla de edicion: SIEMPRE completo."""

    def test_t8_cambiar_la_placa_hasta_coincidir_avisa(self, client, org_headers, world):
        first = _create(client, org_headers, world)
        other = _create(client, org_headers, world, plate="XVW 130")

        edited = _edit(client, org_headers, other, _body(world, plate="SWN-565"))

        assert _named(edited["warnings"]) == [first["double_entry_number"]]

    def test_t8_solo_notas_y_precios_teniendo_gemela_no_avisa(self, client, org_headers, world):
        _create(client, org_headers, world)
        twin = _create(client, org_headers, world)
        assert twin["warnings"]  # de entrada son parecidas

        body = _body(world, notes="otra nota", lines=[_line(world["chatarra"], 23380, buy=905, sell=975)])
        assert _edit(client, org_headers, twin, body)["warnings"] == []

    def test_t8_la_misma_placa_escrita_distinto_no_es_un_cambio(self, client, org_headers, world):
        _create(client, org_headers, world)
        twin = _create(client, org_headers, world)
        assert _edit(client, org_headers, twin, _body(world, plate="swn-565"))["warnings"] == []

    def test_t8_placa_en_null_no_cambia_nada(self, client, org_headers, world):
        """La pantalla manda `placa || null` y `edit` no borra con null."""
        _create(client, org_headers, world)
        twin = _create(client, org_headers, world)
        edited = _edit(client, org_headers, twin, _body(world, plate=None))
        assert edited["vehicle_plate"] == "SWN 565"
        assert edited["warnings"] == []

    @pytest.mark.parametrize("cambio", [
        {"quantity": 23381},
        {"day": DAY + timedelta(days=1)},
        {"invoice": "FE 100"},
    ])
    def test_t8_cambiar_algo_que_se_compara_avisa(self, client, org_headers, world, cambio):
        first = _create(client, org_headers, world)
        twin = _create(client, org_headers, world)
        edited = _edit(client, org_headers, twin, _body(world, **cambio))
        assert _named(edited["warnings"]) == [first["double_entry_number"]]

    def test_t8_vaciar_la_placa_y_cambiar_la_fecha_sigue_avisando(self, client, org_headers, world):
        """`edit` no borra con null: se compara contra la placa que de verdad queda guardada."""
        first = _create(client, org_headers, world)
        twin = _create(client, org_headers, world)
        edited = _edit(client, org_headers, twin, _body(world, plate=None, day=DAY + timedelta(days=1)))
        assert edited["vehicle_plate"] == "SWN 565"
        assert _named(edited["warnings"]) == [first["double_entry_number"]]

    def test_t8_sin_gemela_no_avisa_ni_contra_si_misma(self, client, org_headers, world):
        alone = _create(client, org_headers, world)
        edited = _edit(client, org_headers, alone, _body(world, day=DAY + timedelta(days=1)))
        assert edited["warnings"] == []


# ---------------------------------------------------------------------------
# Consulta previa
# ---------------------------------------------------------------------------

def _member_with(db, org_id, tag, codes):
    role = Role(organization_id=org_id, name=tag, display_name=tag, is_system_role=False)
    db.add(role)
    db.flush()
    permissions = db.execute(select(Permission).where(Permission.code.in_(codes))).scalars().all()
    assert len(permissions) == len(codes)
    db.add_all([RolePermission(role_id=role.id, permission_id=p.id) for p in permissions])
    user = User(email=f"{tag}@example.com", hashed_password=get_password_hash("pass1234"),
                full_name=tag, is_active=True)
    db.add(user)
    db.flush()
    db.add(OrganizationMember(user_id=user.id, organization_id=org_id, role_id=role.id))
    db.commit()
    return {"Authorization": f"Bearer {create_access_token(data={'sub': str(user.id)})}",
            "X-Organization-ID": str(org_id)}


class TestConsultaPrevia:
    def test_t11_devuelve_las_parecidas_sin_precios_y_no_escribe(self, client, org_headers, world, db_session):
        first = _create(client, org_headers, world)

        response = _check(client, org_headers, world)

        assert response.status_code == 200, response.text
        assert response.json() == {"matches": [{
            "id": first["id"],
            "double_entry_number": first["double_entry_number"],
            "date": f"{DAY.isoformat()}T12:00:00+00:00",
            "status": "registered",
            "vehicle_plate": "SWN 565",
            "invoice_number": None,
            "quantities": [{"unit": "kg", "quantity": 23380.0}],
        }]}
        assert len(db_session.execute(select(DoubleEntry)).scalars().all()) == 1

    def test_t11_al_editar_sin_cambios_no_pregunta(self, client, org_headers, world):
        _create(client, org_headers, world)
        twin = _create(client, org_headers, world)
        for plate in ("SWN 565", None):
            response = _check(client, org_headers, world, plate=plate, exclude_id=twin["id"])
            assert response.json() == {"matches": []}

    def test_t11_al_editar_con_cambios_no_se_nombra_a_si_misma(self, client, org_headers, world):
        first = _create(client, org_headers, world)
        twin = _create(client, org_headers, world)
        response = _check(client, org_headers, world, quantity=23381, exclude_id=twin["id"])
        assert [m["id"] for m in response.json()["matches"]] == [first["id"]]

    def test_t11_un_campo_de_mas_es_422(self, client, org_headers, world):
        body = {"supplier_id": str(world["supplier"]), "customer_id": str(world["customer"]),
                "date": DAY.isoformat(), "placa": "SWN 565",
                "lines": [{"material_id": str(world["chatarra"]), "quantity": 1}]}
        assert client.post(CHECK, json=body, headers=org_headers).status_code == 422

    @pytest.mark.parametrize("codes,status", [
        (["double_entries.view"], 403),
        (["double_entries.create"], 200),
        (["double_entries.edit"], 200),
    ])
    def test_t11_permisos(self, client, org_headers, world, db_session, codes, status):
        headers = _member_with(db_session, world["org"], codes[0].replace(".", "-"), codes)
        assert _check(client, headers, world).status_code == status

    def test_t7_otra_organizacion_no_ve_las_de_esta(self, client, org_headers, world, test_organization2, db_session,
                                                    test_user):
        """Con los ids de esta org pedidos desde otra, la consulta no devuelve nada."""
        _create(client, org_headers, world)
        membership = db_session.execute(select(OrganizationMember).where(
            OrganizationMember.user_id == test_user.id,
            OrganizationMember.organization_id == test_organization2.id,
        )).scalar_one()
        membership.role_id = db_session.execute(select(Role.id).where(
            Role.organization_id == test_organization2.id, Role.name == "admin",
        )).scalar_one()
        db_session.commit()
        other_headers = {**org_headers, "X-Organization-ID": str(test_organization2.id)}

        response = _check(client, other_headers, world)

        assert response.status_code == 200, response.text
        assert response.json() == {"matches": []}
