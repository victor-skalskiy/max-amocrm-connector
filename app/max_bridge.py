"""Мост к мессенджеру MAX поверх PyMax (maxapi-python).

Один аккаунт MAX работает шлюзом: резолвит получателя по номеру телефона,
шлёт исходящие и пробрасывает входящие во внешний обработчик (amoCRM).
"""

from __future__ import annotations

import asyncio
import logging
from typing import Awaitable, Callable

from pymax import Client

logger = logging.getLogger("max_bridge")

# Тип обработчика входящих: (Message, Client) -> awaitable
IncomingHandler = Callable[[object, Client], Awaitable[None]]


class _FutureProvider:
    """База для headless-провайдеров: значение приходит не из консоли, а через HTTP."""

    def __init__(self, label: str) -> None:
        self._label = label
        self._future: asyncio.Future[str] | None = None
        self.waiting = False

    async def _await_value(self, prompt_ctx: str) -> str:
        loop = asyncio.get_running_loop()
        self._future = loop.create_future()
        self.waiting = True
        logger.warning("%s requested for %s — submit it via HTTP", self._label, prompt_ctx)
        try:
            return await self._future
        finally:
            self.waiting = False

    def submit(self, value: str) -> bool:
        if self._future and not self._future.done():
            self._future.set_result(value.strip())
            return True
        return False


class WebSmsCodeProvider(_FutureProvider):
    """SMS-код доставляется через POST /auth/code вместо input()."""

    def __init__(self) -> None:
        super().__init__("SMS code")

    async def get_code(self, phone: str) -> str:
        return await self._await_value(phone)

    def submit_code(self, code: str) -> bool:
        return self.submit(code)


class WebPasswordProvider(_FutureProvider):
    """Пароль 2FA доставляется через POST /auth/password (если MAX его потребует)."""

    def __init__(self) -> None:
        super().__init__("2FA password")

    async def get_password(self, hint: str | None = None) -> str:
        return await self._await_value(hint or "account")


class MaxBridge:
    def __init__(self, settings, on_incoming: IncomingHandler) -> None:
        self.settings = settings
        self.sms = WebSmsCodeProvider()
        self.pwd = WebPasswordProvider()
        self.ready = asyncio.Event()
        self._on_incoming = on_incoming
        self._task: asyncio.Task | None = None
        # кэш phone -> user_id: поиск по номеру для не-контактов лимитируется,
        # после первого резолва + add_contact id стабилен, лукап больше не нужен
        self._phone_cache: dict[str, int] = {}

        self.client = Client(
            phone=settings.max_phone,
            session_name=settings.session_name,
            work_dir=settings.work_dir,
            sms_code_provider=self.sms,
            password_provider=self.pwd,
        )
        self._register_handlers()

    # --- lifecycle ---

    def _register_handlers(self) -> None:
        @self.client.on_start()
        async def _on_start(_started_client=None) -> None:
            self.ready.set()
            me = self.client.me
            logger.info("MAX client ready, me_id=%s", me.contact.id if me else None)

        @self.client.on_message()
        async def _on_message(message, client: Client) -> None:
            me = client.me
            # игнорируем собственные исходящие
            if me and message.sender == me.contact.id:
                return
            try:
                await self._on_incoming(message, client)
            except Exception:
                logger.exception("incoming handler failed")

    async def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="max-client")

    async def _run(self) -> None:
        try:
            await self.client.start()  # коннект + авторизация + цикл обработки
        except Exception:
            logger.exception("MAX client crashed")
            self.ready.clear()

    async def stop(self) -> None:
        try:
            await self.client.stop()
        except Exception:
            logger.exception("error on stop")

    # --- helpers ---

    @property
    def me_id(self) -> int | None:
        me = self.client.me
        return me.contact.id if me else None

    async def search_by_phone(self, phone: str):
        """Резолв пользователя MAX по номеру. Бросает исключение, если не найден."""
        return await self.client.search_by_phone(phone)

    async def resolve_user_id(self, phone: str) -> int:
        """phone -> user_id с кэшем. Лукап по номеру дёргаем только при промахе."""
        cached = self._phone_cache.get(phone)
        if cached is not None:
            return cached
        user = await self.client.search_by_phone(phone)  # raises -> not found
        self._phone_cache[phone] = user.id
        return user.id

    async def send_to_phone(self, phone: str, text: str, *, add_contact: bool = True):
        user_id = await self.resolve_user_id(phone)
        if add_contact:
            # для не-контактов отправка не пройдёт без добавления; для контактов — no-op
            await self.client.add_contact(user_id)
        chat_id = self.client.get_chat_id(self.me_id, user_id)
        msg = await self.client.send_message(chat_id, text)
        return user_id, chat_id, msg
