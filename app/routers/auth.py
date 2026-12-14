from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.config import settings
from app.database import get_db
from app.dependencies import validate_csrf
from app.models.team import Team
from app.services.auth_service import authenticate_user
from app.templating import templates

router = APIRouter(tags=["Authentification"])


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    if request.session.get("user_id"):
        return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)

    return templates.TemplateResponse(
        request=request,
        name="auth/login.html",
        context={
            "app_name": settings.APP_NAME,
            "error": None,
            "username": "",
        },
    )


@router.post("/login", response_class=HTMLResponse)
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    _: None = Depends(validate_csrf),
    db: Session = Depends(get_db),
):
    user = authenticate_user(db, username=username, password=password)
    if not user:
        return templates.TemplateResponse(
            request=request,
            name="auth/login.html",
            status_code=status.HTTP_401_UNAUTHORIZED,
            context={
                "app_name": settings.APP_NAME,
                "error": "Identifiant ou mot de passe incorrect.",
                "username": username,
            },
        )

    # Régénère la session après connexion pour prévenir la fixation de session
    request.session.clear()
    request.session["user_id"] = user.id
    # Pré-sélectionne la 1re équipe à la connexion si l'utilisateur gère plusieurs équipes
    readable_ids = user.readable_team_ids
    team_stmt = select(Team).order_by(Team.name.asc())
    if readable_ids is not None:
        team_stmt = team_stmt.where(Team.id.in_(readable_ids))
    user_teams = list(db.scalars(team_stmt).all())
    if len(user_teams) >= 2:
        request.session["active_team_id"] = user_teams[0].id
    return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/logout")
def logout(
    request: Request,
    _: None = Depends(validate_csrf),
):
    request.session.clear()
    return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
