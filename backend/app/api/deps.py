from typing import Generator
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status, Header
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import decode_access_token
from app.services.user import get_user_by_id
from app.services.organization import get_user_role_in_org
from app.services.role import role_service
# Importarlo registra el listener `before_flush` de cuentas restringidas (T13).
from app.services.account_access import register_actor
from app.models.user import User
from app.models.organization import Organization

# OAuth2 scheme for token authentication
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


def get_db() -> Generator[Session, None, None]:
    """
    Dependency to get database session.
    Yields a new database session and ensures it's closed after use.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """
    Get current authenticated user from JWT token.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    user_id_str = decode_access_token(token)

    if user_id_str is None:
        raise credentials_exception

    try:
        user_id = UUID(user_id_str)
    except ValueError:
        raise credentials_exception

    user = get_user_by_id(db, user_id)

    if user is None:
        raise credentials_exception

    return user


async def get_current_active_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """
    Get current active user (must be active).
    """
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user",
        )

    return current_user


async def get_current_superuser(
    current_user: User = Depends(get_current_active_user),
) -> User:
    """
    Get current superuser (must be active and superuser).
    """
    if not current_user.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not enough permissions",
        )

    return current_user


# Organization Context Dependencies


async def get_required_org_context(
    request: Request,
    x_organization_id: str = Header(..., alias="X-Organization-ID"),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> dict:
    """
    Get organization context from header (REQUIRED).
    Validates user is member and loads role + permissions.

    Returns dict with:
        organization_id, user_id, user_role, user_role_id,
        user_permissions, is_admin, user, collector_scope_id

    🔴 Alcance de recolector (SAC, plan recolector-alcance §4/§5): si el usuario
    tiene una fila en `user_collector_scopes`, solo pasa a los endpoints de
    `SCOPED_ENDPOINTS` (deny-by-default, 403 «Fuera de tu alcance»). Lo decide
    la FILA: ni el flag ni `is_admin` lo saltan (T16b/T16c). El superusuario
    no tiene alcance (return temprano, y el endpoint de alcance lo rechaza, N2).
    """
    # Validate UUID format
    try:
        org_uuid = UUID(x_organization_id)
    except (ValueError, AttributeError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Formato de ID de organizacion invalido. Debe ser un UUID valido.",
        )

    # Superuser siempre tiene acceso total a cualquier org
    if current_user.is_superuser:
        return _build_superuser_context(db, org_uuid, current_user)

    # Get user's role info
    role_info = get_user_role_in_org(db, org_uuid, current_user.id)

    if not role_info:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No eres miembro de esta organizacion",
        )

    # Load permissions
    role, perms = role_service.get_user_permissions(db, current_user.id, org_uuid)

    # Alcance de recolector: una consulta por indice unico (org, user) — R2.
    from app.services.collector_scope import get_scope_row, enforce_route_allowed
    scope_row = get_scope_row(db, org_uuid, current_user.id)
    if scope_row is not None:
        enforce_route_allowed(db, request.scope.get("endpoint"), scope_row.collector_id)

    ctx = {
        "organization_id": org_uuid,
        "user_id": current_user.id,
        "user_role": role_info["role_name"],
        "user_role_id": role_info["role_id"],
        "user_permissions": perms,
        "is_admin": role_info["is_admin"],
        "user": current_user,
        "collector_scope_id": scope_row.collector_id if scope_row is not None else None,
    }
    # Cuentas restringidas (§2.1): el usuario del request queda en la sesion
    # para el listener de escrituras. Una asignacion de diccionario, sin consulta.
    register_actor(db, ctx)
    return ctx


def _build_superuser_context(db: Session, org_uuid: UUID, user: User) -> dict:
    """Sintetiza contexto admin para superuser sin membership."""
    org = db.query(Organization).filter(
        Organization.id == org_uuid,
        Organization.is_active == True,
    ).first()
    if not org:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organizacion no encontrada o inactiva",
        )
    all_perms = role_service.get_all_permission_codes(db)
    ctx = {
        "organization_id": org_uuid,
        "user_id": user.id,
        "user_role": "superadmin",
        "user_role_id": None,
        "user_permissions": all_perms,
        "is_admin": True,
        "user": user,
        "collector_scope_id": None,
    }
    register_actor(db, ctx)
    return ctx


