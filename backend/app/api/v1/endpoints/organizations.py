import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import (
    get_db,
    get_current_active_user,
    get_optional_org_context,
    get_required_org_context,
    require_org_flag,
    require_permission,
)
from app.schemas.organization import (
    OrganizationCreate,
    OrganizationUpdate,
    OrganizationResponse,
    OrganizationMemberCreate,
    OrganizationMemberUpdate,
    OrganizationMemberResponse,
    AccountAssignmentsUpdate,
    CollectorScopeUpdate,
    CollectorScopeResponse,
    CreateUserWithMembership,
    ResetMemberPasswordRequest,
    WillardDistributionCentersUpdate,
    WillardDistributionCentersResponse,
    WillardTaxTemplateResponse,
    WillardTaxTemplateUpdate,
)
from app.services.organization import (
    create_organization,
    get_organization,
    get_user_organizations,
    add_member,
    remove_member,
    update_member_role,
    get_organization_members,
    get_user_role_in_org,
    update_organization,
    get_user_account_assignments,
    update_user_account_assignments,
    get_user_org_count,
    users_in_other_active_org,
    user_in_other_active_org,
    update_willard_distribution_centers,
    update_willard_tax_template,
)
from app.services.user import get_user_by_email, get_user_by_id, create_user, reset_password, delete_user
from app.schemas.user import UserCreate
from app.models.user import User
from app.models.organization import Organization
from sqlalchemy import select

from app.services.collector_scope import (
    deny_if_collector_scoped,
    get_scope_row,
    validate_scope_target,
)
from app.models.user import UserCollectorScope

router = APIRouter()
logger = logging.getLogger(__name__)


def _get_role_info(db: Session, organization_id: UUID, user: User) -> dict | None:
    """Como get_user_role_in_org pero con bypass de superuser.

    Si el usuario es superuser y la org existe (activa), retorna admin synthetic
    para que los endpoints de gestion de miembros funcionen como si fuera admin.
    """
    if user.is_superuser:
        exists = db.execute(
            select(Organization.id).where(
                Organization.id == organization_id,
                Organization.is_active == True,  # noqa: E712
            )
        ).scalar()
        if not exists:
            return None
        return {"role_id": None, "role_name": "superadmin", "is_admin": True}
    return get_user_role_in_org(db, organization_id, user.id)


@router.get(
    "",
    response_model=list[OrganizationResponse],
    summary="List user's organizations",
)
def list_user_organizations(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> list[OrganizationResponse]:
    """Get all organizations where current user is a member.
    Superuser ve todas las orgs activas."""
    if current_user.is_superuser:
        # Superuser ve todas las orgs activas, siempre como "superadmin"
        from app.models.organization import Organization
        all_orgs = db.query(Organization).filter(Organization.is_active == True).order_by(Organization.name).all()
        response = []
        for org in all_orgs:
            org_dict = OrganizationResponse.model_validate(org).model_dump()
            org_dict["member_role"] = "superadmin"
            response.append(OrganizationResponse(**org_dict))
        return response

    org_list = get_user_organizations(db, current_user.id)

    response = []
    for org, role_display_name in org_list:
        org_dict = OrganizationResponse.model_validate(org).model_dump()
        org_dict["member_role"] = role_display_name
        response.append(OrganizationResponse(**org_dict))

    return response


@router.post(
    "",
    response_model=OrganizationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create organization",
)
def create_new_organization(
    org_data: OrganizationCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> OrganizationResponse:
    """Create a new organization. Current user becomes admin."""
    try:
        organization = create_organization(db, org_data, current_user.id)

        org_dict = OrganizationResponse.model_validate(organization).model_dump()
        org_dict["member_role"] = "admin"

        return OrganizationResponse(**org_dict)

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.put(
    "/settings/willard-distribution-centers",
    response_model=WillardDistributionCentersResponse,
    summary="Actualizar centros de distribucion Willard",
    dependencies=[
        Depends(require_org_flag("kg_ledger_enabled")),
        Depends(require_permission("config.manage_sac_settings")),
    ],
)
def put_willard_distribution_centers(
    data: WillardDistributionCentersUpdate,
    db: Session = Depends(get_db),
    org_context: dict = Depends(get_required_org_context),
) -> WillardDistributionCentersResponse:
    """Autoservicio de centros de distribucion (ajustes 2026-08-03, item C).

    Superficie DELIBERADAMENTE estrecha: este endpoint solo puede tocar una
    clave del JSONB de settings. Los feature flags siguen siendo exclusivos
    del superusuario via PATCH /system/organizations/{id} — abrirle settings
    completo a un admin de organizacion le permitiria encender maquila o
    traslados de dos pasos.

    No hay GET hermano: el frontend ya lee la lista con useOrgSettings() via
    GET /organizations/{id}, que es la misma query que alimenta el selector de
    la Entrada.
    """
    try:
        centers, warnings = update_willard_distribution_centers(
            db, org_context["organization_id"], data.centers
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e)
        )
    return WillardDistributionCentersResponse(centers=centers, warnings=warnings)


@router.put(
    "/settings/willard-tax-templates",
    response_model=WillardTaxTemplateResponse,
    summary="Actualizar la plantilla de impuestos de una serie de Salida de Plomo",
    dependencies=[
        Depends(require_org_flag("kg_ledger_enabled")),
        Depends(require_permission("config.manage_sac_settings")),
    ],
)
def put_willard_tax_template(
    data: WillardTaxTemplateUpdate,
    db: Session = Depends(get_db),
    org_context: dict = Depends(get_required_org_context),
) -> WillardTaxTemplateResponse:
    """Autoservicio de las plantillas de impuestos al liquidar (plan v1.2).

    Superficie ESTRECHA como la de los centros Willard: solo puede tocar la
    clave `willard_tax_templates` y, dentro de ella, UNA serie por llamada.
    Los feature flags siguen siendo del superusuario.
    """
    try:
        templates, warnings = update_willard_tax_template(
            db, org_context["organization_id"], data.series, data.template
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e)
        )
    return WillardTaxTemplateResponse(templates=templates, warnings=warnings)


