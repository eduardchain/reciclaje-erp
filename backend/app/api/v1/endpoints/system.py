"""Endpoints de super admin para gestion global del sistema."""
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_db, get_current_superuser
from app.core.security import get_password_hash
from app.models.organization import Organization
from app.models.user import User, OrganizationMember
from app.models.role import Role
from app.schemas.system import (
    SystemOrgCreate,
    SystemOrgUpdate,
    SystemOrgResponse,
    SystemUserResponse,
    SystemUserMembership,
    AddUserToOrgRequest,
    ResetPasswordRequest,
)
from app.schemas.organization import OrganizationCreate
from app.schemas.tax_provision import (
    TaxProvisionTransferRequest,
    TaxProvisionTransferResponse,
)
from app.schemas.lingote_backfill import (
    LingoteBackfillRequest,
    LingoteBackfillResponse,
)
from app.services.organization import create_organization, add_member

router = APIRouter()
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Organizaciones
# ---------------------------------------------------------------------------

@router.get("/organizations", response_model=list[SystemOrgResponse])
def list_all_organizations(
    include_inactive: bool = Query(False),
    db: Session = Depends(get_db),
    _su: User = Depends(get_current_superuser),
):
    """Listar todas las organizaciones del sistema."""
    query = db.query(Organization)
    if not include_inactive:
        query = query.filter(Organization.is_active == True)
    orgs = query.order_by(Organization.name).all()

    # Contar miembros por org
    member_counts = dict(
        db.query(
            OrganizationMember.organization_id,
            func.count(OrganizationMember.id),
        ).group_by(OrganizationMember.organization_id).all()
    )

    return [
        SystemOrgResponse(
            id=org.id,
            name=org.name,
            slug=org.slug,
            subscription_plan=org.subscription_plan,
            subscription_status=org.subscription_status,
            max_users=org.max_users,
            is_active=org.is_active,
            member_count=member_counts.get(org.id, 0),
            created_at=org.created_at,
            settings=org.settings,
        )
        for org in orgs
    ]


@router.post("/organizations", response_model=SystemOrgResponse, status_code=201)
def create_system_organization(
    data: SystemOrgCreate,
    db: Session = Depends(get_db),
    _su: User = Depends(get_current_superuser),
):
    """Crear organizacion con admin inicial (usuario existente o nuevo)."""
    # Buscar o crear usuario admin
    admin_user = db.query(User).filter(User.email == data.admin_email).first()
    if not admin_user:
        if not data.admin_full_name:
            raise HTTPException(
                status_code=400,
                detail="admin_full_name es requerido cuando el email no existe",
            )
        # D3 (plan quitar-clave-constante): un admin nuevo nace con la clave que
        # elige el superusuario; no hay clave por defecto. Si el email YA existe,
        # admin_password se ignora y su clave no cambia.
        if not data.admin_password:
            raise HTTPException(
                status_code=400,
                detail="admin_password es requerido cuando el email no existe",
            )
        admin_user = User(
            email=data.admin_email,
            hashed_password=get_password_hash(data.admin_password),
            full_name=data.admin_full_name,
            is_active=True,
        )
        db.add(admin_user)
        db.flush()

    # Crear org usando servicio existente (seed roles + membership)
    org_create = OrganizationCreate(name=data.name)
    org = create_organization(db, org_create, admin_user.id)

    member_count = db.query(func.count(OrganizationMember.id)).filter(
        OrganizationMember.organization_id == org.id
    ).scalar()

    return SystemOrgResponse(
        id=org.id,
        name=org.name,
        slug=org.slug,
        subscription_plan=org.subscription_plan,
        subscription_status=org.subscription_status,
        max_users=org.max_users,
        is_active=org.is_active,
        member_count=member_count,
        created_at=org.created_at,
        settings=org.settings,
    )


@router.patch("/organizations/{org_id}", response_model=SystemOrgResponse)
def update_system_organization(
    org_id: UUID,
    data: SystemOrgUpdate,
    db: Session = Depends(get_db),
    _su: User = Depends(get_current_superuser),
):
    """Actualizar organizacion (nombre, plan, estado, etc)."""
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organizacion no encontrada")

    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(org, field, value)

    db.commit()
    db.refresh(org)

    member_count = db.query(func.count(OrganizationMember.id)).filter(
        OrganizationMember.organization_id == org.id
    ).scalar()

    return SystemOrgResponse(
        id=org.id,
        name=org.name,
        slug=org.slug,
        subscription_plan=org.subscription_plan,
        subscription_status=org.subscription_status,
        max_users=org.max_users,
        is_active=org.is_active,
        member_count=member_count,
        created_at=org.created_at,
        settings=org.settings,
    )


