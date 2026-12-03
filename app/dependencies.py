import secrets

from fastapi import Depends, Form, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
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


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    user_id = request.session.get("user_id")
    if not user_id:
        raise NotAuthenticatedException()

    user = get_user_by_id(db, int(user_id))
    if not user or not user.is_active:
        request.session.clear()
        raise NotAuthenticatedException()

    return user


def require_roles(*allowed_roles: str):
    """Contrôle d'accès générique par rôle."""

    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise PermissionDeniedException(
                "Vous n'avez pas les permissions nécessaires pour cette action."
            )
        return current_user

    return role_checker


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Réserve l'accès à l'administrateur du groupe."""
    if current_user.role != ROLE_ADMIN:
        raise PermissionDeniedException(
            "Cette section est réservée à l'administrateur du groupe."
        )
    return current_user


def assert_can_read_team(user: User, team_id: int | None) -> None:
    """Vérifie que l'utilisateur a le droit de consulter les données de cette équipe."""
    if not user.can_read_team(team_id):
        raise PermissionDeniedException(
            "Vous n'avez pas accès aux informations de cette équipe."
        )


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