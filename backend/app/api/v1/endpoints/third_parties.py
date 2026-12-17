"""
API endpoints for Third Party operations.
"""
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import require_org_flag, require_permission, get_db
from app.schemas.third_party import (
    ThirdPartyCreate,
    ThirdPartyUpdate,
    ThirdPartyResponse,
    ThirdPartyBalanceUpdate,
    RetentionConfigCreate,
    RetentionConfigUpdate,
    RetentionRowResponse,
    TaxEntityRowResponse,
)
from app.schemas.tax_provision import (
    TaxDeclarationAdjustmentCreate,
    TaxDeclarationAdjustmentResponse,
)
from app.services.base import PaginatedResponse
from app.services.third_party import third_party
from app.services.collector_scope import (
    scoped_create_categories,
    not_found,
    scope_of,
)

router = APIRouter()


@router.get("", response_model=PaginatedResponse)
def list_third_parties(
    skip: int = Query(0, ge=0, description="Number of records to skip"),
    limit: int = Query(100, ge=1, le=5000, description="Maximum records to return"),
    is_active: Optional[bool] = Query(None, description="Filter by active status"),
    search: Optional[str] = Query(None, description="Search in name, identification, and email"),
    role: Optional[str] = Query(None, description="Filter by role: supplier, customer, investor, provision"),
    sort_by: Optional[str] = Query(None, description="Columna a ordenar (allowlist en service)"),
    sort_dir: str = Query("asc", regex="^(asc|desc)$", description="Direccion: asc | desc"),
    collector_id: Optional[UUID] = Query(None, description="Solo los terceros de este recolector (SAC)"),
    org_context: tuple = Depends(require_permission("third_parties.view")),
    db: Session = Depends(get_db)
):
    """
    List all third parties for the organization with pagination and filters.

    **Filters:**
    - `is_active`: Show only active/inactive third parties
    - `search`: Search by name, identification, or email
    - `role`: Filter by role (supplier, customer, investor, provision)
    - `sort_by`: Field name to sort by (validado contra allowlist en service, fallback silencioso a 'name')
    - `sort_dir`: Sort direction ("asc" or "desc")
    """
    org_id = org_context["organization_id"]
    # Con alcance de recolector se FUERZA su recolector (fila 10); el del query
    # se ignora.
    scope = scope_of(org_context)
    if scope is not None:
        collector_id = scope

    return third_party.get_multi(
        db=db,
        organization_id=org_id,
        skip=skip,
        limit=limit,
        is_active=is_active,
        search=search,
        role=role,
        sort_by=sort_by,
        sort_order=sort_dir,
        collector_id=collector_id,
    )


@router.get("/suppliers", response_model=PaginatedResponse)
def list_suppliers(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=5000),
    is_active: Optional[bool] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("name"),
    sort_order: str = Query("asc", regex="^(asc|desc)$"),
    org_context: tuple = Depends(require_permission("third_parties.view")),
    db: Session = Depends(get_db)
):
    """
    List only third parties with behavior_type='material_supplier'.
    """
    org_id = org_context["organization_id"]

    return third_party.get_suppliers(
        db=db,
        organization_id=org_id,
        skip=skip,
        limit=limit,
        is_active=is_active,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
        # Con alcance: solo los de su recolector (fila 11).
        collector_id=scope_of(org_context),
    )


@router.get("/payable-suppliers", response_model=PaginatedResponse)
def list_payable_suppliers(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=5000),
    is_active: Optional[bool] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("name"),
    sort_order: str = Query("asc", regex="^(asc|desc)$"),
    org_context: tuple = Depends(require_permission("third_parties.view")),
    db: Session = Depends(get_db)
):
    """List third parties with behavior_type material_supplier or service_provider (for payments/advances)."""
    org_id = org_context["organization_id"]
    return third_party.get_payable_suppliers(
        db=db, organization_id=org_id,
        skip=skip, limit=limit, is_active=is_active, search=search,
        sort_by=sort_by, sort_order=sort_order
    )


