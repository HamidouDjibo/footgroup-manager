from urllib.parse import quote
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.dependencies import (
    PermissionDeniedException,
    get_current_user,
    require_admin,
    validate_csrf,
)
from app.models.player import POSITIONS, STRONG_FEET, Player
from app.models.user import User
from app.services.finance_service import get_player_finance_summary
from app.services.image_service import delete_player_photo, save_player_photo
from app.services.player_service import (
    create_player,
    delete_player,
    get_player_by_id,
    get_player_counts,
    list_players,
    parse_optional_date,
    parse_optional_jersey,
    toggle_player_active,
    update_player,
)
from app.services.stats_service import get_player_stats
from app.services.team_service import add_player_to_team, get_team_by_id
from app.templating import templates

router = APIRouter(prefix="/players", tags=["Joueurs"])


def _can_create_player(user: User) -> bool:
    return user.is_admin or (user.is_captain and user.managed_team_id is not None)


def _can_edit_player(user: User, player: Player) -> bool:
    if user.is_admin:
        return True
    if user.is_captain and user.managed_team_id is not None:
        return player.belongs_to_any_team({user.managed_team_id})
    return False


@router.get("", response_class=HTMLResponse)
def players_list(
    request: Request,
    q: str = "",
    position: str = "",
    status_filter: str = "active",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    allowed_ids = current_user.readable_team_ids
    players = list_players(
        db,
        search=q,
        position=position,
        status_filter=status_filter,
        allowed_team_ids=allowed_ids,
    )
    counts = get_player_counts(db, allowed_team_ids=allowed_ids)

    context = {
        "page_title": "Joueurs",
        "active_nav": "players",
        "app_name": settings.APP_NAME,
        "current_user": current_user,
        "can_create_player": _can_create_player(current_user),
        "players": players,
        "counts": counts,
        "positions": POSITIONS,
        "q": q,
        "selected_position": position,
        "status_filter": status_filter,
    }

    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(
            request=request,
            name="players/_players_grid.html",
            context=context,
        )

    return templates.TemplateResponse(
        request=request,
        name="players/list.html",
        context=context,
    )


@router.get("/new", response_class=HTMLResponse)
def new_player_form(
    request: Request,
    current_user: User = Depends(get_current_user),
):
    if not _can_create_player(current_user):
        raise PermissionDeniedException(
            "Seul l'administrateur ou un capitaine d'équipe peut créer une fiche joueur."
        )

    return templates.TemplateResponse(
        request=request,
        name="players/form.html",
        context={
            "page_title": "Nouveau joueur",
            "active_nav": "players",
            "app_name": settings.APP_NAME,
            "current_user": current_user,
            "player": None,
            "positions": POSITIONS,
            "strong_feet": STRONG_FEET,
            "error": None,
            "form_data": {},
        },
    )


@router.post("/new", response_class=HTMLResponse)
async def create_player_submit(
    request: Request,
    display_name: str = Form(""),
    first_name: str = Form(""),
    last_name: str = Form(""),
    phone: str = Form(""),
    birth_date: str = Form(""),
    position: str = Form(""),
    strong_foot: str = Form(""),
    jersey_number: str = Form(""),
    notes: str = Form(""),
    photo: UploadFile | None = File(None),
    _: None = Depends(validate_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not _can_create_player(current_user):
        raise PermissionDeniedException(
            "Seul l'administrateur ou un capitaine d'équipe peut créer une fiche joueur."
        )

    saved_photo_name: str | None = None
    try:
        parsed_birth_date = parse_optional_date(birth_date)
        parsed_jersey = parse_optional_jersey(jersey_number)

        if photo and photo.filename:
            saved_photo_name = await save_player_photo(photo)

        player = create_player(
            db,
            display_name=display_name,
            first_name=first_name,
            last_name=last_name,
            phone=phone,
            birth_date=parsed_birth_date,
            position=position,
            strong_foot=strong_foot,
            jersey_number=parsed_jersey,
            photo_path=saved_photo_name,
            notes=notes,
        )

        # Si le créateur est un capitaine, rattache automatiquement le joueur à son équipe
        if current_user.is_captain and current_user.managed_team_id:
            managed_team = get_team_by_id(db, current_user.managed_team_id)
            if managed_team:
                add_player_to_team(db, managed_team, player.id)

        return RedirectResponse(
            url=f"/players/{player.id}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    except ValueError as exc:
        if saved_photo_name:
            delete_player_photo(saved_photo_name)
        return templates.TemplateResponse(
            request=request,
            name="players/form.html",
            status_code=status.HTTP_400_BAD_REQUEST,
            context={
                "page_title": "Nouveau joueur",
                "active_nav": "players",
                "app_name": settings.APP_NAME,
                "current_user": current_user,
                "player": None,
                "positions": POSITIONS,
                "strong_feet": STRONG_FEET,
                "error": str(exc),
                "form_data": {
                    "display_name": display_name,
                    "first_name": first_name,
                    "last_name": last_name,
                    "phone": phone,
                    "birth_date": birth_date,
                    "position": position,
                    "strong_foot": strong_foot,
                    "jersey_number": jersey_number,
                    "notes": notes,
                },
            },
        )


@router.get("/{player_id}", response_class=HTMLResponse)
def player_detail(
    request: Request,
    player_id: int,
    error: str = "",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    player = get_player_by_id(db, player_id)
    if not player:
        raise HTTPException(status_code=404, detail="Joueur introuvable.")

    allowed_ids = current_user.readable_team_ids
    is_own_profile = current_user.player_id == player.id
    if not current_user.is_admin and not is_own_profile and not player.belongs_to_any_team(allowed_ids):
        raise PermissionDeniedException(
            "Vous n'avez pas accès à la fiche d'un joueur extérieur à votre équipe."
        )

    stats = get_player_stats(db, player.id, allowed_team_ids=allowed_ids)
    finance_summary = get_player_finance_summary(db, player.id, allowed_team_ids=allowed_ids)

    return templates.TemplateResponse(
        request=request,
        name="players/detail.html",
        context={
            "page_title": player.display_name,
            "active_nav": "players",
            "app_name": settings.APP_NAME,
            "current_user": current_user,
            "can_edit_player": _can_edit_player(current_user, player),
            "player": player,
            "stats": stats,
            "finance_summary": finance_summary,
            "error": error or None,
        },
    )


@router.get("/{player_id}/edit", response_class=HTMLResponse)
def edit_player_form(
    request: Request,
    player_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    player = get_player_by_id(db, player_id)
    if not player:
        raise HTTPException(status_code=404, detail="Joueur introuvable.")
    if not _can_edit_player(current_user, player):
        raise PermissionDeniedException(
            "Vous n'êtes pas autorisé à modifier la fiche de ce joueur."
        )

    return templates.TemplateResponse(
        request=request,
        name="players/form.html",
        context={
            "page_title": f"Modifier — {player.display_name}",
            "active_nav": "players",
            "app_name": settings.APP_NAME,
            "current_user": current_user,
            "player": player,
            "positions": POSITIONS,
            "strong_feet": STRONG_FEET,
            "error": None,
            "form_data": {},
        },
    )


@router.post("/{player_id}/edit", response_class=HTMLResponse)
async def edit_player_submit(
    request: Request,
    player_id: int,
    display_name: str = Form(""),
    first_name: str = Form(""),
    last_name: str = Form(""),
    phone: str = Form(""),
    birth_date: str = Form(""),
    position: str = Form(""),
    strong_foot: str = Form(""),
    jersey_number: str = Form(""),
    notes: str = Form(""),
    remove_photo: str = Form(""),
    photo: UploadFile | None = File(None),
    _: None = Depends(validate_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    player = get_player_by_id(db, player_id)
    if not player:
        raise HTTPException(status_code=404, detail="Joueur introuvable.")
    if not _can_edit_player(current_user, player):
        raise PermissionDeniedException(
            "Vous n'êtes pas autorisé à modifier la fiche de ce joueur."
        )

    new_photo_name: str | None = None
    try:
        parsed_birth_date = parse_optional_date(birth_date)
        parsed_jersey = parse_optional_jersey(jersey_number)

        if photo and photo.filename:
            new_photo_name = await save_player_photo(photo)

        update_player(
            db,
            player,
            display_name=display_name,
            first_name=first_name,
            last_name=last_name,
            phone=phone,
            birth_date=parsed_birth_date,
            position=position,
            strong_foot=strong_foot,
            jersey_number=parsed_jersey,
            new_photo_path=new_photo_name,
            remove_photo=(remove_photo == "1"),
            notes=notes,
        )
        return RedirectResponse(
            url=f"/players/{player.id}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    except ValueError as exc:
        if new_photo_name:
            delete_player_photo(new_photo_name)
        return templates.TemplateResponse(
            request=request,
            name="players/form.html",
            status_code=status.HTTP_400_BAD_REQUEST,
            context={
                "page_title": f"Modifier — {player.display_name}",
                "active_nav": "players",
                "app_name": settings.APP_NAME,
                "current_user": current_user,
                "player": player,
                "positions": POSITIONS,
                "strong_feet": STRONG_FEET,
                "error": str(exc),
                "form_data": {
                    "display_name": display_name,
                    "first_name": first_name,
                    "last_name": last_name,
                    "phone": phone,
                    "birth_date": birth_date,
                    "position": position,
                    "strong_foot": strong_foot,
                    "jersey_number": jersey_number,
                    "notes": notes,
                },
            },
        )


@router.post("/{player_id}/toggle-active")
def player_toggle_active(
    player_id: int,
    _: None = Depends(validate_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    player = get_player_by_id(db, player_id)
    if not player:
        raise HTTPException(status_code=404, detail="Joueur introuvable.")
    if not _can_edit_player(current_user, player):
        raise PermissionDeniedException(
            "Vous n'êtes pas autorisé à archiver ou réactiver ce joueur."
        )

    toggle_player_active(db, player)
    return RedirectResponse(
        url=f"/players/{player.id}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{player_id}/delete")
def player_delete_submit(
    player_id: int,
    _: None = Depends(validate_csrf),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    player = get_player_by_id(db, player_id)
    if not player:
        raise HTTPException(status_code=404, detail="Joueur introuvable.")

    try:
        delete_player(db, player)
    except ValueError as exc:
        return RedirectResponse(
            url=f"/players/{player.id}?error={quote(str(exc))}",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    return RedirectResponse(
        url="/players",
        status_code=status.HTTP_303_SEE_OTHER,
    )