@router.get(
    "/{organization_id}",
    response_model=OrganizationResponse,
    summary="Get organization",
)
def get_organization_by_id(
    organization_id: UUID,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> OrganizationResponse:
    """Get organization details. User must be a member (superuser bypass)."""
    if current_user.is_superuser:
        organization = db.execute(
            select(Organization).where(
                Organization.id == organization_id,
                Organization.is_active == True,  # noqa: E712
            )
        ).scalar_one_or_none()
    else:
        organization = get_organization(db, organization_id, current_user.id)

    if not organization:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organizacion no encontrada o no eres miembro",
        )

    role_info = _get_role_info(db, organization_id, current_user)

    org_dict = OrganizationResponse.model_validate(organization).model_dump()
    org_dict["member_role"] = role_info["role_name"] if role_info else None

    return OrganizationResponse(**org_dict)


@router.patch(
    "/{organization_id}",
    response_model=OrganizationResponse,
    summary="Update organization",
)
def update_organization_details(
    organization_id: UUID,
    org_data: OrganizationUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> OrganizationResponse:
    """Update organization details. Only admins can update."""
    # §5.0 (H4): un usuario con alcance de recolector no administra miembros.
    deny_if_collector_scoped(db, organization_id, current_user)
    role_info = _get_role_info(db, organization_id, current_user)

    if not role_info:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organizacion no encontrada o no eres miembro",
        )

    if not role_info["is_admin"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo administradores pueden actualizar la organizacion",
        )

    try:
        organization = update_organization(db, organization_id, org_data)

        if not organization:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Organizacion no encontrada",
            )

        org_dict = OrganizationResponse.model_validate(organization).model_dump()
        org_dict["member_role"] = role_info["role_name"]

        return OrganizationResponse(**org_dict)

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.get(
    "/{organization_id}/members",
    response_model=list[OrganizationMemberResponse],
    summary="List organization members",
)
def list_organization_members(
    organization_id: UUID,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> list[OrganizationMemberResponse]:
    """Get all members of an organization with their details."""
    # §5.0 (H4): un usuario con alcance de recolector no administra miembros.
    deny_if_collector_scoped(db, organization_id, current_user)
    role_info = _get_role_info(db, organization_id, current_user)

    if not role_info:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organizacion no encontrada o no eres miembro",
        )

    members_list = get_organization_members(db, organization_id)
    # Alcances de recolector de la org en UNA consulta (vacia fuera de SAC).
    scopes = dict(db.execute(
        select(UserCollectorScope.user_id, UserCollectorScope.collector_id).where(
            UserCollectorScope.organization_id == organization_id
        )
    ).all())

    # D5 (plan quitar-clave-constante): quienes estan tambien en otra org ACTIVA,
    # en UNA consulta. Solo gobierna el boton de resetear; `org_count` sigue igual.
    other_active = users_in_other_active_org(
        db, [m.user_id for m, _ in members_list], organization_id
    )

    response = []
    for member, user in members_list:
        if user.is_superuser:
            continue  # Superusers se gestionan desde Sistema > Usuarios
        acc_ids = get_user_account_assignments(db, member.user_id, organization_id)
        member_dict = {
            "id": member.id,
            "user_id": member.user_id,
            "organization_id": member.organization_id,
            "role_id": member.role_id,
            "role_name": member.role.name if member.role else None,
            "role_display_name": member.role.display_name if member.role else None,
            "joined_at": member.joined_at,
            "user_email": user.email,
            "user_full_name": user.full_name,
            "account_ids": acc_ids,
            "org_count": get_user_org_count(db, member.user_id),
            "in_other_active_org": member.user_id in other_active,
            "collector_scope_id": scopes.get(member.user_id),
        }
        response.append(OrganizationMemberResponse(**member_dict))

    return response


