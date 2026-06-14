"""Premium obuna — TG Stars (XTR) orqali to'lov.

Hozircha config.enable_premium=False bilan O'CHIQ. Butun oqim tayyor:
userlar ko'paygach .env da ENABLE_PREMIUM=true qilib yoqasiz. AI tahlili
qo'shilgach premium unga kalit bo'ladi.

TG Stars: aiogram send_invoice'da currency="XTR" va provider_token="" (Stars
uchun provider token shart emas) ishlatiladi.
"""
import logging

from aiogram import Router, F
from aiogram.types import (
    Message,
    LabeledPrice,
    PreCheckoutQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from aiogram.filters import Command

log = logging.getLogger("premium")


class Premium:
    def __init__(self, config, storage):
        self.config = config
        self.storage = storage
        self.router = Router(name="premium")
        self._register()

    def _register(self) -> None:
        self.router.message(Command("premium"))(self.cmd_premium)
        self.router.pre_checkout_query()(self.on_pre_checkout)
        self.router.message(F.successful_payment)(self.on_paid)

    async def cmd_premium(self, message: Message) -> None:
        if not self.config.enable_premium:
            await message.answer(
                "⭐ <b>Premium tez orada!</b>\n\n"
                "Premium obuna AI yordamida chuqur bozor tahlili imkonini beradi. "
                "Hozircha tayyorlanmoqda — kuzatib boring."
            )
            return

        # Premium yoqilgan — TG Stars invoice yuboramiz.
        await message.answer_invoice(
            title="Premium obuna (1 oy)",
            description=(
                "AI yordamida chuqur bozor tahlili, shaxsiy signallar va "
                "kengaytirilgan prognozlar."
            ),
            payload=f"premium_{message.from_user.id}",
            currency="XTR",  # Telegram Stars
            prices=[LabeledPrice(label="Premium 1 oy", amount=self.config.premium_price_stars)],
            provider_token="",  # Stars uchun bo'sh
        )

    async def on_pre_checkout(self, query: PreCheckoutQuery) -> None:
        # To'lovni tasdiqlaymiz (har doim ok — tovar raqamli).
        await query.answer(ok=True)

    async def on_paid(self, message: Message) -> None:
        user = message.from_user
        await self.storage.grant_premium(
            user.id, user.username, self.config.premium_days, source="stars"
        )
        log.info("Premium berildi (Stars): %s", user.id)
        await message.answer(
            f"✅ <b>Premium faollashtirildi!</b> ({self.config.premium_days} kun)\n"
            "Rahmat! Endi kengaytirilgan tahlillardan foydalanishingiz mumkin."
        )


def premium_badge_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="⭐ Premium", callback_data="show_premium")]]
    )
