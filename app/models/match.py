from datetime import date, datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.player import Player
    from app.models.team import Team

RESULT_LABELS = {
    "WIN": "Victoire",
    "DRAW": "Nul",
    "LOSS": "Défaite",
}

RESULT_BADGES = {
    "WIN": "bg-success-subtle text-success border border-success-subtle",
    "DRAW": "bg-warning-subtle text-warning-emphasis border border-warning-subtle",
    "LOSS": "bg-danger-subtle text-danger border border-danger-subtle",
}


class Match(Base):
    __tablename__ = "matches"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    team_id: Mapped[int] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    opponent_name: Mapped[str] = mapped_column(String(100), nullable=False)
    match_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    team_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    opponent_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    result: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    location: Mapped[str | None] = mapped_column(String(120), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    team: Mapped["Team"] = relationship(back_populates="matches")
    participations: Mapped[list["MatchParticipation"]] = relationship(
        back_populates="match",
        cascade="all, delete-orphan",
    )

    @property
    def result_label(self) -> str:
        return RESULT_LABELS.get(self.result, self.result)

    @property
    def result_badge_classes(self) -> str:
        return RESULT_BADGES.get(self.result, "bg-secondary text-white")

    @property
    def assigned_goals(self) -> int:
        return sum(p.goals for p in self.participations)

    @property
    def unassigned_goals(self) -> int:
        return max(0, self.team_score - self.assigned_goals)


class MatchParticipation(Base):
    __tablename__ = "match_participations"
    __table_args__ = (
        UniqueConstraint("match_id", "player_id", name="uq_match_player"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    match_id: Mapped[int] = mapped_column(
        ForeignKey("matches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    player_id: Mapped[int] = mapped_column(
        ForeignKey("players.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    goals: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    assists: Mapped[int | None] = mapped_column(Integer, nullable=True)

    match: Mapped["Match"] = relationship(back_populates="participations")
    player: Mapped["Player"] = relationship(back_populates="match_participations")