@router.get("/customers", response_model=PaginatedResponse)
def list_customers(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=5000),
    is_active: Optional[bool] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("name"),
    sort_order: str = Query("asc", regex="^(asc|desc)$"),
    org_context: tuple = Depends(require_permission("third_parties.view")),
    db: Session = Depends(get_db)
):
    """
    List only third parties with behavior_type='customer'.
    """
    org_id = org_context["organization_id"]
    
    return third_party.get_customers(
        db=db,
        organization_id=org_id,
        skip=skip,
        limit=limit,
        is_active=is_active,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order
    )


@router.get("/provisions", response_model=PaginatedResponse)
def list_provisions(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=5000),
    is_active: Optional[bool] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("name"),
    sort_order: str = Query("asc", regex="^(asc|desc)$"),
    org_context: tuple = Depends(require_permission("third_parties.view")),
    db: Session = Depends(get_db)
):
    """
    List only third parties with behavior_type='provision'.
    """
    org_id = org_context["organization_id"]
    
    return third_party.get_provisions(
        db=db,
        organization_id=org_id,
        skip=skip,
        limit=limit,
        is_active=is_active,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order
    )


@router.get("/liabilities", response_model=PaginatedResponse)
def list_liabilities(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=5000),
    is_active: Optional[bool] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("name"),
    sort_order: str = Query("asc", regex="^(asc|desc)$"),
    include_system: bool = Query(False, description="Incluir entidades sistema '[Retenciones] X' (SAC E2 D9) para pagarlas via payment_to_supplier"),
    org_context: tuple = Depends(require_permission("third_parties.view")),
    db: Session = Depends(get_db)
):
    """
    List only third parties with behavior_type='service_provider'.
    """
    org_id = org_context["organization_id"]

    return third_party.get_liabilities(
        db=db,
        organization_id=org_id,
        skip=skip,
        limit=limit,
        is_active=is_active,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
        include_system=include_system,
    )


@router.get("/payable-providers", response_model=PaginatedResponse)
def list_payable_providers(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=5000),
    is_active: Optional[bool] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("name"),
    sort_order: str = Query("asc", regex="^(asc|desc)$"),
    org_context: tuple = Depends(require_permission("third_parties.view")),
    db: Session = Depends(get_db)
):
    """
    Terceros con behavior_type material_supplier o service_provider.
    Usado para selectors de comisiones y gastos.
    """
    org_id = org_context["organization_id"]
    # Con alcance: solo su recolector, que es el selector de la comision (fila 13).
    scope = scope_of(org_context)
    return third_party.get_payable_providers(
        db=db, organization_id=org_id,
        skip=skip, limit=limit, is_active=is_active,
        search=search, sort_by=sort_by, sort_order=sort_order,
        only_ids=[scope] if scope is not None else None,
    )


@router.get("/investors", response_model=PaginatedResponse)
def list_investors(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=5000),
    is_active: Optional[bool] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("name"),
    sort_order: str = Query("asc", regex="^(asc|desc)$"),
    org_context: tuple = Depends(require_permission("third_parties.view")),
    db: Session = Depends(get_db)
):
    """Terceros con behavior_type investor."""
    org_id = org_context["organization_id"]
    return third_party.get_investors(
        db=db, organization_id=org_id,
        skip=skip, limit=limit, is_active=is_active,
        search=search, sort_by=sort_by, sort_order=sort_order,
    )


@router.get("/generic", response_model=PaginatedResponse)
def list_generic_third_parties(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=5000),
    is_active: Optional[bool] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("name"),
    sort_order: str = Query("asc", regex="^(asc|desc)$"),
    org_context: tuple = Depends(require_permission("third_parties.view")),
    db: Session = Depends(get_db)
):
    """Terceros con behavior_type generic."""
    org_id = org_context["organization_id"]
    return third_party.get_generic(
        db=db, organization_id=org_id,
        skip=skip, limit=limit, is_active=is_active,
        search=search, sort_by=sort_by, sort_order=sort_order,
    )


