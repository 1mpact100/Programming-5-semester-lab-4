# URL Shortener

Асинхронный сервис сокращения ссылок на FastAPI и Redis. Лабораторная работа № 4.

## Запуск приложения

Требуется Docker с Compose. Из корня репозитория выполните:

```bash
docker compose up --build -d
```

Документация API: <http://localhost:8080/docs>.

Описание OpenAPI: <http://localhost:8080/openapi.json>.

Приложение доступно на `127.0.0.1:8080`. Redis доступен приложению по внутренней
сети Compose; его порт на хосте не публикуется. Приложение запускается после
успешной проверки готовности Redis. Образ использует Python 3.11 и uv 0.14.0,
зависимости устанавливаются командой `uv sync --locked --no-dev`.

Для проверки сохранности ссылки при перезапуске приложения:

```bash
docker compose restart app
```

Redis при этом продолжает работать, поэтому ранее созданные ссылки сохраняются.

Остановка стенда:

```bash
docker compose down
```

Постоянное хранение данных после удаления контейнера Redis не настроено.

## Локальный запуск через uv

Требуются uv, Python 3.11 и Docker. Установите зависимости и запустите Redis:

```bash
uv sync --locked
docker run --rm -d --name shortener-redis -p 127.0.0.1:6379:6379 redis:7-alpine
docker exec shortener-redis redis-cli PING
```

После ответа `PONG` запустите приложение:

```bash
uv run uvicorn url_shortener.app:app --reload --port 8080
```

Порт 8080 должен быть свободен: локальное приложение и приложение в Compose
используют один порт. Если стенд Compose уже запущен, сначала остановите его
командой `docker compose down`.

Для остановки локального приложения нажмите `Ctrl+C`, затем остановите Redis:

```bash
docker stop shortener-redis
```

## Конфигурация

Переменные читаются при запуске приложения.

| Переменная | По умолчанию при локальном запуске | В Compose |
|---|---|---|
| `REDIS_URL` | `redis://localhost:6379/0` | `redis://redis:6379/0` |
| `BASE_URL` | `http://localhost:8080` | `http://localhost:8080` |

`BASE_URL` используется при формировании `short_url`. Для локального запуска
значения можно передать перед командой запуска:

```bash
REDIS_URL=redis://localhost:6379/0 BASE_URL=http://localhost:8080 uv run uvicorn url_shortener.app:app --reload --port 8080
```

Для изменения настроек контейнера отредактируйте `environment` в `compose.yaml`
и выполните `docker compose up -d`.

## API и примеры запросов

| Метод и путь | Результат |
|---|---|
| `POST /links` | `201`, JSON с `code` и `short_url` |
| `GET /links/{code}` | `200`, JSON с `code` и `url` |
| `GET /{code}` | `307`, исходный URL в заголовке `Location` |

Создание ссылки:

```bash
curl -i -X POST http://localhost:8080/links \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://example.org/"}'
```

В чистой базе ответ имеет вид:

```json
{"code":"8198d1","short_url":"http://localhost:8080/8198d1"}
```

Далее используйте код, полученный в ответе. Пример для `8198d1`:

```bash
curl -i http://localhost:8080/links/8198d1
curl -i http://localhost:8080/8198d1
docker compose exec redis redis-cli GET link:8198d1
```

Первый запрос возвращает `200` и исходный URL в JSON. Второй возвращает `307`
с заголовком `Location: https://example.org/`. Опция `-L` не используется,
чтобы curl показывал само перенаправление. Команда Redis возвращает исходный URL.

Повторите `POST` с тем же URL: сервис вернёт прежний код и статус `201`.

Проверка неизвестного кода и невалидного ввода:

```bash
curl -i http://localhost:8080/links/unknown-code
curl -i http://localhost:8080/unknown-code
curl -i -X POST http://localhost:8080/links \
  -H 'Content-Type: application/json' -d '{"url":"example"}'
curl -i -X POST http://localhost:8080/links \
  -H 'Content-Type: application/json' -d '{}'
```

Оба запроса неизвестного кода возвращают `404`, оба некорректных тела — `422`.
Принимаются абсолютные HTTP- и HTTPS-адреса. Pydantic может нормализовать URL,
например добавить завершающий `/`; хешируется и сохраняется нормализованная строка.

## Воспроизведение коллизии

Начальный код — первые шесть шестнадцатеричных символов SHA-256 от URL в UTF-8.
Значение хранится по ключу `link:{code}`. Атомарный `SET NX` предотвращает
перезапись: если код занят другим URL, используются суффиксы `-1`, `-2` и далее.
Лимит — 100 кандидатов: исходный код и суффиксы от `-1` до `-99`.
Если все заняты другими URL, API возвращает `503`.

Выполните следующие команды в одном терминале из корня проекта при запущенном
Compose. Создадим отдельный демонстрационный адрес и вычислим его код:

