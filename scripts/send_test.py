#!/usr/bin/env python3
"""Ручной тест: логин по телефону+SMS и пробная отправка сообщения в MAX.

Запускать в ИНТЕРАКТИВНОМ терминале — при первом логине PyMax спросит SMS-код
(и при необходимости пароль 2FA) через стандартный ввод. Сессия сохраняется в
data/session.db, поэтому повторные запуски проходят без SMS.

Примеры:
    # только логин (создать/проверить сессию), без отправки
    MAX_PHONE=+79990000000 python scripts/send_test.py

    # логин + отправка
    python scripts/send_test.py --phone +79990000000 --to +79991234567 --text "Тест из MAX-моста"

    # резолв номера без отправки (проверить, есть ли человек в MAX)
    python scripts/send_test.py --phone +79990000000 --to +79991234567 --search-only
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys

from pymax import Client


def _display_name(user) -> str | None:
    for n in getattr(user, "names", []) or []:
        if n.name:
            return n.name
        if n.first_name or n.last_name:
            return " ".join(p for p in (n.first_name, n.last_name) if p)
    return None


async def run(args: argparse.Namespace) -> int:
    phone = args.phone or os.environ.get("MAX_PHONE")
    if not phone:
        print("Укажи номер аккаунта-моста: --phone +7... или env MAX_PHONE", file=sys.stderr)
        return 2

    client = Client(
        phone=phone,
        session_name=args.session_name,
        work_dir=args.work_dir,
    )

    exit_code = {"value": 0}

    @client.on_start()
    async def _on_ready(_started_client=None) -> None:
        try:
            me = client.me
            print(f"\n[OK] Авторизация прошла. me_id={me.contact.id} ({_display_name(me.contact)})")

            user_id = args.user_id
            if user_id is None:
                if not args.to:
                    print("Цель не задана (--to / --user-id) — только логин. Сессия в "
                          f"{args.work_dir}/{args.session_name}.")
                    return
                print(f"[..] Ищу {args.to} в MAX...")
                user = await client.search_by_phone(args.to)
                user_id = user.id
                print(f"[OK] Найден: user_id={user_id} ({_display_name(user)}), link={user.link}")
            else:
                print(f"[..] Использую user_id={user_id} напрямую (без поиска по номеру)")

            if args.search_only:
                return

            if args.add_contact:
                print(f"[..] Добавляю user_id={user_id} в контакты (add_contact)...")
                await client.add_contact(user_id)
                print("[OK] add_contact выполнен")

            chat_id = client.get_chat_id(me.contact.id, user_id)
            print(f"[..] chat_id={chat_id}, отправляю сообщение...")
            msg = await client.send_message(chat_id, args.text)
            print(f"[OK] Отправлено. message_id={getattr(msg, 'id', None)}")
        except Exception as exc:  # noqa: BLE001
            exit_code["value"] = 1
            print(f"[ERR] {type(exc).__name__}: {exc}", file=sys.stderr)
        finally:
            await client.stop()

    try:
        await client.start()
    except asyncio.CancelledError:
        # штатное завершение: наш stop() отменил recv-цикл соединения
        pass
    except Exception as exc:  # noqa: BLE001
        # сетевые ошибки уже после успешной/неуспешной операции — не маскируем результат
        if exit_code["value"] == 0:
            print(f"[ERR] connection: {type(exc).__name__}: {exc}", file=sys.stderr)
            exit_code["value"] = 1
    return exit_code["value"]


def main() -> None:
    p = argparse.ArgumentParser(description="MAX: логин по SMS + пробная отправка")
    p.add_argument("--phone", help="номер аккаунта-моста (или env MAX_PHONE)")
    p.add_argument("--to", help="номер получателя для теста")
    p.add_argument("--user-id", type=int, help="слать напрямую по user_id (в обход поиска по номеру)")
    p.add_argument("--text", default="Тестовое сообщение из MAX-моста", help="текст сообщения")
    p.add_argument("--search-only", action="store_true", help="только резолв номера, без отправки")
    p.add_argument(
        "--add-contact",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="добавить получателя в контакты перед отправкой (по умолчанию да)",
    )
    p.add_argument("--work-dir", default=os.environ.get("WORK_DIR", "data"))
    p.add_argument("--session-name", default=os.environ.get("SESSION_NAME", "session.db"))
    p.add_argument("-v", "--verbose", action="store_true", help="подробные логи PyMax")
    args = p.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    os.makedirs(args.work_dir, exist_ok=True)
    raise SystemExit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
