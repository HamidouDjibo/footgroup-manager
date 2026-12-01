from datetime import date
from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.database import get_db
from app.dependencies import get_current_user, validate_csrf
from app.models.finance import (
    ALL_CATEGORIES,
    EXPENSE_CATEGORIES,
    INCOME_CATEGORIES,
    TRANSACTION_TYPES,
)
from app.models.player import Player
from app.models.team import Team
from app.models.user import User
from app.services.finance_service import (
    create_transaction,
    delete_transaction,
    get_cash_summary,
    get_players_contribution_summary,
    get_teams_cash_summary,
    get_transaction_by_id,
    list_transactions,
    parse_positive_amount,
    update_transaction,
)
from app.services.team_service import list_teams
from app.templating import templates

router = APIRouter(prefix="/finance", tags=["Caisse"])


def _get_selectable_players_with_teams(
    db: Session,
    include_player_id: int | None = None,
) -> list[dict]:
    stmt = (
        select(Player)
        .options(selectinload(Player.team_memberships))
        .order_by(Player.display_name.asc())
    )
    if include_player_id:
        stmt = stmt.where(or_(Player.is_active.is_(True), Player.id == include_player_id))
    else:
        stmt = stmt.where(Player.is_active.is_(True))

    players = list(db.scalars(stmt).all())
    return [
        {
            "player": p,
            "team_ids_csv": ",".join(str(tm.team_id) for tm in p.team_memberships),
            "team_ids": [tm.team_id for tm in p.team_memberships],
        }
        for p in players
    ]


