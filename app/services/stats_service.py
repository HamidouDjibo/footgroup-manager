from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, joinedload

from app.models.match import Match, MatchParticipation
from app.models.player import Player


def get_player_stats(db: Session, player_id: int) -> dict:
    """Calcule les statistiques individuelles complètes d'un joueur."""
    stmt = (
        select(MatchParticipation)
        .where(MatchParticipation.player_id == player_id)
        .options(joinedload(MatchParticipation.match).joinedload(Match.team))
    )
    participations = list(db.scalars(stmt).all())
    participations.sort(
        key=lambda p: (p.match.match_date, p.match.id),
        reverse=True,
    )

    matches_played = len(participations)
    goals = sum(p.goals for p in participations)
    known_assists = [p.assists for p in participations if p.assists is not None]
    assists = sum(known_assists)
    wins = sum(1 for p in participations if p.match.result == "WIN")
    draws = sum(1 for p in participations if p.match.result == "DRAW")
    losses = sum(1 for p in participations if p.match.result == "LOSS")

    goals_per_match = round(goals / matches_played, 2) if matches_played > 0 else 0.0

    return {
        "matches_played": matches_played,
        "goals": goals,
        "assists": assists,
        "has_known_assists": len(known_assists) > 0,
        "decisive_actions": goals + assists,
        "goals_per_match": goals_per_match,
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "recent_participations": participations[:10],
    }


def get_team_stats(db: Session, team_id: int) -> dict:
    """Calcule le bilan collectif et les derniers résultats d'une équipe."""
    stmt = (
        select(Match)
        .where(Match.team_id == team_id)
        .order_by(Match.match_date.desc(), Match.id.desc())
    )
    matches = list(db.scalars(stmt).all())

    played = len(matches)
    wins = sum(1 for m in matches if m.result == "WIN")
    draws = sum(1 for m in matches if m.result == "DRAW")
    losses = sum(1 for m in matches if m.result == "LOSS")
    goals_for = sum(m.team_score for m in matches)
    goals_against = sum(m.opponent_score for m in matches)
    goal_diff = goals_for - goals_against
    win_rate = round((wins / played) * 100) if played > 0 else 0

    return {
        "matches_played": played,
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "goals_for": goals_for,
        "goals_against": goals_against,
        "goal_diff": goal_diff,
        "win_rate": win_rate,
        "recent_matches": matches[:10],
    }


def get_global_match_summary(db: Session) -> dict:
    """Synthèse globale des rencontres enregistrées."""
    matches = list(db.scalars(select(Match)).all())
    return {
        "total": len(matches),
        "wins": sum(1 for m in matches if m.result == "WIN"),
        "draws": sum(1 for m in matches if m.result == "DRAW"),
        "losses": sum(1 for m in matches if m.result == "LOSS"),
        "goals_for": sum(m.team_score for m in matches),
    }


def get_player_leaderboard(db: Session, limit: int = 10) -> list[dict]:
    """Classement des joueurs par buts puis passes décisives."""
    stmt = (
        select(
            Player,
            func.count(MatchParticipation.id).label("matches_played"),
            func.coalesce(func.sum(MatchParticipation.goals), 0).label("goals"),
            func.coalesce(func.sum(MatchParticipation.assists), 0).label("assists"),
            func.count(
                case((MatchParticipation.assists.is_not(None), 1))
            ).label("known_assists_count"),
        )
        .join(MatchParticipation, MatchParticipation.player_id == Player.id)
        .group_by(Player.id)
        .order_by(
            func.coalesce(func.sum(MatchParticipation.goals), 0).desc(),
            func.coalesce(func.sum(MatchParticipation.assists), 0).desc(),
            func.count(MatchParticipation.id).desc(),
            Player.display_name.asc(),
        )
        .limit(limit)
    )

    rows = db.execute(stmt).all()
    leaderboard: list[dict] = []
    for player, matches_played, goals, assists, known_assists_count in rows:
        leaderboard.append(
            {
                "player": player,
                "matches_played": int(matches_played),
                "goals": int(goals),
                "assists": int(assists),
                "has_known_assists": int(known_assists_count) > 0,
            }
        )
    return leaderboard