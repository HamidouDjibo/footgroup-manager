import getpass
import sys

from app.database import SessionLocal
from app.models.user import User
from app.services.auth_service import get_user_by_username, hash_password


def main() -> None:
    print("=== Création / Mise à jour du compte Gestionnaire ===")
    username = input("Identifiant (ex. admin) : ").strip()
    if not username:
        print("Erreur : l'identifiant ne peut pas être vide.")
        sys.exit(1)

    full_name = input("Nom complet affiché (optionnel, ex. Hamidou) : ").strip() or None

    password = getpass.getpass("Mot de passe (minimum 6 caractères) : ")
    if len(password) < 6:
        print("Erreur : le mot de passe doit contenir au moins 6 caractères.")
        sys.exit(1)

    confirm = getpass.getpass("Confirmez le mot de passe : ")
    if password != confirm:
        print("Erreur : les mots de passe ne correspondent pas.")
        sys.exit(1)

    db = SessionLocal()
    try:
        existing_user = get_user_by_username(db, username)
        if existing_user:
            existing_user.password_hash = hash_password(password)
            existing_user.full_name = full_name or existing_user.full_name
            existing_user.role = "admin"
            existing_user.is_active = True
            db.commit()
            print(f"Compte '{username}' mis à jour avec succès (rôle : Gestionnaire).")
        else:
            new_admin = User(
                username=username,
                full_name=full_name,
                password_hash=hash_password(password),
                role="admin",
                is_active=True,
            )
            db.add(new_admin)
            db.commit()
            print(f"Compte '{username}' créé avec succès (rôle : Gestionnaire).")
    finally:
        db.close()


if __name__ == "__main__":
    main()
