import secrets
from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates

from app.services.finance_service import format_fcfa

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=TEMPLATES_DIR)


def get_csrf_token(request: Request) -> str:
    """Récupère ou génère un jeton CSRF unique stocké dans la session."""
    token = request.session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf_token"] = token
    return token


def get_team_switcher(request: Request) -> dict | None:
    """Récupère l'état du sélecteur d'équipe préparé par get_current_user."""
    return getattr(request.state, "team_switcher", None)


templates.env.globals["csrf_token"] = get_csrf_token
templates.env.globals["get_team_switcher"] = get_team_switcher
templates.env.filters["fcfa"] = format_fcfa