```bash
DEMO_URL="https://example.org/collision-demo-$(docker compose exec -T app .venv/bin/python -c 'from uuid import uuid4; print(uuid4().hex)')/"
DEMO_CODE=$(docker compose exec -T app .venv/bin/python -c 'import hashlib, sys; print(hashlib.sha256(sys.argv[1].encode("utf-8")).hexdigest()[:6])' "$DEMO_URL")
docker compose exec -T redis redis-cli SET "link:$DEMO_CODE" 'https://example.net/original' NX
```

Последняя команда должна вернуть `OK`. Если ключ уже занят и `OK` нет,
повторите этот блок для нового демонстрационного адреса.

Теперь отправьте адрес в API:

```bash
curl -i -X POST http://localhost:8080/links \
  -H 'Content-Type: application/json' \
  -d "{\"url\":\"$DEMO_URL\"}"
```

Ожидается `201` и код `${DEMO_CODE}-1`, если этот кандидат свободен. Проверим
новую ссылку и сохранность исходной записи:

```bash
curl -i "http://localhost:8080/links/${DEMO_CODE}-1"
docker compose exec -T redis redis-cli GET "link:$DEMO_CODE"
```

Поиск возвращает `200` и демонстрационный URL. Redis по исходному ключу
по-прежнему возвращает `https://example.net/original`. Повторный `POST`
демонстрационного адреса возвращает тот же код с суффиксом.

## Структура приложения

```text
url_shortener/
├── __init__.py
├── app.py           # HTTP-маршруты и жизненный цикл клиента
├── config.py        # Переменные окружения
├── schemas.py       # Pydantic-модели запросов и ответов
├── redis_client.py  # Асинхронное чтение и SET NX
└── repository.py    # Генерация кодов, коллизии и поиск
tests/
└── test_links.py
```

## Тесты

Требуются uv, Python 3.11 и запущенный Docker. Установите зависимости, включая
зависимости разработки, из lock-файла:

```bash
uv sync --locked
```

Запустите отдельный Redis для тестов:

```bash
docker run --rm -d --name shortener-test-redis -p 127.0.0.1:6380:6379 redis:7-alpine
docker exec shortener-test-redis redis-cli PING
```

После ответа `PONG` запустите тесты:

```bash
uv run --locked pytest -q
```

Отдельный сценарий можно запустить по имени:

```bash
uv run --locked pytest -q tests/test_links.py::test_collision
```

Тесты используют только `redis://localhost:6380/15`. Перед каждым тестом фикстура
очищает эту базу командой `FLUSHDB`, поэтому по этому адресу должен находиться
отдельный тестовый Redis. Стенд Compose можно оставить работающим: его Redis
находится в отдельном контейнере и не публикует порт на хосте.

Проверяются создание и поиск ссылки, нормализация URL, перенаправление,
невалидный ввод, неизвестные коды, повторные запросы, коллизии и исчерпание
100 попыток выделения кода. Каждый тест готовит собственные данные.

Результат проверки: **9 passed**. Все 9 случаев также прошли при отдельном
запуске каждого в новом процессе pytest. Два сценария параметризованы:
невалидный ввод и неизвестный код.

В текущих версиях зависимостей Starlette выдаёт предупреждение об устаревании
использования `httpx` в `TestClient` и предлагает `httpx2`. Зависимости оставлены
в соответствии с заданием; предупреждение не мешает прохождению тестов.

После проверки остановите тестовый контейнер:

```bash
docker stop shortener-test-redis
```

## Результаты итоговой проверки

Стенд собран командой `docker compose up --build -d` с актуальным lock-файлом.
Проверки выполнены HTTP-запросами к приложению в Compose и командами `redis-cli`.

| Проверка | Результат |
|---|---|
| Swagger UI и OpenAPI | Оба адреса возвращают `200`, описаны три операции API |
| Создание `https://example.org/` | `201`, код `8198d1` и короткая ссылка |
| Поиск созданной ссылки | `200`, исходный URL в JSON |
| Перенаправление | `307`, `Location: https://example.org/` |
| Неизвестный код в обоих маршрутах | `404` |
| Некорректный URL и отсутствующее поле | `422` |
| Повторный запрос того же URL | Прежний код, `201` |
| Искусственная коллизия по инструкции выше | Код с `-1`, новая ссылка доступна, прежняя запись сохранена |
| Повторный запрос после коллизии | Прежний код с суффиксом |
| Перезапуск только приложения | Ссылка доступна, поиск `200`, перенаправление `307` |
| Автоматические тесты | `9 passed`, каждый случай также проверен отдельно |

Временные записи итоговой проверки коллизии удалены. Проверочная ссылка
<http://localhost:8080/8198d1> оставлена в текущем стенде.
