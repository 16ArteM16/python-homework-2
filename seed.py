"""Idempotent demo data initialization."""

from app.database import SessionLocal, TaskType, User, create_database
from app.repositories import task_by_name, user_by_name
from app.security import hash_password


def seed():
    """Create missing tables, accounts and task definitions."""
    create_database()
    with SessionLocal.begin() as db:
        for name, password in (("student", "student123"), ("teacher", "teacher123")):
            if not user_by_name(db, name):
                db.add(User(username=name, password_hash=hash_password(password)))
        for name, description in (
            ("busy", "Вычисления в течение заданного времени"),
            ("pi", "Оценка числа π методом Монте-Карло"),
        ):
            if not task_by_name(db, name):
                db.add(TaskType(name=name, description=description))


if __name__ == "__main__":
    seed()
