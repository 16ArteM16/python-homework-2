"""Interactive terminal client for the task API."""

from pathlib import Path
import requests

BASE_URL = "http://localhost:8000"


def request(method, path, token=None, **kwargs):
    """Send one request and report API errors."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    response = requests.request(
        method, BASE_URL + path, headers=headers, timeout=15, **kwargs
    )
    if not response.ok:
        print("Ошибка:", response.status_code, response.text)
        return None
    return response


def main():
    """Offer login, submission, polling and downloads in a simple menu."""
    token = None
    run_ids = []
    while True:
        print(
            "\n1 Вход | 2 Типы задач | 3 Запуск | 4 Статусы | "
            "5 Результаты | 6 Скачать | 0 Выход"
        )
        choice = input("> ").strip()
        if choice == "0":
            break
        if choice == "1":
            username = input("Логин: ")
            password = input("Пароль: ")
            response = request(
                "POST", "/auth/login", json={"username": username, "password": password}
            )
            if response:
                token = response.json()["access_token"]
                print("Вход выполнен")
        elif not token:
            print("Сначала войдите")
        elif choice == "2":
            response = request("GET", "/tasks", token)
            if response:
                for task in response.json():
                    description = task["description"].replace("π", "pi")
                    print(f"{task['name']}: {description}")
                    schema = task["input_schema"]
                    for name, field in schema["properties"].items():
                        required = (
                            "обязательно" if name in schema["required"] else "необязательно"
                        )
                        limits = f"{field.get('minimum', '—')}…{field.get('maximum', '—')}"
                        print(f"  {name}: {required}, диапазон {limits}")
        elif choice == "3":
            kind = input("Тип busy/pi: ").strip()
            try:
                seconds = int(input("Секунд: "))
                params = {"seconds": seconds}
                if kind == "pi":
                    params["batch_size"] = int(input("Размер блока: "))
            except ValueError:
                print("Ожидается целое число")
                continue
            response = request(
                "POST", "/runs", token, json={"task_type": kind, "parameters": params}
            )
            if response:
                run_id = response.json()["id"]
                run_ids.append(run_id)
                print("Запуск", run_id)
        elif choice == "4":
            for run_id in run_ids:
                response = request("GET", f"/runs/{run_id}", token)
                if response:
                    run = response.json()
                    print(run_id, run["status"])
                    if run["status"] == "failed":
                        print("Причина ошибки:", run.get("error") or "не указана")
        elif choice == "5":
            for run_id in run_ids:
                response = request("GET", f"/runs/{run_id}/result", token)
                if response:
                    print(run_id, response.json())
        elif choice == "6":
            target = Path("downloads")
            target.mkdir(exist_ok=True)
            for run_id in run_ids:
                response = request("GET", f"/runs/{run_id}/file", token)
                if response:
                    path = target / f"run_{run_id}.json"
                    path.write_bytes(response.content)
                    print(path.resolve())
        else:
            print("Неизвестный пункт")


if __name__ == "__main__":
    main()
