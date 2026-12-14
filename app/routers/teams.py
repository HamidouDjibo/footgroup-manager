from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.dependencies import (
    assert_can_manage_team,
    assert_can_read_team,
    get_current_user,
    get_effective_team_ids,
    require_admin,
    validate_csrf,
)
from app.models.team import TEAM_COLORS
from app.models.user import User
from app.services.finance_service import get_cash_summary
from app.services.stats_service import get_team_stats
from app.services.team_service import (
    add_player_to_team,
    create_team,
    delete_team,
    get_available_players_for_team,
    get_sorted_members,
    get_team_by_id,
    list_teams,
    remove_player_from_team,
    toggle_member_captain,
    update_team,
)
from app.templating import templates

router = APIRouter(prefix="/teams", tags=["Équipes"])


@router.get("", response_class=HTMLResponse)
def teams_list(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    teams = list_teams(db, allowed_team_ids=get_effective_team_ids(request, current_user))
    return templates.TemplateResponse(
        request=request,
        name="teams/list.html",
        context={
            "page_title": "Équipes",
            "active_nav": "teams",
            "app_name": settings.APP_NAME,
            "current_user": current_user,
            "teams": teams,
        },
    )


@router.get("/new", response_class=HTMLResponse)
def new_team_form(
    request: Request,
    current_user: User = Depends(require_admin),
):
    return templates.TemplateResponse(
        request=request,
        name="teams/form.html",
        context={
            "page_title": "Nouvelle équipe",
            "active_nav": "teams",
            "app_name": settings.APP_NAME,
            "current_user": current_user,
            "team": None,
            "colors": TEAM_COLORS,
            "error": None,
            "form_data": {},
        },
    )


@router.post("/new", response_class=HTMLResponse)
def create_team_submit(
    request: Request,
    name: str = Form(""),
    description: str = Form(""),
    color: str = Form("success"),
    _: None = Depends(validate_csrf),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        team = create_team(db, name=name, description=description, color=color)
        return RedirectResponse(
            url=f"/teams/{team.id}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    except ValueError as exc:
        return templates.TemplateResponse(
            request=request,
            name="teams/form.html",
            status_code=status.HTTP_400_BAD_REQUEST,
            context={
                "page_title": "Nouvelle équipe",
                "active_nav": "teams",
                "app_name": settings.APP_NAME,
                "current_user": current_user,
                "team": None,
                "colors": TEAM_COLORS,
                "error": str(exc),
                "form_data": {
                    "name": name,
                    "description": description,
                    "color": color,
                },
            },
        )


def _build_squad_context(
    request: Request,
    db: Session,
    team_id: int,
    current_user: User,
    squad_error: str | None = None,
) -> dict:
    team = get_team_by_id(db, team_id)
    if not team:
        raise HTTPException(status_code=404, detail="Équipe introuvable.")
    can_manage = current_user.can_manage_team(team.id)
    return {
        "team": team,
        "members": get_sorted_members(team),
        "available_players": get_available_players_for_team(db, team) if can_manage else [],
        "squad_error": squad_error,
        "current_user": current_user,
        "can_manage": can_manage,
    }


@router.get("/{team_id}", response_class=HTMLResponse)
def team_detail(
    request: Request,
    team_id: int,
    error: str = "",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    squad_ctx = _build_squad_context(request, db, team_id, current_user)
    team = squad_ctx["team"]
    assert_can_read_team(current_user, team.id)

    team_stats = get_team_stats(db, team.id)
    team_cash = get_cash_summary(db, team_id=team.id)

    return templates.TemplateResponse(
        request=request,
        name="teams/detail.html",
        context={
            "page_title": team.name,
            "active_nav": "teams",
            "app_name": settings.APP_NAME,
            "team_stats": team_stats,
            "team_cash": team_cash,
            "error": error or None,
            **squad_ctx,
        },
    )


@router.get("/{team_id}/edit", response_class=HTMLResponse)
def edit_team_form(
    request: Request,
    team_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    team = get_team_by_id(db, team_id)
    if not team:
        raise HTTPException(status_code=404, detail="Équipe introuvable.")
    assert_can_manage_team(current_user, team.id)

    return templates.TemplateResponse(
        request=request,
        name="teams/form.html",
        context={
            "page_title": f"Modifier — {team.name}",
            "active_nav": "teams",
            "app_name": settings.APP_NAME,
            "current_user": current_user,
            "team": team,
            "colors": TEAM_COLORS,
            "error": None,
            "form_data": {},
        },
    )


@router.post("/{team_id}/edit", response_class=HTMLResponse)
def edit_team_submit(
    request: Request,
    team_id: int,
    name: str = Form(""),
    description: str = Form(""),
    color: str = Form("success"),
    _: None = Depends(validate_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    team = get_team_by_id(db, team_id)
    if not team:
        raise HTTPException(status_code=404, detail="Équipe introuvable.")
    assert_can_manage_team(current_user, team.id)

    try:
        update_team(db, team, name=name, description=description, color=color)
        return RedirectResponse(
            url=f"/teams/{team.id}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    except ValueError as exc:
        return templates.TemplateResponse(
            request=request,
            name="teams/form.html",
            status_code=status.HTTP_400_BAD_REQUEST,
            context={
                "page_title": f"Modifier — {team.name}",
                "active_nav": "teams",
                "app_name": settings.APP_NAME,
                "current_user": current_user,
                "team": team,
                "colors": TEAM_COLORS,
                "error": str(exc),
                "form_data": {
                    "name": name,
                    "description": description,
                    "color": color,
                },
            },
        )


@router.post("/{team_id}/members/add", response_class=HTMLResponse)
def team_add_member(
    request: Request,
    team_id: int,
    player_id: str = Form(""),
    is_captain: str = Form(""),
    _: None = Depends(validate_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    team = get_team_by_id(db, team_id)
    if not team:
        raise HTTPException(status_code=404, detail="Équipe introuvable.")
    assert_can_manage_team(current_user, team.id)

    error_msg: str | None = None
    if not player_id.strip().isdigit():
        error_msg = "Veuillez sélectionner un joueur valide dans la liste."
    else:
        try:
            add_player_to_team(
                db,
                team,
                player_id=int(player_id),
                is_captain=(is_captain == "1"),
            )
        except ValueError as exc:
            error_msg = str(exc)

    if request.headers.get("HX-Request"):
        db.expire_all()
        squad_ctx = _build_squad_context(request, db, team_id, current_user, squad_error=error_msg)
        return templates.TemplateResponse(
            request=request,
            name="teams/_squad.html",
            context=squad_ctx,
        )

    return RedirectResponse(url=f"/teams/{team_id}", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/{team_id}/members/{player_id}/toggle-captain", response_class=HTMLResponse)
def team_toggle_captain(
    request: Request,
    team_id: int,
    player_id: int,
    _: None = Depends(validate_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    assert_can_manage_team(current_user, team_id)

    error_msg: str | None = None
    try:
        toggle_member_captain(db, team_id, player_id)
    except ValueError as exc:
        error_msg = str(exc)

    if request.headers.get("HX-Request"):
        db.expire_all()
        squad_ctx = _build_squad_context(request, db, team_id, current_user, squad_error=error_msg)
        return templates.TemplateResponse(
            request=request,
            name="teams/_squad.html",
            context=squad_ctx,
        )

    return RedirectResponse(url=f"/teams/{team_id}", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/{team_id}/members/{player_id}/remove", response_class=HTMLResponse)
def team_remove_member(
    request: Request,
    team_id: int,
    player_id: int,
    _: None = Depends(validate_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    assert_can_manage_team(current_user, team_id)
    remove_player_from_team(db, team_id, player_id)

    if request.headers.get("HX-Request"):
        db.expire_all()
        squad_ctx = _build_squad_context(request, db, team_id, current_user)
        return templates.TemplateResponse(
            request=request,
            name="teams/_squad.html",
            context=squad_ctx,
        )

    return RedirectResponse(url=f"/teams/{team_id}", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/{team_id}/delete")
def team_delete_submit(
    team_id: int,
    _: None = Depends(validate_csrf),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    team = get_team_by_id(db, team_id)
    if not team:
        raise HTTPException(status_code=404, detail="Équipe introuvable.")

    try:
        delete_team(db, team)
    except ValueError as exc:
        return RedirectResponse(
            url=f"/teams/{team.id}?error={quote(str(exc))}",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    return RedirectResponse(url="/teams", status_code=status.HTTP_303_SEE_OTHER)
