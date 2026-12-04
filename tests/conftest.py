import re
from contextlib import contextmanager
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.dependencies import get_current_user
from app.main import app
from app.models.finance import CashTransaction
from app.models.match import Match, MatchParticipation
from app.models.player import Player
from app.models.team import Team, TeamMember
from app.models.user import ROLE_ADMIN, ROLE_CAPTAIN, ROLE_PLAYER, User


@pytest.fixture()
def db_session():
    """Base SQLite en mémoire fraîche pour chaque test."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        bind=engine,
    )
    Base.metadata.create_all(bind=engine)

    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client(db_session: Session):
    """Client HTTP FastAPI branché sur la base de test (HTTPS activé pour les cookies de session)."""

    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app, base_url="https://testserver") as test_client:
        yield test_client
    app.dependency_overrides.clear()


@contextmanager
def as_user(user: User):
    """Simule la connexion d'un utilisateur spécifique le temps d'un bloc `with`."""
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        yield
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def post_with_csrf(client: TestClient, url: str, data: dict | None = None):
    """Récupère un jeton CSRF valide en session puis exécute la requête POST sans suivre les redirections."""
    token = None
    for probe_url in ("/", "/teams", "/login"):
        probe = client.get(probe_url, follow_redirects=True)
        match = re.search(r'name="csrf_token"\s+value="([^"]+)"', probe.text)
        if match:
            token = match.group(1)
            break

    assert token is not None, "Impossible d'extraire un jeton csrf_token depuis les formulaires HTML."
    payload = dict(data or {})
    payload["csrf_token"] = token
    return client.post(url, data=payload, follow_redirects=False)


@pytest.fixture()
def rbac_env(db_session: Session):
    """
    Jeu de données complet pour tester le cloisonnement :
    - Équipe Alpha : Capitaine Alpha + Joueur Alpha + Match A + Cotisation A
    - Équipe Beta  : Joueur Beta + Match B + Dépense B
    - Joueur Libre : sans équipe
    """
    team_a = Team(name="Équipe Alpha", color="success", description="Groupe A")
    team_b = Team(name="Équipe Beta", color="primary", description="Groupe B")
    db_session.add_all([team_a, team_b])
    db_session.flush()

    player_cap_a = Player(display_name="Capitaine Alpha", position="MID", is_active=True)
    player_a = Player(display_name="Joueur Alpha", position="FWD", is_active=True)
    player_b = Player(display_name="Joueur Beta", position="DEF", is_active=True)
    player_free = Player(display_name="Joueur Libre", position="GK", is_active=True)
    db_session.add_all([player_cap_a, player_a, player_b, player_free])
    db_session.flush()

    db_session.add_all(
        [
            TeamMember(team_id=team_a.id, player_id=player_cap_a.id, is_captain=True),
            TeamMember(team_id=team_a.id, player_id=player_a.id, is_captain=False),
            TeamMember(team_id=team_b.id, player_id=player_b.id, is_captain=False),
        ]
    )

    match_a = Match(
        team_id=team_a.id,
        opponent_name="Adversaire A",
        match_date=date(2026, 11, 15),
        team_score=3,
        opponent_score=1,
        result="WIN",
        participations=[MatchParticipation(player_id=player_a.id, goals=2, assists=1)],
    )
    match_b = Match(
        team_id=team_b.id,
        opponent_name="Adversaire B",
        match_date=date(2026, 11, 16),
        team_score=0,
        opponent_score=2,
        result="LOSS",
        participations=[MatchParticipation(player_id=player_b.id, goals=0, assists=0)],
    )
    db_session.add_all([match_a, match_b])
    db_session.flush()

    tx_a = CashTransaction(
        team_id=team_a.id,
        type="INCOME",
        category="COTISATION",
        amount_fcfa=5000,
        transaction_date=date(2026, 11, 15),
        player_id=player_a.id,
    )
    tx_b = CashTransaction(
        team_id=team_b.id,
        type="EXPENSE",
        category="TERRAIN",
        amount_fcfa=15000,
        transaction_date=date(2026, 11, 16),
    )
    db_session.add_all([tx_a, tx_b])
    db_session.flush()

    admin = User(
        username="admin",
        full_name="Administrateur",
        password_hash="hashed-test-password",
        role=ROLE_ADMIN,
        is_active=True,
    )
    captain_a = User(
        username="cap_alpha",
        full_name="Cap Alpha",
        password_hash="hashed-test-password",
        role=ROLE_CAPTAIN,
        is_active=True,
        player_id=player_cap_a.id,
        managed_team_id=team_a.id,
    )
    player_user_a = User(
        username="joueur_alpha",
        full_name="Joueur Alpha",
        password_hash="hashed-test-password",
        role=ROLE_PLAYER,
        is_active=True,
        player_id=player_a.id,
    )

    db_session.add_all([admin, captain_a, player_user_a])
    db_session.commit()

    db_session.refresh(admin)
    db_session.refresh(captain_a)
    db_session.refresh(player_user_a)

    return {
        "team_a": team_a,
        "team_b": team_b,
        "player_cap_a": player_cap_a,
        "player_a": player_a,
        "player_b": player_b,
        "player_free": player_free,
        "match_a": match_a,
        "match_b": match_b,
        "tx_a": tx_a,
        "tx_b": tx_b,
        "admin": admin,
        "captain_a": captain_a,
        "player_user_a": player_user_a,
    }
