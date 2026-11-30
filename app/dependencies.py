import secrets
from fastapi import Depends, Form, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.services.auth_service import get_user_by_id


class NotAuthenticatedException(Exception):
    """Exception levée lorsqu'un utilisateur non connecté accède à une page protégée."""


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
    """Prépare le contrôle d'accès par rôle pour les futures évolutions multi-utilisateurs."""
    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Vous n'avez pas les permissions nécessaires pour cette action.",
            )
        return current_user

    return role_checker


def validate_csrf(request: Request, csrf_token: str = Form(...)) -> None:
    """Vérifie la validité du jeton CSRF soumis dans un formulaire POST."""
    session_token = request.session.get("csrf_token")
    if not session_token or not secrets.compare_digest(session_token, csrf_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Jeton de sécurité expiré ou invalide. Rechargez la page et réessayez.",
        )