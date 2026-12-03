from datetime import date, datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import Date, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.match import Match
    from app.models.player import Player
    from app.models.team import Team

DAYS_FR = [
    "Lundi",
    "Mardi",
    "Mercredi",
    "Jeudi",
    "Vendredi",
    "Samedi",
    "Dimanche",
]

AVAILABILITY_STATUSES = [
    ("PLAYING", "Présent (Joueur)"),
    ("SPECTATOR", "Spectateur / Supporter"),
    ("ABSENT", "Absent"),
]

AVAILABILITY_LABELS = dict(AVAILABILITY_STATUSES)


class UpcomingMatch(Base):
    __tablename__ = "upcoming_matches"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    team_id: Mapped[int] = mapped_column(
        ForeignKey("teams.id", name="fk_upcoming_matches_team_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    opponent_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    match_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    match_time: Mapped[str | None] = mapped_column(String(10), nullable=True)
    location: Mapped[str | None] = mapped_column(String(150), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # SCHEDULED | COMPLETED | CANCELLED
    status: Mapped[str] = mapped_column(
        String(20),
        default="SCHEDULED",
        nullable=False,
        index=True,
    )
    converted_match_id: Mapped[int | None] = mapped_column(
        ForeignKey("matches.id", name="fk_upcoming_matches_converted_match_id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", name="fk_upcoming_matches_created_by", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    team: Mapped["Team"] = relationship("Team", lazy="joined")
    converted_match: Mapped["Match | None"] = relationship("Match")
    availabilities: Mapped[list["UpcomingMatchAvailability"]] = relationship(
        back_populates="upcoming_match",
        cascade="all, delete-orphan",
    )

    @property
    def day_name_fr(self) -> str:
        return DAYS_FR[self.match_date.weekday()]

    @property
    def formatted_date_fr(self) -> str:
        return f"{self.day_name_fr} {self.match_date.strftime('%d/%m/%Y')}"

    @property
    def display_title(self) -> str:
        if self.opponent_name and self.opponent_name.strip():
            return f"{self.team.name} vs {self.opponent_name.strip()}"
        return f"{self.team.name} — Match programmé"

    @property
    def is_scheduled(self) -> bool:
        return self.status == "SCHEDULED"


class UpcomingMatchAvailability(Base):
    __tablename__ = "upcoming_match_availabilities"
    __table_args__ = (
        UniqueConstraint(
            "upcoming_match_id",
            "player_id",
            name="uq_upcoming_match_availability_match_player",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    upcoming_match_id: Mapped[int] = mapped_column(
        ForeignKey(
            "upcoming_matches.id",
            name="fk_upcoming_avail_match_id",
            ondelete="CASCADE",
        ),
        nullable=False,
        index=True,
    )
    player_id: Mapped[int] = mapped_column(
        ForeignKey(
            "players.id",
            name="fk_upcoming_avail_player_id",
            ondelete="CASCADE",
        ),
        nullable=False,
        index=True,
    )
    # PLAYING | SPECTATOR | ABSENT
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    note: Mapped[str | None] = mapped_column(String(160), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    upcoming_match: Mapped["UpcomingMatch"] = relationship(back_populates="availabilities")
    player: Mapped["Player"] = relationship("Player", lazy="joined")

    @property
    def status_label(self) -> str:
        return AVAILABILITY_LABELS.get(self.status, self.status)