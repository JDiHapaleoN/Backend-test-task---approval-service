# Сервис согласования контента (approval-service)

Микросервис для процесса согласования публикаций, сценариев и других материалов перед публикацией с фиксацией итогового решения.

---

## Технологический стек
- **Python 3.12** + **FastAPI**
- **SQLAlchemy 2.0** + **Alembic** (миграции)
- **PostgreSQL** (основная БД) / **SQLite** (для тестов)
- **Docker** + **Docker Compose**
- **Pytest** (автоматические тесты)

---

## Быстрый запуск

### Вариант 1: Запуск через Docker Compose (Рекомендуемый)

Это самый быстрый способ поднять PostgreSQL, применить миграции базы данных и запустить веб-сервер.

1. Убедитесь, что у вас установлен Docker и запущен Docker daemon.
2. Соберите и запустите контейнеры:
   ```bash
   docker-compose up --build
   ```
3. Сервис станет доступен по адресу: [http://localhost:8000](http://localhost:8000).
4. Интерактивная документация Swagger UI доступна по адресу: [http://localhost:8000/docs](http://localhost:8000/docs).

### Вариант 2: Локальный запуск (для разработки)

Для локального запуска вам понадобится установленный Python 3.10+ и работающий экземпляр PostgreSQL (или SQLite).

1. Создайте виртуальное окружение и установите зависимости:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   pip install greenlet
   ```
2. Создайте файл конфигурации `.env` из шаблона:
   ```bash
   cp .env.example .env
   ```
   *Примечание: Если вы хотите запустить локально с SQLite, измените в `.env` строку `DATABASE_URL` на `sqlite+aiosqlite:///dev.db`.*

3. Примените миграции Alembic:
   ```bash
   alembic upgrade head
   ```

4. Запустите сервер разработки:
   ```bash
   uvicorn app.main:app --reload --port 8000
   ```

---

## Тестирование

### Запуск тестов локально
```bash
PYTHONPATH=. pytest
```

### Запуск тестов в Docker-контейнере
```bash
docker-compose run --rm test
```

---

## Auth-заглушка (Аутентификация и Авторизация)

Для локальной работы и тестирования используется авторизационный stub на основе HTTP-заголовков. Каждый запрос должен содержать:

| Заголовок | Описание | Пример |
| :--- | :--- | :--- |
| `X-User-Id` | Идентификатор пользователя | `usr_1` |
| `X-Workspace-Id` | Идентификатор текущего воркспейса | `ws_123` |
| `X-User-Actions` | Список разрешенных действий через запятую | `approval:read,approval:create` |

### Доступные действия (Permissions)
- `approval:read` — чтение списков и деталей заявок
- `approval:create` — создание новой заявки
- `approval:decide` — принятие решения (согласование / отклонение)
- `approval:cancel` — отмена заявки

*Примечание: Сервис осуществляет строгую изоляцию рабочих пространств. Если `X-Workspace-Id` в заголовке не совпадает с `{workspace_id}` в пути API, сервер вернет ответ `403 Forbidden`.*

---

## Примеры использования API

Для всех примеров ниже используем заголовки авторизации:
```http
X-User-Id: usr_1
X-Workspace-Id: ws_123
X-User-Actions: approval:read,approval:create,approval:decide,approval:cancel
```

### 1. Создать заявку на согласование
* **Метод и путь**: `POST /api/v1/workspaces/ws_123/approval-requests`
* **Идемпотентность**: Передайте заголовок `X-Idempotency-Key: <UUID>` для защиты от повторных отправлений.
* **Тело запроса**:
  ```json
  {
    "sourceType": "publication",
    "sourceId": "pub_123",
    "title": "Instagram reel draft",
    "description": "Needs final approval",
    "reviewerUserIds": ["usr_1", "usr_2"]
  }
  ```
* **Ответ (201 Created)**:
  ```json
  {
    "id": "7ca64b4c-9f60-4960-96f3-9bfd22384a27",
    "workspaceId": "ws_123",
    "sourceType": "publication",
    "sourceId": "pub_123",
    "title": "Instagram reel draft",
    "description": "Needs final approval",
    "status": "pending",
    "reviewerUserIds": ["usr_1", "usr_2"],
    "comment": null,
    "reason": null,
    "decidedBy": null,
    "decidedAt": null,
    "createdAt": "2026-07-08T17:30:00Z",
    "updatedAt": "2026-07-08T17:30:00Z"
  }
  ```

### 2. Согласовать заявку
* **Метод и путь**: `POST /api/v1/workspaces/ws_123/approval-requests/7ca64b4c-9f60-4960-96f3-9bfd22384a27/approve`
* **Тело запроса**:
  ```json
  {
    "comment": "Approved"
  }
  ```

### 3. Отклонить заявку
* **Метод и путь**: `POST /api/v1/workspaces/ws_123/approval-requests/7ca64b4c-9f60-4960-96f3-9bfd22384a27/reject`
* **Тело запроса**:
  ```json
  {
    "reason": "Brand tone is wrong"
  }
  ```

### 4. Отменить заявку
* **Метод и путь**: `POST /api/v1/workspaces/ws_123/approval-requests/7ca64b4c-9f60-4960-96f3-9bfd22384a27/cancel`
* **Тело запроса**:
  ```json
  {
    "reason": "Draft was removed"
  }
  ```
