from uuid import UUID
import re

from sqlalchemy import select, func
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.organization import Organization
from app.models.user import User, OrganizationMember, UserAccountAssignment
from app.models.role import Role
from app.schemas.organization import OrganizationCreate, OrganizationUpdate
from app.services.role import role_service


def _generate_slug_from_name(name: str) -> str:
    """
    Generate a URL-friendly slug from organization name.
    
    Args:
        name: Organization name
        
    Returns:
        Slug string (lowercase, hyphens, alphanumeric)
    """
    # Convert to lowercase
    slug = name.lower()
    # Replace spaces and special chars with hyphens
    slug = re.sub(r'[^\w\s-]', '', slug)
    slug = re.sub(r'[-\s]+', '-', slug)
    # Remove leading/trailing hyphens
    slug = slug.strip('-')
    return slug


def _ensure_unique_slug(db: Session, base_slug: str) -> str:
    """
    Ensure slug is unique by appending numbers if necessary.
    
    Args:
        db: Database session
        base_slug: Base slug to check
        
    Returns:
        Unique slug
    """
    slug = base_slug
    counter = 1
    
    while True:
        existing = db.execute(
            select(Organization).where(Organization.slug == slug)
        ).scalar_one_or_none()
        
        if not existing:
            return slug
        
        slug = f"{base_slug}-{counter}"
        counter += 1


def create_organization(
    db: Session,
    org_data: OrganizationCreate,
    owner_user_id: UUID
) -> Organization:
    """
    Create a new organization and add owner as admin.
    
    Args:
        db: Database session
        org_data: Organization creation data
        owner_user_id: User ID to set as admin
        
    Returns:
        Created Organization object
    """
    # Generate or validate slug
    if org_data.slug:
        slug = _ensure_unique_slug(db, org_data.slug)
    else:
        base_slug = _generate_slug_from_name(org_data.name)
        slug = _ensure_unique_slug(db, base_slug)
    
    # Create organization
    organization = Organization(
        name=org_data.name,
        slug=slug,
    )
    
    db.add(organization)
    db.flush()  # Get organization.id without committing
    
    # Seed permisos globales (idempotente) y crear roles del sistema
    role_service.seed_permissions(db)
    role_service.create_system_roles_for_org(db, organization.id)

    # Seed categorías default de terceros para la nueva org
    from app.models.third_party_category import ThirdPartyCategory
    for cat_name, bt in [
        ("Proveedor Material", "material_supplier"),
        ("Proveedor Servicios", "service_provider"),
        ("Cliente", "customer"),
        ("Socios", "investor"),
        ("Genérico", "generic"),
        ("Provisión", "provision"),
        ("Pasivo", "liability"),
    ]:
        db.add(ThirdPartyCategory(
            name=cat_name,
            behavior_type=bt,
            organization_id=organization.id,
        ))
    db.flush()

    # Seed UN de sistema "Pasa Mano" (system_code='double_entry').
    # Path de seed nuevo: las orgs no reciben otras BUs por defecto.
    # Sin materiales, excluida del prorrateo — solo para gastos directos de DP.
    from app.models.business_unit import BusinessUnit
    db.add(BusinessUnit(
        name="Pasa Mano",
        description="Unidad de sistema para gastos directos de doble partida",
        organization_id=organization.id,
        system_code="double_entry",
    ))
    db.flush()

    # Obtener rol admin para asignar al owner
    admin_role = role_service.get_admin_role_for_org(db, organization.id)

    # Add owner as admin
    membership = OrganizationMember(
        user_id=owner_user_id,
        organization_id=organization.id,
        role_id=admin_role.id,
    )

    db.add(membership)
    db.commit()
    db.refresh(organization)

    return organization


def get_organization(db: Session, organization_id: UUID, user_id: UUID) -> Organization | None:
    """
    Get organization if user is a member.
    
    Args:
        db: Database session
        organization_id: Organization UUID
        user_id: User UUID
        
    Returns:
        Organization object if user is member, None otherwise
    """
    # Check if user is member
    membership = db.execute(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.user_id == user_id
        )
    ).scalar_one_or_none()
    
    if not membership:
        return None
    
    # Get organization
    organization = db.execute(
        select(Organization).where(Organization.id == organization_id)
    ).scalar_one_or_none()
    
    return organization


