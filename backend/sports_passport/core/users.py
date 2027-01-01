"""User lookup shared by the auth routes."""
from sqlalchemy import func
from sqlalchemy.orm import Session

from sports_passport.models.user import User


def find_user_by_email(db: Session, email: str) -> User | None:
    """The account for an address, ignoring case.

    An exact match wins. Accounts created before addresses were lowercased can
    differ only by case; those are reachable by their exact spelling alone,
    since guessing between them could hand one person the other's account.
    """
    exact = db.query(User).filter(User.email == email).first()
    if exact:
        return exact
    matches = db.query(User).filter(func.lower(User.email) == email.lower()).limit(2).all()
    return matches[0] if len(matches) == 1 else None


def email_is_registered(db: Session, email: str) -> bool:
    return (
        db.query(User.id).filter(func.lower(User.email) == email.lower()).first() is not None
    )
