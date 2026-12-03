import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.player import Player
from app.models.team import TeamMember
from tests.conftest import as_user, post_with_csrf


# ==============================================================================
# 1. UTILISATEURS NON AUTHENTIFIÉS
# ==============================================================================
@pytest.mark.parametrize(
    "protected_url",
    ["/", "/teams", "/players", "/matches", "/finance", "/users"],
)
def test_anonymous_users_redirected_to_login(client, protected_url):
    response = client.get(protected_url, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


# ==============================================================================
# 2. CLOISONNEMENT EN LECTURE (ADMIN vs CAPITAINE vs JOUEUR)
# ==============================================================================
def test_read_isolation_across_roles(client, rbac_env):
    team_a, team_b = rbac_env["team_a"], rbac_env["team_b"]
    player_a, player_b = rbac_env["player_a"], rbac_env["player_b"]
    match_a, match_b = rbac_env["match_a"], rbac_env["match_b"]

    # --- ADMIN : voit tout et accède à la gestion des comptes ---
    with as_user(rbac_env["admin"]):
        assert client.get("/users").status_code == 200
        assert client.get(f"/teams/{team_a.id}").status_code == 200
        assert client.get(f"/teams/{team_b.id}").status_code == 200
        assert client.get(f"/players/{player_b.id}").status_code == 200
        assert client.get(f"/matches/{match_b.id}").status_code == 200

        teams_html = client.get("/teams").text
        assert "Équipe Alpha" in teams_html
        assert "Équipe Beta" in teams_html

    # --- CAPITAINE A : voit uniquement Équipe A, bloqué (403) sur Équipe B & /users ---
    with as_user(rbac_env["captain_a"]):
        assert client.get("/users").status_code == 403
        assert client.get(f"/teams/{team_a.id}").status_code == 200
        assert client.get(f"/teams/{team_b.id}").status_code == 403
        assert client.get(f"/players/{player_a.id}").status_code == 200
        assert client.get(f"/players/{player_b.id}").status_code == 403
        assert client.get(f"/matches/{match_a.id}").status_code == 200
        assert client.get(f"/matches/{match_b.id}").status_code == 403
        assert client.get(f"/finance?team_id={team_b.id}").status_code == 403

        teams_html = client.get("/teams").text
        assert "Équipe Alpha" in teams_html
        assert "Équipe Beta" not in teams_html

    # --- JOUEUR A : voit uniquement Équipe A en lecture, bloqué (403) sur Équipe B & /users ---
    with as_user(rbac_env["player_user_a"]):
        assert client.get("/users").status_code == 403
        assert client.get(f"/teams/{team_a.id}").status_code == 200
        assert client.get(f"/teams/{team_b.id}").status_code == 403
        assert client.get(f"/players/{player_a.id}").status_code == 200
        assert client.get(f"/players/{player_b.id}").status_code == 403
        assert client.get(f"/matches/{match_a.id}").status_code == 200
        assert client.get(f"/matches/{match_b.id}").status_code == 403
        assert client.get(f"/finance?team_id={team_b.id}").status_code == 403


# ==============================================================================
# 3. ROUTES D'ÉQUIPES (/teams)
# ==============================================================================
def test_teams_write_permissions(client, rbac_env):
    team_a, team_b = rbac_env["team_a"], rbac_env["team_b"]
    player_free = rbac_env["player_free"]

    # Création d'équipe : Admin uniquement
    for denied_user in (rbac_env["captain_a"], rbac_env["player_user_a"]):
        with as_user(denied_user):
            assert client.get("/teams/new").status_code == 403
            resp = post_with_csrf(client, "/teams/new", {"name": "Équipe Pirate", "color": "danger"})
            assert resp.status_code == 403

    with as_user(rbac_env["admin"]):
        assert client.get("/teams/new").status_code == 200
        resp = post_with_csrf(client, "/teams/new", {"name": "Équipe Gamma", "color": "info"})
        assert resp.status_code == 303

    # Modification & gestion d'effectif : Admin + Capitaine de l'équipe concernée
    with as_user(rbac_env["captain_a"]):
        assert client.get(f"/teams/{team_a.id}/edit").status_code == 200
        assert client.get(f"/teams/{team_b.id}/edit").status_code == 403

        # Ajout d'un joueur libre dans son équipe -> OK (303)
        resp_add = post_with_csrf(
            client,
            f"/teams/{team_a.id}/members/add",
            {"player_id": str(player_free.id), "is_captain": ""},
        )
        assert resp_add.status_code == 303

        # Tentative d'ajout dans Équipe B -> Interdit (403)
        resp_add_b = post_with_csrf(
            client,
            f"/teams/{team_b.id}/members/add",
            {"player_id": str(player_free.id), "is_captain": ""},
        )
        assert resp_add_b.status_code == 403

        # Suppression d'équipe -> Interdit même pour un Capitaine (403)
        assert post_with_csrf(client, f"/teams/{team_a.id}/delete").status_code == 403

    # Joueur simple : aucune écriture sur son équipe
    with as_user(rbac_env["player_user_a"]):
        assert client.get(f"/teams/{team_a.id}/edit").status_code == 403
        assert (
            post_with_csrf(
                client,
                f"/teams/{team_a.id}/members/add",
                {"player_id": str(player_free.id)},
            ).status_code
            == 403
        )
        assert post_with_csrf(client, f"/teams/{team_a.id}/delete").status_code == 403


# ==============================================================================
# 4. ROUTES DE JOUEURS (/players)
# ==============================================================================
def test_players_write_permissions(client, db_session: Session, rbac_env):
    team_a = rbac_env["team_a"]
    player_a, player_b, player_free = (
        rbac_env["player_a"],
        rbac_env["player_b"],
        rbac_env["player_free"],
    )

    # Joueur simple : lecture seule stricte
    with as_user(rbac_env["player_user_a"]):
        assert client.get("/players/new").status_code == 403
        assert post_with_csrf(client, "/players/new", {"display_name": "Intrus"}).status_code == 403
        assert client.get(f"/players/{player_a.id}/edit").status_code == 403
        assert post_with_csrf(client, f"/players/{player_a.id}/toggle-active").status_code == 403
        assert post_with_csrf(client, f"/players/{player_a.id}/delete").status_code == 403

    # Capitaine A : crée un joueur (auto-rattaché à Équipe A), modifie Équipe A, bloqué sur Équipe B & delete
    with as_user(rbac_env["captain_a"]):
        assert client.get("/players/new").status_code == 200
        resp = post_with_csrf(
            client,
            "/players/new",
            {"display_name": "Recrue Alpha", "position": "DEF"},
        )
        assert resp.status_code == 303

        created_player = db_session.scalar(
            select(Player).where(Player.display_name == "Recrue Alpha")
        )
        assert created_player is not None
        membership = db_session.scalar(
            select(TeamMember).where(
                TeamMember.team_id == team_a.id,
                TeamMember.player_id == created_player.id,
            )
        )
        assert membership is not None, "Le joueur créé par un capitaine doit être rattaché à son équipe."

        assert client.get(f"/players/{player_a.id}/edit").status_code == 200
        assert client.get(f"/players/{player_b.id}/edit").status_code == 403
        assert post_with_csrf(client, f"/players/{player_free.id}/delete").status_code == 403

    # Admin : peut supprimer un joueur sans historique
    with as_user(rbac_env["admin"]):
        resp_del = post_with_csrf(client, f"/players/{player_free.id}/delete")
        assert resp_del.status_code == 303


# ==============================================================================
# 5. ROUTES DE MATCHS (/matches)
# ==============================================================================
def test_matches_write_permissions(client, rbac_env):
    team_a, team_b = rbac_env["team_a"], rbac_env["team_b"]
    match_a, match_b = rbac_env["match_a"], rbac_env["match_b"]

    # Joueur simple : interdit sur création / édition / suppression
    with as_user(rbac_env["player_user_a"]):
        assert client.get("/matches/new").status_code == 403
        assert (
            post_with_csrf(
                client,
                "/matches/new",
                {
                    "team_id": str(team_a.id),
                    "opponent_name": "FC Test",
                    "match_date": "2026-11-20",
                    "team_score": "1",
                    "opponent_score": "0",
                },
            ).status_code
            == 403
        )
        assert client.get(f"/matches/{match_a.id}/edit").status_code == 403
        assert post_with_csrf(client, f"/matches/{match_a.id}/delete").status_code == 403

    # Capitaine A : autorisé sur Équipe A, bloqué (403) s'il cible Équipe B
    with as_user(rbac_env["captain_a"]):
        assert client.get("/matches/new").status_code == 200
        assert client.get(f"/matches/{match_a.id}/edit").status_code == 200
        assert client.get(f"/matches/{match_b.id}/edit").status_code == 403

        resp_ok = post_with_csrf(
            client,
            "/matches/new",
            {
                "team_id": str(team_a.id),
                "opponent_name": "FC Victoire",
                "match_date": "2026-11-22",
                "team_score": "2",
                "opponent_score": "1",
            },
        )
        assert resp_ok.status_code == 303

        resp_forbidden = post_with_csrf(
            client,
            "/matches/new",
            {
                "team_id": str(team_b.id),
                "opponent_name": "FC Fraude",
                "match_date": "2026-11-22",
                "team_score": "2",
                "opponent_score": "1",
            },
        )
        assert resp_forbidden.status_code == 403
        assert post_with_csrf(client, f"/matches/{match_b.id}/delete").status_code == 403


# ==============================================================================
# 6. ROUTES DE CAISSE & COTISATIONS (/finance)
# ==============================================================================
def test_finance_write_permissions(client, rbac_env):
    team_a, team_b = rbac_env["team_a"], rbac_env["team_b"]
    player_a = rbac_env["player_a"]
    tx_a, tx_b = rbac_env["tx_a"], rbac_env["tx_b"]

    # Joueur simple : lecture seule sur sa caisse
    with as_user(rbac_env["player_user_a"]):
        assert client.get("/finance").status_code == 200
        assert client.get("/finance/new").status_code == 403
        assert (
            post_with_csrf(
                client,
                "/finance/new",
                {
                    "team_id": str(team_a.id),
                    "tx_type": "INCOME",
                    "category": "COTISATION",
                    "amount_fcfa": "2000",
                    "transaction_date": "2026-11-20",
                    "player_id": str(player_a.id),
                },
            ).status_code
            == 403
        )
        assert client.get(f"/finance/{tx_a.id}/edit").status_code == 403
        assert post_with_csrf(client, f"/finance/{tx_a.id}/delete").status_code == 403

    # Capitaine A : autorisé sur Équipe A, bloqué (403) sur Équipe B
    with as_user(rbac_env["captain_a"]):
        assert client.get("/finance/new").status_code == 200
        assert client.get(f"/finance/{tx_a.id}/edit").status_code == 200
        assert client.get(f"/finance/{tx_b.id}/edit").status_code == 403

        resp_ok = post_with_csrf(
            client,
            "/finance/new",
            {
                "team_id": str(team_a.id),
                "tx_type": "EXPENSE",
                "category": "TERRAIN",
                "amount_fcfa": "3000",
                "transaction_date": "2026-11-23",
                "comment": "Location terrain match",
            },
        )
        assert resp_ok.status_code == 303

        resp_forbidden = post_with_csrf(
            client,
            "/finance/new",
            {
                "team_id": str(team_b.id),
                "tx_type": "EXPENSE",
                "category": "TERRAIN",
                "amount_fcfa": "3000",
                "transaction_date": "2026-11-23",
            },
        )
        assert resp_forbidden.status_code == 403
        assert post_with_csrf(client, f"/finance/{tx_b.id}/delete").status_code == 403