async def get_optional_org_context(
    x_organization_id: str | None = Header(None, alias="X-Organization-ID"),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> dict | None:
    """
    Get organization context from header (OPTIONAL).
    Returns None if header not provided.
    """
    if not x_organization_id:
        return None

    # Validate UUID format
    try:
        org_uuid = UUID(x_organization_id)
    except (ValueError, AttributeError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Formato de ID de organizacion invalido. Debe ser un UUID valido.",
        )

    # Superuser siempre tiene acceso total
    if current_user.is_superuser:
        return _build_superuser_context(db, org_uuid, current_user)

    # Get user's role info
    role_info = get_user_role_in_org(db, org_uuid, current_user.id)

    if not role_info:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No eres miembro de esta organizacion",
        )

    role, perms = role_service.get_user_permissions(db, current_user.id, org_uuid)

    return {
        "organization_id": org_uuid,
        "user_id": current_user.id,
        "user_role": role_info["role_name"],
        "user_role_id": role_info["role_id"],
        "user_permissions": perms,
        "is_admin": role_info["is_admin"],
        "user": current_user,
    }


def require_permission(*perms: str):
    """
    Factory que retorna un Depends que verifica permisos.
    Admin bypassa todos los permisos.

    Uso:
        @router.post("")
        async def create_purchase(..., ctx=Depends(require_permission("purchases.create"))):
    """
    async def checker(
        org_context: dict = Depends(get_required_org_context),
    ) -> dict:
        if org_context["is_admin"]:
            return org_context

        missing = set(perms) - org_context["user_permissions"]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permisos insuficientes: {', '.join(sorted(missing))}",
            )
        return org_context

    return checker


def ensure_can_auto_liquidate(org_context: dict, auto_liquidate: bool, permission: str) -> None:
    """
    Crear y liquidar en un paso exige tambien el permiso de liquidar.

    Las tres rutas de creacion piden solo `*.create`; sin esto, el flag
    `auto_liquidate` liquidaba por la API lo que PATCH /liquidate niega. Se
    llama ANTES del servicio, para no escribir nada. Admin bypassa, igual que
    en `require_permission`.
    """
    if not auto_liquidate or org_context["is_admin"]:
        return
    if permission not in org_context["user_permissions"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Permisos insuficientes: {permission}. Sin ese permiso puede "
                "registrar, pero no liquidar en el mismo paso."
            ),
        )


def require_any_permission(*perms: str):
    """
    ⚠️ `api/v1/endpoints/attachments.py::_check` REPLICA esta semantica a mano
    (el modulo dueno del adjunto se conoce en runtime, no al declarar la ruta).
    Si cambia la LOGICA de aca — no las llaves del contexto, que ya las consume
    todo el sistema — hay que cambiarla alla tambien.

    Factory que retorna un Depends que verifica que el usuario tenga AL MENOS UNO
    de los permisos dados (logica OR). Admin bypassa todos los permisos.

    Uso:
        @router.get("")
        async def list_items(..., ctx=Depends(require_any_permission("module.view", "module.view_sub"))):
    """
    async def checker(
        org_context: dict = Depends(get_required_org_context),
    ) -> dict:
        if org_context["is_admin"]:
            return org_context

        if not org_context["user_permissions"].intersection(perms):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permisos insuficientes: necesita al menos uno de {', '.join(sorted(perms))}",
            )
        return org_context

    return checker


def require_any_org_flag(*flag_keys: str):
    """Como `require_org_flag`, pero basta con UNO de los flags encendido.

    Para maestros que comparten dos modulos (el catalogo de conductores lo usan
    SAC y las remisiones de despacho). 403 si ninguno esta encendido, tambien
    para admins.
    """
    from app.utils.org_settings import get_org_setting

    async def checker(
        db: Session = Depends(get_db),
        org_context: dict = Depends(get_required_org_context),
    ) -> dict:
        if not any(get_org_setting(db, org_context["organization_id"], k) for k in flag_keys):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Modulo no habilitado para esta organizacion",
            )
        return org_context

    return checker


def require_org_flag(flag_key: str):
    """
    Factory que retorna un Depends que exige un feature flag de organizacion
    encendido (organization.settings JSONB, plan SAC E2 D10). 403 si esta
    apagado/NULL — INCLUSO para admins: el flag es de la org, no del usuario
    (sin el, un admin de otra org podria operar modulos SAC via API cruda).

    Costo: db.get() con identity map — ~0 en requests que ya cargan la org.

    Uso (a nivel de router — gatea el modulo completo):
        router = APIRouter(dependencies=[Depends(require_org_flag("kg_ledger_enabled"))])
    """
    from app.utils.org_settings import get_org_setting

    async def checker(
        db: Session = Depends(get_db),
        org_context: dict = Depends(get_required_org_context),
    ) -> dict:
        if not get_org_setting(db, org_context["organization_id"], flag_key):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Modulo no habilitado para esta organizacion",
            )
        return org_context

    return checker
