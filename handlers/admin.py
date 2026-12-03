import asyncio
import logging
from typing import Optional

from aiogram import BaseMiddleware, Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from config import ADMIN_ID
from database import crud
from database.connection import AsyncSessionLocal
from database.models import OrderStatus
from utils.helpers import (
    chunk_text, escape, format_price, format_product_list_for_admin, parse_int,
    STATUS_LABELS,
)
from utils.keyboards import (
    CANCEL_TEXT, MENU_BUTTONS, broadcast_confirm_keyboard, cancel_keyboard, main_menu_keyboard,
)

logger = logging.getLogger(__name__)

router = Router()
router.message.filter(F.from_user.id == ADMIN_ID)
router.callback_query.filter(F.from_user.id == ADMIN_ID)

MAX_PRICE = 1_000_000_000
MAX_QUANTITY = 100_000
MAX_BROADCAST_LENGTH = 4000
BROADCAST_DELAY = 0.05
SKIP_TEXT = "-"


class ResetStateMiddleware(BaseMiddleware):
    async def __call__(self, handler, event: Message, data):
        text = event.text or ""
        is_other_action = (text.startswith("/") and not text.startswith("/cancel")) or text in MENU_BUTTONS
        if is_other_action and event.from_user and event.from_user.id == ADMIN_ID:
            await data["state"].clear()
        return await handler(event, data)


class AddProduct(StatesGroup):
    name = State()
    model = State()
    color = State()
    storage = State()
    price = State()
    quantity = State()
    description = State()


class EditProduct(StatesGroup):
    product_id = State()
    value = State()


class Broadcast(StatesGroup):
    text = State()
    confirm = State()


def read_text(message: Message, max_length: int, optional: bool = False) -> tuple[bool, Optional[str]]:
    text = (message.text or "").strip()
    if optional and text == SKIP_TEXT:
        return True, None
    if not text or len(text) > max_length:
        return False, None
    return True, text


@router.message(Command("admin"))
async def admin_panel(message: Message):
    await message.answer(
        "🔧 <b>ADMIN PANEL</b>\n\n"
        "/stats — Statistika\n"
        "/all_orders — Oxirgi buyurtmalar\n"
        "/products_admin — Barcha mahsulotlar\n"
        "/add_product — Mahsulot qo'shish\n"
        "/set_price — Narxni o'zgartirish\n"
        "/set_stock — Sonini o'zgartirish\n"
        "/toggle_product — Sotuvdan olish yoki qaytarish\n"
        "/broadcast — Barcha foydalanuvchilarga xabar\n"
        "/cancel — Joriy amalni bekor qilish"
    )


@router.message(Command("cancel"), StateFilter("*"))
@router.message(F.text == CANCEL_TEXT, StateFilter("*"))
async def cancel_action(message: Message, state: FSMContext):
    if await state.get_state() is None:
        await message.answer("Bekor qilinadigan amal yo'q.", reply_markup=main_menu_keyboard())
        return
    await state.clear()
    await message.answer("Amal bekor qilindi.", reply_markup=main_menu_keyboard())


@router.message(Command("stats"))
async def admin_stats(message: Message):
    async with AsyncSessionLocal() as session:
        stats = await crud.get_order_stats(session)

    by_status = stats["by_status"]
    total_orders = sum(by_status.values())
    await message.answer(
        f"📊 <b>STATISTIKA</b>\n\n"
        f"👥 Jami foydalanuvchilar: <b>{stats['users']}</b>\n\n"
        f"🛒 Jami buyurtmalar: <b>{total_orders}</b>\n"
        f"⏳ Kutilayotgan: <b>{by_status.get(OrderStatus.PENDING, 0)}</b>\n"
        f"✅ Tasdiqlangan: <b>{by_status.get(OrderStatus.CONFIRMED, 0)}</b>\n"
        f"❌ Bekor qilingan: <b>{by_status.get(OrderStatus.CANCELLED, 0)}</b>\n\n"
        f"📦 Ombordagi mahsulotlar: <b>{stats['stock']} ta</b>"
    )


@router.message(Command("all_orders"))
async def all_orders(message: Message):
    async with AsyncSessionLocal() as session:
        orders = await crud.get_recent_orders(session, limit=20)

    if not orders:
        await message.answer("Hali buyurtma yo'q.")
        return

    lines = ["📋 <b>OXIRGI 20 TA BUYURTMA:</b>\n"]
    for order in orders:
        customer = order.customer_name or "Noma'lum"
        lines.append(
            f"{STATUS_LABELS[order.status]} #{order.id} — {escape(order.product_name)} "
            f"({order.quantity} ta) — {escape(customer)}"
        )
    for chunk in chunk_text("\n".join(lines)):
        await message.answer(chunk)


@router.message(Command("products_admin"))
async def admin_products(message: Message):
    async with AsyncSessionLocal() as session:
        products = await crud.get_all_products(session)

    for chunk in chunk_text(format_product_list_for_admin(products)):
        await message.answer(chunk)