@router.delete("/organizations/{org_id}", status_code=200)
def delete_system_organization(
    org_id: UUID,
    db: Session = Depends(get_db),
    _su: User = Depends(get_current_superuser),
):
    """Soft delete: desactivar org y usuarios huerfanos."""
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organizacion no encontrada")

    # No permitir eliminar la ultima org activa
    active_count = db.query(func.count(Organization.id)).filter(
        Organization.is_active == True
    ).scalar()
    if active_count <= 1 and org.is_active:
        raise HTTPException(
            status_code=400,
            detail="No se puede desactivar la unica organizacion activa",
        )

    org.is_active = False

    # Desactivar usuarios que solo pertenecen a esta org
    members = db.query(OrganizationMember).filter(
        OrganizationMember.organization_id == org_id
    ).all()
    orphaned = 0
    for member in members:
        other_count = db.query(func.count(OrganizationMember.id)).filter(
            OrganizationMember.user_id == member.user_id,
            OrganizationMember.organization_id != org_id,
        ).scalar()
        if other_count == 0:
            user = db.query(User).filter(User.id == member.user_id).first()
            if user:
                user.is_active = False
                orphaned += 1

    db.commit()
    return {
        "message": f"Organizacion '{org.name}' desactivada",
        "orphaned_users_deactivated": orphaned,
    }


# ---------------------------------------------------------------------------
# Usuarios
# ---------------------------------------------------------------------------

@router.get("/users", response_model=list[SystemUserResponse])
def list_all_users(
    db: Session = Depends(get_db),
    _su: User = Depends(get_current_superuser),
):
    """Listar todos los usuarios del sistema con sus memberships."""
    users = db.query(User).order_by(User.email).all()

    # Cargar memberships con org y role info
    memberships_query = (
        db.query(OrganizationMember)
        .options(
            joinedload(OrganizationMember.organization),
            joinedload(OrganizationMember.role),
        )
        .all()
    )

    # Agrupar por user_id
    user_memberships: dict[UUID, list[SystemUserMembership]] = {}
    for m in memberships_query:
        if m.user_id not in user_memberships:
            user_memberships[m.user_id] = []
        user_memberships[m.user_id].append(
            SystemUserMembership(
                organization_id=m.organization_id,
                organization_name=m.organization.name if m.organization else "—",
                role_name=m.role.name if m.role else "—",
                role_display_name=m.role.display_name if m.role else "—",
            )
        )

    return [
        SystemUserResponse(
            id=u.id,
            email=u.email,
            full_name=u.full_name,
            is_active=u.is_active,
            is_superuser=u.is_superuser,
            created_at=u.created_at,
            memberships=user_memberships.get(u.id, []),
        )
        for u in users
    ]


@router.get("/organizations/{org_id}/roles")
def get_organization_roles(
    org_id: UUID,
    db: Session = Depends(get_db),
    _su: User = Depends(get_current_superuser),
):
    """Listar roles de una organizacion especifica."""
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organizacion no encontrada")

    roles = db.query(Role).filter(Role.organization_id == org_id).order_by(Role.name).all()
    return [
        {
            "id": str(r.id),
            "name": r.name,
            "display_name": r.display_name,
            "is_system_role": r.is_system_role,
        }
        for r in roles
    ]


