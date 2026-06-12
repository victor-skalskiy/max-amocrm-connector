"""FastAPI-коннектор MAX ↔ amoCRM.

Эндпоинты (все, кроме /health, требуют Bearer API_TOKEN):
  GET  /health                 — статус моста / ожидание SMS / me_id
  POST /auth/code              — отдать SMS-код при первом логине
  POST /auth/password          — отдать пароль 2FA (если MAX потребует)
  GET  /contacts/search?phone= — резолв пользователя MAX по номеру
  POST /messages/send          — исходящее: {phone, text} -> сообщение в MAX
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException

from . import schemas
from .amocrm import AmoCRMClient
from .config import Settings
from .max_bridge import MaxBridge

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("connector")

settings = Settings()
amocrm = AmoCRMClient(settings.amocrm_inbound_url, settings.amocrm_inbound_token)


def _display_name(user) -> str | None:
    for n in getattr(user, "names", []) or []:
        if n.name:
            return n.name
        if n.first_name or n.last_name:
            return " ".join(p for p in (n.first_name, n.last_name) if p)
    return None


async def on_incoming(message, client) -> None:
    """Входящее из MAX -> в amoCRM (двусторонний канал)."""
    sender_id = message.sender
    phone = None
    name = None
    try:
        users = await client.fetch_users([sender_id]) if sender_id else []
        if users:
            phone = users[0].phone
            name = _display_name(users[0])
    except Exception:
        logger.exception("не удалось дозагрузить отправителя %s", sender_id)

    await amocrm.push_incoming(
        {
            "max_user_id": sender_id,
            "phone": phone,
            "name": name,
            "chat_id": message.chat_id,
            "text": message.text,
            "message_id": message.id,
        }
    )


bridge = MaxBridge(settings, on_incoming)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await bridge.start()
    yield
    await bridge.stop()


app = FastAPI(title="MAX ↔ amoCRM connector", version="0.1.0", lifespan=lifespan)


def auth(authorization: str | None = Header(default=None)) -> None:
    if authorization != f"Bearer {settings.api_token}":
        raise HTTPException(status_code=401, detail="invalid API token")


def _require_ready() -> None:
    if not bridge.ready.is_set():
        raise HTTPException(
            status_code=503,
            detail="MAX client не готов (идёт авторизация — см. /health и /auth/code)",
        )


@app.get("/health")
async def health():
    return {
        "max_ready": bridge.ready.is_set(),
        "awaiting_sms": bridge.sms.waiting,
        "awaiting_2fa": bridge.pwd.waiting,
        "me_id": bridge.me_id,
    }


@app.post("/auth/code")
async def submit_code(req: schemas.CodeRequest, _: None = Depends(auth)):
    if not bridge.sms.submit_code(req.code):
        raise HTTPException(status_code=409, detail="нет ожидающего запроса SMS-кода")
    return {"ok": True}


@app.post("/auth/password")
async def submit_password(req: schemas.PasswordRequest, _: None = Depends(auth)):
    if not bridge.pwd.submit(req.password):
        raise HTTPException(status_code=409, detail="нет ожидающего запроса 2FA")
    return {"ok": True}


@app.get("/contacts/search", response_model=schemas.ContactResponse)
async def search_contact(phone: str, _: None = Depends(auth)):
    _require_ready()
    try:
        user = await bridge.search_by_phone(phone)
    except Exception as exc:
        logger.info("поиск по номеру %s не дал результата: %s", phone, exc)
        raise HTTPException(status_code=404, detail="пользователь не найден в MAX")
    return schemas.ContactResponse(
        found=True,
        user_id=user.id,
        name=_display_name(user),
        phone=user.phone,
        link=user.link,
    )


@app.post("/messages/send", response_model=schemas.SendResponse)
async def send_message(req: schemas.SendRequest, _: None = Depends(auth)):
    _require_ready()
    try:
        user_id, chat_id, msg = await bridge.send_to_phone(
            req.phone, req.text, add_contact=settings.add_contact_before_send
        )
    except Exception as exc:
        logger.info("отправка на %s не удалась: %s", req.phone, exc)
        raise HTTPException(
            status_code=404,
            detail="не удалось отправить — пользователь не найден в MAX или закрыт настройками приватности",
        )
    return schemas.SendResponse(
        ok=True,
        user_id=user_id,
        chat_id=chat_id,
        message_id=getattr(msg, "id", None),
    )
