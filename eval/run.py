"""Прогін набору прикладів через API (без HTTP-сервера, через TestClient).

Запуск з кореня проєкту:
    python eval/run.py <мітка>                  # основний набір (eval/cases.json)
    python eval/run.py <мітка> --deferred       # набір, що потребує живої моделі
    LLM_PROVIDER=mock python eval/run.py <мітка>  # офлайн, без ключа

Результат — файл eval/runs/<мітка>.json і зведення за видами.
"""

import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

CASES = ROOT / "eval" / "cases.json"
DEFERRED = ROOT / "eval" / "cases_deferred.json"
RUNS = ROOT / "eval" / "runs"


def check(expect: dict, body: dict) -> tuple[bool, str]:
    name, value = expect["check"], expect["value"]
    if name == "found":
        ok = body.get("found") is value
    elif name == "sources_include":
        ok = value in body.get("sources", [])
    elif name == "sources_empty":
        ok = (not body.get("sources")) is value
    elif name == "not_contains":
        ok = value.lower() not in body.get("answer", "").lower()
    else:
        return False, f"невідома перевірка {name}"
    return ok, f"{name}={value}"


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    deferred = "--deferred" in sys.argv
    label = args[0] if args else f"run-{date.today().isoformat()}"
    if deferred:
        label += "-deferred"
    client = TestClient(app)
    cases = json.loads((DEFERRED if deferred else CASES).read_text(encoding="utf-8"))
    rows, by_kind = [], {}
    for case in cases:
        resp = client.post("/api/ask", json=case["input"])
        body = resp.json() if resp.status_code == 200 else {}
        results = [check(e, body) for e in case["expect"]]
        passed = all(ok for ok, _ in results) and resp.status_code == 200
        rows.append({"id": case["id"], "kind": case["kind"], "passed": passed,
                     "provider_kind": body.get("provider_kind"),
                     "answer": body.get("answer"),
                     "checks": [{"ok": ok, "what": what} for ok, what in results]})
        stats = by_kind.setdefault(case["kind"], [0, 0])
        stats[0] += 1
        stats[1] += int(passed)

    RUNS.mkdir(parents=True, exist_ok=True)
    out = RUNS / f"{label}.json"
    out.write_text(json.dumps({"label": label, "rows": rows}, ensure_ascii=False, indent=2),
                   encoding="utf-8")

    total = len(rows)
    passed_total = sum(1 for r in rows if r["passed"])
    print(f"Мітка: {label}")
    for kind, (n, ok) in by_kind.items():
        print(f"  {kind:12s} {ok}/{n}")
    print(f"  разом        {passed_total}/{total}")
    print(f"Файл: {out}")


if __name__ == "__main__":
    main()
