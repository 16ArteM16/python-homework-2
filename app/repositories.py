"""Small database repository functions."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import Result, Run, TaskType, Token, User


def user_by_name(db: Session, username: str):
    """Find a user by login."""
    return db.scalar(select(User).where(User.username == username))


def user_by_token_hash(db: Session, token_hash: str):
    """Find a token and its owner."""
    return db.scalar(select(Token).where(Token.token_hash == token_hash))


def task_by_name(db: Session, name: str):
    """Find a supported task type."""
    return db.scalar(select(TaskType).where(TaskType.name == name))


def user_run(db: Session, user_id: int, run_id: int):
    """Return a run only to its owner."""
    return db.scalar(select(Run).where(Run.id == run_id, Run.user_id == user_id))


def user_runs(db: Session, user_id: int):
    """List the account's own runs."""
    return db.scalars(select(Run).where(Run.user_id == user_id).order_by(Run.id)).all()


def result_for_run(db: Session, run_id: int):
    """Find persisted output for a run."""
    return db.scalar(select(Result).where(Result.run_id == run_id))
