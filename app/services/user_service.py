from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.player import Player
from app.models.team import Team
from app.models.user import (
    ROLE_ADMIN,
    ROLE_CAPTAIN,
    ROLE_PLAYER,
    VALID_ROLES,
    User,
)
from app.services.auth_service import hash_password


def list_users(db: Session) -> list[User]:
    stmt = select(User).order_by(User.is_active.desc(), User.role.asc(), User.username.asc())
    return list(db.scalars(stmt).unique().all())


def get_user(db: Session, user_id: int) -> User | None:
    return db.scalar(select(User).where(User.id == user_id))


def list_players_for_account_form(db: Session) -> list[Player]:
    stmt = select(Player).order_by(Player.is_active.desc(), Player.last_name.asc(), Player.first_name.asc())
    return list(db.scalars(stmt).unique().all())


def list_teams_for_account_form(db: Session) -> list[Team]:
    stmt = select(Team).order_by(Team.name.asc())
    return list(db.scalars(stmt).unique().all())


def _validate_and_normalize_user_data(
    db: Session,
    *,
    username: str,
    full_name: str | None,
    role: str,
    player_id: int | None,
    managed_team_id: int | None,
    password: str | None,
    existing_user: User | None = None,
) -> dict:
    clean_username = username.strip()
    if len(clean_username) < 3:
        raise ValueError("L'identifiant de connexion doit contenir au moins 3 caractères.")

    stmt_username = select(User).where(func.lower(User.username) == clean_username.lower())
    if existing_user is not None:
        stmt_username = stmt_username.where(User.id != existing_user.id)
    if db.scalar(stmt_username) is not None:
        raise ValueError(f"L'identifiant « {clean_username} » est déjà utilisé par un autre compte.")

    if role not in VALID_ROLES:
        raise ValueError("Rôle utilisateur invalide.")

    if existing_user is None:
        if not password or len(password.strip()) < 6:
            raise ValueError("Le mot de passe initial doit contenir au moins 6 caractères.")
    elif password and password.strip() and len(password.strip()) < 6:
        raise ValueError("Le nouveau mot de passe doit contenir au moins 6 caractères.")

    resolved_team_id: int | None = None
    if role == ROLE_CAPTAIN:
        if not managed_team_id:
            raise ValueError("Vous devez sélectionner l'équipe gérée pour un compte Capitaine.")
        team = db.get(Team, managed_team_id)
        if team is None:
            raise ValueError("L'équipe sélectionnée est introuvable.")
        resolved_team_id = team.id

    resolved_player_id: int | None = None
    if player_id:
        player = db.get(Player, player_id)
        if player is None:
            raise ValueError("La fiche joueur sélectionnée est introuvable.")
        stmt_player = select(User).where(User.player_id == player.id)
        if existing_user is not None:
            stmt_player = stmt_player.where(User.id != existing_user.id)
        if db.scalar(stmt_player) is not None:
            raise ValueError(
                f"Le joueur « {player.display_name} » est déjà rattaché à un autre compte utilisateur."
            )
        resolved_player_id = player.id

    clean_full_name = full_name.strip() if full_name and full_name.strip() else None

    return {
        "username": clean_username,
        "full_name": clean_full_name,
        "role": role,
        "player_id": resolved_player_id,
        "managed_team_id": resolved_team_id,
        "password": password.strip() if password and password.strip() else None,
    }


def create_user_account(
    db: Session,
    *,
    username: str,
    full_name: str | None,
    role: str,
    player_id: int | None,
    managed_team_id: int | None,
    password: str,
) -> User:
    data = _validate_and_normalize_user_data(
        db,
        username=username,
        full_name=full_name,
        role=role,
        player_id=player_id,
        managed_team_id=managed_team_id,
        password=password,
    )

    user = User(
        username=data["username"],
        full_name=data["full_name"],
        password_hash=hash_password(data["password"]),
        role=data["role"],
        player_id=data["player_id"],
        managed_team_id=data["managed_team_id"],
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def update_user_account(
    db: Session,
    user: User,
    *,
    username: str,
    full_name: str | None,
    role: str,
    player_id: int | None,
    managed_team_id: int | None,
    password: str | None,
    actor_user_id: int,
) -> User:
    if user.id == actor_user_id and role != ROLE_ADMIN:
        raise ValueError("Vous ne pouvez pas retirer le rôle Administrateur à votre propre compte.")

    data = _validate_and_normalize_user_data(
        db,
        username=username,
        full_name=full_name,
        role=role,
        player_id=player_id,
        managed_team_id=managed_team_id,
        password=password,
        existing_user=user,
    )

    user.username = data["username"]
    user.full_name = data["full_name"]
    user.role = data["role"]
    user.player_id = data["player_id"]
    user.managed_team_id = data["managed_team_id"]
    if data["password"]:
        user.password_hash = hash_password(data["password"])

    db.commit()
    db.refresh(user)
    return user


def toggle_user_active(db: Session, user: User, *, actor_user_id: int) -> User:
    if user.id == actor_user_id:
        raise ValueError("Vous ne pouvez pas désactiver votre propre compte.")
    user.is_active = not user.is_active
    db.commit()
    db.refresh(user)
    return user


def delete_user_account(db: Session, user: User, *, actor_user_id: int) -> None:
    if user.id == actor_user_id:
        raise ValueError("Vous ne pouvez pas supprimer votre propre compte.")
    db.delete(user)
    db.commit()