"""Швидка перевірка розгорнутого сервісу. Без ключа і без моделі.

Запуск:
    APP_URL=https://kurs-ai-docs.onrender.com python scripts/smoke.py
    APP_URL=http://localhost:8000 python scripts/smoke.py

Код виходу 0 — усе добре, 1 — є збій. Ключ сюди не потрібен.
"""

import os
import sys

import httpx

BASE = os.environ.get("APP_URL", "http://localhost:8000").rstrip("/")
TIMEOUT = float(os.environ.get("SMOKE_TIMEOUT", "90"))  # Render може прокидатися до хвилини
failures: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("OK   " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))
    if not ok:
        failures.append(name)


def main() -> int:
    with httpx.Client(base_url=BASE, timeout=TIMEOUT) as c:
        r = c.get("/health")
        check("health 200", r.status_code == 200, f"код {r.status_code}")
        body = r.json() if r.status_code == 200 else {}
        check("health status ok", body.get("status") == "ok")
        check("health без секретів", "api_key" not in r.text.lower())

        r = c.post("/api/ask", json={"question": "Скільки днів можна повернути товар?"})
        check("ask 200", r.status_code == 200, f"код {r.status_code}: {r.text[:200]}")
        if r.status_code == 200:
            data = r.json()
            check("ask має поля answer/found/sources",
                  all(k in data for k in ("answer", "found", "sources")))

        r = c.post("/api/ask", json={"question": "   "})
        err = r.json().get("error", {}) if r.headers.get("content-type", "").startswith("application/json") else {}
        check("порожнє питання → 422 у форматі помилки",
              r.status_code == 422 and err.get("kind") == "validation", f"код {r.status_code}")
        check("помилка містить request_id", bool(err.get("request_id")))

    print("Результат:", "усе добре" if not failures else f"збоїв: {len(failures)}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
