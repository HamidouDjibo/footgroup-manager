import secrets

from fastapi import Depends, Form, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.team import Team
from app.models.user import ROLE_ADMIN, User
from app.services.auth_service import get_user_by_id


class NotAuthenticatedException(Exception):
    """Exception levée lorsqu'un utilisateur non connecté accède à une page protégée."""


class PermissionDeniedException(Exception):
    """Exception levée lorsqu'un utilisateur connecté n'a pas les droits requis."""

    def __init__(
        self,
        message: str = "Vous n'avez pas les autorisations nécessaires pour effectuer cette action.",
    ):
        self.message = message
        super().__init__(message)


def _sync_team_switcher_state(request: Request, db: Session, user: User) -> None:
    """Prépare le contexte du sélecteur d'équipe pour les comptes multi-équipes."""
    readable_ids = user.readable_team_ids

    if readable_ids is None:
        # Admin : accès à toutes les équipes existantes
        stmt = select(Team).order_by(Team.name.asc())
    else:
        if len(readable_ids) < 2:
            request.state.team_switcher = None
            return
        stmt = select(Team).where(Team.id.in_(readable_ids)).order_by(Team.name.asc())

    teams = list(db.scalars(stmt).all())
    if len(teams) < 2:
        request.state.team_switcher = None
        return

    valid_ids = {t.id for t in teams}
    raw_active = request.session.get("active_team_id")

    if raw_active in (None, "all"):
        active_value: int | str = "all"
    else:
        try:
            parsed_id = int(raw_active)
        except (TypeError, ValueError):
            parsed_id = None

        if parsed_id in valid_ids:
            active_value = parsed_id
        else:
            active_value = "all"
            request.session["active_team_id"] = "all"

    request.state.team_switcher = {
        "teams": teams,
        "active": active_value,
    }


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    user_id = request.session.get("user_id")
    if not user_id:
        raise NotAuthenticatedException()

    user = get_user_by_id(db, int(user_id))
    if not user or not user.is_active:
        request.session.clear()
        raise NotAuthenticatedException()

    _sync_team_switcher_state(request, db, user)
    return user


def get_effective_team_ids(request: Request, user: User) -> set[int] | None:
    """Retourne les IDs d'équipes à afficher selon le sélecteur actif en session."""
    readable_ids = user.readable_team_ids  # None pour Admin (= toutes les équipes), set[int] sinon
    raw_active = request.session.get("active_team_id")

    if raw_active in (None, "all"):
        return readable_ids

    try:
        selected_id = int(raw_active)
    except (TypeError, ValueError):
        return readable_ids

    if user.can_read_team(selected_id):
        return {selected_id}

    return readable_ids


def get_preferred_team_id(request: Request, user: User) -> int | None:
    """Retourne l'équipe à pré-sélectionner dans les formulaires de création."""
    effective_ids = get_effective_team_ids(request, user)
    if effective_ids is not None and len(effective_ids) == 1:
        return next(iter(effective_ids))
    return None

def require_roles(*allowed_roles: str):
    """Contrôle d'accès générique par rôle."""

    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise PermissionDeniedException("Vous n'avez pas les permissions nécessaires pour cette action.")
        return current_user

    return role_checker


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Réserve l'accès à l'administrateur du groupe."""
    if current_user.role != ROLE_ADMIN:
        raise PermissionDeniedException("Cette section est réservée à l'administrateur du groupe.")
    return current_user


def assert_can_read_team(user: User, team_id: int | None) -> None:
    """Vérifie que l'utilisateur a le droit de consulter les données de cette équipe."""
    if not user.can_read_team(team_id):
        raise PermissionDeniedException("Vous n'avez pas accès aux informations de cette équipe.")


def assert_can_manage_team(user: User, team_id: int | None) -> None:
    """Vérifie que l'utilisateur est Admin ou Capitaine de cette équipe."""
    if not user.can_manage_team(team_id):
        raise PermissionDeniedException(
            "Seul l'administrateur ou le capitaine de cette équipe peut effectuer cette modification."
        )


def validate_csrf(request: Request, csrf_token: str = Form(...)) -> None:
    """Vérifie la validité du jeton CSRF soumis dans un formulaire POST."""
    session_token = request.session.get("csrf_token")
    if not session_token or not secrets.compare_digest(session_token, csrf_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Jeton de sécurité expiré ou invalide. Rechargez la page et réessayez.",
        )
