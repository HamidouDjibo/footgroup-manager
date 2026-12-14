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
    get_effective_team_ids,
    validate_csrf,
)
from app.models.user import User
from app.services.match_service import (
    create_match,
    delete_match,
    get_match_by_id,
    get_players_for_match_form,
    get_sorted_participations,
    list_matches,
    parse_non_negative_int,
    update_match,
)
from app.services.stats_service import get_global_match_summary, get_player_leaderboard
from app.services.team_service import list_teams
from app.services.upcoming_match_service import (
    get_upcoming_match_by_id,
    mark_upcoming_match_completed,
)
from app.templating import templates

router = APIRouter(prefix="/matches", tags=["Matchs"])


def _can_create_match(user: User) -> bool:
    return user.is_admin or (user.is_captain and user.managed_team_id is not None)


def _extract_match_form_payload(form) -> tuple[dict, list[dict]]:
    """Extrait les données brutes du formulaire (utile pour validation et pré-remplissage en cas d'erreur)."""
    selected_ids = form.getlist("player_ids")
    participations_map: dict[int, dict] = {}
    participations_input: list[dict] = []

    for raw_pid in selected_ids:
        if not str(raw_pid).isdigit():
            continue
        pid = int(raw_pid)
        raw_goals = str(form.get(f"goals_{pid}", "0")).strip()
        raw_assists = str(form.get(f"assists_{pid}", "")).strip()

        goals = parse_non_negative_int(raw_goals if raw_goals != "" else "0", "Buts")
        assists = None if raw_assists == "" else parse_non_negative_int(raw_assists, "Passes décisives")

        entry = {"player_id": pid, "goals": goals, "assists": assists}
        participations_input.append(entry)
        participations_map[pid] = {
            "selected": True,
            "goals": goals,
            "assists": "" if assists is None else str(assists),
        }

    form_data = {
        "upcoming_id": str(form.get("upcoming_id", "")),
        "team_id": str(form.get("team_id", "")),
        "opponent_name": str(form.get("opponent_name", "")),
        "match_date": str(form.get("match_date", "")),
        "team_score": str(form.get("team_score", "0")),
        "opponent_score": str(form.get("opponent_score", "0")),
        "location": str(form.get("location", "")),
        "notes": str(form.get("notes", "")),
        "participations": participations_map,
    }
    return form_data, participations_input


