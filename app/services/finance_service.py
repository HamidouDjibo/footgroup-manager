from datetime import date
from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session, joinedload

from app.models.finance import (
    EXPENSE_CATEGORIES,
    INCOME_CATEGORIES,
    CashTransaction,
)
from app.models.player import Player
from app.models.team import Team, TeamMember

VALID_INCOME_CODES = {code for code, _ in INCOME_CATEGORIES}
VALID_EXPENSE_CODES = {code for code, _ in EXPENSE_CATEGORIES}


def format_fcfa(amount: int | None) -> str:
    """Formate un montant entier avec séparateur de milliers (ex. 15 000 FCFA)."""
    if amount is None:
        return "0 FCFA"
    formatted = f"{int(amount):,}".replace(",", " ")
    return f"{formatted} FCFA"


def parse_positive_amount(raw_value: str) -> int:
    cleaned = raw_value.replace(" ", "").replace("\u00a0", "").strip()
    if not cleaned:
        raise ValueError("Le montant en FCFA est obligatoire.")
    try:
        amount = int(cleaned)
    except ValueError as exc:
        raise ValueError("Le montant doit être un nombre entier en FCFA (sans virgule).") from exc
    if amount <= 0:
        raise ValueError("Le montant doit être strictement supérieur à 0 FCFA.")
    return amount


def get_cash_summary(db: Session, team_id: int | None = None) -> dict:
    """Calcule le total des entrées, des dépenses et le solde (global ou pour une équipe)."""
    base_filter = [CashTransaction.team_id == team_id] if team_id else []

    total_income = (
        db.scalar(
            select(func.coalesce(func.sum(CashTransaction.amount_fcfa), 0)).where(
                CashTransaction.type == "INCOME",
                *base_filter,
            )
        )
        or 0
    )
    total_expense = (
        db.scalar(
            select(func.coalesce(func.sum(CashTransaction.amount_fcfa), 0)).where(
                CashTransaction.type == "EXPENSE",
                *base_filter,
            )
        )
        or 0
    )
    income_count = (
        db.scalar(
            select(func.count(CashTransaction.id)).where(
                CashTransaction.type == "INCOME",
                *base_filter,
            )
        )
        or 0
    )
    expense_count = (
        db.scalar(
            select(func.count(CashTransaction.id)).where(
                CashTransaction.type == "EXPENSE",
                *base_filter,
            )
        )
        or 0
    )

    total_income = int(total_income)
    total_expense = int(total_expense)
    return {
        "total_income": total_income,
        "total_expense": total_expense,
        "balance": total_income - total_expense,
        "income_count": int(income_count),
        "expense_count": int(expense_count),
    }


def get_teams_cash_summary(db: Session) -> list[dict]:
    """Retourne le solde de caisse détaillé de chaque équipe."""
    income_case = case((CashTransaction.type == "INCOME", CashTransaction.amount_fcfa), else_=0)
    expense_case = case((CashTransaction.type == "EXPENSE", CashTransaction.amount_fcfa), else_=0)

    stmt = (
        select(
            Team,
            func.coalesce(func.sum(income_case), 0).label("total_income"),
            func.coalesce(func.sum(expense_case), 0).label("total_expense"),
        )
        .outerjoin(CashTransaction, CashTransaction.team_id == Team.id)
        .group_by(Team.id)
        .order_by(Team.name.asc())
    )
    rows = db.execute(stmt).all()
    summaries: list[dict] = []
    for team, total_income, total_expense in rows:
        inc = int(total_income)
        exp = int(total_expense)
        summaries.append(
            {
                "team": team,
                "total_income": inc,
                "total_expense": exp,
                "balance": inc - exp,
            }
        )
    return summaries


def list_transactions(
    db: Session,
    team_id: int | None = None,
    tx_type: str = "",
    category: str = "",
    player_id: int | None = None,
) -> list[CashTransaction]:
    stmt = (
        select(CashTransaction)
        .options(
            joinedload(CashTransaction.player),
            joinedload(CashTransaction.team),
        )
        .order_by(CashTransaction.transaction_date.desc(), CashTransaction.id.desc())
    )

    if team_id:
        stmt = stmt.where(CashTransaction.team_id == team_id)
    if tx_type in ("INCOME", "EXPENSE"):
        stmt = stmt.where(CashTransaction.type == tx_type)
    if category:
        stmt = stmt.where(CashTransaction.category == category)
    if player_id:
        stmt = stmt.where(CashTransaction.player_id == player_id)

    return list(db.scalars(stmt).all())


def get_transaction_by_id(db: Session, tx_id: int) -> CashTransaction | None:
    stmt = (
        select(CashTransaction)
        .where(CashTransaction.id == tx_id)
        .options(
            joinedload(CashTransaction.player),
            joinedload(CashTransaction.team),
        )
    )
    return db.scalar(stmt)


