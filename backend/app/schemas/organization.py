from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator
import re


class TaxTemplate(BaseModel):
    """Plantilla de impuestos de UNA serie de Salida de Plomo (plan v1.2 §3.1).

    SOLO tipos JSON-nativos (ids como `str`, % como `float`): es parte de
    `OrgSettingsPayload` y el write path no admite Decimal (H1). La plantilla
    REFERENCIA tarifas del catalogo por id: el % sale del catalogo al cargar la
    pantalla, nada se copia.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    iva: bool = False
    config_ids: list[str] = Field(default_factory=list, max_length=8)
    prompt_payment_pct: float | None = Field(None, gt=0, le=100)

    @field_validator("config_ids")
    @classmethod
    def _config_ids_are_uuid(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for raw in v:
            try:
                out.append(str(UUID(raw)))
            except ValueError:
                raise ValueError(f"config_ids debe llevar ids (UUID) de tarifas; llego {raw!r}")
        return out


class WillardTaxTemplates(BaseModel):
    """`willard_tax_templates`: una plantilla por serie (`venta` y `abono`)."""

    model_config = ConfigDict(extra="forbid", strict=True)

    venta: TaxTemplate | None = None
    abono: TaxTemplate | None = None

    @model_validator(mode="after")
    def _prompt_payment_only_in_venta(self):
        if self.abono is not None and self.abono.prompt_payment_pct is not None:
            raise ValueError("prompt_payment_pct solo aplica a la serie venta")
        return self


class OrgSettingsPayload(BaseModel):
    """Payload tipado de organization.settings (SAC E1, D3).

    SOLO tipos JSON-NATIVOS (bool/int/float/list[int]) — el write path es
    model_dump() python-mode + json.dumps default del engine (sin
    json_serializer): un Decimal aqui revienta con 500 (H1 QA). PROHIBIDO
    Decimal en este payload; transfer_tolerance_pct es float (porcentaje de
    configuracion, no dinero).

    Semantica REPLACE del JSONB completo: el PATCH de sistema persiste
    exactamente las claves enviadas — un payload con subset BORRA el resto.
    El operador manda siempre el dict completo (runbook post-deploy E1).
    Claves ausentes/null -> get_org_setting retorna el default.

    strict=True: sin coercion lax ("yes" NO es bool, "30" NO es int) — ni
    claves desconocidas ni tipos basura llegan al JSONB (D3).
    """
    model_config = ConfigDict(extra="forbid", strict=True)

    kg_ledger_enabled: bool | None = None
    remissions_enabled: bool | None = None
    two_step_transfers_enabled: bool | None = None
    internal_maquila_enabled: bool | None = None
    transfer_tolerance_pct: float | None = Field(
        None, ge=0, le=1,
        description="Tolerancia despachado vs recibido en traslados (0.05 = 5%)",
    )
    intersede_stale_days: int | None = Field(
        None, ge=1,
        description="Dias sin movimiento para alertar saldo intersede huerfano",
    )
    # CC-013 (D6): float, no Decimal — es la regla dura de este payload.
    iva_rate_pct: float | None = Field(
        None, ge=0, le=100,
        description="Tasa de IVA para el precalculo de la factura (19 = 19%)",
    )
    aging_buckets: list[int] | None = Field(
        None,
        description="Cortes de antiguedad para cartera y deuda kg (ej [30,60,90])",
    )
    # SAC E2 (D12): lista de centros de distribucion Willard — "extensible sin
    # migracion" (v0.5 §6.5); el inbound valida pertenencia contra esta lista
    willard_distribution_centers: list[str] | None = Field(
        None,
        description="Centros de distribucion Willard validos en la recepcion (ej ['baq','bog','monteria'])",
    )
    # SAC Ciclo B (B2): sedes deterministas Willard — warehouse IDs como STR
    # (JSON-nativo H1; UUID no es tipo JSON). None = sin configurar -> no valida.
    willard_sede_drosses: str | None = Field(
        None,
        description="Warehouse ID (str) de la planta de drosses — la recepcion drosses valida contra esta bodega (Q-03: Juan Mina)",
    )
    willard_sede_postconsumo_default: str | None = Field(
        None,
        description="Warehouse ID (str) default del selector en recepcion postconsumo (Q-05: Circunvalar); editable entre sedes con cuenta de baterias",
    )
    # W1 (D4c) — la sede que factura a Willard no se puede deducir: la salida
    # sale de planta (D8), pero la otra punta hay que decirla.
    willard_sede_facturacion: str | None = Field(
        None,
        description="Warehouse ID (str) de la sede que factura a Willard (Circunvalar)",
    )
    # SAC #93 (D8): tolerancia del descuadre pesado vs repartido al liquidar
    # una Entrada — FRACCION igual que transfer_tolerance_pct. Nunca bloquea.
    inbound_discrepancy_tolerance_pct: float | None = Field(
        None, ge=0, le=1,
        description="Tolerancia del descuadre de entrada (0.05 = 5%); dentro avisa, fuera resalta, jamas bloquea",
    )
    # Planta como proveedor (plan-sac-planta-como-proveedor D1): con un id, las
    # maquilas entre sedes se causan como deuda con ESE tercero en vez del par
    # interno. None = el par de siempre. STR por la regla JSON-nativa de este
    # payload; el formato UUID se valida aca (N4 de QA) y la pertenencia a la
    # org, el estado y la categoria al USARLO (D3), que es donde hay org.
    plant_third_party_id: str | None = Field(
        None,
        description="Third party ID (str) de la planta cuando funciona como proveedor de maquila; None = par interno entre sedes",
    )

    # Plantillas de impuestos por serie de Salida de Plomo (plan v1.2). None =
    # sin plantilla: la Salida queda exactamente como hoy.
    willard_tax_templates: WillardTaxTemplates | None = Field(
        None,
        description="Impuestos y pronto pago que se proponen al liquidar una Salida de Plomo, por serie (venta / abono)",
    )

    @field_validator("plant_third_party_id")
    @classmethod
    def _plant_third_party_is_uuid(cls, v: str | None) -> str | None:
        if v is None:
            return v
        try:
            return str(UUID(v))
        except ValueError:
            raise ValueError(
                f"plant_third_party_id debe ser el id (UUID) de un tercero; llego {v!r}"
            )


class WillardDistributionCentersUpdate(BaseModel):
    """Ajustes reunion 2026-08-03 (C) — autoservicio de centros Willard.

    Payload de la UNICA clave de settings que un admin de organizacion puede
    escribir. El PATCH de sistema (superuser) sigue siendo el unico camino
    para los feature flags: dejarlos al alcance de un admin de org seria
    escalada de privilegios (podria encender maquila o traslados).
    """
    model_config = ConfigDict(extra="forbid")

    centers: list[str] = Field(
        ...,
        min_length=1,
        description="Centros de distribucion Willard validos en la recepcion",
    )


class WillardTaxTemplateUpdate(BaseModel):
    """Autoservicio de UNA serie de la plantilla (calco de #87c).

    Superficie estrecha: este endpoint solo toca la clave `willard_tax_templates`
    y, dentro de ella, la serie pedida. Los feature flags siguen siendo del
    superusuario.
    """

    model_config = ConfigDict(extra="forbid")

    series: Literal["venta", "abono"]
    template: TaxTemplate | None = Field(
        None, description="Plantilla de la serie; null la quita"
    )


class WillardTaxTemplateResponse(BaseModel):
    templates: dict
    warnings: list[str] = []


class WillardDistributionCentersResponse(BaseModel):
    centers: list[str]
    warnings: list[str] = []


class OrganizationBase(BaseModel):
    """Base organization schema with common attributes."""
    name: str = Field(..., min_length=2, max_length=255)


class OrganizationCreate(OrganizationBase):
    """Schema for creating a new organization."""
    slug: str | None = Field(None, min_length=2, max_length=100)

    @field_validator('slug')
    @classmethod
    def validate_slug(cls, v: str | None) -> str | None:
        if v is not None:
            if not re.match(r'^[a-z0-9-]+$', v):
                raise ValueError('Slug must contain only lowercase letters, numbers, and hyphens')
        return v


class OrganizationUpdate(BaseModel):
    """Schema for updating an organization."""
    name: str | None = Field(None, min_length=2, max_length=255)
    logo_url: str | None = Field(None, max_length=500)
    max_users: int | None = Field(None, ge=1, le=1000)


class OrganizationResponse(OrganizationBase):
    """Schema for organization response."""
    id: UUID
    slug: str
    logo_url: str | None = None
    subscription_plan: str
    subscription_status: str
    max_users: int
    is_active: bool = True
    created_at: datetime
    member_role: str | None = None  # User's role display name in this organization
    settings: dict | None = None  # Flags/parametros SAC (D3) — model_validate lo propaga solo

    class Config:
        from_attributes = True


class OrganizationMemberCreate(BaseModel):
    """Schema for adding a member to an organization."""
    user_id: UUID
    role_id: UUID


class OrganizationMemberUpdate(BaseModel):
    """Schema for updating a member's role."""
    role_id: UUID


class OrganizationMemberResponse(BaseModel):
    """Schema for organization member response with user details."""
    id: UUID
    user_id: UUID
    organization_id: UUID
    role_id: UUID
    role_name: str | None = None
    role_display_name: str | None = None
    joined_at: datetime
    user_email: str | None = None
    user_full_name: str | None = None
    account_ids: list[UUID] = []
    org_count: int = 1
    # D5 del plan quitar-clave-constante: el miembro pertenece ademas a OTRA org
    # ACTIVA. Gobierna solo el reseteo de clave; `org_count` (que cuenta tambien
    # orgs dadas de baja) sigue decidiendo el dialogo de quitar y el borrado.
    in_other_active_org: bool = False
    # Alcance de recolector (SAC, plan recolector-alcance §4). None = sin alcance.
    collector_scope_id: UUID | None = None

    class Config:
        from_attributes = True


class AccountAssignmentsUpdate(BaseModel):
    """Schema para actualizar cuentas asignadas a un usuario."""
    account_ids: list[UUID] = []


class CollectorScopeUpdate(BaseModel):
    """Poner (o quitar con null) el alcance de recolector de un miembro (§4)."""
    model_config = ConfigDict(extra="forbid")

    collector_id: UUID | None


class CollectorScopeResponse(BaseModel):
    user_id: UUID
    collector_id: UUID | None = None
    collector_name: str | None = None


class CreateUserWithMembership(BaseModel):
    """Schema para crear usuario nuevo con membership en la org.

    La clave la elige el admin (D2 del plan quitar-clave-constante): calco de
    `UserCreate.password` (min 8), el schema con el que se crea el usuario. No
    vuelve en la respuesta ni se escribe en logs.
    """
    email: EmailStr
    full_name: str
    role_id: UUID
    password: str = Field(..., min_length=8, max_length=100)


class ResetMemberPasswordRequest(BaseModel):
    """Reseteo de clave de un miembro por el admin de la org (D1, patron #85).

    min_length=6 es calco de `ChangePassword.new_password` y de
    `ResetPasswordRequest` de Sistema. La clave NUNCA vuelve en el response
    ni se escribe en logs.
    """
    new_password: str = Field(..., min_length=6)
