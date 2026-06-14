"""Majburiy obuna — bot funksiyalari faqat kanal a'zolariga ochiladi.

aiogram middleware har bir xabardan oldin foydalanuvchi kanalga obuna ekanini
tekshiradi. Obuna bo'lmagan bo'lsa — xabarni to'xtatadi va obuna tugmasini
ko'rsatadi. Bu — kanalingiz o'sishining texnik dvigateli.
"""
from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import (
    Message,
    CallbackQuery,
    TelegramObject,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from aiogram.exceptions import TelegramBadRequest

log = logging.getLogger("subscription")

# A'zolik hisoblanadigan statuslar (chiqib ketgan/banlangan emas)
_MEMBER_STATUSES = {"member", "administrator", "creator"}


async def is_subscribed(bot, channel_id: str, user_id: int) -> bool:
    """Foydalanuvchi kanalga obuna bo'lganmi? Bot kanalда admin bo'lishi shart."""
    try:
        member = await bot.get_chat_member(chat_id=channel_id, user_id=user_id)
        return member.status in _MEMBER_STATUSES
    except TelegramBadRequest as exc:
        # Bot kanalда admin emas yoki channel_id noto'g'ri — gate'ni ochiq qoldiramiz,
        # lekin ogohlantirib qo'yamiz (botни blok qilib qo'ymaslik uchun).
        log.warning("Obunani tekshirib bo'lmadi (%s). Bot kanalда adminmi?", exc)
        return True


def _subscribe_keyboard(channel_url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="\U0001F4E2 Kanalga obuna bo'lish", url=channel_url)],
            [InlineKeyboardButton(text="✅ Obuna bo'ldim", callback_data="check_sub")],
        ]
    )


class SubscriptionMiddleware(BaseMiddleware):
    def __init__(self, config):
        self.config = config

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        # Gate o'chirilgan yoki kanal sozlanmagan bo'lsa — o'tkazib yuboramiz.
        if not self.config.require_subscription or not self.config.channel_id:
            return await handler(event, data)

        user = data.get("event_from_user")
        if user is None:
            return await handler(event, data)

        # Adminlar gate'dan o'tmaydi.
        if str(user.id) in self.config.admin_ids:
            return await handler(event, data)

        bot = data["bot"]
        if await is_subscribed(bot, self.config.channel_id, user.id):
            return await handler(event, data)

        # Obuna emas — bloklash va tugma ko'rsatish.
        text = (
            "\U0001F512 <b>Botdan foydalanish uchun avval kanalga obuna bo'ling.</b>\n\n"
            "Kanalda kunlik bozor tahlili va prognozlar chiqib turadi — "
            "obuna bo'lgach, pastdagi tugmani bosing."
        )
        kb = _subscribe_keyboard(self.config.channel_url or self._fallback_url())
        if isinstance(event, CallbackQuery):
            await event.answer("Hali obuna ko'rinmadi. Obuna bo'lib, qayta urinib ko'ring.", show_alert=True)
        elif isinstance(event, Message):
            await event.answer(text, reply_markup=kb)
        return None  # handler chaqirilmaydi

    def _fallback_url(self) -> str:
        cid = self.config.channel_id.lstrip("@")
        return f"https://t.me/{cid}"
