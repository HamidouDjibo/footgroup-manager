from sqlalchemy import func, select

from app.config import settings
from app.database import SessionLocal
from app.models.user import User
from app.security import hash_password


def ensure_initial_admin() -> None:
    username = settings.ADMIN_USERNAME.strip()
    password = settings.ADMIN_PASSWORD.strip()
    display_name = settings.ADMIN_DISPLAY_NAME.strip() or "Gestionnaire"

    if not username or not password:
        print("[seed_admin] ADMIN_USERNAME ou ADMIN_PASSWORD non défini : création ignorée.")
        return

    db = SessionLocal()
    try:
        existing_admin = db.scalar(
            select(User).where(func.lower(User.username) == username.lower())
        )
        if existing_admin:
            print(f"[seed_admin] L'utilisateur '{existing_admin.username}' existe déjà.")
            return

        total_users = db.scalar(select(func.count(User.id))) or 0
        if total_users > 0:
            print("[seed_admin] Des comptes existent déjà en base : création ignorée.")
            return

        admin = User(
            username=username,
            display_name=display_name,
            hashed_password=hash_password(password),
            role="admin",
            is_active=True,
        )
        db.add(admin)
        db.commit()
        print(f"[seed_admin] Compte administrateur '{username}' créé avec succès.")
    finally:
        db.close()


if __name__ == "__main__":
    ensure_initial_admin()