@router.post(
    "/{organization_id}/members/create-user",
    response_model=OrganizationMemberResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create user and add as member",
)
def create_user_with_membership(
    organization_id: UUID,
    data: CreateUserWithMembership,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> OrganizationMemberResponse:
    """Crear usuario nuevo con la clave que eligio el admin y agregarlo a la org.

    D2 del plan quitar-clave-constante: no hay clave por defecto. La clave se
    valida con `UserCreate` (min 8) y no vuelve en la respuesta ni en logs.
    """
    # §5.0 (H4): un usuario con alcance de recolector no administra miembros.
    deny_if_collector_scoped(db, organization_id, current_user)
    role_info = _get_role_info(db, organization_id, current_user)

    if not role_info:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organizacion no encontrada o no eres miembro",
        )

    if not role_info["is_admin"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo administradores pueden crear usuarios",
        )

    # Verificar email unico
    existing = get_user_by_email(db, data.email)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Este email ya esta registrado",
        )

    try:
        user_data = UserCreate(email=data.email, password=data.password, full_name=data.full_name)
        new_user = create_user(db, user_data)

        # Agregar como miembro
        membership = add_member(db, organization_id, new_user.id, data.role_id)

        return OrganizationMemberResponse(
            id=membership.id,
            user_id=membership.user_id,
            organization_id=membership.organization_id,
            role_id=membership.role_id,
            role_name=membership.role.name if membership.role else None,
            role_display_name=membership.role.display_name if membership.role else None,
            joined_at=membership.joined_at,
            user_email=new_user.email,
            user_full_name=new_user.full_name,
            org_count=1,
        )

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.post(
    "/{organization_id}/members",
    response_model=OrganizationMemberResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add member",
)
def add_organization_member(
    organization_id: UUID,
    member_data: OrganizationMemberCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> OrganizationMemberResponse:
    """Add a user to the organization. Only admins can add members."""
    # §5.0 (H4): un usuario con alcance de recolector no administra miembros.
    deny_if_collector_scoped(db, organization_id, current_user)
    role_info = _get_role_info(db, organization_id, current_user)

    if not role_info:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organizacion no encontrada o no eres miembro",
        )

    if not role_info["is_admin"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo administradores pueden agregar miembros",
        )

    try:
        membership = add_member(db, organization_id, member_data.user_id, member_data.role_id)

        from app.services.user import get_user_by_id
        user = get_user_by_id(db, member_data.user_id)

        member_dict = {
            "id": membership.id,
            "user_id": membership.user_id,
            "organization_id": membership.organization_id,
            "role_id": membership.role_id,
            "role_name": membership.role.name if membership.role else None,
            "role_display_name": membership.role.display_name if membership.role else None,
            "joined_at": membership.joined_at,
            "user_email": user.email if user else None,
            "user_full_name": user.full_name if user else None,
        }

        return OrganizationMemberResponse(**member_dict)

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.patch(
    "/{organization_id}/members/{user_id}",
    response_model=OrganizationMemberResponse,
    summary="Update member role",
)
def update_organization_member_role(
    organization_id: UUID,
    user_id: UUID,
    role_data: OrganizationMemberUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> OrganizationMemberResponse:
    """Update a member's role. Only admins can update roles."""
    # §5.0 (H4): un usuario con alcance de recolector no administra miembros.
    deny_if_collector_scoped(db, organization_id, current_user)
    current_role_info = _get_role_info(db, organization_id, current_user)

    if not current_role_info:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organizacion no encontrada o no eres miembro",
        )

    if not current_role_info["is_admin"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo administradores pueden cambiar roles",
        )

    # Superusers no se pueden modificar desde Admin > Usuarios
    target_user = get_user_by_id(db, user_id)
    if target_user and target_user.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No se puede modificar un superadmin",
        )

    try:
        membership = update_member_role(db, organization_id, user_id, role_data.role_id)

        user = target_user

        member_dict = {
            "id": membership.id,
            "user_id": membership.user_id,
            "organization_id": membership.organization_id,
            "role_id": membership.role_id,
            "role_name": membership.role.name if membership.role else None,
            "role_display_name": membership.role.display_name if membership.role else None,
            "joined_at": membership.joined_at,
            "user_email": user.email if user else None,
            "user_full_name": user.full_name if user else None,
        }

        return OrganizationMemberResponse(**member_dict)

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.post(
    "/{organization_id}/members/{user_id}/reset-password",
    summary="Reset member password",
)
def reset_member_password(
    organization_id: UUID,
    user_id: UUID,
    data: ResetMemberPasswordRequest,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> dict:
    """Fijar la clave que elige el admin para un miembro (patron #85). Solo admins.

    D1: la clave viene en el cuerpo y nunca vuelve. D5: si el miembro pertenece
    tambien a OTRA org activa, 403 — un admin de esta org no puede fijar la clave
    con la que se entra a la otra; ese reseteo lo hace soporte (Sistema).
    D7: las sesiones ya emitidas siguen validas hasta que vence su token.
    """
    # §5.0 (H4): un usuario con alcance de recolector no administra miembros.
    deny_if_collector_scoped(db, organization_id, current_user)
    current_role_info = _get_role_info(db, organization_id, current_user)

    if not current_role_info:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organizacion no encontrada o no eres miembro",
        )

    if not current_role_info["is_admin"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo administradores pueden resetear contraseñas",
        )

    # Superusers no se pueden modificar desde Admin > Usuarios
    target_user = get_user_by_id(db, user_id)
    if target_user and target_user.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No se puede resetear contraseña de un superadmin",
        )

    # Verificar que el usuario es miembro de esta org
    target_role = get_user_role_in_org(db, organization_id, user_id)
    if not target_role:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="El usuario no es miembro de esta organizacion",
        )

    if user_in_other_active_org(db, user_id, organization_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Este usuario también pertenece a otra organización: "
                "el reseteo lo hace soporte (Sistema → Usuarios)"
            ),
        )

    result = reset_password(db, user_id, data.new_password)
    if not result:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Usuario no encontrado",
        )

    # D6, calco de #85 D5: auditoria por log. SOLO actor, objetivo y org;
    # JAMAS el payload ni la clave.
    logger.warning(
        "member_password_reset org_id=%s actor_id=%s actor_email=%s target_id=%s target_email=%s",
        organization_id, current_user.id, current_user.email, result.id, result.email,
    )

    return {"message": "Contraseña actualizada"}


