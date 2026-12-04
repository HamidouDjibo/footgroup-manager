from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.upcoming_match import UpcomingMatch, UpcomingMatchAvailability
from tests.conftest import as_user, post_with_csrf


def test_upcoming_anonymous_redirected(client):
    resp = client.get("/upcoming", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/login"


def test_upcoming_creation_and_team_isolation(client, db_session: Session, rbac_env):
    team_a, team_b = rbac_env["team_a"], rbac_env["team_b"]

    # Un joueur simple ne peut pas programmer de match
    with as_user(rbac_env["player_user_a"]):
        assert client.get("/upcoming/new").status_code == 403
        resp = post_with_csrf(
            client,
            "/upcoming/new",
            {"team_id": str(team_a.id), "match_date": "2026-12-10"},
        )
        assert resp.status_code == 403

    # Capitaine A programme un match pour Équipe A (adversaire optionnel vide)
    with as_user(rbac_env["captain_a"]):
        assert client.get("/upcoming/new").status_code == 200
        resp_ok = post_with_csrf(
            client,
            "/upcoming/new",
            {
                "team_id": str(team_a.id),
                "match_date": "2026-12-12",
                "match_time": "08:00",
                "location": "Terrain 2 Plateaux",
                "description": "Maillot vert obligatoire",
            },
        )
        assert resp_ok.status_code == 303

        # Capitaine A bloqué s'il tente de programmer pour Équipe B
        resp_forbidden = post_with_csrf(
            client,
            "/upcoming/new",
            {"team_id": str(team_b.id), "match_date": "2026-12-12"},
        )
        assert resp_forbidden.status_code == 403

    # Admin programme un match pour Équipe B
    with as_user(rbac_env["admin"]):
        resp_b = post_with_csrf(
            client,
            "/upcoming/new",
            {
                "team_id": str(team_b.id),
                "match_date": "2026-12-13",
                "opponent_name": "FC Riviera",
            },
        )
        assert resp_b.status_code == 303

    match_a = db_session.scalar(select(UpcomingMatch).where(UpcomingMatch.team_id == team_a.id))
    match_b = db_session.scalar(select(UpcomingMatch).where(UpcomingMatch.team_id == team_b.id))
    assert match_a is not None
    assert match_b is not None

    # Cloisonnement en lecture : Joueur A voit match A, bloqué (403) sur match B
    with as_user(rbac_env["player_user_a"]):
        assert client.get(f"/upcoming/{match_a.id}").status_code == 200
        assert client.get(f"/upcoming/{match_b.id}").status_code == 403


def test_player_rsvp_and_captain_pointage(client, db_session: Session, rbac_env):
    team_a = rbac_env["team_a"]
    player_a = rbac_env["player_a"]
    player_cap_a = rbac_env["player_cap_a"]

    upcoming = UpcomingMatch(
        team_id=team_a.id,
        match_date=date(2026, 12, 15),
        location="Terrain Cocody",
        status="SCHEDULED",
    )
    db_session.add(upcoming)
    db_session.commit()

    # 1. Joueur A répond "Spectateur / Supporter" avec un motif
    with as_user(rbac_env["player_user_a"]):
        resp = post_with_csrf(
            client,
            f"/upcoming/{upcoming.id}/availability",
            {
                "player_id": str(player_a.id),
                "status": "SPECTATOR",
                "note": "Blessé à la cheville, présent pour supporter",
            },
        )
        assert resp.status_code == 303

        # Joueur A ne peut pas modifier la présence du capitaine
        resp_other = post_with_csrf(
            client,
            f"/upcoming/{upcoming.id}/availability",
            {
                "player_id": str(player_cap_a.id),
                "status": "ABSENT",
            },
        )
        assert resp_other.status_code == 403

    avail_a = db_session.scalar(
        select(UpcomingMatchAvailability).where(
            UpcomingMatchAvailability.upcoming_match_id == upcoming.id,
            UpcomingMatchAvailability.player_id == player_a.id,
        )
    )
    assert avail_a is not None
    assert avail_a.status == "SPECTATOR"
    assert "cheville" in (avail_a.note or "")

    # 2. Capitaine A pointe les présences de l'effectif
    with as_user(rbac_env["captain_a"]):
        resp_cap = post_with_csrf(
            client,
            f"/upcoming/{upcoming.id}/availability",
            {
                "player_id": str(player_cap_a.id),
                "status": "PLAYING",
            },
        )
        assert resp_cap.status_code == 303

    avail_cap = db_session.scalar(
        select(UpcomingMatchAvailability).where(
            UpcomingMatchAvailability.upcoming_match_id == upcoming.id,
            UpcomingMatchAvailability.player_id == player_cap_a.id,
        )
    )
    assert avail_cap is not None
    assert avail_cap.status == "PLAYING"


def test_convert_upcoming_to_played_match(client, db_session: Session, rbac_env):
    team_a = rbac_env["team_a"]
    player_cap_a = rbac_env["player_cap_a"]
    player_a = rbac_env["player_a"]

    upcoming = UpcomingMatch(
        team_id=team_a.id,
        opponent_name="AS Plateau",
        match_date=date(2026, 12, 20),
        location="Stade Municipal",
        status="SCHEDULED",
    )
    db_session.add(upcoming)
    db_session.flush()

    # Capitaine A est PLAYING, Joueur A est SPECTATOR
    db_session.add_all(
        [
            UpcomingMatchAvailability(
                upcoming_match_id=upcoming.id,
                player_id=player_cap_a.id,
                status="PLAYING",
            ),
            UpcomingMatchAvailability(
                upcoming_match_id=upcoming.id,
                player_id=player_a.id,
                status="SPECTATOR",
            ),
        ]
    )
    db_session.commit()

    with as_user(rbac_env["captain_a"]):
        # Ouverture du formulaire pré-rempli
        form_resp = client.get(f"/matches/new?upcoming_id={upcoming.id}")
        assert form_resp.status_code == 200
        assert "AS Plateau" in form_resp.text

        # Enregistrement du match joué (le capitaine garde la liberté d'ajuster les joueurs)
        create_resp = post_with_csrf(
            client,
            "/matches/new",
            {
                "upcoming_id": str(upcoming.id),
                "team_id": str(team_a.id),
                "opponent_name": "AS Plateau",
                "match_date": "2026-12-20",
                "team_score": "2",
                "opponent_score": "1",
                "player_ids": [str(player_cap_a.id)],
                f"goals_{player_cap_a.id}": "1",
                f"assists_{player_cap_a.id}": "0",
            },
        )
        assert create_resp.status_code == 303

    db_session.refresh(upcoming)
    assert upcoming.status == "COMPLETED"
    assert upcoming.converted_match_id is not None

    # Une fois clôturé, impossible de modifier les disponibilités
    with as_user(rbac_env["player_user_a"]):
        locked_resp = post_with_csrf(
            client,
            f"/upcoming/{upcoming.id}/availability",
            {"player_id": str(player_a.id), "status": "PLAYING"},
        )
        assert locked_resp.status_code == 403
