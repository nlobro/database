# Чек-лист проекта

| Требование | Статус | Файл | Фактическое доказательство |
|---|---|---|---|
| Открытый датасет, происхождение, условия и ≥1 млн строк | Готово | `data/raw/README.md`, `results/quality_report.txt` | Два листа UCI, 1 067 371 исходных строк, хеш XLSX и лицензия CC BY 4.0 |
| Краткое описание процессов, пользователей и решений | Готово | `docs/analysis/data_map.md` | Описаны каталог, счета, позиции, оплаты, возвраты, анализ и поддержка |
| Не менее восьми сущностей, кардинальности, нормализация | Готово | `sql/schema.sql`, `docs/diagrams/er_diagram.png` | 10 физических таблиц, роли справочников, составные FK по версиям |
| Типы, обязательность, уникальность, карта данных | Готово | `docs/analysis/data_map.md` | Полная карта полей с ровно восемью колонками методички |
| PK, FK, NOT NULL, UNIQUE, CHECK на пустой базе | Готово | `sql/schema.sql`, `results/checks.txt` | DDL выполнен до импорта, каталог PostgreSQL подтвердил все пять ограничений |
| Классификация ПДн и коммерческих сведений | Готово | `docs/analysis/data_map.md`, `docs/analysis/access_matrix.md` | Разделён открытый UCI и возможные ограничения рабочего контура |
| Матрица с 4 ролями, SELECT/INSERT/UPDATE/DELETE | Готово | `docs/analysis/access_matrix.md`, `sql/roles.sql` | Четыре роли NOLOGIN; менеджер получил DML по платежам, права аналитика и поддержки ограничены |
| Обезличивание доступных аналитику результатов | Готово | `sql/views.sql`, `results/checks.txt` | Агрегация по месяцу и стране, от десяти счетов. Фактические отказы 42501 для исходных данных |
| Аудит, маскирование, шифрование, сроки и резервное копирование | Готово | `docs/analysis/access_matrix.md`, `results/backup_restore.txt` | Проверен аудит и восстановление pg_restore в отдельной БД. TLS и шифрование указаны как меры рабочего контура |
| Аналитический набор, CTE + JOIN, окно, JOIN + GROUP BY | Готово | `sql/queries.sql`, `results/analytics/` | Восемь выполненных запросов Q01–Q08; все вернули строки |
| Обычное и материализованное представления, REFRESH | Готово | `sql/views.sql`, `sql/refresh.sql`, `results/checks.txt` | Три VIEW и одна MATERIALIZED VIEW; обновление успешно под администратором проекта |
| Функция PL/pgSQL с параметром покупателя | Готово | `sql/triggers_functions.sql`, `results/checks.txt` | Проверено совпадение с сегментом и NO_ACTIVITY для неизвестного ключа |
| BEFORE INSERT OR UPDATE и тесты бизнес-правила | Готово | `sql/triggers_functions.sql`, `results/checks.txt` | Верная вставка проходит, неверные INSERT/UPDATE возвращают 23514 |
| AFTER-аудит INSERT, UPDATE и DELETE, JSONB | Готово | `sql/triggers_functions.sql`, `results/checks.txt` | Зафиксированы три операции оплаты, роль менеджера и защищённые снимки |
| Мониторинг таблиц, индексов, размеров и запросов | Готово | `sql/monitoring.sql`, `sql/statement_stats.sql`, `results/monitoring.txt` | Выполнены SQL статистики и запросы pg_stat_statements 1.12 |
| Python-подключение и параметризованный SELECT | Готово | `python/db_access.py`, `results/checks.txt` | Поиск существующего и отсутствующего покупателя |
| Python-транзакция, COMMIT и ROLLBACK | Готово | `python/db_access.py`, `results/checks.txt` | Оплата читается после COMMIT, ошибочная операция полностью откатывается |
| pandas DataFrame и CSV из материализованной витрины | Готово | `exports/sales_dashboard.csv`, `results/checks.txt` | Четыре сегмента; CSV с BOM перечитан pandas |
| Пакетная загрузка и версионирование | Готово | `python/load_dataset.py`, `sql/prepare_load.sql`, `sql/promote_load.sql` | COPY, SQL-проверка, единая транзакция, SHA-256 и advisory lock |
| Методический текст о паттернах | Частично | `docs/adaptation.md` | Шаблоны о паттернах не приложены; выбран staging → контроль → публикация с версией |
| Повторяемый импорт и контроль качества | Готово | `python/validate_data.py`, `results/quality_report.txt`, `results/idempotence.txt` | 1 033 031 позиций после очистки, ноль нарушений FK и дублей ссылок, повтор подтвердил версию 1 |
| Пять пар EXPLAIN ANALYZE с BUFFERS до и после | Готово | `python/benchmark.py`, `results/explain/`, `README.md` | 30 исходных планов, пять медиан до и после |
| Сопоставимые условия и влияние кеша | Готово | `README.md`, `results/explain/summary.json` | Съёмка после прогрева, по три прогона, кеш ОС и shared buffers не сбрасывались |
| Не менее трёх индексов, реально участвующих в запросах | Готово | `sql/indexes.sql`, `results/explain/` | Четыре B-tree выбраны планировщиком в Q04, Q05, Q06 и Q08 |
| ER и потоки данных в PNG | Готово | `docs/diagrams/er_diagram.png`, `docs/analysis/data_flow.png` | Две схемы соответствуют SQL и ETL |
| README, PDF, редактируемый отчёт, русский текст | Готово | `README.md`, `report.pdf`, `report.md` | Команды PowerShell и отчёт с фактическими результатами |
| Сдача проекта | Готово | README.md, корень проекта | Команда установки, пояснительная записка, SQL, Python и реальные результаты |
| Преподавательский чек-лист семинара 14 | Частично | Этот файл, `docs/adaptation.md` | Дополнительные файлы семинара не приложены; сопоставление выполнено по выданной методичке |
| Граничные сценарии | Готово | tests/regression.py, results/regression.txt | Проверены состав аудита, нулевая сумма в Q03 и вычисление в Q08 |