def get_user_organizations(db: Session, user_id: UUID) -> list[tuple[Organization, str]]:
    """
    Get all organizations where user is a member, with their role name in each.

    Args:
        db: Database session
        user_id: User UUID

    Returns:
        List of tuples (Organization, role_name)
    """
    statement = (
        select(Organization, Role.name)
        .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
        .join(Role, Role.id == OrganizationMember.role_id)
        .where(
            OrganizationMember.user_id == user_id,
            # Una org dada de baja (#29: soft delete) desaparece del selector.
            # El filtro existia en la rama de superusuario y en el GET
            # individual, pero NO aca: sus miembros la seguian viendo para
            # siempre. Detectado en pruebas de usuario (dos "SAC" en pantalla
            # tras un --reset del seeder, que da de baja la org y crea otra).
            Organization.is_active.is_(True),
        )
        .order_by(Organization.created_at.desc())
    )

    results = db.execute(statement).all()

    return [(org, role_name) for org, role_name in results]


def add_member(
    db: Session,
    organization_id: UUID,
    user_id: UUID,
    role_id: UUID,
) -> OrganizationMember:
    """
    Add a user to an organization with specified role.
    Validates max_users limit.
    
    Args:
        db: Database session
        organization_id: Organization UUID
        user_id: User UUID to add
        role: Role to assign
        
    Returns:
        Created OrganizationMember object
        
    Raises:
        ValueError: If organization is at max capacity or user already member
    """
    # Get organization
    organization = db.execute(
        select(Organization).where(Organization.id == organization_id)
    ).scalar_one_or_none()
    
    if not organization:
        raise ValueError("Organization not found")
    
    # Check if user is already a member
    existing = db.execute(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.user_id == user_id
        )
    ).scalar_one_or_none()
    
    if existing:
        raise ValueError("User is already a member of this organization")
    
    # Check max_users limit
    current_member_count = db.execute(
        select(func.count(OrganizationMember.id)).where(
            OrganizationMember.organization_id == organization_id
        )
    ).scalar()
    
    if current_member_count >= organization.max_users:
        raise ValueError(f"Organization has reached maximum capacity ({organization.max_users} users)")
    
    # Verify user exists
    user = db.execute(
        select(User).where(User.id == user_id)
    ).scalar_one_or_none()
    
    if not user:
        raise ValueError("User not found")
    
    # Verify role belongs to organization
    role = db.execute(
        select(Role).where(
            Role.id == role_id,
            Role.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if not role:
        raise ValueError("Rol no encontrado en esta organizacion")

    # Create membership
    membership = OrganizationMember(
        user_id=user_id,
        organization_id=organization_id,
        role_id=role_id,
    )
    
    db.add(membership)
    db.commit()
    db.refresh(membership)
    
    return membership


def remove_member(
    db: Session,
    organization_id: UUID,
    user_id: UUID
) -> bool:
    """
    Remove a user from an organization.
    Prevents removing the last admin.
    
    Args:
        db: Database session
        organization_id: Organization UUID
        user_id: User UUID to remove
        
    Returns:
        True if removed successfully
        
    Raises:
        ValueError: If trying to remove last admin or member not found
    """
    # Get membership
    membership = db.execute(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.user_id == user_id
        )
    ).scalar_one_or_none()
    
    if not membership:
        raise ValueError("User is not a member of this organization")
    
    # If removing an admin, check if it's the last one
    member_role = db.execute(
        select(Role).where(Role.id == membership.role_id)
    ).scalar_one_or_none()
    if member_role and member_role.name == "admin" and member_role.is_system_role:
        admin_count = db.execute(
            select(func.count(OrganizationMember.id))
            .join(Role, Role.id == OrganizationMember.role_id)
            .where(
                OrganizationMember.organization_id == organization_id,
                Role.name == "admin",
                Role.is_system_role == True,
            )
        ).scalar()

        if admin_count <= 1:
            raise ValueError("No se puede remover al ultimo administrador")
    
    db.delete(membership)
    db.commit()
    
    return True


def update_member_role(
    db: Session,
    organization_id: UUID,
    user_id: UUID,
    new_role_id: UUID,
) -> OrganizationMember:
    """
    Actualizar el rol de un miembro en una organizacion.
    Previene cambiar al ultimo administrador.
    """
    membership = db.execute(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.user_id == user_id,
        )
    ).scalar_one_or_none()

    if not membership:
        raise ValueError("El usuario no es miembro de esta organizacion")

    # Verificar que el nuevo rol pertenece a la org
    new_role = db.execute(
        select(Role).where(
            Role.id == new_role_id,
            Role.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if not new_role:
        raise ValueError("Rol no encontrado en esta organizacion")

    # Si cambiando de admin a otro rol, verificar que no sea el ultimo admin
    current_role = db.execute(
        select(Role).where(Role.id == membership.role_id)
    ).scalar_one_or_none()

    if (current_role and current_role.name == "admin" and current_role.is_system_role
            and not (new_role.name == "admin" and new_role.is_system_role)):
        admin_count = db.execute(
            select(func.count(OrganizationMember.id))
            .join(Role, Role.id == OrganizationMember.role_id)
            .where(
                OrganizationMember.organization_id == organization_id,
                Role.name == "admin",
                Role.is_system_role == True,
            )
        ).scalar()

        if admin_count <= 1:
            raise ValueError("No se puede cambiar el rol del ultimo administrador")

    membership.role_id = new_role_id
    db.commit()
    db.refresh(membership)

    return membership


def get_organization_members(
    db: Session,
    organization_id: UUID
) -> list[tuple[OrganizationMember, User]]:
    """
    Get all members of an organization with their user details.
    
    Args:
        db: Database session
        organization_id: Organization UUID
        
    Returns:
        List of tuples (OrganizationMember, User)
    """
    statement = (
        select(OrganizationMember, User)
        .join(User, OrganizationMember.user_id == User.id)
        .options(selectinload(OrganizationMember.role))
        .where(OrganizationMember.organization_id == organization_id)
        .order_by(OrganizationMember.joined_at.desc())
    )

    results = db.execute(statement).unique().all()

    return [(member, user) for member, user in results]


def get_user_role_in_org(
    db: Session,
    organization_id: UUID,
    user_id: UUID
) -> dict | None:
    """
    Get user's role info in a specific organization.

    NOTE: This function will be called on EVERY authenticated request
    that requires organization context. In Phase 2, we will implement
    Redis caching to avoid repeated database queries.

    Returns:
        Dict with role_id, role_name, is_admin or None if not member
    """
    result = db.execute(
        select(OrganizationMember.role_id, Role.name, Role.is_system_role)
        .join(Role, Role.id == OrganizationMember.role_id)
        .join(Organization, Organization.id == OrganizationMember.organization_id)
        .where(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.user_id == user_id,
            # Sin esto, quitar la org del selector no bastaba: un miembro con
            # el org_id guardado (authStore, deep-link) seguia OPERANDO dentro
            # de una org dada de baja. La rama de superusuario ya lo validaba
            # (deps.py `_build_superuser_context`); la de miembro no.
            Organization.is_active.is_(True),
        )
    ).first()

    if not result:
        return None

    role_id, role_name, is_system_role = result
    return {
        "role_id": role_id,
        "role_name": role_name,
        "is_admin": role_name == "admin" and is_system_role,
    }


def update_organization(
    db: Session,
    organization_id: UUID,
    org_data: OrganizationUpdate
) -> Organization | None:
    """
    Update organization details.
    
    Args:
        db: Database session
        organization_id: Organization UUID
        org_data: Organization update data
        
    Returns:
        Updated Organization object or None if not found
    """
    organization = db.execute(
        select(Organization).where(Organization.id == organization_id)
    ).scalar_one_or_none()
    
    if not organization:
        return None
    
    # Update fields if provided
    if org_data.name is not None:
        organization.name = org_data.name
    
    if org_data.logo_url is not None:
        organization.logo_url = org_data.logo_url
    
    if org_data.max_users is not None:
        # Validate new max_users is not less than current member count
        current_member_count = db.execute(
            select(func.count(OrganizationMember.id)).where(
                OrganizationMember.organization_id == organization_id
            )
        ).scalar()
        
        if org_data.max_users < current_member_count:
            raise ValueError(
                f"Cannot set max_users to {org_data.max_users}. "
                f"Organization currently has {current_member_count} members"
            )
        
        organization.max_users = org_data.max_users
    
    db.commit()
    db.refresh(organization)

    return organization


def users_in_other_active_org(
    db: Session, user_ids: list[UUID], organization_id: UUID
) -> set[UUID]:
    """De `user_ids`, los que son miembros de OTRA org ACTIVA, distinta de esta.

    D5 del plan quitar-clave-constante (H1): el admin de una org no resetea la
    clave de alguien que tambien entra a otra org. Solo cuentan orgs activas:
    los miembros de una org dada de baja ya reciben 403 en ella (#29), asi que
    ahi no hay riesgo. UNA consulta para todos los ids (el listado).

    ⚠️ No reemplaza a `get_user_org_count`: esa cuenta TODAS las membresias y
    decide si quitar a un miembro BORRA el usuario; cambiarla a solo activas
    borraria a quien sigue en una org inactiva.
    """
    if not user_ids:
        return set()
    rows = db.execute(
        select(OrganizationMember.user_id)
        .join(Organization, Organization.id == OrganizationMember.organization_id)
        .where(
            OrganizationMember.user_id.in_(user_ids),
            OrganizationMember.organization_id != organization_id,
            Organization.is_active.is_(True),
        )
        .distinct()
    ).scalars().all()
    return set(rows)


def user_in_other_active_org(db: Session, user_id: UUID, organization_id: UUID) -> bool:
    """Un solo usuario: ver `users_in_other_active_org`."""
    return user_id in users_in_other_active_org(db, [user_id], organization_id)


def get_user_org_count(db: Session, user_id: UUID) -> int:
    """Cuenta cuantas organizaciones tiene el usuario."""
    return db.execute(
        select(func.count(OrganizationMember.id)).where(
            OrganizationMember.user_id == user_id
        )
    ).scalar() or 0


# ---------------------------------------------------------------------------
# Asignacion de cuentas por usuario
# ---------------------------------------------------------------------------

def get_user_account_assignments(
    db: Session, user_id: UUID, organization_id: UUID
) -> list[UUID]:
    """Retorna lista de account_ids asignados al usuario. Lista vacia = sin restriccion."""
    rows = db.execute(
        select(UserAccountAssignment.account_id).where(
            UserAccountAssignment.user_id == user_id,
            UserAccountAssignment.organization_id == organization_id,
        )
    ).scalars().all()
    return list(rows)


def update_user_account_assignments(
    db: Session, user_id: UUID, organization_id: UUID, account_ids: list[UUID]
) -> list[UUID]:
    """Reemplaza todas las asignaciones de cuentas de un usuario."""
    # Eliminar asignaciones existentes
    db.execute(
        select(UserAccountAssignment).where(
            UserAccountAssignment.user_id == user_id,
            UserAccountAssignment.organization_id == organization_id,
        )
    )
    from sqlalchemy import delete as sa_delete
    db.execute(
        sa_delete(UserAccountAssignment).where(
            UserAccountAssignment.user_id == user_id,
            UserAccountAssignment.organization_id == organization_id,
        )
    )

    # Crear nuevas
    from uuid import uuid4 as _uuid4
    for acc_id in account_ids:
        db.add(UserAccountAssignment(
            id=_uuid4(),
            user_id=user_id,
            account_id=acc_id,
            organization_id=organization_id,
        ))

    db.commit()
    return account_ids


# ---------------------------------------------------------------------------
# Settings de organizacion — superficie ESTRECHA para admins de org
# (ajustes reunion 2026-08-03, item C)
# ---------------------------------------------------------------------------

def _normalize_center(raw: str) -> str:
    """Slug canonico de un centro de distribucion.

    Reusa normalize_entity_name (dueño del formato desde #78: NFKD, sin
    acentos, minusculas) y ademas colapsa espacios a '_' — los valores
    existentes son slugs ('santa_marta', 'motocosta').
    """
    from app.services.retention_entities import normalize_entity_name

    return re.sub(r"\s+", "_", normalize_entity_name(raw)).strip("_")


def update_willard_distribution_centers(
    db: Session, organization_id: UUID, centers: list[str]
) -> tuple[list[str], list[str]]:
    """Reemplaza SOLO la clave willard_distribution_centers de settings.

    El resto del JSONB — en particular los 3 feature flags — pasa intacto por
    construccion: se copia el dict, se reemplaza una clave y se REASIGNA.

    ⚠️ La columna NO usa MutableDict (models/organization.py: "toda escritura
    reasigna el dict completo"). Mutar in-place NO persistiria, y el fallo
    seria SILENCIOSO: los flags quedarian intactos... por no haberse escrito
    nada. Por eso se reasigna y por eso el test relee desde BD.

    Retorna (centros efectivos, warnings).
    """
    from app.models.inbound_order import InboundOrder
    from app.utils.org_settings import SETTING_DEFAULTS

    org = db.get(Organization, organization_id)
    if org is None:
        raise ValueError("Organizacion no encontrada")

    normalized: list[str] = []
    for raw in centers:
        slug = _normalize_center(raw)
        if not slug:
            raise ValueError(f"Centro invalido: {raw!r}")
        if len(slug) > 24:
            raise ValueError(
                f"'{slug}' excede 24 caracteres (limite del campo en la Entrada)"
            )
        if slug not in normalized:  # dedup preservando orden
            normalized.append(slug)

    if not normalized:
        raise ValueError(
            "La lista no puede quedar vacia: ninguna entrada Willard podria "
            "declarar centro de distribucion"
        )

    previous = (org.settings or {}).get(
        "willard_distribution_centers", SETTING_DEFAULTS["willard_distribution_centers"]
    )

    # Avisar, no bloquear (#17/#76): el historico guarda el string en la fila,
    # no una FK — no hay integridad que proteger, solo deja de poder elegirse.
    warnings: list[str] = []
    for removed in [c for c in (previous or []) if c not in normalized]:
        used = db.scalar(
            select(func.count(InboundOrder.id)).where(
                InboundOrder.organization_id == organization_id,
                InboundOrder.willard_distribution_center == removed,
            )
        )
        if used:
            warnings.append(
                f"'{removed}' se uso en {used} entrada(s); el historico no "
                "cambia, pero ya no podra elegirse"
            )

    new_settings = dict(org.settings or {})
    new_settings["willard_distribution_centers"] = normalized
    org.settings = new_settings  # REASIGNACION, no mutacion in-place
    db.commit()

    return normalized, warnings


def update_willard_tax_template(
    db: Session,
    organization_id: UUID,
    series: str,
    template,
) -> tuple[dict, list[str]]:
    """Reemplaza SOLO la serie pedida de `willard_tax_templates` (plan v1.2).

    Calco de `update_willard_distribution_centers` (#87c) con tres diferencias:

    * **Valida contra el catalogo** (422 con `ValueError`): cada tarifa existe en
      la org, esta activa y es usable (ICA con municipio); no hay dos tarifas con
      la misma clave de servidor (`tax_server_key`, la MISMA que usa
      `apply_taxes`); una tarifa sobre el IVA exige `iva: true` (si no, la fila
      no tendria base); `prompt_payment_pct` solo en `venta`.
    * **Bloquea la fila de la organizacion** con `FOR UPDATE` y la **refresca**
      (`populate_existing=True`): `Session.get(..., with_for_update=True)` emite
      el bloqueo pero NO refresca un objeto ya cargado, y `require_org_flag` ya
      cargo la organizacion antes de entrar. Sin el refresco, la segunda
      escritura de dos administradores simultaneos leeria `settings` viejo y
      pisaria la primera (N2 de QA 2).
    * Conserva TODAS las demas claves (`plant_third_party_id`, flags...): se
      copia el dict, se cambia una clave y se REASIGNA (la columna no usa
      `MutableDict`; mutar in-place no persiste y falla en silencio).
    """
    from app.models.retention_config import RetentionConfig
    from app.services.tax_entities import tax_server_key

    org = db.get(
        Organization, organization_id, with_for_update=True, populate_existing=True
    )
    if org is None:
        raise ValueError("Organizacion no encontrada")

    if template is not None:
        if series != "venta" and template.prompt_payment_pct is not None:
            raise ValueError("prompt_payment_pct solo aplica a la serie venta")
        seen: set = set()
        needs_iva = False
        for raw in template.config_ids:
            cfg = db.get(RetentionConfig, UUID(raw))
            if cfg is None or cfg.organization_id != organization_id:
                raise ValueError(f"La tarifa {raw} no existe en esta organizacion")
            if not cfg.is_active:
                raise ValueError(
                    f"La tarifa {raw} ({cfg.retention_type}) esta desactivada en "
                    "Tesoreria → Retenciones; activela o quitela de la plantilla"
                )
            if cfg.retention_type == "ica" and not (cfg.municipality or "").strip():
                raise ValueError(f"La tarifa ICA {raw} no tiene municipio")
            key = tax_server_key(cfg.retention_type, cfg.municipality)
            if key in seen:
                raise ValueError(
                    "La plantilla trae dos tarifas del mismo tipo y municipio: el "
                    "servidor solo admite una por documento"
                )
            seen.add(key)
            if cfg.base_kind == "iva":
                needs_iva = True
        if needs_iva and not template.iva:
            raise ValueError(
                "Hay una tarifa que se calcula sobre el IVA y la plantilla no lleva "
                "IVA: la fila no tendria base"
            )

    new_settings = dict(org.settings or {})
    templates = dict(new_settings.get("willard_tax_templates") or {})
    if template is None:
        templates.pop(series, None)
    else:
        templates[series] = template.model_dump()
    new_settings["willard_tax_templates"] = templates
    org.settings = new_settings  # REASIGNACION, no mutacion in-place
    db.commit()
    return templates, []
