from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.dependencies import require_admin, validate_csrf
from app.models.user import User
from app.services import user_service
from app.templating import templates

router = APIRouter(prefix="/users", tags=["Utilisateurs"])


def _parse_optional_int(raw: str | None) -> int | None:
    if not raw or not raw.strip():
        return None
    try:
        return int(raw.strip())
    except ValueError:
        return None


@router.get("", response_class=HTMLResponse)
def list_users_page(
    request: Request,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    users = user_service.list_users(db)
    return templates.TemplateResponse(
        request=request,
        name="users/list.html",
        context={
            "page_title": "Gestion des accès",
            "active_nav": "users",
            "app_name": settings.APP_NAME,
            "current_user": current_user,
            "users": users,
        },
    )


@router.get("/new", response_class=HTMLResponse)
def new_user_form(
    request: Request,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return templates.TemplateResponse(
        request=request,
        name="users/form.html",
        context={
            "page_title": "Nouveau compte utilisateur",
            "active_nav": "users",
            "app_name": settings.APP_NAME,
            "current_user": current_user,
            "target_user": None,
            "players": user_service.list_players_for_account_form(db),
            "teams": user_service.list_teams_for_account_form(db),
            "error": None,
            "form_data": {"role": "player"},
        },
    )


@router.post("/new", response_class=HTMLResponse)
def create_user_submit(
    request: Request,
    username: str = Form(...),
    full_name: str = Form(""),
    role: str = Form("player"),
    player_id: str = Form(""),
    managed_team_id: str = Form(""),
    password: str = Form(...),
    _: None = Depends(validate_csrf),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    parsed_player_id = _parse_optional_int(player_id)
    parsed_team_id = _parse_optional_int(managed_team_id)

    try:
        user_service.create_user_account(
            db,
            username=username,
            full_name=full_name,
            role=role,
            player_id=parsed_player_id,
            managed_team_id=parsed_team_id,
            password=password,
        )
        return RedirectResponse(url="/users", status_code=status.HTTP_303_SEE_OTHER)
    except ValueError as exc:
        return templates.TemplateResponse(
            request=request,
            name="users/form.html",
            status_code=status.HTTP_400_BAD_REQUEST,
            context={
                "page_title": "Nouveau compte utilisateur",
                "active_nav": "users",
                "app_name": settings.APP_NAME,
                "current_user": current_user,
                "target_user": None,
                "players": user_service.list_players_for_account_form(db),
                "teams": user_service.list_teams_for_account_form(db),
                "error": str(exc),
                "form_data": {
                    "username": username,
                    "full_name": full_name,
                    "role": role,
                    "player_id": parsed_player_id,
                    "managed_team_id": parsed_team_id,
                },
            },
        )


@router.get("/{user_id}/edit", response_class=HTMLResponse)
def edit_user_form(
    user_id: int,
    request: Request,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target_user = user_service.get_user(db, user_id)
    if not target_user:
        raise HTTPException(status_code=404, detail="Compte utilisateur introuvable")

    return templates.TemplateResponse(
        request=request,
        name="users/form.html",
        context={
            "page_title": f"Modifier {target_user.username}",
            "active_nav": "users",
            "app_name": settings.APP_NAME,
            "current_user": current_user,
            "target_user": target_user,
            "players": user_service.list_players_for_account_form(db),
            "teams": user_service.list_teams_for_account_form(db),
            "error": None,
            "form_data": {
                "username": target_user.username,
                "full_name": target_user.full_name or "",
                "role": target_user.role,
                "player_id": target_user.player_id,
                "managed_team_id": target_user.managed_team_id,
            },
        },
    )


@router.post("/{user_id}/edit", response_class=HTMLResponse)
def edit_user_submit(
    user_id: int,
    request: Request,
    username: str = Form(...),
    full_name: str = Form(""),
    role: str = Form("player"),
    player_id: str = Form(""),
    managed_team_id: str = Form(""),
    password: str = Form(""),
    _: None = Depends(validate_csrf),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target_user = user_service.get_user(db, user_id)
    if not target_user:
        raise HTTPException(status_code=404, detail="Compte utilisateur introuvable")

    parsed_player_id = _parse_optional_int(player_id)
    parsed_team_id = _parse_optional_int(managed_team_id)

    try:
        user_service.update_user_account(
            db,
            target_user,
            username=username,
            full_name=full_name,
            role=role,
            player_id=parsed_player_id,
            managed_team_id=parsed_team_id,
            password=password,
            actor_user_id=current_user.id,
        )
        return RedirectResponse(url="/users", status_code=status.HTTP_303_SEE_OTHER)
    except ValueError as exc:
        return templates.TemplateResponse(
            request=request,
            name="users/form.html",
            status_code=status.HTTP_400_BAD_REQUEST,
            context={
                "page_title": f"Modifier {target_user.username}",
                "active_nav": "users",
                "app_name": settings.APP_NAME,
                "current_user": current_user,
                "target_user": target_user,
                "players": user_service.list_players_for_account_form(db),
                "teams": user_service.list_teams_for_account_form(db),
                "error": str(exc),
                "form_data": {
                    "username": username,
                    "full_name": full_name,
                    "role": role,
                    "player_id": parsed_player_id,
                    "managed_team_id": parsed_team_id,
                },
            },
        )


@router.post("/{user_id}/toggle-active")
def toggle_user_active_submit(
    user_id: int,
    _: None = Depends(validate_csrf),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target_user = user_service.get_user(db, user_id)
    if not target_user:
        raise HTTPException(status_code=404, detail="Compte utilisateur introuvable")
    user_service.toggle_user_active(db, target_user, actor_user_id=current_user.id)
    return RedirectResponse(url="/users", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/{user_id}/delete")
def delete_user_submit(
    user_id: int,
    _: None = Depends(validate_csrf),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target_user = user_service.get_user(db, user_id)
    if not target_user:
        raise HTTPException(status_code=404, detail="Compte utilisateur introuvable")
    user_service.delete_user_account(db, target_user, actor_user_id=current_user.id)
    return RedirectResponse(url="/users", status_code=status.HTTP_303_SEE_OTHER)
