from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.dependencies import validate_csrf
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
    return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/logout")
def logout(
    request: Request,
    _: None = Depends(validate_csrf),
):
    request.session.clear()
    return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
