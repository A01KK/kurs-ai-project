# Розгортання (Render, безкоштовний план)

## Налаштування
Файл `render.yaml` у корені описує сервіс: runtime Docker, план free, перевірка `/health`. Змінні:
- `LLM_PROVIDER=openai`, `LLM_BASE_URL`, `LLM_MODEL` — задані у файлі.
- `LLM_API_KEY` — **задається вручну** в Render → Environment. У файлі не зберігається.

## Кроки
1. Render → New → Blueprint → репозиторій `A01KK/kurs-ai-project` → Blueprint Name `kurs-ai-project` → Apply.
2. Ввести `LLM_API_KEY` (ключ Gemini), дочекатися статусу Live.
3. Перевірити: `APP_URL=<адреса> python scripts/smoke.py`.

## Обмеження безкоштовного плану
- Сервіс засинає після ~15 хвилин без запитів. Перший запит після сну: до ~1 хвилини. Це очікувано, не помилка.
- Файлова система ефемерна; журнал і лічильник ліміту не переживають перезапуск.
- Оновлення коду: push у `main` перебудовує сервіс автоматично.

## Перевірка з чистого клона (для ПР20)
```
git clone https://github.com/A01KK/kurs-ai-project.git
cd kurs-ai-project
docker build -t kurs-ai-docs .
docker run --rm -p 8000:8000 -e LLM_PROVIDER=mock kurs-ai-docs
# в іншому вікні:
APP_URL=http://localhost:8000 python scripts/smoke.py
```
Без Docker: `python -m venv .venv`, активувати, `pip install -r requirements.txt`, `LLM_PROVIDER=mock uvicorn app.main:app --port 8000`.
