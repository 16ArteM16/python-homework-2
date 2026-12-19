"""Celery calculations and durable output."""

import json
import math
import os
import time
from pathlib import Path

import numpy as np
from celery import Celery

from .database import Result, Run, SessionLocal

celery_app = Celery("homework", broker=os.getenv("REDIS_URL", "redis://redis:6379/0"))
celery_app.conf.update(broker_connection_retry_on_startup=True, task_acks_late=True)
RESULT_DIR = Path(os.getenv("RESULT_DIR", "./data/results"))


def compute_busy(seconds: int):
    """Perform CPU arithmetic until the requested duration expires."""
    start = time.monotonic()
    count = 0
    checksum = 0.0
    while time.monotonic() - start < seconds:
        for value in range(5000):
            checksum += math.sin(value + count % 997) ** 2
        count += 5000
    return {
        "iterations": count,
        "checksum": checksum,
        "elapsed_seconds": time.monotonic() - start,
    }


def compute_pi(seconds: int, batch_size: int):
    """Estimate pi with independent random points in repeated batches."""
    start = time.monotonic()
    rng = np.random.default_rng()
    inside = points = 0
    while time.monotonic() - start < seconds:
        xy = rng.random((batch_size, 2))
        inside += int(np.count_nonzero(np.sum(xy * xy, axis=1) <= 1))
        points += batch_size
    estimate = 4 * inside / points
    return {
        "pi": estimate,
        "points": points,
        "absolute_error": abs(estimate - math.pi),
        "elapsed_seconds": time.monotonic() - start,
    }


@celery_app.task(name="app.execute_run")
def execute_run(run_id: int):
    """Execute a submitted run in a separate worker process."""
    with SessionLocal.begin() as db:
        run = db.get(Run, run_id)
        if run is None or run.status != "pending":
            return
        run.status = "running"
        kind = run.task_type.name
        parameters = dict(run.parameters)
    try:
        payload = (
            compute_busy(**parameters) if kind == "busy" else compute_pi(**parameters)
        )
        RESULT_DIR.mkdir(parents=True, exist_ok=True)
        target = RESULT_DIR / f"run_{run_id}.json"
        temporary = RESULT_DIR / f"run_{run_id}.tmp"
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temporary.replace(target)
        with SessionLocal.begin() as db:
            db.add(Result(run_id=run_id, payload=payload, file_path=str(target)))
            db.get(Run, run_id).status = "completed"
    except Exception as exc:
        with SessionLocal.begin() as db:
            run = db.get(Run, run_id)
            run.status = "failed"
            run.error = f"Ошибка вычисления: {type(exc).__name__}: {exc}"[:500]
        raise