@router.message(Command("add_product"))
async def add_product_start(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(AddProduct.name)
    await message.answer(
        "Mahsulot nomini kiriting (masalan: iPhone 15):", reply_markup=cancel_keyboard()
    )


@router.message(AddProduct.name)
async def add_product_name(message: Message, state: FSMContext):
    valid, text = read_text(message, 255)
    if not valid:
        await message.answer("Nom bo'sh bo'lmasligi va 255 belgidan oshmasligi kerak. Qayta kiriting:")
        return
    await state.update_data(name=text)
    await state.set_state(AddProduct.model)
    await message.answer("Modelni kiriting (masalan: iPhone 15 128GB):")


@router.message(AddProduct.model)
async def add_product_model(message: Message, state: FSMContext):
    valid, text = read_text(message, 255)
    if not valid:
        await message.answer("Model bo'sh bo'lmasligi va 255 belgidan oshmasligi kerak. Qayta kiriting:")
        return
    await state.update_data(model=text)
    await state.set_state(AddProduct.color)
    await message.answer(f"Rangini kiriting (o'tkazib yuborish uchun {SKIP_TEXT}):")


@router.message(AddProduct.color)
async def add_product_color(message: Message, state: FSMContext):
    valid, text = read_text(message, 100, optional=True)
    if not valid:
        await message.answer("Rang 100 belgidan oshmasligi kerak. Qayta kiriting:")
        return
    await state.update_data(color=text)
    await state.set_state(AddProduct.storage)
    await message.answer(f"Xotirasini kiriting (masalan: 128GB, o'tkazib yuborish uchun {SKIP_TEXT}):")


@router.message(AddProduct.storage)
async def add_product_storage(message: Message, state: FSMContext):
    valid, text = read_text(message, 50, optional=True)
    if not valid:
        await message.answer("Xotira 50 belgidan oshmasligi kerak. Qayta kiriting:")
        return
    await state.update_data(storage=text)
    await state.set_state(AddProduct.price)
    await message.answer("Narxini so'mda kiriting (faqat raqam, masalan: 12500000):")


@router.message(AddProduct.price)
async def add_product_price(message: Message, state: FSMContext):
    price = parse_int(message.text or "", 1, MAX_PRICE)
    if price is None:
        await message.answer(f"Narx 1 dan {format_price(MAX_PRICE)} gacha butun son bo'lishi kerak. Qayta kiriting:")
        return
    await state.update_data(price=price)
    await state.set_state(AddProduct.quantity)
    await message.answer("Ombordagi sonini kiriting:")


@router.message(AddProduct.quantity)
async def add_product_quantity(message: Message, state: FSMContext):
    quantity = parse_int(message.text or "", 0, MAX_QUANTITY)
    if quantity is None:
        await message.answer(f"Soni 0 dan {MAX_QUANTITY} gacha butun son bo'lishi kerak. Qayta kiriting:")
        return
    await state.update_data(quantity=quantity)
    await state.set_state(AddProduct.description)
    await message.answer(f"Tavsifni kiriting (o'tkazib yuborish uchun {SKIP_TEXT}):")


@router.message(AddProduct.description)
async def add_product_description(message: Message, state: FSMContext):
    valid, text = read_text(message, 2000, optional=True)
    if not valid:
        await message.answer("Tavsif 2000 belgidan oshmasligi kerak. Qayta kiriting:")
        return

    data = await state.get_data()
    await state.clear()

    async with AsyncSessionLocal() as session:
        product = await crud.create_product(
            session,
            name=data["name"],
            model=data["model"],
            color=data["color"],
            storage=data["storage"],
            price=data["price"],
            quantity=data["quantity"],
            description=text,
        )

    await message.answer(
        f"✅ Mahsulot qo'shildi.\n\n"
        f"ID: <b>{product.id}</b>\n"
        f"{escape(product.model)} — {format_price(product.price)} so'm, {product.quantity} ta",
        reply_markup=main_menu_keyboard(),
    )


async def start_edit(message: Message, state: FSMContext, action: str, prompt: str):
    await state.clear()
    async with AsyncSessionLocal() as session:
        products = await crud.get_all_products(session)

    if not products:
        await message.answer("Mahsulotlar yo'q. Avval /add_product bilan qo'shing.")
        return

    await state.set_state(EditProduct.product_id)
    await state.update_data(action=action)
    for chunk in chunk_text(format_product_list_for_admin(products)):
        await message.answer(chunk)
    await message.answer(prompt, reply_markup=cancel_keyboard())


@router.message(Command("set_price"))
async def set_price_start(message: Message, state: FSMContext):
    await start_edit(message, state, "price", "Narxi o'zgaradigan mahsulot ID raqamini yuboring:")


@router.message(Command("set_stock"))
async def set_stock_start(message: Message, state: FSMContext):
    await start_edit(message, state, "stock", "Soni o'zgaradigan mahsulot ID raqamini yuboring:")


@router.message(Command("toggle_product"))
async def toggle_start(message: Message, state: FSMContext):
    await start_edit(message, state, "toggle", "Sotuvdan olinadigan yoki qaytariladigan mahsulot ID raqamini yuboring:")


@router.message(EditProduct.product_id)
async def edit_product_id(message: Message, state: FSMContext):
    product_id = parse_int(message.text or "", 1, 2_147_483_647)
    async with AsyncSessionLocal() as session:
        product = await crud.get_product_by_id(session, product_id) if product_id else None
        if product is None:
            await message.answer("Bunday ID li mahsulot topilmadi. Qayta kiriting:")
            return

        data = await state.get_data()
        if data["action"] == "toggle":
            updated = await crud.toggle_product_availability(session, product.id)
            await state.clear()
            state_text = "sotuvga qaytarildi" if updated.is_available else "sotuvdan olindi"
            await message.answer(
                f"✅ {escape(updated.model)} {state_text}.", reply_markup=main_menu_keyboard()
            )
            return

    await state.update_data(product_id=product.id)
    await state.set_state(EditProduct.value)
    if data["action"] == "price":
        await message.answer(
            f"{escape(product.model)}: joriy narx {format_price(product.price)} so'm.\n"
            f"Yangi narxni kiriting:"
        )
    else:
        await message.answer(
            f"{escape(product.model)}: joriy soni {product.quantity} ta.\nYangi sonini kiriting:"
        )


@router.message(EditProduct.value)
async def edit_product_value(message: Message, state: FSMContext):
    data = await state.get_data()
    is_price = data["action"] == "price"

    if is_price:
        value = parse_int(message.text or "", 1, MAX_PRICE)
        error = f"Narx 1 dan {format_price(MAX_PRICE)} gacha butun son bo'lishi kerak. Qayta kiriting:"
    else:
        value = parse_int(message.text or "", 0, MAX_QUANTITY)
        error = f"Soni 0 dan {MAX_QUANTITY} gacha butun son bo'lishi kerak. Qayta kiriting:"
    if value is None:
        await message.answer(error)
        return

    await state.clear()
    async with AsyncSessionLocal() as session:
        if is_price:
            updated = await crud.set_product_price(session, data["product_id"], value)
        else:
            updated = await crud.set_product_quantity(session, data["product_id"], value)

    if not updated:
        await message.answer("Mahsulot topilmadi.", reply_markup=main_menu_keyboard())
        return
    result_text = f"narxi {format_price(value)} so'm" if is_price else f"soni {value} ta"
    await message.answer(f"✅ Mahsulot (ID {data['product_id']}) {result_text} qilib o'zgartirildi.", reply_markup=main_menu_keyboard())


@router.message(Command("broadcast"))
async def broadcast_start(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(Broadcast.text)
    await message.answer(
        "Barcha foydalanuvchilarga yuboriladigan xabar matnini kiriting:",
        reply_markup=cancel_keyboard(),
    )


@router.message(Broadcast.text)
async def broadcast_text(message: Message, state: FSMContext):
    valid, text = read_text(message, MAX_BROADCAST_LENGTH)
    if not valid:
        await message.answer(
            f"Matn bo'sh bo'lmasligi va {MAX_BROADCAST_LENGTH} belgidan oshmasligi kerak. Qayta kiriting:"
        )
        return

    async with AsyncSessionLocal() as session:
        recipients = len(await crud.get_user_telegram_ids(session))

    await state.update_data(text=text)
    await state.set_state(Broadcast.confirm)
    await message.answer(
        f"Quyidagi xabar {recipients} ta foydalanuvchiga yuboriladi:\n\n{escape(text)}",
        reply_markup=broadcast_confirm_keyboard(),
    )


@router.callback_query(Broadcast.confirm, F.data == "broadcast_cancel")
async def broadcast_cancel(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer("Yuborish bekor qilindi.", reply_markup=main_menu_keyboard())
    await callback.answer()


async def send_one(bot: Bot, chat_id: int, text: str) -> bool:
    for _ in range(2):
        try:
            await bot.send_message(chat_id, text, parse_mode=None)
            return True
        except TelegramRetryAfter as error:
            await asyncio.sleep(error.retry_after)
        except TelegramAPIError as error:
            logger.info("Broadcast to %s failed: %s", chat_id, error)
            return False
    return False


@router.callback_query(Broadcast.confirm, F.data == "broadcast_confirm")
async def broadcast_confirm(callback: CallbackQuery, state: FSMContext, bot: Bot):
    text = (await state.get_data())["text"]
    await state.clear()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("Yuborish boshlandi")

    async with AsyncSessionLocal() as session:
        recipients = await crud.get_user_telegram_ids(session)

    sent = failed = 0
    for chat_id in recipients:
        if await send_one(bot, chat_id, text):
            sent += 1
        else:
            failed += 1
        await asyncio.sleep(BROADCAST_DELAY)

    await callback.message.answer(
        f"📢 Yuborish yakunlandi.\n\nYuborildi: <b>{sent}</b>\nXato: <b>{failed}</b>",
        reply_markup=main_menu_keyboard(),
    )
