# Домашнее задание №2: Python

Проект содержит три задания:

| Задание | Что сделано |
| --- | --- |
| A | Проверка пяти связанных таблиц об обучении, описательная статистика, графики, кластеризация студентов по оценкам и проекция PCA. |
| B | Очистка транзакций, анализ доходов и расходов, расчёт баланса и прогноз линейной и полиномиальной моделями на 1–4 года. |
| C | API для запуска двух фоновых вычислений с авторизацией, хранением результатов и терминальным клиентом. |

`notebooks/task_a.ipynb` и `notebooks/task_b.ipynb` сохранены с таблицами и графиками. Код сервиса находится в `app/`, начальное заполнение БД — в `seed.py`, клиент — в `client.py`, тесты — в `tests/`.

## Запуск ноутбуков

Используйте Python 3.12. После клонирования положите `dataset_1.zip` и `transactions.csv` в корень проекта рядом с README. Эти файлы исключены из Git. Все команды выполняйте из корня проекта.

```text
python -m venv .venv
```

Активируйте окружение: `.venv\Scripts\Activate.ps1` в PowerShell или `source .venv/bin/activate` в Linux. Затем установите зависимости и откройте ноутбуки:

```text
python -m pip install -r requirements-notebooks.txt
python -m jupyter notebook notebooks
```

Для повторного выполнения с чистого ядра:

```text
python -m jupyter nbconvert --to notebook --execute --inplace notebooks/task_a.ipynb
python -m jupyter nbconvert --to notebook --execute --inplace notebooks/task_b.ipynb
```

## Сервис и клиент

```text
docker compose up --build -d
python -m pip install requests
python client.py
```

API доступен на `http://localhost:8000`, интерактивная документация — на `/docs`. Демонстрационные учётные записи: `student` / `student123` и `teacher` / `teacher123`. При публичном размещении пароли следует изменить.

### Архитектура

```mermaid
flowchart LR
    Client["Терминальный клиент<br/>client.py"] -->|"HTTP, Bearer-токен"| API[FastAPI]
    API -->|"очередь Celery"| Redis["Redis: брокер"]
    Redis --> Worker["Celery worker<br/>concurrency=2"]
    subgraph Volume["Docker volume: app_data"]
        DB[("SQLite: /data/app.db")]
        Files["JSON: /data/results/"]
    end
    API <-->|SQLAlchemy| DB
    Worker -->|SQLAlchemy| DB
    Worker -->|запись| Files
    Files -->|чтение для скачивания| API
```

Клиент отправляет HTTP-запросы в FastAPI. После входа API выдаёт случайный токен на 8 часов; в запросах он передаётся как `Authorization: Bearer <token>`. API сохраняет запуск со статусом `pending` в SQLite и отправляет его в очередь Redis. Celery worker выполняет расчёт в отдельном процессе, обновляет статус и записывает результат в SQLite и JSON-файл. API возвращает только запуски и результаты текущего пользователя. Клиент хранит идентификаторы запусков во время работы и сохраняет скачанные файлы в `downloads/`.

| Тип | Назначение | Параметры | Результат |
| --- | --- | --- | --- |
| `busy` | Вычисления с математическими операциями в течение заданного времени. | `seconds`: целое число от 1 до 60. | `iterations`, `checksum`, `elapsed_seconds`. |
| `pi` | Приближение числа π методом Монте-Карло с NumPy. | `seconds`: целое число от 5 до 60; `batch_size`: от 10 000 до 1 000 000, по умолчанию 100 000. | `pi`, `points`, `absolute_error`, `elapsed_seconds`. |

Статусы запуска: `pending` — ожидает worker; `running` — вычисляется; `completed` — результат сохранён; `failed` — ошибка записана в поле `error` запуска.

| Метод и маршрут | Назначение |
| --- | --- |
| `POST /auth/login` | Проверить логин и пароль, выдать токен. |
| `GET /tasks` | Показать типы задач и схемы параметров и результатов. |
| `GET /tasks/{task_type}` | Показать один тип задачи и его схемы. |
| `POST /runs` | Проверить параметры и поставить задачу в очередь; ответ `202` содержит ID запуска. |
| `GET /runs` | Показать свои запуски. |
| `GET /runs/{run_id}` | Показать статус и ошибку своего запуска. |
| `GET /runs/{run_id}/result` | Получить JSON-результат завершённой задачи. |
| `GET /runs/{run_id}/file` | Скачать JSON-файл результата. |

Все перечисленные маршруты, кроме входа, требуют Bearer-токен. Пока результат не готов, маршруты результата и файла отвечают `409`.

### Пример запросов в PowerShell

Обе задачи отправляются до ожидания завершения первой:

```powershell
$base = "http://localhost:8000"
$login = Invoke-RestMethod -Method Post -Uri "$base/auth/login" -ContentType "application/json" -Body '{"username":"student","password":"student123"}'
$headers = @{ Authorization = "Bearer $($login.access_token)" }

$busy = Invoke-RestMethod -Method Post -Uri "$base/runs" -Headers $headers -ContentType "application/json" -Body '{"task_type":"busy","parameters":{"seconds":2}}'
$pi = Invoke-RestMethod -Method Post -Uri "$base/runs" -Headers $headers -ContentType "application/json" -Body '{"task_type":"pi","parameters":{"seconds":5,"batch_size":100000}}'

foreach ($id in @($busy.id, $pi.id)) {
    do {
        Start-Sleep -Seconds 1
        $run = Invoke-RestMethod -Uri "$base/runs/$id" -Headers $headers
    } until ($run.status -in @("completed", "failed"))
    if ($run.status -eq "failed") { Write-Output $run.error; continue }
    Invoke-RestMethod -Uri "$base/runs/$id/result" -Headers $headers
    Invoke-WebRequest -Uri "$base/runs/$id/file" -Headers $headers -OutFile "run_$id.json"
}
```

SQLite (`/data/app.db`) и JSON-файлы (`/data/results/`) находятся в общей именованной Docker volume `app_data`, доступной API и worker. Данные сохраняются при перезапуске контейнеров и после `docker compose down`; для остановки выполните:

```text
docker compose down
```

## Тесты

```text
docker compose exec -T api python -m pytest -q
docker compose exec -T -e HW2_LIVE=1 api python -m pytest -q tests/test_live.py
```

Вторая команда проверяет работающий стек, включая параллельность задач и меню клиента.
