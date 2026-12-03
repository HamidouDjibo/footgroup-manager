from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.dependencies import (
    PermissionDeniedException,
    assert_can_manage_team,
    assert_can_read_team,
    get_current_user,
    validate_csrf,
)
from app.models.upcoming_match import AVAILABILITY_STATUSES
from app.models.user import User
from app.services.team_service import list_teams
from app.services.upcoming_match_service import (
    build_availability_overview,
    create_upcoming_match,
    delete_upcoming_match,
    get_upcoming_counts_summary,
    get_upcoming_match_by_id,
    list_upcoming_matches,
    set_player_availability,
    update_upcoming_match,
)
from app.templating import templates

router = APIRouter(prefix="/upcoming", tags=["Matchs à venir"])


def _can_schedule_match(user: User) -> bool:
    return user.is_admin or (user.is_captain and user.managed_team_id is not None)


def _build_detail_context(request: Request, db: Session, current_user: User, upcoming, error: str | None = None) -> dict:
    overview = build_availability_overview(db, upcoming)
    can_manage = current_user.can_manage_team(upcoming.team_id)

    my_player_id = current_user.player_id
    can_self_rsvp = (
        upcoming.is_scheduled
        and my_player_id is not None
        and my_player_id in overview["by_player"]
    )
    my_status = (
        overview["by_player"][my_player_id]["status"]
        if my_player_id and my_player_id in overview["by_player"]
        else "PENDING"
    )
    my_note = (
        overview["by_player"][my_player_id]["note"]
        if my_player_id and my_player_id in overview["by_player"]
        else ""
    )

    return {
        "page_title": upcoming.display_title,
        "active_nav": "upcoming",
        "app_name": settings.APP_NAME,
        "current_user": current_user,
        "upcoming": upcoming,
        "overview": overview,
        "can_manage": can_manage,
        "can_self_rsvp": can_self_rsvp,
        "my_player_id": my_player_id,
        "my_status": my_status,
        "my_note": my_note or "",
        "availability_statuses": AVAILABILITY_STATUSES,
        "error": error,
    }


