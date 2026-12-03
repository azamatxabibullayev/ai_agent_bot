import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import ErrorEvent

from config import ADMIN_ID, BOT_TOKEN
from database.connection import engine
from handlers.admin import ResetStateMiddleware
from handlers.admin import router as admin_router
from handlers.orders import router as orders_router
from handlers.start import router as start_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


async def on_startup(bot: Bot):
    try:
        await bot.send_message(
            ADMIN_ID,
            "🟢 <b>AI Agent Bot ishga tushdi!</b>\n\n"
            "Bot muvaffaqiyatli ishga tushirildi va buyurtma qabul qilishga tayyor.\n\n"
            "/admin — Admin panel",
        )
    except TelegramAPIError:
        logger.warning("Could not notify admin about startup", exc_info=True)
    logger.info("Bot started")


async def on_shutdown(bot: Bot):
    try:
        await bot.send_message(ADMIN_ID, "🔴 Bot to'xtatildi.")
    except TelegramAPIError:
        logger.warning("Could not notify admin about shutdown", exc_info=True)
    await engine.dispose()
    logger.info("Bot stopped")


async def on_error(event: ErrorEvent) -> bool:
    logger.error("Unhandled error while processing update", exc_info=event.exception)
    update = event.update
    try:
        if update.callback_query:
            await update.callback_query.answer("Xatolik yuz berdi. Keyinroq urinib ko'ring.", show_alert=True)
        elif update.message:
            await update.message.answer("Xatolik yuz berdi. Keyinroq urinib ko'ring.")
    except TelegramAPIError:
        logger.warning("Could not report the error to the user", exc_info=True)
    return True


async def main():
    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())

    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)
    dp.errors.register(on_error)
    dp.message.outer_middleware(ResetStateMiddleware())

    dp.include_router(start_router)
    dp.include_router(admin_router)
    dp.include_router(orders_router)

    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