@router.get("", response_class=HTMLResponse)
def matches_list(
    request: Request,
    team_id: str = "",
    result: str = "",
    error: str = "",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    allowed_ids = get_effective_team_ids(request, current_user)
    parsed_team_id = int(team_id) if team_id.strip().isdigit() else None
    if parsed_team_id is not None:
        assert_can_read_team(current_user, parsed_team_id)

    matches = list_matches(
        db,
        team_id=parsed_team_id,
        result_filter=result,
        allowed_team_ids=allowed_ids,
    )
    teams = list_teams(db, allowed_team_ids=allowed_ids)
    summary = get_global_match_summary(db, allowed_team_ids=allowed_ids)
    leaderboard = get_player_leaderboard(db, limit=10, allowed_team_ids=allowed_ids)

    return templates.TemplateResponse(
        request=request,
        name="matches/list.html",
        context={
            "page_title": "Matchs & Statistiques",
            "active_nav": "matches",
            "app_name": settings.APP_NAME,
            "current_user": current_user,
            "can_create_match": _can_create_match(current_user),
            "matches": matches,
            "teams": teams,
            "summary": summary,
            "leaderboard": leaderboard,
            "selected_team_id": parsed_team_id,
            "selected_result": result,
            "error": error or None,
        },
    )


@router.get("/new", response_class=HTMLResponse)
def new_match_form(
    request: Request,
    team_id: str = "",
    upcoming_id: str = "",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not _can_create_match(current_user):
        raise PermissionDeniedException("Seul l'administrateur ou un capitaine peut enregistrer un match.")

    teams = list_teams(db, allowed_team_ids=current_user.writable_team_ids)
    default_team_id: int | None = None
    prefill_opponent = ""
    prefill_date = date.today().isoformat()
    prefill_location = ""
    prefill_notes = ""
    prefill_participations: dict[int, dict] = {}
    source_upcoming = None

    if upcoming_id.strip().isdigit():
        source_upcoming = get_upcoming_match_by_id(db, int(upcoming_id))
        if source_upcoming:
            assert_can_manage_team(current_user, source_upcoming.team_id)
            default_team_id = source_upcoming.team_id
            prefill_opponent = source_upcoming.opponent_name or ""
            prefill_date = source_upcoming.match_date.isoformat()
            prefill_location = source_upcoming.location or ""
            prefill_notes = source_upcoming.description or ""
            for av in source_upcoming.availabilities:
                if av.status == "PLAYING":
                    prefill_participations[av.player_id] = {
                        "selected": True,
                        "goals": 0,
                        "assists": "",
                    }
    elif team_id.strip().isdigit():
        requested_id = int(team_id)
        assert_can_manage_team(current_user, requested_id)
        default_team_id = requested_id
    elif len(teams) == 1:
        default_team_id = teams[0].id

    player_entries = get_players_for_match_form(
        db,
        preferred_team_id=default_team_id,
        allowed_team_ids=current_user.readable_team_ids,
    )

    return templates.TemplateResponse(
        request=request,
        name="matches/form.html",
        context={
            "page_title": "Enregistrer un match",
            "active_nav": "matches",
            "app_name": settings.APP_NAME,
            "current_user": current_user,
            "match": None,
            "source_upcoming": source_upcoming,
            "teams": teams,
            "player_entries": player_entries,
            "error": None,
            "form_data": {
                "upcoming_id": str(source_upcoming.id) if source_upcoming else "",
                "team_id": str(default_team_id) if default_team_id else "",
                "opponent_name": prefill_opponent,
                "match_date": prefill_date,
                "team_score": "0",
                "opponent_score": "0",
                "location": prefill_location,
                "notes": prefill_notes,
                "participations": prefill_participations,
            },
        },
    )


@router.post("/new", response_class=HTMLResponse)
async def create_match_submit(
    request: Request,
    _: None = Depends(validate_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not _can_create_match(current_user):
        raise PermissionDeniedException("Seul l'administrateur ou un capitaine peut enregistrer un match.")

    form = await request.form()
    teams = list_teams(db, allowed_team_ids=current_user.writable_team_ids)
    form_data: dict = {
        "upcoming_id": str(form.get("upcoming_id", "")),
        "team_id": str(form.get("team_id", "")),
        "opponent_name": str(form.get("opponent_name", "")),
        "match_date": str(form.get("match_date", "")),
        "team_score": str(form.get("team_score", "0")),
        "opponent_score": str(form.get("opponent_score", "0")),
        "location": str(form.get("location", "")),
        "notes": str(form.get("notes", "")),
        "participations": {},
    }

    try:
        form_data, participations_input = _extract_match_form_payload(form)

        if not form_data["team_id"].isdigit():
            raise ValueError("Veuillez sélectionner l'équipe du groupe ayant disputé le match.")
        team_id = int(form_data["team_id"])
        assert_can_manage_team(current_user, team_id)

        if not form_data["match_date"]:
            raise ValueError("La date du match est obligatoire.")
        try:
            parsed_date = date.fromisoformat(form_data["match_date"])
        except ValueError as exc:
            raise ValueError("La date du match n'est pas valide.") from exc

        team_score = parse_non_negative_int(form_data["team_score"], "Score de notre équipe")
        opponent_score = parse_non_negative_int(form_data["opponent_score"], "Score adverse")

        match = create_match(
            db,
            team_id=team_id,
            opponent_name=form_data["opponent_name"],
            match_date=parsed_date,
            team_score=team_score,
            opponent_score=opponent_score,
            location=form_data["location"],
            notes=form_data["notes"],
            participations_input=participations_input,
        )

        # Clôture automatiquement le match programmé s'il est lié
        raw_upcoming_id = form_data.get("upcoming_id", "").strip()
        if raw_upcoming_id.isdigit():
            u_id = int(raw_upcoming_id)
            source_up = get_upcoming_match_by_id(db, u_id)
            if source_up and current_user.can_manage_team(source_up.team_id):
                mark_upcoming_match_completed(db, u_id, match.id)

        return RedirectResponse(
            url=f"/matches/{match.id}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    except ValueError as exc:
        pref_team = int(form_data["team_id"]) if form_data["team_id"].isdigit() else None
        raw_up = form_data.get("upcoming_id", "").strip()
        source_upcoming = get_upcoming_match_by_id(db, int(raw_up)) if raw_up.isdigit() else None

        player_entries = get_players_for_match_form(
            db,
            preferred_team_id=pref_team,
            allowed_team_ids=current_user.readable_team_ids,
        )
        return templates.TemplateResponse(
            request=request,
            name="matches/form.html",
            status_code=status.HTTP_400_BAD_REQUEST,
            context={
                "page_title": "Enregistrer un match",
                "active_nav": "matches",
                "app_name": settings.APP_NAME,
                "current_user": current_user,
                "match": None,
                "source_upcoming": source_upcoming,
                "teams": teams,
                "player_entries": player_entries,
                "error": str(exc),
                "form_data": form_data,
            },
        )


@router.get("/{match_id}", response_class=HTMLResponse)
def match_detail(
    request: Request,
    match_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    match = get_match_by_id(db, match_id)
    if not match:
        raise HTTPException(status_code=404, detail="Match introuvable.")
    assert_can_read_team(current_user, match.team_id)

    participations = get_sorted_participations(match)
    return templates.TemplateResponse(
        request=request,
        name="matches/detail.html",
        context={
            "page_title": f"{match.team.name} vs {match.opponent_name}",
            "active_nav": "matches",
            "app_name": settings.APP_NAME,
            "current_user": current_user,
            "can_manage_match": current_user.can_manage_team(match.team_id),
            "match": match,
            "participations": participations,
        },
    )


@router.get("/{match_id}/edit", response_class=HTMLResponse)
def edit_match_form(
    request: Request,
    match_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    match = get_match_by_id(db, match_id)
    if not match:
        raise HTTPException(status_code=404, detail="Match introuvable.")
    assert_can_manage_team(current_user, match.team_id)

    teams = list_teams(db, allowed_team_ids=current_user.writable_team_ids)
    player_entries = get_players_for_match_form(
        db,
        preferred_team_id=match.team_id,
        existing_match=match,
        allowed_team_ids=current_user.readable_team_ids,
    )

    participations_map = {
        p.player_id: {
            "selected": True,
            "goals": p.goals,
            "assists": "" if p.assists is None else str(p.assists),
        }
        for p in match.participations
    }

    return templates.TemplateResponse(
        request=request,
        name="matches/form.html",
        context={
            "page_title": f"Modifier — {match.team.name} vs {match.opponent_name}",
            "active_nav": "matches",
            "app_name": settings.APP_NAME,
            "current_user": current_user,
            "match": match,
            "teams": teams,
            "player_entries": player_entries,
            "error": None,
            "form_data": {
                "team_id": str(match.team_id),
                "opponent_name": match.opponent_name,
                "match_date": match.match_date.isoformat(),
                "team_score": str(match.team_score),
                "opponent_score": str(match.opponent_score),
                "location": match.location or "",
                "notes": match.notes or "",
                "participations": participations_map,
            },
        },
    )


@router.post("/{match_id}/edit", response_class=HTMLResponse)
async def edit_match_submit(
    request: Request,
    match_id: int,
    _: None = Depends(validate_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    match = get_match_by_id(db, match_id)
    if not match:
        raise HTTPException(status_code=404, detail="Match introuvable.")
    assert_can_manage_team(current_user, match.team_id)

    form = await request.form()
    teams = list_teams(db, allowed_team_ids=current_user.writable_team_ids)
    form_data: dict = {
        "team_id": str(form.get("team_id", "")),
        "opponent_name": str(form.get("opponent_name", "")),
        "match_date": str(form.get("match_date", "")),
        "team_score": str(form.get("team_score", "0")),
        "opponent_score": str(form.get("opponent_score", "0")),
        "location": str(form.get("location", "")),
        "notes": str(form.get("notes", "")),
        "participations": {},
    }

    try:
        form_data, participations_input = _extract_match_form_payload(form)

        if not form_data["team_id"].isdigit():
            raise ValueError("Veuillez sélectionner l'équipe du groupe ayant disputé le match.")
        team_id = int(form_data["team_id"])
        assert_can_manage_team(current_user, team_id)

        if not form_data["match_date"]:
            raise ValueError("La date du match est obligatoire.")
        try:
            parsed_date = date.fromisoformat(form_data["match_date"])
        except ValueError as exc:
            raise ValueError("La date du match n'est pas valide.") from exc

        team_score = parse_non_negative_int(form_data["team_score"], "Score de notre équipe")
        opponent_score = parse_non_negative_int(form_data["opponent_score"], "Score adverse")

        update_match(
            db,
            match,
            team_id=team_id,
            opponent_name=form_data["opponent_name"],
            match_date=parsed_date,
            team_score=team_score,
            opponent_score=opponent_score,
            location=form_data["location"],
            notes=form_data["notes"],
            participations_input=participations_input,
        )
        return RedirectResponse(
            url=f"/matches/{match.id}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    except ValueError as exc:
        pref_team = int(form_data["team_id"]) if form_data["team_id"].isdigit() else match.team_id
        player_entries = get_players_for_match_form(
            db,
            preferred_team_id=pref_team,
            existing_match=match,
            allowed_team_ids=current_user.readable_team_ids,
        )
        return templates.TemplateResponse(
            request=request,
            name="matches/form.html",
            status_code=status.HTTP_400_BAD_REQUEST,
            context={
                "page_title": f"Modifier — {match.team.name} vs {match.opponent_name}",
                "active_nav": "matches",
                "app_name": settings.APP_NAME,
                "current_user": current_user,
                "match": match,
                "teams": teams,
                "player_entries": player_entries,
                "error": str(exc),
                "form_data": form_data,
            },
        )


@router.post("/{match_id}/delete")
def delete_match_submit(
    match_id: int,
    _: None = Depends(validate_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    match = get_match_by_id(db, match_id)
    if not match:
        raise HTTPException(status_code=404, detail="Match introuvable.")
    assert_can_manage_team(current_user, match.team_id)

    delete_match(db, match)
    return RedirectResponse(
        url="/matches",
        status_code=status.HTTP_303_SEE_OTHER,
    )
