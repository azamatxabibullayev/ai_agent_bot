import logging
from dataclasses import dataclass
from typing import Optional

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from ai.agent import MAX_HISTORY_MESSAGES, AIAgent, AIError, format_products_for_ai
from config import ADMIN_ID
from database import crud
from database.connection import AsyncSessionLocal
from database.crud import TransitionResult
from database.models import Order, OrderStatus, Product
from utils.helpers import escape, format_order_for_admin, format_order_for_user, normalize_phone
from utils.keyboards import admin_order_keyboard, confirm_order_keyboard, main_menu_keyboard

logger = logging.getLogger(__name__)

router = Router()
ai_agent = AIAgent()

AI_BUSY_TEXT = "Hozirda bandman. Iltimos, 30 soniyadan keyin qayta yozing."
AI_ERROR_TEXT = "Tizimda uzilish bo'ldi. Birozdan so'ng qayta yozib ko'ring."
ORDER_UNREADABLE_TEXT = (
    "Buyurtma ma'lumotlarini o'qib bo'lmadi. "
    "Iltimos, ism, telefon raqam va manzilingizni qaytadan yozing."
)
PRODUCT_UNAVAILABLE_TEXT = (
    "Tanlangan mahsulot topilmadi yoki sotuvda yo'q. "
    "Iltimos, mahsulotni ro'yxatdan qaytadan tanlang."
)
INVALID_PHONE_TEXT = "Telefon raqami noto'g'ri. Iltimos, uni +998901234567 formatida yuboring."
MISSING_DETAILS_TEXT = "Buyurtma uchun ism va manzil to'liq kerak. Iltimos, ularni yozing."
NOT_FOUND_TEXT = "Buyurtma topilmadi."

CUSTOMER_STATUS_NOTICES = {
    OrderStatus.PENDING: "Bu buyurtma allaqachon tasdiqlangan va operator javobini kutmoqda.",
    OrderStatus.CONFIRMED: "Bu buyurtma allaqachon qabul qilingan.",
    OrderStatus.CANCELLED: "Bu buyurtma bekor qilingan.",
    OrderStatus.NEW: "Bu buyurtma hozir tasdiqlanmaydi.",
}
ADMIN_STATUS_NOTICES = {
    OrderStatus.NEW: "Mijoz bu buyurtmani hali tasdiqlamagan.",
    OrderStatus.PENDING: "Bu buyurtma hali ko'rib chiqilmagan.",
    OrderStatus.CONFIRMED: "Bu buyurtma allaqachon tasdiqlangan.",
    OrderStatus.CANCELLED: "Bu buyurtma allaqachon bekor qilingan.",
}


@dataclass
class OrderRequest:
    product_id: int
    quantity: int
    customer_name: str
    customer_phone: str
    customer_address: str
    notes: Optional[str]


def to_int(value) -> Optional[int]:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def to_text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


async def validate_order(session, data: dict) -> tuple[Optional[OrderRequest], Optional[str], Optional[Product]]:
    product_id = to_int(data.get("product_id"))
    product = await crud.get_product_by_id(session, product_id) if product_id is not None else None
    if product is None or not product.is_available or product.quantity <= 0:
        return None, PRODUCT_UNAVAILABLE_TEXT, None

    quantity = to_int(data.get("quantity", 1))
    if quantity is None or quantity < 1:
        return None, ORDER_UNREADABLE_TEXT, None
    if quantity > product.quantity:
        return None, f"Omborda faqat {product.quantity} ta qolgan. Iltimos, miqdorni qayta ko'rsating.", None

    name = to_text(data.get("customer_name"))
    address = to_text(data.get("customer_address"))
    if not name or not address:
        return None, MISSING_DETAILS_TEXT, None

    phone = normalize_phone(to_text(data.get("customer_phone")))
    if phone is None:
        return None, INVALID_PHONE_TEXT, None

    request = OrderRequest(
        product_id=product.id,
        quantity=quantity,
        customer_name=name[:255],
        customer_phone=phone,
        customer_address=address,
        notes=to_text(data.get("summary")) or None,
    )
    return request, None, product


async def drop_markup(callback: CallbackQuery) -> None:
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except TelegramBadRequest:
        pass