@router.post("/users/{user_id}/add-to-org", status_code=201)
def add_user_to_organization(
    user_id: UUID,
    data: AddUserToOrgRequest,
    db: Session = Depends(get_db),
    _su: User = Depends(get_current_superuser),
):
    """Agregar usuario existente a una organizacion con un rol."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    org = db.query(Organization).filter(
        Organization.id == data.organization_id,
        Organization.is_active == True,
    ).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organizacion no encontrada o inactiva")

    # Verificar que no sea ya miembro
    existing = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == user_id,
        OrganizationMember.organization_id == data.organization_id,
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="El usuario ya es miembro de esta organizacion")

    # Verificar que el rol pertenece a la org
    role = db.query(Role).filter(
        Role.id == data.role_id,
        Role.organization_id == data.organization_id,
    ).first()
    if not role:
        raise HTTPException(status_code=400, detail="Rol no encontrado en esta organizacion")

    member = OrganizationMember(
        user_id=user_id,
        organization_id=data.organization_id,
        role_id=data.role_id,
    )
    db.add(member)
    db.commit()

    return {"message": f"Usuario '{user.email}' agregado a '{org.name}' como {role.display_name}"}


@router.post("/users/{user_id}/reset-password", response_model=SystemUserResponse)
def reset_user_password(
    user_id: UUID,
    data: ResetPasswordRequest,
    db: Session = Depends(get_db),
    _su: User = Depends(get_current_superuser),
):
    """Resetear la contrasena de un usuario (solo superusuario).

    Unica via de recuperacion de acceso del sistema: /auth/change-password
    exige la clave actual y no hay flujo de "olvide mi contrasena".

    Limitaciones declaradas (plan §4):
    - D3: NO reactiva al usuario. Un usuario inactivo sigue sin poder entrar
      (login y get_current_user lo rechazan); la reactivacion es otro camino.
    - D4: NO invalida las sesiones ya emitidas — no existe token_version ni
      lista negra de JWT, y el token vive 7 dias. Sirve para "olvide mi
      clave"; NO alcanza para "me robaron la cuenta".
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    # D2 — superusuario -> superusuario es toma de cuenta lateral. Un
    # superusuario cambia su propia clave con /auth/change-password.
    if user.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "No se puede resetear la contrasena de otro superusuario. "
                "Use /auth/change-password para la suya."
            ),
        )

    user.hashed_password = get_password_hash(data.new_password)
    db.commit()
    db.refresh(user)

    # D5 — auditoria por log (el sistema no tiene tabla de auditoria sobre
    # users). H3: SOLO actor y objetivo. JAMAS el payload ni la clave: eso
    # desharia D1 (el secreto no viaja de vuelta ni queda en disco).
    logger.warning(
        "password_reset actor_id=%s actor_email=%s target_id=%s target_email=%s",
        _su.id, _su.email, user.id, user.email,
    )

    memberships = (
        db.query(OrganizationMember)
        .options(
            joinedload(OrganizationMember.organization),
            joinedload(OrganizationMember.role),
        )
        .filter(OrganizationMember.user_id == user.id)
        .all()
    )
    return SystemUserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_active=user.is_active,
        is_superuser=user.is_superuser,
        created_at=user.created_at,
        memberships=[
            SystemUserMembership(
                organization_id=m.organization_id,
                organization_name=m.organization.name if m.organization else "—",
                role_name=m.role.name if m.role else "—",
                role_display_name=m.role.display_name if m.role else "—",
            )
            for m in memberships
        ],
    )


# ---------------------------------------------------------------------------
# Traspaso de provisiones de impuestos (SAC, Q-82; plan v1.2 §3)
# ---------------------------------------------------------------------------

@router.post(
    "/organizations/{org_id}/tax-provision-transfers/preview",
    response_model=TaxProvisionTransferResponse,
)
def preview_tax_provision_transfer(
    org_id: UUID,
    data: TaxProvisionTransferRequest,
    db: Session = Depends(get_db),
    _su: User = Depends(get_current_superuser),
):
    """Vista previa de solo lectura del traspaso: la misma función de plan que
    el traspaso real, sin crear la entidad ni escribir nada."""
    from app.services.tax_provision_transfer import preview_tax_provision_transfer as preview
    return preview(db, org_id, data)


@router.post(
    "/organizations/{org_id}/tax-provision-transfers",
    response_model=TaxProvisionTransferResponse,
    status_code=status.HTTP_201_CREATED,
)
def apply_tax_provision_transfer(
    org_id: UUID,
    data: TaxProvisionTransferRequest,
    db: Session = Depends(get_db),
    _su: User = Depends(get_current_superuser),
):
    """Traspasa el saldo completo de una provisión (PROVISION IVA o PROVISION
    RETEFUENTE) a su entidad del sistema, con un par de cruce. Solo
    superusuario (D1); lo corre el Coordinador con el OK de Daniel."""
    from app.services.tax_provision_transfer import apply_tax_provision_transfer as apply
    result = apply(db, org_id, data, user_id=_su.id)
    logger.warning(
        "tax_provision_transfer actor_id=%s org_id=%s provision_id=%s target=%s amount=%s",
        _su.id, org_id, result["provision_id"], result["target"], result["amount"],
    )
    return result


# ---------------------------------------------------------------------------
# Conversion unica a lingote (SAC, plan-sac-lingote-al-recibir §7, D8)
# ---------------------------------------------------------------------------

@router.post(
    "/organizations/{org_id}/transfer-lingote-backfill",
    response_model=LingoteBackfillResponse,
)
def transfer_lingote_backfill(
    org_id: UUID,
    data: LingoteBackfillRequest,
    db: Session = Depends(get_db),
    _su: User = Depends(get_current_superuser),
):
    """Convierte a lingote lo ya recibido en la planta que la regla de recibir
    habria convertido. `dry_run=True` corre exactamente lo mismo y hace rollback.
    Solo superusuario; en produccion la corre el Coordinador con el OK de Daniel."""
    from app.services.transfer import transfer_service

    result = transfer_service.backfill_lingote(
        db, org_id,
        dry_run=data.dry_run,
        exclude_transfer_ids=data.exclude_transfer_ids,
        user_id=_su.id,
    )
    if not data.dry_run:
        logger.warning(
            "transfer_lingote_backfill actor_id=%s org_id=%s lines=%s lingote_kg=%s cost_adjustment=%s",
            _su.id, org_id, result["totals"]["lines"],
            result["totals"]["lingote_quantity"], result["totals"]["cost_adjustment"],
        )
    return result