@router.delete(
    "/{organization_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove member",
)
def remove_organization_member(
    organization_id: UUID,
    user_id: UUID,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> None:
    """Remover miembro. Si solo pertenece a esta org, eliminar usuario completo."""
    # §5.0 (H4): un usuario con alcance de recolector no administra miembros.
    deny_if_collector_scoped(db, organization_id, current_user)
    current_role_info = _get_role_info(db, organization_id, current_user)

    if not current_role_info:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organizacion no encontrada o no eres miembro",
        )

    if not current_role_info["is_admin"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo administradores pueden remover miembros",
        )

    if user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No puedes eliminarte a ti mismo",
        )

    # Superusers no se pueden eliminar desde Admin > Usuarios
    target_user = get_user_by_id(db, user_id)
    if target_user and target_user.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No se puede eliminar un superadmin",
        )

    try:
        org_count = get_user_org_count(db, user_id)
        remove_member(db, organization_id, user_id)

        # Si solo pertenecia a esta org, eliminar usuario completo
        if org_count <= 1:
            delete_user(db, user_id)

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.post(
    "/{organization_id}/leave",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Leave organization",
)
def leave_organization(
    organization_id: UUID,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> None:
    """Current user leaves the organization. Cannot leave if last admin."""
    # §5.0 (H4): un usuario con alcance de recolector no administra miembros.
    deny_if_collector_scoped(db, organization_id, current_user)
    role_info = _get_role_info(db, organization_id, current_user)

    if not role_info:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organizacion no encontrada o no eres miembro",
        )

    try:
        remove_member(db, organization_id, current_user.id)

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.put(
    "/{organization_id}/members/{user_id}/account-assignments",
    response_model=list[str],
    summary="Update account assignments",
)
def update_account_assignments(
    organization_id: UUID,
    user_id: UUID,
    data: AccountAssignmentsUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> list[str]:
    """Actualizar cuentas asignadas a un usuario. Solo admins."""
    # §5.0 (H4): un usuario con alcance de recolector no administra miembros.
    deny_if_collector_scoped(db, organization_id, current_user)
    current_role_info = _get_role_info(db, organization_id, current_user)

    if not current_role_info:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organizacion no encontrada o no eres miembro",
        )

    if not current_role_info["is_admin"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo administradores pueden asignar cuentas",
        )

    # Verificar que el usuario es miembro
    target_role = get_user_role_in_org(db, organization_id, user_id)
    if not target_role:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="El usuario no es miembro de esta organizacion",
        )

    result = update_user_account_assignments(db, user_id, organization_id, data.account_ids)
    return [str(aid) for aid in result]


