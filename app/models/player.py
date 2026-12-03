from datetime import date, datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.finance import CashTransaction
    from app.models.match import MatchParticipation
    from app.models.team import Team, TeamMember

POSITIONS = [
    ("GK", "Gardien"),
    ("DEF", "Défenseur"),
    ("MID", "Milieu"),
    ("FWD", "Attaquant"),
    ("UTIL", "Polyvalent"),
]

STRONG_FEET = [
    ("RIGHT", "Droit"),
    ("LEFT", "Gauche"),
    ("BOTH", "Les deux (Ambidextre)"),
]

POSITION_LABELS = dict(POSITIONS)
FOOT_LABELS = dict(STRONG_FEET)


class Player(Base):
    __tablename__ = "players"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    first_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    last_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    birth_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    position: Mapped[str | None] = mapped_column(String(20), nullable=True)
    strong_foot: Mapped[str | None] = mapped_column(String(20), nullable=True)
    jersey_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    photo_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    team_memberships: Mapped[list["TeamMember"]] = relationship(
        back_populates="player",
        cascade="all, delete-orphan",
    )
    match_participations: Mapped[list["MatchParticipation"]] = relationship(
        back_populates="player",
    )
    cash_transactions: Mapped[list["CashTransaction"]] = relationship(
        back_populates="player",
    )

    @property
    def teams(self) -> list["Team"]:
        return [tm.team for tm in self.team_memberships if tm.team is not None]

    def belongs_to_any_team(self, team_ids: set[int] | None) -> bool:
        if team_ids is None:
            return True
        if not team_ids:
            return False
        return any(tm.team_id in team_ids for tm in self.team_memberships)

    @property
    def full_identity(self) -> str:
        """Retourne le nom complet s'il est renseigné, sinon le nom affiché."""
        parts = [p for p in (self.first_name, self.last_name) if p]
        return " ".join(parts) if parts else self.display_name

    @property
    def initials(self) -> str:
        words = self.display_name.strip().split()
        if len(words) >= 2:
            return (words[0][0] + words[1][0]).upper()
        return self.display_name[:2].upper()

    @property
    def position_label(self) -> str:
        if not self.position:
            return "Non précisé"
        return POSITION_LABELS.get(self.position, self.position)

    @property
    def strong_foot_label(self) -> str:
        if not self.strong_foot:
            return "Non précisé"
        return FOOT_LABELS.get(self.strong_foot, self.strong_foot)

    @property
    def age(self) -> int | None:
        if not self.birth_date:
            return None
        today = date.today()
        return (
            today.year
            - self.birth_date.year
            - ((today.month, today.day) < (self.birth_date.month, self.birth_date.day))
        )

    @property
    def photo_url(self) -> str | None:
        if not self.photo_path:
            return None
        return f"/static/uploads/players/{self.photo_path}"