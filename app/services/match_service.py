from datetime import date
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.match import Match, MatchParticipation
from app.models.player import Player
from app.models.team import Team


def compute_match_result(team_score: int, opponent_score: int) -> str:
    if team_score > opponent_score:
        return "WIN"
    if team_score < opponent_score:
        return "LOSS"
    return "DRAW"


def list_matches(
    db: Session,
    team_id: int | None = None,
    result_filter: str = "",
    allowed_team_ids: set[int] | None = None,
) -> list[Match]:
    if allowed_team_ids is not None and len(allowed_team_ids) == 0:
        return []

    stmt = (
        select(Match)
        .options(
            joinedload(Match.team),
            selectinload(Match.participations).joinedload(MatchParticipation.player),
        )
        .order_by(Match.match_date.desc(), Match.id.desc())
    )

    if allowed_team_ids is not None:
        stmt = stmt.where(Match.team_id.in_(allowed_team_ids))
    if team_id:
        stmt = stmt.where(Match.team_id == team_id)
    if result_filter in ("WIN", "DRAW", "LOSS"):
        stmt = stmt.where(Match.result == result_filter)

    return list(db.scalars(stmt).all())


def get_match_by_id(db: Session, match_id: int) -> Match | None:
    stmt = (
        select(Match)
        .where(Match.id == match_id)
        .options(
            joinedload(Match.team),
            selectinload(Match.participations).joinedload(MatchParticipation.player),
        )
    )
    return db.scalar(stmt)


def get_sorted_participations(match: Match) -> list[MatchParticipation]:
    """Trie les participants d'un match par buts décroissants, passes décroissantes puis nom."""
    return sorted(
        match.participations,
        key=lambda p: (
            -p.goals,
            -(p.assists if p.assists is not None else -1),
            p.player.display_name.lower(),
        ),
    )


def get_players_for_match_form(
    db: Session,
    preferred_team_id: int | None = None,
    existing_match: Match | None = None,
    allowed_team_ids: set[int] | None = None,
) -> list[dict]:
    """
    Prépare la liste ordonnée des joueurs pour la feuille de match :
    1. Membres de l'équipe sélectionnée en tête
    2. Autres joueurs autorisés du groupe
    3. Joueurs archivés uniquement s'ils figuraient déjà sur la feuille modifiée
    """
    existing_ids = {p.player_id for p in existing_match.participations} if existing_match else set()

    stmt = (
        select(Player)
        .options(selectinload(Player.team_memberships))
        .order_by(Player.display_name.asc())
    )
    all_players = list(db.scalars(stmt).all())

    entries: list[dict] = []
    for player in all_players:
        if not player.is_active and player.id not in existing_ids:
            continue
        team_ids = {tm.team_id for tm in player.team_memberships}
        if (
            allowed_team_ids is not None
            and player.id not in existing_ids
            and not (team_ids & allowed_team_ids)
        ):
            continue

        is_team_member = preferred_team_id in team_ids if preferred_team_id else False
        entries.append(
            {
                "player": player,
                "team_ids": list(team_ids),
                "is_team_member": is_team_member,
            }
        )

    entries.sort(key=lambda item: (not item["is_team_member"], item["player"].display_name.lower()))
    return entries


def parse_non_negative_int(raw_value: str, field_label: str) -> int:
    clean = raw_value.strip()
    if clean == "":
        raise ValueError(f"Le champ '{field_label}' est obligatoire.")
    try:
        val = int(clean)
    except ValueError as exc:
        raise ValueError(f"Le champ '{field_label}' doit être un nombre entier.") from exc
    if val < 0:
        raise ValueError(f"Le champ '{field_label}' ne peut pas être négatif.")
    return val


def validate_and_build_participations(
    db: Session,
    *,
    team_score: int,
    participations_input: list[dict],
) -> list[MatchParticipation]:
    """
    Valide la cohérence de la feuille de match et construit les entités MatchParticipation.
    """
    total_goals = 0
    total_assists = 0
    built: list[MatchParticipation] = []
    seen_player_ids: set[int] = set()

    for item in participations_input:
        player_id = item["player_id"]
        if player_id in seen_player_ids:
            continue
        seen_player_ids.add(player_id)

        player = db.scalar(select(Player).where(Player.id == player_id))
        if not player:
            raise ValueError("Un des joueurs sélectionnés est introuvable.")

        goals = item["goals"]
        assists = item["assists"]

        if goals < 0:
            raise ValueError(f"Le nombre de buts de {player.display_name} ne peut pas être négatif.")
        if assists is not None and assists < 0:
            raise ValueError(f"Le nombre de passes de {player.display_name} ne peut pas être négatif.")

        total_goals += goals
        if assists is not None:
            total_assists += assists

        built.append(
            MatchParticipation(
                player_id=player.id,
                goals=goals,
                assists=assists,
            )
        )

    if total_goals > team_score:
        raise ValueError(
            f"Incohérence détectée : le total des buts attribués ({total_goals}) dépasse le score de l'équipe ({team_score})."
        )

    if total_assists > team_score:
        raise ValueError(
            f"Incohérence détectée : le total des passes décisives ({total_assists}) dépasse le score de l'équipe ({team_score})."
        )

    return built


def create_match(
    db: Session,
    *,
    team_id: int,
    opponent_name: str,
    match_date: date,
    team_score: int,
    opponent_score: int,
    location: str | None = None,
    notes: str | None = None,
    participations_input: list[dict],
) -> Match:
    team = db.scalar(select(Team).where(Team.id == team_id))
    if not team:
        raise ValueError("L'équipe sélectionnée est introuvable.")

    clean_opponent = opponent_name.strip()
    if not clean_opponent:
        raise ValueError("Le nom de l'équipe adverse est obligatoire.")

    participations = validate_and_build_participations(
        db,
        team_score=team_score,
        participations_input=participations_input,
    )

    match = Match(
        team_id=team.id,
        opponent_name=clean_opponent,
        match_date=match_date,
        team_score=team_score,
        opponent_score=opponent_score,
        result=compute_match_result(team_score, opponent_score),
        location=(location or "").strip() or None,
        notes=(notes or "").strip() or None,
        participations=participations,
    )
    db.add(match)
    db.commit()
    db.refresh(match)
    return match


def update_match(
    db: Session,
    match: Match,
    *,
    team_id: int,
    opponent_name: str,
    match_date: date,
    team_score: int,
    opponent_score: int,
    location: str | None = None,
    notes: str | None = None,
    participations_input: list[dict],
) -> Match:
    team = db.scalar(select(Team).where(Team.id == team_id))
    if not team:
        raise ValueError("L'équipe sélectionnée est introuvable.")

    clean_opponent = opponent_name.strip()
    if not clean_opponent:
        raise ValueError("Le nom de l'équipe adverse est obligatoire.")

    participations = validate_and_build_participations(
        db,
        team_score=team_score,
        participations_input=participations_input,
    )

    match.team_id = team.id
    match.opponent_name = clean_opponent
    match.match_date = match_date
    match.team_score = team_score
    match.opponent_score = opponent_score
    match.result = compute_match_result(team_score, opponent_score)
    match.location = (location or "").strip() or None
    match.notes = (notes or "").strip() or None

    match.participations.clear()
    db.flush()
    match.participations.extend(participations)

    db.commit()
    db.refresh(match)
    return match


def delete_match(db: Session, match: Match) -> None:
    db.delete(match)
    db.commit()