def get_players_contribution_summary(db: Session, team_id: int | None = None) -> list[dict]:
    """Retourne le cumul des entrées financières par joueur (global ou filtré par équipe)."""
    join_conditions = [
        CashTransaction.player_id == Player.id,
        CashTransaction.type == "INCOME",
    ]
    if team_id:
        join_conditions.append(CashTransaction.team_id == team_id)

    stmt = (
        select(
            Player,
            func.coalesce(func.sum(CashTransaction.amount_fcfa), 0).label("total_paid"),
            func.count(CashTransaction.id).label("tx_count"),
            func.max(CashTransaction.transaction_date).label("last_date"),
        )
        .outerjoin(CashTransaction, and_(*join_conditions))
        .group_by(Player.id)
        .order_by(
            func.coalesce(func.sum(CashTransaction.amount_fcfa), 0).desc(),
            Player.display_name.asc(),
        )
    )

    if team_id:
        member_subq = select(TeamMember.player_id).where(TeamMember.team_id == team_id)
        stmt = stmt.where(Player.id.in_(member_subq))

    rows = db.execute(stmt).all()
    results: list[dict] = []
    for player, total_paid, tx_count, last_date in rows:
        total_int = int(total_paid)
        if not player.is_active and total_int == 0:
            continue
        results.append(
            {
                "player": player,
                "total_paid": total_int,
                "tx_count": int(tx_count),
                "last_date": last_date,
            }
        )
    return results


def get_player_finance_summary(db: Session, player_id: int) -> dict:
    """Calcule l'historique financier complet (entrées et dépenses) associé à un joueur."""
    stmt = (
        select(CashTransaction)
        .where(CashTransaction.player_id == player_id)
        .options(joinedload(CashTransaction.team))
        .order_by(CashTransaction.transaction_date.desc(), CashTransaction.id.desc())
    )
    transactions = list(db.scalars(stmt).all())

    incomes = [tx for tx in transactions if tx.type == "INCOME"]
    expenses = [tx for tx in transactions if tx.type == "EXPENSE"]

    return {
        "total_contributed": sum(tx.amount_fcfa for tx in incomes),
        "contributions_count": len(incomes),
        "total_expenses": sum(tx.amount_fcfa for tx in expenses),
        "expenses_count": len(expenses),
        "recent_transactions": transactions[:12],
    }


def _validate_transaction_payload(
    db: Session,
    *,
    team_id: int,
    tx_type: str,
    category: str,
    player_id: int | None,
    allow_existing_player_id: int | None = None,
) -> None:
    team = db.scalar(select(Team).where(Team.id == team_id))
    if not team:
        raise ValueError("L'équipe sélectionnée est introuvable.")

    if tx_type not in ("INCOME", "EXPENSE"):
        raise ValueError("Le type de mouvement financier est invalide.")

    if tx_type == "INCOME" and category not in VALID_INCOME_CODES:
        raise ValueError("Veuillez sélectionner une nature d'entrée valide.")
    if tx_type == "EXPENSE" and category not in VALID_EXPENSE_CODES:
        raise ValueError("Veuillez sélectionner une catégorie de dépense valide.")

    if category == "COTISATION" and not player_id:
        raise ValueError("Veuillez sélectionner un membre de l'équipe pour cette cotisation.")

    if player_id is not None:
        player = db.scalar(select(Player).where(Player.id == player_id))
        if not player:
            raise ValueError("Le joueur sélectionné est introuvable.")

        if category == "COTISATION" and player_id != allow_existing_player_id:
            membership = db.scalar(
                select(TeamMember).where(
                    TeamMember.team_id == team_id,
                    TeamMember.player_id == player_id,
                )
            )
            if not membership:
                raise ValueError(
                    f"{player.display_name} n'appartient pas à l'effectif de {team.name}."
                )


def create_transaction(
    db: Session,
    *,
    team_id: int,
    tx_type: str,
    category: str,
    amount_fcfa: int,
    transaction_date: date,
    player_id: int | None = None,
    comment: str | None = None,
    created_by: int | None = None,
) -> CashTransaction:
    if amount_fcfa <= 0:
        raise ValueError("Le montant doit être strictement supérieur à 0 FCFA.")

    _validate_transaction_payload(
        db,
        team_id=team_id,
        tx_type=tx_type,
        category=category,
        player_id=player_id,
    )

    tx = CashTransaction(
        team_id=team_id,
        type=tx_type,
        category=category,
        amount_fcfa=amount_fcfa,
        transaction_date=transaction_date,
        player_id=player_id,
        comment=(comment or "").strip() or None,
        created_by=created_by,
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)
    return tx


def update_transaction(
    db: Session,
    tx: CashTransaction,
    *,
    team_id: int,
    tx_type: str,
    category: str,
    amount_fcfa: int,
    transaction_date: date,
    player_id: int | None = None,
    comment: str | None = None,
) -> CashTransaction:
    if amount_fcfa <= 0:
        raise ValueError("Le montant doit être strictement supérieur à 0 FCFA.")

    allow_existing = tx.player_id if tx.team_id == team_id else None
    _validate_transaction_payload(
        db,
        team_id=team_id,
        tx_type=tx_type,
        category=category,
        player_id=player_id,
        allow_existing_player_id=allow_existing,
    )

    tx.team_id = team_id
    tx.type = tx_type
    tx.category = category
    tx.amount_fcfa = amount_fcfa
    tx.transaction_date = transaction_date
    tx.player_id = player_id
    tx.comment = (comment or "").strip() or None

    db.commit()
    db.refresh(tx)
    return tx


def delete_transaction(db: Session, tx: CashTransaction) -> None:
    db.delete(tx)
    db.commit()