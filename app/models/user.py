from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime, timezone


from app.database import Base

if TYPE_CHECKING:
    from app.models.player import Player
    from app.models.team import Team

ROLE_ADMIN = "admin"
ROLE_CAPTAIN = "captain"
ROLE_PLAYER = "player"

VALID_ROLES = {ROLE_ADMIN, ROLE_CAPTAIN, ROLE_PLAYER}


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("player_id", name="uq_users_player_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), default=ROLE_ADMIN, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    player_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.id", name="fk_users_player_id", ondelete="SET NULL"),
        nullable=True,
    )
    managed_team_id: Mapped[int | None] = mapped_column(
        ForeignKey("teams.id", name="fk_users_managed_team_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    player: Mapped["Player | None"] = relationship(
        "Player",
        foreign_keys=[player_id],
        lazy="joined",
    )
    managed_team: Mapped["Team | None"] = relationship(
        "Team",
        foreign_keys=[managed_team_id],
        lazy="joined",
    )

    @property
    def display_name(self) -> str:
        if self.full_name and self.full_name.strip():
            return self.full_name.strip()
        if self.player is not None:
            return self.player.display_name
        return self.username

    @property
    def is_admin(self) -> bool:
        return self.role == ROLE_ADMIN

    @property
    def is_captain(self) -> bool:
        return self.role == ROLE_CAPTAIN

    @property
    def is_player(self) -> bool:
        return self.role == ROLE_PLAYER

    @property
    def role_label(self) -> str:
        if self.is_admin:
            return "Administrateur"
        if self.is_captain:
            if self.managed_team is not None:
                return f"Capitaine · {self.managed_team.name}"
            return "Capitaine"
        return "Joueur"

    @property
    def readable_team_ids(self) -> set[int] | None:
        """
        Retourne None pour l'administrateur (accès à toutes les équipes),
        ou l'ensemble des IDs d'équipes visibles par le capitaine / joueur.
        """
        if self.is_admin:
            return None

        team_ids: set[int] = set()
        if self.managed_team_id is not None:
            team_ids.add(self.managed_team_id)
        if self.player is not None:
            for team in self.player.teams:
                team_ids.add(team.id)
        return team_ids

    @property
    def writable_team_ids(self) -> set[int] | None:
        """
        Retourne None pour l'administrateur (écriture sur toutes les équipes),
        {managed_team_id} pour un capitaine, et un ensemble vide pour un joueur.
        """
        if self.is_admin:
            return None
        if self.is_captain and self.managed_team_id is not None:
            return {self.managed_team_id}
        return set()

    def can_read_team(self, team_id: int | None) -> bool:
        if self.is_admin:
            return True
        if team_id is None:
            return False
        allowed = self.readable_team_ids
        return allowed is not None and team_id in allowed

    def can_manage_team(self, team_id: int | None) -> bool:
        if self.is_admin:
            return True
        if team_id is None:
            return False
        return self.is_captain and self.managed_team_id == team_id