# --- Retenciones: catalogo + entidades (SAC E2 D9 + v2 CC-006) --- #
# Rutas ESTATICAS: declaradas antes de /{third_party_id} para no ser capturadas.

@router.get(
    "/similar",
    dependencies=[Depends(require_org_flag("kg_ledger_enabled"))],
)
def find_similar_third_parties(
    name: Optional[str] = Query(None, max_length=200),
    identification: Optional[str] = Query(None, max_length=50),
    org_context: tuple = Depends(require_permission("third_parties.view")),
    db: Session = Depends(get_db),
):
    """Reparto por compra §3.3 (R10): antes de crear un proveedor desde la
    liquidacion de la Entrada, la pantalla pregunta si ya existe. Ruta
    ESTATICA, declarada antes de /{third_party_id}."""
    return third_party.find_similar(
        db, org_context["organization_id"], name=name, identification=identification,
        # Con alcance: solo terceros de su recolector (fila 12).
        collector_id=scope_of(org_context),
    )


@router.get(
    "/retention-entities",
    response_model=list[RetentionRowResponse],
    dependencies=[Depends(require_org_flag("kg_ledger_enabled"))],
)
def list_retention_rows_endpoint(
    org_context: tuple = Depends(require_permission("third_parties.view")),
    db: Session = Depends(get_db),
):
    """GET unificado del tab Retenciones + selector de la liquidacion:
    UNIÓN de configs (tarifas) y entidades '[Retenciones] X' (saldos),
    matcheadas por nombre canonico normalizado (D-v2-1)."""
    from app.services.retention_entities import list_retention_rows
    return list_retention_rows(db, org_context["organization_id"])


@router.get(
    "/tax-entities",
    response_model=list[TaxEntityRowResponse],
    dependencies=[Depends(require_org_flag("kg_ledger_enabled"))],
)
def list_tax_entity_rows_endpoint(
    org_context: tuple = Depends(require_permission("third_parties.view")),
    db: Session = Depends(get_db),
):
    """Entidades '[Impuestos] X' (IVA y retenciones que le practican a SAC) para
    Tesorería → Impuestos y retenciones. Reconocidas por la categoría con
    `system_code='taxes'`, nunca por el nombre (#112 D4b). Ruta ESTÁTICA,
    declarada antes de /{third_party_id}."""
    from app.services.tax_entities import list_tax_entity_rows
    return list_tax_entity_rows(db, org_context["organization_id"])


@router.post(
    "/tax-entities/{entity_id}/declaration-adjustment",
    response_model=TaxDeclarationAdjustmentResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_org_flag("kg_ledger_enabled"))],
)
def create_tax_declaration_adjustment(
    entity_id: UUID,
    data: TaxDeclarationAdjustmentCreate,
    org_context: dict = Depends(require_permission("treasury.adjust_balances")),
    db: Session = Depends(get_db),
):
    """Ajuste de la diferencia de una declaración (Q-83; plan traspaso de
    provisiones §4.2). Solo `[Impuestos] IVA por Pagar` y las `[Retenciones] X`.
    Ruta ESTÁTICA, declarada antes de /{third_party_id}. Un usuario con alcance
    de recolector recibe 403 (no está en SCOPED_ENDPOINTS)."""
    from app.services.tax_declaration_adjustment import adjust_declaration
    return adjust_declaration(
        db, org_context["organization_id"], entity_id, data,
        user_id=org_context["user_id"],
    )


