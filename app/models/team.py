from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.finance import CashTransaction
    from app.models.match import Match
    from app.models.player import Player

TEAM_COLORS = [
    ("success", "Vert"),
    ("primary", "Bleu"),
    ("danger", "Rouge"),
    ("warning", "Jaune / Or"),
    ("dark", "Noir"),
    ("info", "Cyan"),
]

TEAM_COLOR_LABELS = dict(TEAM_COLORS)


class Team(Base):
    __tablename__ = "teams"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    color: Mapped[str] = mapped_column(String(20), default="success", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    members: Mapped[list["TeamMember"]] = relationship(
        back_populates="team",
        cascade="all, delete-orphan",
    )
    matches: Mapped[list["Match"]] = relationship(
        back_populates="team",
    )
    cash_transactions: Mapped[list["CashTransaction"]] = relationship(
        back_populates="team",
    )

    @property
    def color_label(self) -> str:
        return TEAM_COLOR_LABELS.get(self.color, "Vert")

    @property
    def badge_classes(self) -> str:
        if self.color in ("warning", "info"):
            return f"bg-{self.color} text-dark"
        return f"bg-{self.color} text-white"


class TeamMember(Base):
    __tablename__ = "team_members"

    team_id: Mapped[int] = mapped_column(
        ForeignKey("teams.id", ondelete="CASCADE"),
        primary_key=True,
    )
    player_id: Mapped[int] = mapped_column(
        ForeignKey("players.id", ondelete="CASCADE"),
        primary_key=True,
    )
    is_captain: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    team: Mapped["Team"] = relationship(back_populates="members")
    player: Mapped["Player"] = relationship(back_populates="team_memberships")