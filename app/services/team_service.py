from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.finance import CashTransaction
from app.models.match import Match
from app.models.player import Player
from app.models.team import TEAM_COLOR_LABELS, Team, TeamMember


def list_teams(db: Session, allowed_team_ids: set[int] | None = None) -> list[Team]:
    if allowed_team_ids is not None and len(allowed_team_ids) == 0:
        return []

    stmt = (
        select(Team)
        .options(selectinload(Team.members).joinedload(TeamMember.player))
        .order_by(Team.name.asc())
    )
    if allowed_team_ids is not None:
        stmt = stmt.where(Team.id.in_(allowed_team_ids))

    return list(db.scalars(stmt).all())


def get_team_by_id(db: Session, team_id: int) -> Team | None:
    stmt = (
        select(Team)
        .where(Team.id == team_id)
        .options(selectinload(Team.members).joinedload(TeamMember.player))
    )
    return db.scalar(stmt)


def get_sorted_members(team: Team) -> list[TeamMember]:
    """Trie les membres avec les capitaines en tête puis par ordre alphabétique."""
    return sorted(
        team.members,
        key=lambda m: (not m.is_captain, m.player.display_name.lower()),
    )


def get_available_players_for_team(db: Session, team: Team) -> list[Player]:
    """Retourne les joueurs actifs qui ne sont pas encore dans cette équipe."""
    existing_ids = {member.player_id for member in team.members}
    stmt = select(Player).where(Player.is_active.is_(True))
    if existing_ids:
        stmt = stmt.where(Player.id.notin_(existing_ids))
    stmt = stmt.order_by(Player.display_name.asc())
    return list(db.scalars(stmt).all())


def create_team(
    db: Session,
    *,
    name: str,
    description: str | None = None,
    color: str = "success",
) -> Team:
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Le nom de l'équipe est obligatoire.")

    duplicate = db.scalar(
        select(Team).where(func.lower(Team.name) == clean_name.lower())
    )
    if duplicate:
        raise ValueError("Une équipe portant ce nom existe déjà.")

    valid_color = color if color in TEAM_COLOR_LABELS else "success"

    team = Team(
        name=clean_name,
        description=(description or "").strip() or None,
        color=valid_color,
    )
    db.add(team)
    db.commit()
    db.refresh(team)
    return team


def update_team(
    db: Session,
    team: Team,
    *,
    name: str,
    description: str | None = None,
    color: str = "success",
) -> Team:
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Le nom de l'équipe est obligatoire.")

    duplicate = db.scalar(
        select(Team).where(
            func.lower(Team.name) == clean_name.lower(),
            Team.id != team.id,
        )
    )
    if duplicate:
        raise ValueError("Une autre équipe porte déjà ce nom.")

    team.name = clean_name
    team.description = (description or "").strip() or None
    team.color = color if color in TEAM_COLOR_LABELS else "success"

    db.commit()
    db.refresh(team)
    return team


def add_player_to_team(
    db: Session,
    team: Team,
    player_id: int,
    is_captain: bool = False,
) -> None:
    player = db.scalar(select(Player).where(Player.id == player_id))
    if not player:
        raise ValueError("Le joueur sélectionné est introuvable.")
    if not player.is_active:
        raise ValueError("Impossible d'ajouter un joueur archivé à une équipe.")

    existing = db.scalar(
        select(TeamMember).where(
            TeamMember.team_id == team.id,
            TeamMember.player_id == player_id,
        )
    )
    if existing:
        raise ValueError("Ce joueur fait déjà partie de l'effectif.")

    membership = TeamMember(
        team_id=team.id,
        player_id=player.id,
        is_captain=is_captain,
    )
    db.add(membership)
    db.commit()


def toggle_member_captain(db: Session, team_id: int, player_id: int) -> None:
    membership = db.scalar(
        select(TeamMember).where(
            TeamMember.team_id == team_id,
            TeamMember.player_id == player_id,
        )
    )
    if not membership:
        raise ValueError("Ce joueur n'appartient pas à cette équipe.")

    membership.is_captain = not membership.is_captain
    db.commit()


def remove_player_from_team(db: Session, team_id: int, player_id: int) -> None:
    membership = db.scalar(
        select(TeamMember).where(
            TeamMember.team_id == team_id,
            TeamMember.player_id == player_id,
        )
    )
    if membership:
        db.delete(membership)
        db.commit()


def delete_team(db: Session, team: Team) -> None:
    match_count = db.scalar(
        select(func.count(Match.id)).where(Match.team_id == team.id)
    ) or 0
    if match_count > 0:
        raise ValueError(
            "Impossible de supprimer cette équipe car elle possède un historique de matchs enregistrés."
        )

    tx_count = db.scalar(
        select(func.count(CashTransaction.id)).where(CashTransaction.team_id == team.id)
    ) or 0
    if tx_count > 0:
        raise ValueError(
            "Impossible de supprimer cette équipe car elle possède des mouvements de caisse enregistrés."
        )

    db.delete(team)
    db.commit()