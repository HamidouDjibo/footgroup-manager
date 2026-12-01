from passlib.context import CryptContext
from sqlalchemy import func, select

from app.config import settings
from app.database import SessionLocal
from app.models.user import User

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def _hash_password(password: str) -> str:
    try:
        from app.services.auth_service import hash_password

        return hash_password(password)
    except ImportError:
        return pwd_context.hash(password)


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

        user_columns = {col.name for col in User.__table__.columns}
        user_kwargs: dict = {
            "username": username,
            "hashed_password": _hash_password(password),
        }

        if "full_name" in user_columns:
            user_kwargs["full_name"] = display_name
        if "role" in user_columns:
            user_kwargs["role"] = "admin"
        if "is_admin" in user_columns:
            user_kwargs["is_admin"] = True
        if "is_active" in user_columns:
            user_kwargs["is_active"] = True

        admin = User(**user_kwargs)
        db.add(admin)
        db.commit()
        print(f"[seed_admin] Compte administrateur '{username}' créé avec succès.")
    finally:
        db.close()


if __name__ == "__main__":
    ensure_initial_admin()