@router.message(F.text == "📋 Mening buyurtmalarim")
@router.message(Command("myorders"))
async def my_orders(message: Message):
    async with AsyncSessionLocal() as session:
        orders = await crud.get_user_orders(session, message.from_user.id, limit=10)

    if not orders:
        await message.answer(
            "📋 Sizda hali buyurtma yo'q.\n"
            "Buyurtma berish uchun shunchaki yozing: <i>\"iPhone 15 kerak\"</i>",
            reply_markup=main_menu_keyboard(),
        )
        return

    text = "📋 <b>SIZNING BUYURTMALARINGIZ:</b>\n\n"
    text += "\n\n".join(format_order_for_user(order) for order in orders)
    await message.answer(text, reply_markup=main_menu_keyboard())


@router.callback_query(F.data.startswith("confirm_order:"))
async def user_confirm_order(callback: CallbackQuery, bot: Bot):
    order_id = int(callback.data.split(":")[1])

    async with AsyncSessionLocal() as session:
        result, order = await crud.customer_confirm_order(session, order_id, callback.from_user.id)

    if result is TransitionResult.NOT_FOUND:
        await callback.answer(NOT_FOUND_TEXT, show_alert=True)
        return

    if result is TransitionResult.WRONG_STATUS:
        await callback.answer(CUSTOMER_STATUS_NOTICES[order.status], show_alert=True)
        await drop_markup(callback)
        return

    if result is TransitionResult.OUT_OF_STOCK:
        await callback.message.edit_text(
            "😔 Afsuski, bu mahsulot omborda yetarli qolmadi, buyurtma bekor qilindi.\n"
            "Boshqa mahsulot tanlash uchun yozing."
        )
        await callback.answer("Mahsulot qolmadi", show_alert=True)
        return

    try:
        await bot.send_message(
            ADMIN_ID,
            f"🔔 <b>YANGI TASDIQLANGAN BUYURTMA!</b>\n\n{format_order_for_admin(order, order.user)}",
            reply_markup=admin_order_keyboard(order.id),
        )
    except TelegramAPIError:
        logger.exception("Failed to notify admin about order %s", order.id)

    await callback.message.edit_text(
        f"✅ <b>Buyurtmangiz qabul qilindi!</b>\n\n"
        f"📦 {escape(order.product_name)}\n"
        f"🔢 Miqdor: {order.quantity} ta\n\n"
        f"Tez orada operator siz bilan bog'lanadi. 📞"
    )
    await callback.answer("Buyurtma tasdiqlandi! ✅")


@router.callback_query(F.data.startswith("cancel_order:"))
async def user_cancel_order(callback: CallbackQuery):
    order_id = int(callback.data.split(":")[1])

    async with AsyncSessionLocal() as session:
        result, order = await crud.customer_cancel_order(session, order_id, callback.from_user.id)

    if result is TransitionResult.NOT_FOUND:
        await callback.answer(NOT_FOUND_TEXT, show_alert=True)
        return

    if result is TransitionResult.WRONG_STATUS:
        await callback.answer(CUSTOMER_STATUS_NOTICES[order.status], show_alert=True)
        await drop_markup(callback)
        return

    await callback.message.edit_text(
        "❌ Buyurtma bekor qilindi.\n\nYana buyurtma bermoqchi bo'lsangiz, yozing!"
    )
    await callback.answer("Bekor qilindi")


async def notify_customer(bot: Bot, order: Order, text: str) -> None:
    try:
        await bot.send_message(order.user.telegram_id, text)
    except TelegramAPIError:
        logger.warning("Failed to notify customer about order %s", order.id)


@router.callback_query(F.data.startswith("admin_confirm:"))
async def admin_confirm_order(callback: CallbackQuery, bot: Bot):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return

    order_id = int(callback.data.split(":")[1])

    async with AsyncSessionLocal() as session:
        result, order = await crud.admin_confirm_order(session, order_id)

    if result is TransitionResult.NOT_FOUND:
        await callback.answer(NOT_FOUND_TEXT, show_alert=True)
        return

    if result is TransitionResult.WRONG_STATUS:
        await callback.answer(ADMIN_STATUS_NOTICES[order.status], show_alert=True)
        await drop_markup(callback)
        return

    await notify_customer(
        bot,
        order,
        f"🎉 <b>Xushxabar!</b>\n\n"
        f"Sizning buyurtmangiz <b>#{order.id}</b> tasdiqlandi!\n"
        f"📦 {escape(order.product_name)}\n\n"
        f"Tez orada yetkazib beriladi. 🚚",
    )
    await callback.message.edit_text(
        callback.message.html_text + "\n\n✅ <b>ADMIN TOMONIDAN TASDIQLANDI</b>"
    )
    await callback.answer("Tasdiqlandi ✅")


