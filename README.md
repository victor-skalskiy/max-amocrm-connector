# MAX ↔ amoCRM connector (прототип)

Шлюз между **amoCRM** и мессенджером **MAX**. Один MAX-аккаунт работает мостом:

- **Исходящие**: amoCRM (виджет/сценарий) → `POST /messages/send {phone, text}` → резолв
  получателя по номеру → отправка в MAX.
- **Поиск контакта по номеру**: `GET /contacts/search?phone=` — глобальный резолв
  пользователя MAX; если номера нет в MAX → `404`.
- **Входящие** (двусторонний канал): ответ клиента в MAX → пуш в amoCRM (`AMOCRM_INBOUND_URL`).

Построено на [PyMax / maxapi-python](https://github.com/MaxApiTeam/PyMax) — неофициальной
обёртке внутреннего API MAX (протокол `api.oneme.ru`).

## Как это работает технически

- `search_by_phone(phone)` — нативный метод PyMax (opcode «contact info by phone»),
  возвращает `User` или бросает исключение → у нас `404`.
- `chat_id` личного диалога = `me_id XOR user_id` (`client.get_chat_id`).
- `send_message(chat_id, text)` — отправка.

## Запуск (локально)

```bash
cd max-amocrm-connector
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # впиши MAX_PHONE и API_TOKEN
uvicorn app.main:app --host 127.0.0.1 --port 8080
```

### Первый логин (headless, без консоли)

На VPS код из консоли не ввести — поэтому SMS-код отдаётся по HTTP:

1. Старт сервиса → он коннектится к MAX и запрашивает SMS. Проверь:
   ```bash
   curl localhost:8080/health
   # {"max_ready":false,"awaiting_sms":true,...}
   ```
2. Пришёл SMS — отдай код:
   ```bash
   curl -X POST localhost:8080/auth/code \
     -H "Authorization: Bearer <API_TOKEN>" \
     -H 'Content-Type: application/json' -d '{"code":"12345"}'
   ```
3. Если MAX потребует пароль 2FA — аналогично `POST /auth/password {"password":"..."}`.
4. Сессия сохраняется в `data/session.db` — дальше переавторизация не нужна.

`max_ready: true` в `/health` = мост готов принимать `/messages/send` и `/contacts/search`.

## API

| Метод | Эндпоинт | Назначение |
|-------|----------|------------|
| GET | `/health` | статус моста, ожидание SMS/2FA, `me_id` |
| POST | `/auth/code` | отдать SMS-код при первом логине |
| POST | `/auth/password` | отдать пароль 2FA |
| GET | `/contacts/search?phone=+7...` | резолв пользователя MAX по номеру |
| POST | `/messages/send` | `{phone, text}` → сообщение в MAX |

Все, кроме `/health`, требуют заголовок `Authorization: Bearer <API_TOKEN>`.

Примеры:

```bash
# поиск
curl "localhost:8080/contacts/search?phone=%2B79991234567" \
  -H "Authorization: Bearer <API_TOKEN>"

# отправка
curl -X POST localhost:8080/messages/send \
  -H "Authorization: Bearer <API_TOKEN>" \
  -H 'Content-Type: application/json' \
  -d '{"phone":"+79991234567","text":"Здравствуйте! На связи менеджер."}'
```

## Деплой на VPS

```bash
sudo cp -r . /opt/max-amocrm-connector
cd /opt/max-amocrm-connector
python -m venv .venv && .venv/bin/pip install -r requirements.txt
sudo cp deploy/max-connector.service /etc/systemd/system/
sudo systemctl enable --now max-connector
```

Сервис слушает `127.0.0.1:8080` — наружу пробрасывай через nginx/Apache c TLS,
amoCRM ходит только по HTTPS.

## Ограничения прототипа (важно)

- **PyMax неофициальный** — нарушает ToS MAX, протокол может меняться. Используй
  отдельный номер, не личный. Пинуй версию `maxapi-python`.
- **Отправить можно не любому номеру**: только тем, кто есть в MAX и не закрыт
  настройками приватности. `404` — штатный кейс. При проблемах попробуй
  `ADD_CONTACT_BEFORE_SEND=true`.
- **Входящие** в прототипе — простой пуш на `AMOCRM_INBOUND_URL` (для полноценной
  переписки в карточке сделки нужен официальный amoCRM **Chats API / amojo** — это
  следующий шаг, не входит в прототип).
- Один аккаунт = один поток. Под нагрузкой нужен rate-limit / очередь.
