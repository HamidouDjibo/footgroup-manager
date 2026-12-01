from datetime import date, datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.player import Player
    from app.models.team import Team
    from app.models.user import User

TRANSACTION_TYPES = [
    ("INCOME", "Entrée (Cotisation / Apport)"),
    ("EXPENSE", "Sortie (Dépense)"),
]

INCOME_CATEGORIES = [
    ("COTISATION", "Cotisation"),
    ("APPORT", "Apport ponctuel"),
    ("AUTRE_ENTREE", "Autre entrée"),
]

EXPENSE_CATEGORIES = [
    ("TERRAIN", "Location de terrain"),
    ("EQUIPEMENT", "Équipement (ballons, chasubles...)"),
    ("LOGISTIQUE", "Eau / Pharmacie / Logistique"),
    ("AUTRE_DEPENSE", "Autre dépense"),
]

ALL_CATEGORIES = INCOME_CATEGORIES + EXPENSE_CATEGORIES
TYPE_LABELS = dict(TRANSACTION_TYPES)
CATEGORY_LABELS = dict(ALL_CATEGORIES)


class CashTransaction(Base):
    __tablename__ = "cash_transactions"
    __table_args__ = (
        CheckConstraint("amount_fcfa > 0", name="ck_cash_transaction_amount_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    team_id: Mapped[int] = mapped_column(
        ForeignKey("teams.id", name="fk_cash_transactions_team_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    type: Mapped[str] = mapped_column(String(15), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    amount_fcfa: Mapped[int] = mapped_column(Integer, nullable=False)
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    player_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    team: Mapped["Team"] = relationship(back_populates="cash_transactions")
    player: Mapped["Player | None"] = relationship(back_populates="cash_transactions")
    creator: Mapped["User | None"] = relationship()

    @property
    def is_income(self) -> bool:
        return self.type == "INCOME"

    @property
    def type_label(self) -> str:
        return "Entrée" if self.is_income else "Dépense"

    @property
    def category_label(self) -> str:
        return CATEGORY_LABELS.get(self.category, self.category)