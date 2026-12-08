# Карта практичних 13–20

Де що лежить для кожної роботи. Статус — що зроблено в коді і що лишилось за вами.

| Робота | Що здано | Де в репозиторії | Статус |
|---|---|---|---|
| ПР13 Постановка | Паспорт, backlog, архітектура, 3 ADR, 20 прикладів, журнал ШІ | `docs/passport.md`, `docs/backlog.md`, `docs/architecture.md`, `docs/adr/`, `eval/cases.json`, `AI_USAGE.md` | Зроблено. Тему згодити з викладачем |
| ПР14 Каркас | Сервіс FastAPI, `/health`, базові тести | `app/main.py`, `tests/test_app.py`, `pytest.ini` | Зроблено |
| ПР15 Основний сценарій | Шаблон промпта з версією, схема відповіді, перевірка чисел і джерел | `prompts/rag_answer/v1.md`, `app/main.py` (`render_prompt`, `parse_model_output`), `tests/test_validation.py` | Код готовий. Прогін на живій моделі — за вами |
| ПР16 Додатковий компонент | Пошук за ключовими словами зі стоп-словами | `app/main.py` (`search`, `STOPWORDS`) | Частково: синоніми не реалізовано |
| ПР17 Інтерфейс | Сторінка з полем питання, джерелами, станами, безпечним виводом тексту | `app/static/index.html`, `docs/ui-states.md` | Зроблено. Перевірка одногрупником — за вами |
| ПР18 Надійність | Формат помилок, таймаут, один повтор, добовий ліміт, вимикач, журнал без секретів | `app/main.py` (`ERRORS`, `call_model`, `take_daily_slot`, `log`), `docs/reliability.md`, `tests/test_security.py` | Зроблено |
| ПР19 Оцінювання | 20 прикладів, 3 відкладених, запуск, знімок контракту | `eval/cases.json`, `eval/cases_deferred.json`, `eval/run.py`, `eval/runs/`, `docs/evaluation.md`, `tests/test_contract.py`, `docs/openapi.json` | Офлайн 20/20 (mock). Прогін на Gemini — за вами |
| ПР20 Розгортання | Dockerfile, Render Blueprint, smoke-скрипт, інструкція | `Dockerfile`, `.dockerignore`, `render.yaml`, `scripts/smoke.py`, `docs/deployment.md` | Зроблено. Перевірка з чистого клона — за вами |

Тести: `pytest -q` (41 тест). Усе без ключа.