@router.put(
    "/{organization_id}/members/{user_id}/collector-scope",
    response_model=CollectorScopeResponse,
    summary="Poner o quitar el alcance de recolector de un miembro",
)
def update_collector_scope(
    organization_id: UUID,
    user_id: UUID,
    data: CollectorScopeUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> CollectorScopeResponse:
    """SAC, plan recolector-alcance §4. Solo admin de la org, con el flag
    `kg_ledger_enabled`. `collector_id: null` quita el alcance. 422 si el
    destino es admin, superusuario (N2) o el recolector no cumple §3."""
    # §5.0: un usuario con alcance no administra (tampoco un admin con fila, T16c).
    deny_if_collector_scoped(db, organization_id, current_user)
    current_role_info = _get_role_info(db, organization_id, current_user)
    if not current_role_info:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organizacion no encontrada o no eres miembro",
        )
    if not current_role_info["is_admin"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo administradores pueden asignar el alcance de recolector",
        )

    from app.utils.org_settings import get_org_setting
    if not get_org_setting(db, organization_id, "kg_ledger_enabled"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="El alcance de recolector no esta habilitado para esta organizacion",
        )

    target_role = get_user_role_in_org(db, organization_id, user_id)
    target_user = get_user_by_id(db, user_id)
    if not target_role or target_user is None:
        # Un superusuario no es miembro: cae aca si no lo es; si lo es, N2 abajo.
        if target_user is not None and target_user.is_superuser and data.collector_id is not None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="No se le puede poner alcance de recolector a un superusuario",
            )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="El usuario no es miembro de esta organizacion",
        )

    row = get_scope_row(db, organization_id, user_id)
    if data.collector_id is None:
        if row is not None:
            db.delete(row)
            db.commit()
        return CollectorScopeResponse(user_id=user_id, collector_id=None, collector_name=None)

    collector = validate_scope_target(
        db, organization_id, target_user, target_role["is_admin"], data.collector_id
    )
    if row is None:
        db.add(UserCollectorScope(
            organization_id=organization_id,
            user_id=user_id,
            collector_id=collector.id,
        ))
    else:
        row.collector_id = collector.id
    db.commit()
    return CollectorScopeResponse(user_id=user_id, collector_id=collector.id, collector_name=collector.name)

