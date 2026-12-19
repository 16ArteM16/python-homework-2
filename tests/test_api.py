"""API and worker behavior without external Redis."""

import importlib
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select


@pytest.fixture
def service(tmp_path, monkeypatch):
    """Prepare isolated SQLite state and replace Celery dispatch."""
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'app.db').as_posix()}")
    monkeypatch.setenv("RESULT_DIR", str(tmp_path / "results"))
    import app.database as database
    import app.repositories as repositories
    import app.worker as worker
    import app.main as main
    import seed

    for module in (database, repositories, worker, main, seed):
        importlib.reload(module)
    seed.seed()
    submissions = []
    monkeypatch.setattr(
        main.execute_run, "delay", lambda run_id: submissions.append(run_id)
    )
    return TestClient(main.app), database, worker, submissions


def login(client, username="student", password="student123"):
    """Issue a bearer authorization header."""
    response = client.post(
        "/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_authentication_and_expiry(service):
    """Reject wrong, missing, invalid and expired credentials."""
    client, database, _, _ = service
    assert (
        client.post(
            "/auth/login", json={"username": "student", "password": "wrong"}
        ).status_code
        == 401
    )
    assert client.get("/tasks").status_code == 401
    assert (
        client.get("/tasks", headers={"Authorization": "Bearer false"}).status_code
        == 401
    )
    headers = login(client)
    assert client.get("/tasks", headers=headers).status_code == 200
    with database.SessionLocal.begin() as db:
        db.scalar(select(database.Token)).expires_at = datetime.now(
            timezone.utc
        ) - timedelta(seconds=1)
    assert client.get("/tasks", headers=headers).status_code == 401


def test_submit_and_ownership(service):
    """Queue both tasks and restrict runs, results and files by owner."""
    client, database, worker, submissions = service
    student = login(client)
    teacher = login(client, "teacher", "teacher123")
    assert len(client.get("/tasks", headers=student).json()) == 2
    assert client.get("/tasks/pi", headers=student).status_code == 200
    assert (
        client.post(
            "/runs",
            headers=student,
            json={"task_type": "pi", "parameters": {"seconds": 1}},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/runs",
            headers=student,
            json={"task_type": "busy", "parameters": {"seconds": 1, "unused": 7}},
        ).status_code
        == 422
    )
    first = client.post(
        "/runs",
        headers=student,
        json={"task_type": "busy", "parameters": {"seconds": 1}},
    )
    second = client.post(
        "/runs", headers=student, json={"task_type": "pi", "parameters": {"seconds": 5}}
    )
    assert first.status_code == second.status_code == 202
    ids = [first.json()["id"], second.json()["id"]]
    assert submissions == ids
    assert [r["status"] for r in client.get("/runs", headers=student).json()] == [
        "pending",
        "pending",
    ]
    for run_id in ids:
        for suffix in ("", "/result", "/file"):
            assert (
                client.get(f"/runs/{run_id}{suffix}", headers=teacher).status_code
                == 404
            )
    assert client.get("/runs", headers=teacher).json() == []
    assert client.get(f"/runs/{ids[0]}/result", headers=student).status_code == 409
    worker.execute_run(ids[0])
    assert (
        client.get(f"/runs/{ids[0]}", headers=student).json()["status"] == "completed"
    )
    assert client.get(f"/runs/{ids[0]}/result", headers=student).status_code == 200
    assert client.get(f"/runs/{ids[0]}/file", headers=student).status_code == 200
    with database.SessionLocal() as db:
        assert (
            db.scalar(select(database.Result).where(database.Result.run_id == ids[0]))
            is not None
        )


def test_worker_failure(service, monkeypatch):
    """Record computation failures in durable run state."""
    client, _, worker, _ = service
    headers = login(client)
    run_id = client.post(
        "/runs",
        headers=headers,
        json={"task_type": "busy", "parameters": {"seconds": 1}},
    ).json()["id"]
    monkeypatch.setattr(worker, "compute_busy", lambda **kwargs: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        worker.execute_run(run_id)
    result = client.get(f"/runs/{run_id}", headers=headers).json()
    assert result["status"] == "failed" and "ZeroDivisionError" in result["error"]


def test_pi_duration_and_result(service):
    """The Monte Carlo task must run for at least five seconds."""
    import time

    client, database, worker, _ = service
    headers = login(client)
    response = client.post(
        "/runs",
        headers=headers,
        json={"task_type": "pi", "parameters": {"seconds": 5, "batch_size": 10000}},
    )
    assert response.status_code == 202
    run_id = response.json()["id"]
    start = time.monotonic()
    worker.execute_run(run_id)
    elapsed = time.monotonic() - start
    assert elapsed >= 5
    payload = client.get(f"/runs/{run_id}/result", headers=headers).json()
    assert payload["elapsed_seconds"] >= 5
    assert payload["points"] >= 10000
    assert 0 < payload["pi"] < 4
    assert abs(payload["pi"] - 3.141592653589793) == pytest.approx(
        payload["absolute_error"]
    )
    assert client.get(f"/runs/{run_id}/file", headers=headers).json() == payload
    with database.SessionLocal() as db:
        assert db.scalar(
            select(database.Result).where(database.Result.run_id == run_id)
        )


def test_seed_idempotence_and_password_hash(service):
    """Repeat initial data creation without duplicating accounts or tasks."""
    _, database, _, _ = service
    import seed

    seed.seed()
    with database.SessionLocal() as db:
        users = db.scalars(select(database.User)).all()
        tasks = db.scalars(select(database.TaskType)).all()
    assert len(users) == len(tasks) == 2
    assert all("$" in user.password_hash for user in users)
    from app.security import verify_password

    passwords = {"student": "student123", "teacher": "teacher123"}
    for user in users:
        assert verify_password(passwords[user.username], user.password_hash)
        assert not verify_password("wrong-password", user.password_hash)


def test_client_displays_failed_run_error(monkeypatch, capsys):
    """Show the server's error description beside a failed run status."""
    from types import SimpleNamespace

    import client

    answers = iter(["1", "student", "student123", "3", "busy", "1", "4", "0"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))

    def fake_request(method, path, token=None, **kwargs):
        """Return login, submission and failed status responses."""
        payloads = {
            "/auth/login": {"access_token": "demo-token"},
            "/runs": {"id": 7},
            "/runs/7": {"status": "failed", "error": "Ошибка вычисления"},
        }
        return SimpleNamespace(json=lambda: payloads[path])

    monkeypatch.setattr(client, "request", fake_request)
    client.main()
    output = capsys.readouterr().out
    assert "failed" in output
    assert "Ошибка вычисления" in output