@router.post(
    "/retention-configs",
    response_model=RetentionRowResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_org_flag("kg_ledger_enabled"))],
)
def create_retention_config_endpoint(
    data: RetentionConfigCreate,
    org_context: tuple = Depends(require_permission("third_parties.create")),
    db: Session = Depends(get_db),
):
    """Crear una tarifa del catalogo. Colision por (tipo, municipio, concepto)
    normalizados H4 → 409 con el config_id existente en el detail (editar esa,
    no duplicar — dos configs con OTRO % serian ambiguedad de tarifa)."""
    from app.models.retention_config import RetentionConfig
    from app.services.retention_entities import find_active_config

    org_id = org_context["organization_id"]
    existing = find_active_config(
        db, org_id, data.retention_type, data.municipality, data.concept
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Ya existe una tarifa activa para esa combinación "
                f"({existing.rate_pct}%). Edítela en vez de crear otra. "
                f"[config_id={existing.id}]"
            ),
        )
    cfg = RetentionConfig(
        organization_id=org_id,
        retention_type=data.retention_type,
        municipality=data.municipality.strip() if data.municipality else None,
        concept=data.concept.strip() if data.concept else None,
        rate_pct=data.rate_pct,
        base_kind=data.base_kind,  # CC-013 D5
        is_active=True,
    )
    db.add(cfg)
    db.commit()
    db.refresh(cfg)
    return RetentionRowResponse(
        config_id=cfg.id,
        entity_id=None,
        retention_type=cfg.retention_type,
        municipality=cfg.municipality,
        concept=cfg.concept,
        rate_pct=float(cfg.rate_pct),
        base_kind=cfg.base_kind,
        name=None,
        current_balance=0.0,
        is_active=cfg.is_active,
    )


@router.patch(
    "/retention-configs/{config_id}",
    response_model=RetentionRowResponse,
    dependencies=[Depends(require_org_flag("kg_ledger_enabled"))],
)
def update_retention_config_endpoint(
    config_id: UUID,
    data: RetentionConfigUpdate,
    org_context: tuple = Depends(require_permission("third_parties.create")),
    db: Session = Depends(get_db),
):
    """Editar tarifa (%) o activar/desactivar. In-place: el % usado en cada
    liquidacion queda auditado en purchase_retentions.rate/base."""
    from app.models.retention_config import RetentionConfig
    from app.services.retention_entities import find_active_config

    org_id = org_context["organization_id"]
    cfg = db.get(RetentionConfig, config_id)
    if cfg is None or cfg.organization_id != org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tarifa no encontrada")
    if data.rate_pct is not None:
        cfg.rate_pct = data.rate_pct
    if data.base_kind is not None:
        cfg.base_kind = data.base_kind
    if data.is_active is not None:
        if data.is_active and not cfg.is_active:
            clash = find_active_config(
                db, org_id, cfg.retention_type, cfg.municipality, cfg.concept
            )
            if clash is not None and clash.id != cfg.id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Ya hay otra tarifa activa para esa combinación ({clash.rate_pct}%). [config_id={clash.id}]",
                )
        cfg.is_active = data.is_active
    db.commit()
    db.refresh(cfg)
    return RetentionRowResponse(
        config_id=cfg.id,
        entity_id=None,
        retention_type=cfg.retention_type,
        municipality=cfg.municipality,
        concept=cfg.concept,
        rate_pct=float(cfg.rate_pct),
        base_kind=cfg.base_kind,
        name=None,
        current_balance=0.0,
        is_active=cfg.is_active,
    )


@router.post("", response_model=ThirdPartyResponse, status_code=status.HTTP_201_CREATED)
def create_third_party(
    third_party_in: ThirdPartyCreate,
    org_context: tuple = Depends(require_permission("third_parties.create")),
    db: Session = Depends(get_db)
):
    """
    Create a new third party.
    
    **Defaults:**
    - `current_balance`: 0
    - `is_active`: True
    - All boolean flags default to False if not specified
    """
    org_id = org_context["organization_id"]

    scope = scope_of(org_context)
    if scope is not None:
        third_party_in = _scoped_create_payload(db, org_id, scope, third_party_in)

    return third_party.create(
        db=db,
        obj_in=third_party_in,
        organization_id=org_id
    )


