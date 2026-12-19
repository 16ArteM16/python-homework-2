"""Optional integration tests against the running Compose stack."""

import builtins
import os
import time

import pytest
import requests


pytestmark = pytest.mark.skipif(
    os.getenv("HW2_LIVE") != "1", reason="Set HW2_LIVE=1 inside the API container"
)
BASE = "http://localhost:8000"


def bearer(username, password):
    """Log into the live API."""
    response = requests.post(
        BASE + "/auth/login",
        json={"username": username, "password": password},
        timeout=10,
    )
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_parallel_runs_and_owner_isolation():
    """Check real concurrent work, responsive API and private outputs."""
    student = bearer("student", "student123")
    teacher = bearer("teacher", "teacher123")
    start = time.monotonic()
    ids = []
    for kind, seconds in (("busy", 6), ("pi", 5)):
        response = requests.post(
            BASE + "/runs",
            headers=student,
            json={"task_type": kind, "parameters": {"seconds": seconds}},
            timeout=10,
        )
        assert response.status_code == 202
        ids.append(response.json()["id"])
    assert time.monotonic() - start < 3
    assert requests.get(BASE + "/tasks", headers=student, timeout=5).status_code == 200
    for run_id in ids:
        for suffix in ("", "/result", "/file"):
            assert (
                requests.get(
                    f"{BASE}/runs/{run_id}{suffix}", headers=teacher, timeout=5
                ).status_code
                == 404
            )
    deadline = time.monotonic() + 20
    statuses = []
    while time.monotonic() < deadline:
        statuses = [
            requests.get(f"{BASE}/runs/{run_id}", headers=student, timeout=5).json()[
                "status"
            ]
            for run_id in ids
        ]
        if statuses == ["completed", "completed"]:
            break
        time.sleep(0.2)
    assert statuses == ["completed", "completed"]
    assert time.monotonic() - start < 10
    for run_id in ids:
        result = requests.get(
            f"{BASE}/runs/{run_id}/result", headers=student, timeout=5
        )
        file = requests.get(f"{BASE}/runs/{run_id}/file", headers=student, timeout=5)
        assert result.status_code == file.status_code == 200
        assert result.json() == file.json()


def test_interactive_client_menu(monkeypatch, tmp_path, capsys):
    """Exercise login, listing, launch, status, result, download and exit."""
    import client

    monkeypatch.chdir(tmp_path)
    answers = iter(
        ["1", "student", "student123", "2", "3", "busy", "1", "4", "5", "6", "0"]
    )
    number = 0

    def answer(prompt=""):
        """Supply menu inputs and allow the submitted job to finish."""
        nonlocal number
        number += 1
        if number == 9:
            time.sleep(2)
        return next(answers)

    monkeypatch.setattr(builtins, "input", answer)
    client.main()
    output = capsys.readouterr().out
    assert "Вход выполнен" in output
    assert "busy" in output and "pi" in output
    assert "Запуск" in output and "iterations" in output
    assert len(list((tmp_path / "downloads").glob("run_*.json"))) == 1
