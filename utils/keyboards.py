from aiogram.types import (
    InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder

CANCEL_TEXT = "❌ Bekor qilish"


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(
        KeyboardButton(text="🛍 Buyurtma berish"),
        KeyboardButton(text="📦 Mahsulotlar"),
    )
    builder.row(
        KeyboardButton(text="📋 Mening buyurtmalarim"),
        KeyboardButton(text="ℹ️ Yordam"),
    )
    builder.row(KeyboardButton(text="🔄 Suhbatni tozalash"))
    return builder.as_markup(resize_keyboard=True)


def cancel_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(KeyboardButton(text=CANCEL_TEXT))
    return builder.as_markup(resize_keyboard=True)


def confirm_order_keyboard(order_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"confirm_order:{order_id}"),
        InlineKeyboardButton(text=CANCEL_TEXT, callback_data=f"cancel_order:{order_id}"),
    )
    return builder.as_markup()


def admin_order_keyboard(order_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Qabul qilindi", callback_data=f"admin_confirm:{order_id}"),
        InlineKeyboardButton(text="❌ Rad etish", callback_data=f"admin_cancel:{order_id}"),
    )
    return builder.as_markup()


def broadcast_confirm_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Yuborish", callback_data="broadcast_confirm"),
        InlineKeyboardButton(text=CANCEL_TEXT, callback_data="broadcast_cancel"),
    )
    return builder.as_markup()