@router.callback_query(F.data.startswith("admin_cancel:"))
async def admin_cancel_order(callback: CallbackQuery, bot: Bot):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q!", show_alert=True)
        return

    order_id = int(callback.data.split(":")[1])

    async with AsyncSessionLocal() as session:
        result, order = await crud.admin_cancel_order(session, order_id)

    if result is TransitionResult.NOT_FOUND:
        await callback.answer(NOT_FOUND_TEXT, show_alert=True)
        return

    if result is TransitionResult.WRONG_STATUS:
        await callback.answer(ADMIN_STATUS_NOTICES[order.status], show_alert=True)
        await drop_markup(callback)
        return

    await notify_customer(
        bot,
        order,
        f"😔 Buyurtmangiz <b>#{order.id}</b> rad etildi.\n\n"
        f"Boshqa mahsulot tanlash uchun yozing yoki operator bilan bog'laning.",
    )
    await callback.message.edit_text(
        callback.message.html_text + "\n\n❌ <b>ADMIN TOMONIDAN RAD ETILDI</b>"
    )
    await callback.answer("Rad etildi ❌")


@router.message(F.text == "🛍 Buyurtma berish")
async def start_order(message: Message):
    await message.answer(
        "🛍 <b>Buyurtma berish</b>\n\n"
        "Qaysi mahsulot kerakligini yozing.\n"
        "Masalan:\n"
        "• <i>iPhone 15 kerak</i>\n"
        "• <i>256GB qora iPhone 15 Pro bor mi?</i>\n"
        "• <i>10 million atrofida telefon taklif qiling</i>\n\n"
        "AI assistant sizga yordam beradi! 🤖",
        reply_markup=main_menu_keyboard(),
    )


@router.message(F.text & ~F.text.startswith("/"))
async def ai_chat_handler(message: Message, bot: Bot):
    await bot.send_chat_action(message.chat.id, "typing")
    telegram_id = message.from_user.id

    async with AsyncSessionLocal() as session:
        user = await crud.get_or_create_user(
            session,
            telegram_id=telegram_id,
            username=message.from_user.username,
            full_name=message.from_user.full_name,
        )
        products = await crud.get_available_products(session)
        history = await crud.get_conversation_history(session, telegram_id, limit=MAX_HISTORY_MESSAGES)

        try:
            reply = await ai_agent.get_response(
                user_message=message.text,
                history=[(item.role, item.message) for item in history],
                products_info=format_products_for_ai(products),
            )
        except AIError as error:
            await message.answer(AI_BUSY_TEXT if error.rate_limited else AI_ERROR_TEXT)
            return

        order_request = None
        product = None
        failure_text = None
        wants_order = reply.order_invalid or bool(reply.order and reply.order.get("ready") is True)

        if reply.order_invalid:
            failure_text = ORDER_UNREADABLE_TEXT
        elif wants_order:
            order_request, failure_text, product = await validate_order(session, reply.order)

        if failure_text:
            await crud.save_exchange(session, telegram_id, message.text, failure_text)
            await message.answer(failure_text, reply_markup=main_menu_keyboard())
            return

        if order_request is None:
            answer_text = reply.text or AI_ERROR_TEXT
            await crud.save_exchange(session, telegram_id, message.text, answer_text)
            await message.answer(escape(answer_text), reply_markup=main_menu_keyboard())
            return

        await crud.save_exchange(session, telegram_id, message.text, reply.text or "Buyurtma tayyor.")

        order = await crud.create_order(
            session,
            user_id=user.id,
            product=product,
            quantity=order_request.quantity,
            customer_name=order_request.customer_name,
            customer_phone=order_request.customer_phone,
            customer_address=order_request.customer_address,
            notes=order_request.notes,
        )
        await crud.update_user_contact(
            session,
            telegram_id,
            phone_number=order_request.customer_phone,
            address=order_request.customer_address,
            full_name=order_request.customer_name,
        )

    if reply.text:
        await message.answer(escape(reply.text), reply_markup=main_menu_keyboard())

    await message.answer(
        f"📋 <b>BUYURTMA MA'LUMOTLARI:</b>\n"
        f"📦 Mahsulot: {escape(order.product_name)}\n"
        f"🔢 Miqdor: {order.quantity} ta\n"
        f"👤 Ism: {escape(order.customer_name)}\n"
        f"📱 Telefon: {escape(order.customer_phone)}\n"
        f"📍 Manzil: {escape(order.customer_address)}\n\n"
        f"Buyurtmani tasdiqlaymizmi?",
        reply_markup=confirm_order_keyboard(order.id),
    )
