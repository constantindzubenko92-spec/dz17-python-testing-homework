# Звіт про тестування та покриття

Локальне середовище не могло встановити залежності з PyPI. Для завдань 1, 2 і 4 виконано наявні сценарії через окремий запуск на стандартній бібліотеці Python. Coverage.py 6.5.0 виміряв покриття рядків і гілок під час цього запуску.

| Завдання | Сценарії | Результат | Покриття |
| --- | ---: | --- | ---: |
| 1. Bank Account | 31 | Пройдено | [100%](coverage_reports/task_1_bank_account/index.html) |
| 2. Online Store | 38 | Пройдено | [100%](coverage_reports/task_2_online_store/index.html) |
| 3. REST API | 34 | HTTP-тести очікують запуску з FastAPI та httpx | — |
| 4. Advanced | 17 | Пройдено | [99%](coverage_reports/task_4_advanced/index.html) |

У стандартному середовищі виконайте команди з [README.md](README.md) для повного прогону через pytest. GitHub Actions запускає всі чотири набори та публікує HTML-звіти.
