"""Проброс входящих сообщений из MAX в amoCRM.

Прототип шлёт POST на сконфигурированный URL (вебхук amoCRM или промежуточный
сервис). Привязка к сделке/контакту по номеру — на стороне amoCRM.
"""

from __future__ import annotations

import logging

import httpx

logger = logging.getLogger("amocrm")


class AmoCRMClient:
    def __init__(self, url: str, token: str) -> None:
        self.url = url
        self.token = token

    async def push_incoming(self, payload: dict) -> None:
        if not self.url:
            logger.info("AMOCRM_INBOUND_URL не задан, входящее только логируется: %s", payload)
            return
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(self.url, json=payload, headers=headers)
                resp.raise_for_status()
                logger.info("входящее проброшено в amoCRM (%s)", resp.status_code)
        except Exception:
            logger.exception("не удалось отправить входящее в amoCRM")
