"""User lookup shared by the auth routes."""
from sqlalchemy.orm import Session

from sports_passport.models.user import User


def _ids_matching(db: Session, email: str) -> list[int]:
    # Compared in Python: SQLite's lower() folds ASCII only, so it would miss
    # "Élan@" against "élan@". The users table is family-sized.
    wanted = email.lower()
    return [uid for uid, stored in db.query(User.id, User.email) if stored.lower() == wanted]


def find_user_by_email(db: Session, email: str) -> User | None:
    """The account for an address, ignoring case.

    An exact match wins. Accounts created before addresses were lowercased can
    differ only by case; those are reachable by their exact spelling alone,
    since guessing between them could hand one person the other's account.
    """
    exact = db.query(User).filter(User.email == email).first()
    if exact:
        return exact
    ids = _ids_matching(db, email)
    return db.get(User, ids[0]) if len(ids) == 1 else None


def email_is_registered(db: Session, email: str) -> bool:
    return bool(_ids_matching(db, email))