@router.get("", response_class=HTMLResponse)
def finance_dashboard(
    request: Request,
    team_id: str = "",
    tx_type: str = "",
    category: str = "",
    player_id: str = "",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    parsed_team_id = int(team_id) if team_id.strip().isdigit() else None
    parsed_player_id = int(player_id) if player_id.strip().isdigit() else None

    summary = get_cash_summary(db, team_id=parsed_team_id)
    teams_cash = get_teams_cash_summary(db)
    transactions = list_transactions(
        db,
        team_id=parsed_team_id,
        tx_type=tx_type,
        category=category,
        player_id=parsed_player_id,
    )
    player_contributions = get_players_contribution_summary(db, team_id=parsed_team_id)
    teams = list_teams(db)
    all_players = list(db.scalars(select(Player).order_by(Player.display_name.asc())).all())
    selected_team = next((t for t in teams if t.id == parsed_team_id), None)

    return templates.TemplateResponse(
        request=request,
        name="finance/list.html",
        context={
            "page_title": "Caisse & Cotisations (FCFA)",
            "active_nav": "finance",
            "app_name": settings.APP_NAME,
            "current_user": current_user,
            "summary": summary,
            "teams_cash": teams_cash,
            "transactions": transactions,
            "player_contributions": player_contributions,
            "teams": teams,
            "selected_team": selected_team,
            "all_players": all_players,
            "all_categories": ALL_CATEGORIES,
            "selected_team_id": parsed_team_id,
            "selected_type": tx_type,
            "selected_category": category,
            "selected_player_id": parsed_player_id,
        },
    )


@router.get("/new", response_class=HTMLResponse)
def new_transaction_form(
    request: Request,
    type: str = "INCOME",
    team_id: str = "",
    player_id: str = "",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    teams = list_teams(db)
    default_type = type if type in ("INCOME", "EXPENSE") else "INCOME"
    default_category = "COTISATION" if default_type == "INCOME" else "TERRAIN"
    default_player_id = player_id.strip() if player_id.strip().isdigit() else ""

    players_data = _get_selectable_players_with_teams(
        db,
        include_player_id=int(default_player_id) if default_player_id else None,
    )

    default_team_id = team_id.strip() if team_id.strip().isdigit() else ""
    if not default_team_id:
        if default_player_id:
            p_entry = next(
                (item for item in players_data if str(item["player"].id) == default_player_id),
                None,
            )
            if p_entry and len(p_entry["team_ids"]) == 1:
                default_team_id = str(p_entry["team_ids"][0])
        elif len(teams) == 1:
            default_team_id = str(teams[0].id)

    return templates.TemplateResponse(
        request=request,
        name="finance/form.html",
        context={
            "page_title": "Nouveau mouvement de caisse",
            "active_nav": "finance",
            "app_name": settings.APP_NAME,
            "current_user": current_user,
            "tx": None,
            "teams": teams,
            "players_data": players_data,
            "tx_types": TRANSACTION_TYPES,
            "income_categories": INCOME_CATEGORIES,
            "expense_categories": EXPENSE_CATEGORIES,
            "error": None,
            "form_data": {
                "team_id": default_team_id,
                "type": default_type,
                "category": default_category,
                "amount_fcfa": "",
                "transaction_date": date.today().isoformat(),
                "player_id": default_player_id,
                "comment": "",
            },
        },
    )


@router.post("/new", response_class=HTMLResponse)
def create_transaction_submit(
    request: Request,
    team_id: str = Form(""),
    tx_type: str = Form("INCOME"),
    category: str = Form(""),
    amount_fcfa: str = Form(""),
    transaction_date: str = Form(""),
    player_id: str = Form(""),
    comment: str = Form(""),
    _: None = Depends(validate_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    parsed_player_id = int(player_id) if player_id.strip().isdigit() else None
    try:
        if not team_id.strip().isdigit():
            raise ValueError("Veuillez sélectionner l'équipe concernée par ce mouvement.")
        parsed_team_id = int(team_id)

        parsed_amount = parse_positive_amount(amount_fcfa)
        if not transaction_date.strip():
            raise ValueError("La date de l'opération est obligatoire.")
        try:
            parsed_date = date.fromisoformat(transaction_date.strip())
        except ValueError as exc:
            raise ValueError("La date saisie n'est pas valide.") from exc

        create_transaction(
            db,
            team_id=parsed_team_id,
            tx_type=tx_type,
            category=category,
            amount_fcfa=parsed_amount,
            transaction_date=parsed_date,
            player_id=parsed_player_id,
            comment=comment,
            created_by=current_user.id,
        )
        return RedirectResponse(
            url=f"/finance?team_id={parsed_team_id}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    except ValueError as exc:
        teams = list_teams(db)
        players_data = _get_selectable_players_with_teams(db, include_player_id=parsed_player_id)
        return templates.TemplateResponse(
            request=request,
            name="finance/form.html",
            status_code=status.HTTP_400_BAD_REQUEST,
            context={
                "page_title": "Nouveau mouvement de caisse",
                "active_nav": "finance",
                "app_name": settings.APP_NAME,
                "current_user": current_user,
                "tx": None,
                "teams": teams,
                "players_data": players_data,
                "tx_types": TRANSACTION_TYPES,
                "income_categories": INCOME_CATEGORIES,
                "expense_categories": EXPENSE_CATEGORIES,
                "error": str(exc),
                "form_data": {
                    "team_id": team_id,
                    "type": tx_type,
                    "category": category,
                    "amount_fcfa": amount_fcfa,
                    "transaction_date": transaction_date,
                    "player_id": player_id,
                    "comment": comment,
                },
            },
        )


@router.get("/{tx_id}/edit", response_class=HTMLResponse)
def edit_transaction_form(
    request: Request,
    tx_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tx = get_transaction_by_id(db, tx_id)
    if not tx:
        raise HTTPException(status_code=404, detail="Opération financière introuvable.")

    teams = list_teams(db)
    players_data = _get_selectable_players_with_teams(db, include_player_id=tx.player_id)
    return templates.TemplateResponse(
        request=request,
        name="finance/form.html",
        context={
            "page_title": "Modifier l'opération",
            "active_nav": "finance",
            "app_name": settings.APP_NAME,
            "current_user": current_user,
            "tx": tx,
            "teams": teams,
            "players_data": players_data,
            "tx_types": TRANSACTION_TYPES,
            "income_categories": INCOME_CATEGORIES,
            "expense_categories": EXPENSE_CATEGORIES,
            "error": None,
            "form_data": {
                "team_id": str(tx.team_id),
                "type": tx.type,
                "category": tx.category,
                "amount_fcfa": str(tx.amount_fcfa),
                "transaction_date": tx.transaction_date.isoformat(),
                "player_id": str(tx.player_id) if tx.player_id else "",
                "comment": tx.comment or "",
            },
        },
    )


@router.post("/{tx_id}/edit", response_class=HTMLResponse)
def edit_transaction_submit(
    request: Request,
    tx_id: int,
    team_id: str = Form(""),
    tx_type: str = Form("INCOME"),
    category: str = Form(""),
    amount_fcfa: str = Form(""),
    transaction_date: str = Form(""),
    player_id: str = Form(""),
    comment: str = Form(""),
    _: None = Depends(validate_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tx = get_transaction_by_id(db, tx_id)
    if not tx:
        raise HTTPException(status_code=404, detail="Opération financière introuvable.")

    parsed_player_id = int(player_id) if player_id.strip().isdigit() else None
    try:
        if not team_id.strip().isdigit():
            raise ValueError("Veuillez sélectionner l'équipe concernée par ce mouvement.")
        parsed_team_id = int(team_id)

        parsed_amount = parse_positive_amount(amount_fcfa)
        if not transaction_date.strip():
            raise ValueError("La date de l'opération est obligatoire.")
        try:
            parsed_date = date.fromisoformat(transaction_date.strip())
        except ValueError as exc:
            raise ValueError("La date saisie n'est pas valide.") from exc

        update_transaction(
            db,
            tx,
            team_id=parsed_team_id,
            tx_type=tx_type,
            category=category,
            amount_fcfa=parsed_amount,
            transaction_date=parsed_date,
            player_id=parsed_player_id,
            comment=comment,
        )
        return RedirectResponse(
            url=f"/finance?team_id={parsed_team_id}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    except ValueError as exc:
        teams = list_teams(db)
        players_data = _get_selectable_players_with_teams(db, include_player_id=parsed_player_id)
        return templates.TemplateResponse(
            request=request,
            name="finance/form.html",
            status_code=status.HTTP_400_BAD_REQUEST,
            context={
                "page_title": "Modifier l'opération",
                "active_nav": "finance",
                "app_name": settings.APP_NAME,
                "current_user": current_user,
                "tx": tx,
                "teams": teams,
                "players_data": players_data,
                "tx_types": TRANSACTION_TYPES,
                "income_categories": INCOME_CATEGORIES,
                "expense_categories": EXPENSE_CATEGORIES,
                "error": str(exc),
                "form_data": {
                    "team_id": team_id,
                    "type": tx_type,
                    "category": category,
                    "amount_fcfa": amount_fcfa,
                    "transaction_date": transaction_date,
                    "player_id": player_id,
                    "comment": comment,
                },
            },
        )


@router.post("/{tx_id}/delete")
def delete_transaction_submit(
    tx_id: int,
    _: None = Depends(validate_csrf),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tx = get_transaction_by_id(db, tx_id)
    if not tx:
        raise HTTPException(status_code=404, detail="Opération financière introuvable.")

    delete_transaction(db, tx)
    return RedirectResponse(url="/finance", status_code=status.HTTP_303_SEE_OTHER)