def _scoped_create_payload(
    db: Session, org_id: UUID, scope: UUID, third_party_in: ThirdPartyCreate
) -> ThirdPartyCreate:
    """Fila 15 (H1): con alcance de recolector el tercero nace con SU
    recolector (forzado), sin saldo inicial y solo como proveedor de material
    o conductor («Empleados», v1.5). Todo se valida ANTES de escribir: un 422
    no deja ninguna fila. El mensaje no nombra lo ajeno (M1)."""
    from decimal import Decimal

    if third_party_in.initial_balance != Decimal("0"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Con tu usuario el tercero se crea sin saldo inicial",
        )
    if not third_party_in.category_ids:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Elige si el tercero es proveedor de material o conductor",
        )
    # v1.5: la MISMA funcion que alimenta el flat de la fila 15b.
    allowed = {c.id for c in scoped_create_categories(db, org_id)}
    if not set(third_party_in.category_ids) <= allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Con tu usuario el tercero solo puede ser proveedor de material o conductor",
        )
    return third_party_in.model_copy(update={"collector_id": scope})


@router.get("/{third_party_id}", response_model=ThirdPartyResponse)
def get_third_party(
    third_party_id: UUID,
    org_context: tuple = Depends(require_permission("third_parties.view")),
    db: Session = Depends(get_db)
):
    """
    Get a specific third party by ID.
    
    **Returns:**
    - 404 if third party not found or doesn't belong to organization
    """
    org_id = org_context["organization_id"]

    tp = third_party.get_or_404(
        db=db,
        id=third_party_id,
        organization_id=org_id,
        detail="Tercero no encontrado"
    )
    # Con alcance: 404 si no es de su recolector (fila 14, §5.3).
    scope = scope_of(org_context)
    if scope is not None and tp.collector_id != scope:
        raise not_found("Tercero")
    return tp


@router.patch("/{third_party_id}", response_model=ThirdPartyResponse)
def update_third_party(
    third_party_id: UUID,
    third_party_in: ThirdPartyUpdate,
    org_context: tuple = Depends(require_permission("third_parties.edit")),
    db: Session = Depends(get_db)
):
    """
    Update a third party.
    
    **Returns:**
    - 404 if third party not found
    """
    org_id = org_context["organization_id"]
    
    return third_party.update(
        db=db,
        id=third_party_id,
        obj_in=third_party_in,
        organization_id=org_id
    )


@router.delete("/{third_party_id}", response_model=ThirdPartyResponse)
def delete_third_party(
    third_party_id: UUID,
    org_context: tuple = Depends(require_permission("third_parties.delete")),
    db: Session = Depends(get_db)
):
    """
    Soft delete a third party (sets is_active = False).
    
    **Validation:**
    - Cannot delete third party with current_balance != 0
    
    **Returns:**
    - 404 if third party not found
    - 400 if third party has outstanding balance
    """
    org_id = org_context["organization_id"]
    
    return third_party.delete(
        db=db,
        id=third_party_id,
        organization_id=org_id
    )


@router.patch("/{third_party_id}/reactivate", response_model=ThirdPartyResponse)
def reactivate_third_party(
    third_party_id: UUID,
    org_context: tuple = Depends(require_permission("third_parties.delete")),
    db: Session = Depends(get_db)
):
    """Reactivar un tercero desactivado."""
    org_id = org_context["organization_id"]
    return third_party.reactivate(db=db, id=third_party_id, organization_id=org_id)


@router.post("/{third_party_id}/balance", response_model=ThirdPartyResponse)
def update_third_party_balance(
    third_party_id: UUID,
    balance_update: ThirdPartyBalanceUpdate,
    org_context: tuple = Depends(require_permission("third_parties.view_balance")),
    db: Session = Depends(get_db)
):
    """
    Update third party balance by adding or subtracting an amount.
    
    **Usage:**
    - Positive `amount_delta`: Increase balance (e.g., invoice issued)
    - Negative `amount_delta`: Decrease balance (e.g., payment received)
    
    **Note:** 
    - Balance can be negative (indicates debt)
    - Transaction records will be created in Phase 2
    
    **Returns:**
    - 404 if third party not found
    """
    org_id = org_context["organization_id"]
    
    return third_party.update_balance(
        db=db,
        third_party_id=third_party_id,
        amount_delta=balance_update.amount_delta,
        organization_id=org_id
    )
