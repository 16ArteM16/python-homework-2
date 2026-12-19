"""Authenticated task submission API."""

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.responses import FileResponse
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import Run, SessionLocal, TaskType, Token, User
from .repositories import (
    result_for_run,
    task_by_name,
    user_by_name,
    user_by_token_hash,
    user_run,
    user_runs,
)
from .schemas import (
    BusyInput,
    BusyResult,
    LoginInput,
    PiInput,
    PiResult,
    RunInput,
    RunOutput,
    TaskOutput,
    TokenOutput,
)
from .security import hash_token, verify_password
from .worker import execute_run

app = FastAPI(title="Python Homework 2")
SCHEMAS = {"busy": (BusyInput, BusyResult), "pi": (PiInput, PiResult)}


def get_db():
    """Yield one SQLAlchemy session per API request."""
    with SessionLocal() as db:
        yield db


def current_user(
    authorization: str | None = Header(default=None), db: Session = Depends(get_db)
):
    """Authenticate a bearer token and reject expired credentials."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Требуется Bearer-токен")
    token = user_by_token_hash(db, hash_token(authorization[7:]))
    if token is None or token.expires_at.replace(tzinfo=timezone.utc) <= datetime.now(
        timezone.utc
    ):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Недействительный или просроченный токен"
        )
    return token.user


def owned_run(run_id: int, user: User, db: Session):
    """Resolve an owned run or hide its existence."""
    run = user_run(db, user.id, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Запуск не найден")
    return run


@app.post("/auth/login", response_model=TokenOutput)
def login(data: LoginInput, db: Session = Depends(get_db)):
    """Exchange valid credentials for an expiring random token."""
    user = user_by_name(db, data.username)
    if user is None or not verify_password(data.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неверный логин или пароль")
    raw = secrets.token_urlsafe(32)
    expiry = datetime.now(timezone.utc) + timedelta(hours=8)
    db.add(Token(user_id=user.id, token_hash=hash_token(raw), expires_at=expiry))
    db.commit()
    return TokenOutput(access_token=raw, expires_at=expiry)


@app.get("/tasks", response_model=list[TaskOutput])
def list_tasks(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """List task types with their input and output JSON schemas."""
    return [
        TaskOutput(
            name=t.name,
            description=t.description,
            input_schema=SCHEMAS[t.name][0].model_json_schema(),
            result_schema=SCHEMAS[t.name][1].model_json_schema(),
        )
        for t in db.scalars(select(TaskType)).all()
    ]


@app.get("/tasks/{task_type}", response_model=TaskOutput)
def get_task(
    task_type: str, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    """Describe one task type."""
    task = task_by_name(db, task_type)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Тип задачи не найден")
    return TaskOutput(
        name=task.name,
        description=task.description,
        input_schema=SCHEMAS[task.name][0].model_json_schema(),
        result_schema=SCHEMAS[task.name][1].model_json_schema(),
    )


@app.post("/runs", response_model=RunOutput, status_code=202)
def create_run(
    data: RunInput, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    """Validate and enqueue a computation without blocking the request."""
    try:
        parameters = (
            SCHEMAS[data.task_type][0].model_validate(data.parameters).model_dump()
        )
    except ValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, exc.errors()) from exc
    task = task_by_name(db, data.task_type)
    run = Run(user_id=user.id, task_type_id=task.id, parameters=parameters)
    db.add(run)
    db.commit()
    db.refresh(run)
    try:
        execute_run.delay(run.id)
    except Exception as exc:
        run.status = "failed"
        run.error = f"Очередь недоступна: {type(exc).__name__}"
        db.commit()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, run.error) from exc
    return run


@app.get("/runs", response_model=list[RunOutput])
def list_runs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """List only the caller's runs."""
    return user_runs(db, user.id)


@app.get("/runs/{run_id}", response_model=RunOutput)
def get_run(
    run_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    """Get one owned run."""
    return owned_run(run_id, user, db)


@app.get("/runs/{run_id}/result")
def get_result(
    run_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    """Return JSON output for a completed owned run."""
    run = owned_run(run_id, user, db)
    result = result_for_run(db, run.id)
    if result is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Результат ещё не готов")
    return result.payload


@app.get("/runs/{run_id}/file")
def get_file(
    run_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    """Download JSON output for a completed owned run."""
    run = owned_run(run_id, user, db)
    result = result_for_run(db, run.id)
    if result is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Результат ещё не готов")
    return FileResponse(
        result.file_path, media_type="application/json", filename=f"run_{run_id}.json"
    )