@router.get("", response_class=HTMLResponse)
def upcoming_list(
    request: Request,
    team_id: str = "",
    show_history: str = "",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    allowed_ids = current_user.readable_team_ids
    parsed_team_id = int(team_id) if team_id.strip().isdigit() else None
    if parsed_team_id is not None:
        assert_can_read_team(current_user, parsed_team_id)

    include_history = show_history == "1"
    matches = list_upcoming_matches(
        db,
        allowed_team_ids=allowed_ids,
        team_id=parsed_team_id,
        include_history=include_history,
    )
    teams = list_teams(db, allowed_team_ids=allowed_ids)

    items = []
    for m in matches:
        counts = get_upcoming_counts_summary(m)
        my_status = None
        if current_user.player_id:
            for a in m.availabilities:
                if a.player_id == current_user.player_id:
                    my_status = a.status
                    break
        items.append(
            {
                "match": m,
                "counts": counts,
                "my_status": my_status,
                "can_manage": current_user.can_manage_team(m.team_id),
            }
        )

    return templates.TemplateResponse(
        request=request,
        name="upcoming_matches/list.html",
        context={
            "page_title": "Matchs à venir",
            "active_nav": "upcoming",
            "app_name": settings.APP_NAME,
            "current_user": current_user,
            "can_schedule": _can_schedule_match(current_user),
            "items": items,
            "teams": teams,
            "selected_team_id": parsed_team_id,
            "include_history": include_history,
        },
    )


@router.get("/new", response_class=HTMLResponse)
def new_upcoming_form(
    request: Request,
    team_id: str = "",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not _can_schedule_match(current_user):
        raise PermissionDeniedException(
            "Seul l'administrateur ou un capitaine peut programmer un match à venir."
        )

    teams = list_teams(db, allowed_team_ids=current_user.writable_team_ids)
    default_team_id: int | None = None
    if team_id.strip().isdigit():
        req_id = int(team_id)
        assert_can_manage_team(current_user, req_id)
        default_team_id = req_id
    elif len(teams) == 1:
        default_team_id = teams[0].id

    return templates.TemplateResponse(
        request=request,
        name="upcoming_matches/form.html",
        context={
            "page_title": "Programmer un match",
            "active_nav": "upcoming",
            "app_name": settings.APP_NAME,
            "current_user": current_user,
            "upcoming": None,
            "teams": teams,
            "error": None,
            "form_data": {
                "team_id": str(default_team_id) if default_team_id else "",
                "match_date": date.today().isoformat(),
                "match_time": "",
                "opponent_name": "",
                "location": "",
                "description": "",
            },
        },
    )


@router.post("/new", response_class=HTMLResponse)
async def create_upcoming_submit(
    request: Request,
    _: None = Depends(validate_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not _can_schedule_match(current_user):
        raise PermissionDeniedException(
            "Seul l'administrateur ou un capitaine peut programmer un match à venir."
        )

    form = await request.form()
    teams = list_teams(db, allowed_team_ids=current_user.writable_team_ids)
    form_data = {
        "team_id": str(form.get("team_id", "")),
        "match_date": str(form.get("match_date", "")),
        "match_time": str(form.get("match_time", "")),
        "opponent_name": str(form.get("opponent_name", "")),
        "location": str(form.get("location", "")),
        "description": str(form.get("description", "")),
    }

    try:
        if not form_data["team_id"].isdigit():
            raise ValueError("Veuillez sélectionner l'équipe concernée.")
        team_id = int(form_data["team_id"])
        assert_can_manage_team(current_user, team_id)

        if not form_data["match_date"]:
            raise ValueError("La date du match est obligatoire.")
        try:
            parsed_date = date.fromisoformat(form_data["match_date"])
        except ValueError as exc:
            raise ValueError("La date renseignée n'est pas valide.") from exc

        upcoming = create_upcoming_match(
            db,
            team_id=team_id,
            match_date=parsed_date,
            match_time=form_data["match_time"],
            opponent_name=form_data["opponent_name"],
            location=form_data["location"],
            description=form_data["description"],
            created_by=current_user.id,
        )
        return RedirectResponse(
            url=f"/upcoming/{upcoming.id}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    except ValueError as exc:
        return templates.TemplateResponse(
            request=request,
            name="upcoming_matches/form.html",
            status_code=status.HTTP_400_BAD_REQUEST,
            context={
                "page_title": "Programmer un match",
                "active_nav": "upcoming",
                "app_name": settings.APP_NAME,
                "current_user": current_user,
                "upcoming": None,
                "teams": teams,
                "error": str(exc),
                "form_data": form_data,
            },
        )


@router.get("/{upcoming_id}", response_class=HTMLResponse)
def upcoming_detail(
    request: Request,
    upcoming_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    upcoming = get_upcoming_match_by_id(db, upcoming_id)
    if not upcoming:
        raise HTTPException(status_code=404, detail="Match à venir introuvable.")
    assert_can_read_team(current_user, upcoming.team_id)

    ctx = _build_detail_context(request, db, current_user, upcoming)
    return templates.TemplateResponse(
        request=request,
        name="upcoming_matches/detail.html",
        context=ctx,
    )


@router.get("/{upcoming_id}/edit", response_class=HTMLResponse)
def edit_upcoming_form(
    request: Request,
    upcoming_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    upcoming = get_upcoming_match_by_id(db, upcoming_id)
    if not upcoming:
        raise HTTPException(status_code=404, detail="Match à venir introuvable.")
    assert_can_manage_team(current_user, upcoming.team_id)

    teams = list_teams(db, allowed_team_ids=current_user.writable_team_ids)
    return templates.TemplateResponse(
        request=request,
        name="upcoming_matches/form.html",
        context={
            "page_title": f"Modifier — {upcoming.display_title}",
            "active_nav": "upcoming",
            "app_name": settings.APP_NAME,
            "current_user": current_user,
            "upcoming": upcoming,
            "teams": teams,
            "error": None,
            "form_data": {
                "team_id": str(upcoming.team_id),
                "match_date": upcoming.match_date.isoformat(),
                "match_time": upcoming.match_time or "",
                "opponent_name": upcoming.opponent_name or "",
                "location": upcoming.location or "",
                "description": upcoming.description or "",
            },
        },
    )


@router.post("/{upcoming_id}/edit", response_class=HTMLResponse)
async def edit_upcoming_submit(
    request: Request,
    upcoming_id: int,
    _: None = Depends(validate_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    upcoming = get_upcoming_match_by_id(db, upcoming_id)
    if not upcoming:
        raise HTTPException(status_code=404, detail="Match à venir introuvable.")
    assert_can_manage_team(current_user, upcoming.team_id)

    form = await request.form()
    teams = list_teams(db, allowed_team_ids=current_user.writable_team_ids)
    form_data = {
        "team_id": str(form.get("team_id", "")),
        "match_date": str(form.get("match_date", "")),
        "match_time": str(form.get("match_time", "")),
        "opponent_name": str(form.get("opponent_name", "")),
        "location": str(form.get("location", "")),
        "description": str(form.get("description", "")),
    }

    try:
        if not form_data["team_id"].isdigit():
            raise ValueError("Veuillez sélectionner l'équipe concernée.")
        team_id = int(form_data["team_id"])
        assert_can_manage_team(current_user, team_id)

        if not form_data["match_date"]:
            raise ValueError("La date du match est obligatoire.")
        try:
            parsed_date = date.fromisoformat(form_data["match_date"])
        except ValueError as exc:
            raise ValueError("La date renseignée n'est pas valide.") from exc

        update_upcoming_match(
            db,
            upcoming,
            team_id=team_id,
            match_date=parsed_date,
            match_time=form_data["match_time"],
            opponent_name=form_data["opponent_name"],
            location=form_data["location"],
            description=form_data["description"],
        )
        return RedirectResponse(
            url=f"/upcoming/{upcoming.id}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    except ValueError as exc:
        return templates.TemplateResponse(
            request=request,
            name="upcoming_matches/form.html",
            status_code=status.HTTP_400_BAD_REQUEST,
            context={
                "page_title": f"Modifier — {upcoming.display_title}",
                "active_nav": "upcoming",
                "app_name": settings.APP_NAME,
                "current_user": current_user,
                "upcoming": upcoming,
                "teams": teams,
                "error": str(exc),
                "form_data": form_data,
            },
        )


@router.post("/{upcoming_id}/availability", response_class=HTMLResponse)
async def update_availability_submit(
    request: Request,
    upcoming_id: int,
    _: None = Depends(validate_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    upcoming = get_upcoming_match_by_id(db, upcoming_id)
    if not upcoming:
        raise HTTPException(status_code=404, detail="Match à venir introuvable.")
    assert_can_read_team(current_user, upcoming.team_id)

    if not upcoming.is_scheduled:
        raise PermissionDeniedException(
            "Ce match est déjà clôturé : les disponibilités ne peuvent plus être modifiées."
        )

    form = await request.form()
    raw_player_id = str(form.get("player_id", "")).strip()
    status_code = str(form.get("status", "")).strip().upper()
    note = str(form.get("note", ""))

    target_player_id = int(raw_player_id) if raw_player_id.isdigit() else current_user.player_id
    if target_player_id is None:
        raise PermissionDeniedException(
            "Votre compte utilisateur n'est rattaché à aucune fiche joueur."
        )

    # Un joueur standard ne peut modifier que sa propre disponibilité ;
    # un Admin ou le Capitaine de l'équipe peut pointer n'importe quel membre.
    if target_player_id != current_user.player_id:
        assert_can_manage_team(current_user, upcoming.team_id)

    overview_before = build_availability_overview(db, upcoming)
    if target_player_id not in overview_before["by_player"]:
        raise PermissionDeniedException(
            "Ce joueur ne fait pas partie de l'effectif de cette équipe."
        )

    error_msg: str | None = None
    try:
        set_player_availability(
            db,
            upcoming,
            player_id=target_player_id,
            status_code=status_code,
            note=note,
        )
    except ValueError as exc:
        error_msg = str(exc)

    if request.headers.get("HX-Request") == "true":
        refreshed = get_upcoming_match_by_id(db, upcoming_id)
        ctx = _build_detail_context(request, db, current_user, refreshed, error=error_msg)
        return templates.TemplateResponse(
            request=request,
            name="upcoming_matches/_availability_panel.html",
            context=ctx,
        )

    return RedirectResponse(
        url=f"/upcoming/{upcoming_id}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{upcoming_id}/delete")
def delete_upcoming_submit(
    upcoming_id: int,
    _: None = Depends(validate_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    upcoming = get_upcoming_match_by_id(db, upcoming_id)
    if not upcoming:
        raise HTTPException(status_code=404, detail="Match à venir introuvable.")
    assert_can_manage_team(current_user, upcoming.team_id)

    delete_upcoming_match(db, upcoming)
    return RedirectResponse(
        url="/upcoming",
        status_code=status.HTTP_303_SEE_OTHER,
    )