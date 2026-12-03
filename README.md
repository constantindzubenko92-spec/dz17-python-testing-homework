# ДЗ 17. Testing in Python

| Завдання | Реалізація | Перевірки |
| --- | --- | --- |
| 1. Bank Account | Баланс, внесення, зняття, перекази та історія | Модульні тести й граничні значення |
| 2. Online Store | Каталог, кошик, замовлення, склад та імітація оплати | Модульні й інтеграційні тести з підміною оплати |
| 3. REST API | CRUD користувачів на FastAPI з SQLite | HTTP-тести з окремими SQLite-файлами |
| 4. Advanced | Синхронне й асинхронне бронювання | TDD і тести платіжного та поштового API через моки |

## Запуск усіх тестів

Потрібні Python 3.11 або новіший і SQLite 3.35 або новіша. Для GitHub Actions налаштовано Python 3.12.

З кореня проєкту виконайте:

~~~bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -v
~~~

На Windows PowerShell активація виконується командою `.venv\Scripts\Activate.ps1`.

Для звіту окремого завдання перейдіть до його папки й запустіть:

~~~bash
python -m pytest --cov=app --cov-branch --cov-report=term-missing --cov-report=html
~~~

HTML-звіт відкривається у `htmlcov/index.html`. Зведений статус перевірки є у [COVERAGE.md](COVERAGE.md). GitHub Actions автоматично запускає тести кожного завдання та зберігає його HTML-звіт як артефакт.
