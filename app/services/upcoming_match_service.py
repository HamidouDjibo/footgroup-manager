from datetime import date
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.player import Player
from app.models.team import TeamMember
from app.models.upcoming_match import (
    AVAILABILITY_LABELS,
    UpcomingMatch,
    UpcomingMatchAvailability,
)


def list_upcoming_matches(
    db: Session,
    *,
    allowed_team_ids: set[int] | None = None,
    team_id: int | None = None,
    include_history: bool = False,
) -> list[UpcomingMatch]:
    if allowed_team_ids is not None and len(allowed_team_ids) == 0:
        return []

    stmt = select(UpcomingMatch).options(
        joinedload(UpcomingMatch.team),
        joinedload(UpcomingMatch.availabilities).joinedload(
            UpcomingMatchAvailability.player
        ),
    )

    if allowed_team_ids is not None:
        stmt = stmt.where(UpcomingMatch.team_id.in_(allowed_team_ids))

    if team_id is not None:
        stmt = stmt.where(UpcomingMatch.team_id == team_id)

    if not include_history:
        stmt = stmt.where(UpcomingMatch.status == "SCHEDULED")
        stmt = stmt.order_by(
            UpcomingMatch.match_date.asc(),
            UpcomingMatch.match_time.asc().nulls_last(),
            UpcomingMatch.id.asc(),
        )
    else:
        stmt = stmt.order_by(
            UpcomingMatch.match_date.desc(),
            UpcomingMatch.id.desc(),
        )

    return list(db.scalars(stmt).unique().all())


def get_upcoming_match_by_id(db: Session, upcoming_id: int) -> UpcomingMatch | None:
    stmt = (
        select(UpcomingMatch)
        .options(
            joinedload(UpcomingMatch.team),
            joinedload(UpcomingMatch.availabilities).joinedload(
                UpcomingMatchAvailability.player
            ),
        )
        .where(UpcomingMatch.id == upcoming_id)
    )
    return db.scalars(stmt).unique().first()


def create_upcoming_match(
    db: Session,
    *,
    team_id: int,
    match_date: date,
    match_time: str | None = None,
    opponent_name: str | None = None,
    location: str | None = None,
    description: str | None = None,
    created_by: int | None = None,
) -> UpcomingMatch:
    clean_time = (match_time or "").strip() or None
    clean_opponent = (opponent_name or "").strip() or None
    clean_location = (location or "").strip() or None
    clean_description = (description or "").strip() or None

    upcoming = UpcomingMatch(
        team_id=team_id,
        match_date=match_date,
        match_time=clean_time,
        opponent_name=clean_opponent,
        location=clean_location,
        description=clean_description,
        status="SCHEDULED",
        created_by=created_by,
    )
    db.add(upcoming)
    db.commit()
    db.refresh(upcoming)
    return upcoming


def update_upcoming_match(
    db: Session,
    upcoming: UpcomingMatch,
    *,
    team_id: int,
    match_date: date,
    match_time: str | None = None,
    opponent_name: str | None = None,
    location: str | None = None,
    description: str | None = None,
) -> UpcomingMatch:
    upcoming.team_id = team_id
    upcoming.match_date = match_date
    upcoming.match_time = (match_time or "").strip() or None
    upcoming.opponent_name = (opponent_name or "").strip() or None
    upcoming.location = (location or "").strip() or None
    upcoming.description = (description or "").strip() or None

    db.commit()
    db.refresh(upcoming)
    return upcoming


def delete_upcoming_match(db: Session, upcoming: UpcomingMatch) -> None:
    db.delete(upcoming)
    db.commit()


