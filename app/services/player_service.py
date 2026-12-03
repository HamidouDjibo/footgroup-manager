from datetime import date
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.finance import CashTransaction
from app.models.match import MatchParticipation
from app.models.player import Player
from app.models.team import TeamMember
from app.services.image_service import delete_player_photo


def list_players(
    db: Session,
    search: str = "",
    position: str = "",
    status_filter: str = "active",
    allowed_team_ids: set[int] | None = None,
) -> list[Player]:
    if allowed_team_ids is not None and len(allowed_team_ids) == 0:
        return []

    stmt = select(Player).options(
        selectinload(Player.team_memberships).joinedload(TeamMember.team)
    )

    if allowed_team_ids is not None:
        member_subq = select(TeamMember.player_id).where(
            TeamMember.team_id.in_(allowed_team_ids)
        )
        stmt = stmt.where(Player.id.in_(member_subq))

    if status_filter == "active":
        stmt = stmt.where(Player.is_active.is_(True))
    elif status_filter == "inactive":
        stmt = stmt.where(Player.is_active.is_(False))

    if position:
        stmt = stmt.where(Player.position == position)

    clean_search = search.strip()
    if clean_search:
        pattern = f"%{clean_search}%"
        stmt = stmt.where(
            or_(
                Player.display_name.ilike(pattern),
                Player.first_name.ilike(pattern),
                Player.last_name.ilike(pattern),
                Player.phone.ilike(pattern),
            )
        )

    stmt = stmt.order_by(Player.is_active.desc(), Player.display_name.asc())
    return list(db.scalars(stmt).all())


def get_player_counts(
    db: Session,
    allowed_team_ids: set[int] | None = None,
) -> dict[str, int]:
    if allowed_team_ids is not None and len(allowed_team_ids) == 0:
        return {"active": 0, "inactive": 0, "total": 0}

    team_filter = []
    if allowed_team_ids is not None:
        member_subq = select(TeamMember.player_id).where(
            TeamMember.team_id.in_(allowed_team_ids)
        )
        team_filter.append(Player.id.in_(member_subq))

    active_count = (
        db.scalar(
            select(func.count(Player.id)).where(Player.is_active.is_(True), *team_filter)
        )
        or 0
    )
    inactive_count = (
        db.scalar(
            select(func.count(Player.id)).where(Player.is_active.is_(False), *team_filter)
        )
        or 0
    )
    return {
        "active": active_count,
        "inactive": inactive_count,
        "total": active_count + inactive_count,
    }


def get_player_by_id(db: Session, player_id: int) -> Player | None:
    stmt = (
        select(Player)
        .where(Player.id == player_id)
        .options(selectinload(Player.team_memberships).joinedload(TeamMember.team))
    )
    return db.scalar(stmt)


def parse_optional_date(raw_value: str | None) -> date | None:
    if not raw_value or not raw_value.strip():
        return None
    try:
        return date.fromisoformat(raw_value.strip())
    except ValueError as exc:
        raise ValueError("La date de naissance saisie n'est pas valide.") from exc


def parse_optional_jersey(raw_value: str | None) -> int | None:
    if not raw_value or not raw_value.strip():
        return None
    try:
        num = int(raw_value.strip())
    except ValueError as exc:
        raise ValueError("Le numéro de maillot doit être un nombre entier.") from exc
    if num < 1 or num > 99:
        raise ValueError("Le numéro de maillot doit être compris entre 1 et 99.")
    return num


def create_player(
    db: Session,
    *,
    display_name: str,
    first_name: str | None = None,
    last_name: str | None = None,
    phone: str | None = None,
    birth_date: date | None = None,
    position: str | None = None,
    strong_foot: str | None = None,
    jersey_number: int | None = None,
    photo_path: str | None = None,
    notes: str | None = None,
) -> Player:
    clean_display = display_name.strip()
    if not clean_display:
        raise ValueError("Le nom ou surnom du joueur est obligatoire.")

    player = Player(
        display_name=clean_display,
        first_name=(first_name or "").strip() or None,
        last_name=(last_name or "").strip() or None,
        phone=(phone or "").strip() or None,
        birth_date=birth_date,
        position=(position or "").strip() or None,
        strong_foot=(strong_foot or "").strip() or None,
        jersey_number=jersey_number,
        photo_path=photo_path,
        notes=(notes or "").strip() or None,
        is_active=True,
    )
    db.add(player)
    db.commit()
    db.refresh(player)
    return player


def update_player(
    db: Session,
    player: Player,
    *,
    display_name: str,
    first_name: str | None = None,
    last_name: str | None = None,
    phone: str | None = None,
    birth_date: date | None = None,
    position: str | None = None,
    strong_foot: str | None = None,
    jersey_number: int | None = None,
    new_photo_path: str | None = None,
    remove_photo: bool = False,
    notes: str | None = None,
) -> Player:
    clean_display = display_name.strip()
    if not clean_display:
        raise ValueError("Le nom ou surnom du joueur est obligatoire.")

    player.display_name = clean_display
    player.first_name = (first_name or "").strip() or None
    player.last_name = (last_name or "").strip() or None
    player.phone = (phone or "").strip() or None
    player.birth_date = birth_date
    player.position = (position or "").strip() or None
    player.strong_foot = (strong_foot or "").strip() or None
    player.jersey_number = jersey_number
    player.notes = (notes or "").strip() or None

    if remove_photo and player.photo_path:
        delete_player_photo(player.photo_path)
        player.photo_path = None

    if new_photo_path:
        if player.photo_path:
            delete_player_photo(player.photo_path)
        player.photo_path = new_photo_path

    db.commit()
    db.refresh(player)
    return player


def toggle_player_active(db: Session, player: Player) -> Player:
    player.is_active = not player.is_active
    db.commit()
    db.refresh(player)
    return player


def delete_player(db: Session, player: Player) -> None:
    match_count = db.scalar(
        select(func.count(MatchParticipation.id)).where(MatchParticipation.player_id == player.id)
    ) or 0
    if match_count > 0:
        raise ValueError(
            "Impossible de supprimer ce joueur car il figure sur des feuilles de match. Utilisez plutôt le bouton « Archiver »."
        )

    tx_count = db.scalar(
        select(func.count(CashTransaction.id)).where(CashTransaction.player_id == player.id)
    ) or 0
    if tx_count > 0:
        raise ValueError(
            "Impossible de supprimer ce joueur car il possède des mouvements financiers enregistrés. Utilisez plutôt le bouton « Archiver »."
        )

    if player.photo_path:
        delete_player_photo(player.photo_path)
    db.delete(player)
    db.commit()