def set_player_availability(
    db: Session,
    upcoming: UpcomingMatch,
    *,
    player_id: int,
    status_code: str,
    note: str | None = None,
) -> None:
    if status_code == "PENDING":
        existing = db.scalar(
            select(UpcomingMatchAvailability).where(
                UpcomingMatchAvailability.upcoming_match_id == upcoming.id,
                UpcomingMatchAvailability.player_id == player_id,
            )
        )
        if existing:
            db.delete(existing)
            db.commit()
        return

    if status_code not in AVAILABILITY_LABELS:
        raise ValueError("Statut de disponibilité invalide.")

    clean_note = (note or "").strip()[:160] or None

    existing = db.scalar(
        select(UpcomingMatchAvailability).where(
            UpcomingMatchAvailability.upcoming_match_id == upcoming.id,
            UpcomingMatchAvailability.player_id == player_id,
        )
    )
    if existing:
        existing.status = status_code
        existing.note = clean_note
    else:
        db.add(
            UpcomingMatchAvailability(
                upcoming_match_id=upcoming.id,
                player_id=player_id,
                status=status_code,
                note=clean_note,
            )
        )
    db.commit()


def build_availability_overview(db: Session, upcoming: UpcomingMatch) -> dict:
    """
    Construit la liste complète des joueurs de l'équipe avec leur réponse actuelle
    ainsi que les compteurs par statut.
    """
    members_stmt = (
        select(TeamMember)
        .options(joinedload(TeamMember.player))
        .where(TeamMember.team_id == upcoming.team_id)
    )
    members = list(db.scalars(members_stmt).unique().all())

    avail_by_player: dict[int, UpcomingMatchAvailability] = {
        a.player_id: a for a in upcoming.availabilities
    }

    rows_by_player_id: dict[int, dict] = {}
    for m in members:
        p = m.player
        if not p or not p.is_active:
            continue
        avail = avail_by_player.get(p.id)
        rows_by_player_id[p.id] = {
            "player": p,
            "is_captain": m.is_captain,
            "status": avail.status if avail else "PENDING",
            "status_label": avail.status_label if avail else "En attente",
            "note": avail.note if avail else None,
        }

    # Inclut aussi un joueur ayant répondu même s'il a été retiré de l'équipe ensuite
    for pid, avail in avail_by_player.items():
        if pid not in rows_by_player_id and avail.player is not None:
            rows_by_player_id[pid] = {
                "player": avail.player,
                "is_captain": False,
                "status": avail.status,
                "status_label": avail.status_label,
                "note": avail.note,
            }

    status_order = {"PLAYING": 0, "SPECTATOR": 1, "PENDING": 2, "ABSENT": 3}
    rows = sorted(
        rows_by_player_id.values(),
        key=lambda r: (
            status_order.get(r["status"], 9),
            not r["is_captain"],
            r["player"].display_name.lower(),
        ),
    )

    counts = {
        "PLAYING": sum(1 for r in rows if r["status"] == "PLAYING"),
        "SPECTATOR": sum(1 for r in rows if r["status"] == "SPECTATOR"),
        "ABSENT": sum(1 for r in rows if r["status"] == "ABSENT"),
        "PENDING": sum(1 for r in rows if r["status"] == "PENDING"),
        "TOTAL": len(rows),
    }

    return {
        "rows": rows,
        "counts": counts,
        "by_player": rows_by_player_id,
    }


def get_upcoming_counts_summary(upcoming: UpcomingMatch) -> dict:
    """Calcul rapide des compteurs depuis les relations déjà chargées (pour cartes et dashboard)."""
    playing = sum(1 for a in upcoming.availabilities if a.status == "PLAYING")
    spectator = sum(1 for a in upcoming.availabilities if a.status == "SPECTATOR")
    absent = sum(1 for a in upcoming.availabilities if a.status == "ABSENT")
    return {
        "PLAYING": playing,
        "SPECTATOR": spectator,
        "ABSENT": absent,
    }


def mark_upcoming_match_completed(
    db: Session,
    upcoming_id: int,
    match_id: int,
) -> None:
    upcoming = get_upcoming_match_by_id(db, upcoming_id)
    if upcoming and upcoming.status == "SCHEDULED":
        upcoming.status = "COMPLETED"
        upcoming.converted_match_id = match_id
        db.commit()