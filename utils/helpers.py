import html
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from database.models import Order, OrderStatus, Product, User

LOCAL_TZ = timezone(timedelta(hours=5))
PHONE_PATTERN = re.compile(r"\+?(998\d{9})")
UNKNOWN = "Noma'lum"
NOT_PROVIDED = "Ko'rsatilmagan"
NO_USERNAME = "yo'q"
NO_NOTES = "Yo'q"

STATUS_LABELS = {
    OrderStatus.NEW: "📝 Tasdiqlanmagan",
    OrderStatus.PENDING: "⏳ Kutilmoqda",
    OrderStatus.CONFIRMED: "✅ Tasdiqlangan",
    OrderStatus.CANCELLED: "❌ Bekor qilingan",
}


def escape(value: str) -> str:
    return html.escape(value, quote=False)


def format_price(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def format_datetime(value: datetime) -> str:
    return value.astimezone(LOCAL_TZ).strftime("%d.%m.%Y %H:%M")


def normalize_phone(raw: str) -> Optional[str]:
    cleaned = re.sub(r"[\s\-()]", "", raw)
    match = PHONE_PATTERN.fullmatch(cleaned)
    return f"+{match.group(1)}" if match else None


def parse_int(raw: str, minimum: int, maximum: int) -> Optional[int]:
    cleaned = re.sub(r"[\s,]", "", raw)
    if not cleaned.isdigit():
        return None
    value = int(cleaned)
    return value if minimum <= value <= maximum else None


def chunk_text(text: str, limit: int = 4000) -> list[str]:
    chunks = []
    current = ""
    for line in text.split("\n"):
        if current and len(current) + len(line) + 1 > limit:
            chunks.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    if current:
        chunks.append(current)
    return chunks


def format_order_for_admin(order: Order, user: User) -> str:
    return (
        f"🛒 <b>YANGI BUYURTMA #{order.id}</b>\n\n"
        f"👤 <b>Mijoz:</b> {escape(order.customer_name or user.full_name or UNKNOWN)}\n"
        f"📱 <b>Telefon:</b> {escape(order.customer_phone or user.phone_number or NOT_PROVIDED)}\n"
        f"📍 <b>Manzil:</b> {escape(order.customer_address or NOT_PROVIDED)}\n\n"
        f"📦 <b>Mahsulot:</b> {escape(order.product_name)}\n"
        f"🔢 <b>Miqdor:</b> {order.quantity} ta\n\n"
        f"💬 <b>Telegram:</b> @{escape(user.username or NO_USERNAME)} (ID: {user.telegram_id})\n"
        f"📝 <b>Izoh:</b> {escape(order.notes or NO_NOTES)}\n\n"
        f"⏰ <b>Vaqt:</b> {format_datetime(order.created_at)}"
    )


def format_order_for_user(order: Order) -> str:
    return (
        f"🛒 <b>Buyurtma #{order.id}</b>\n"
        f"📦 {escape(order.product_name)}\n"
        f"🔢 Miqdor: {order.quantity} ta\n"
        f"📊 Status: {STATUS_LABELS[order.status]}\n"
        f"⏰ {format_datetime(order.created_at)}"
    )


def format_product_list(products: list[Product]) -> str:
    if not products:
        return "😔 Hozirda omborda mahsulot yo'q."

    lines = ["📱 <b>MAVJUD MAHSULOTLAR:</b>\n"]
    current_name = None

    for product in sorted(products, key=lambda item: (item.name, item.storage or "", item.color or "")):
        if product.name != current_name:
            if current_name is not None:
                lines.append("")
            lines.append(f"<b>📱 {escape(product.name)}</b>")
            current_name = product.name

        details = " ".join(part for part in (product.storage, product.color) if part)
        lines.append(
            f"  • {escape(details)} — <b>{format_price(product.price)} so'm</b> "
            f"(mavjud: {product.quantity} ta)"
        )

    return "\n".join(lines)


def format_product_list_for_admin(products: list[Product]) -> str:
    if not products:
        return "Mahsulotlar yo'q."

    lines = ["📦 <b>BARCHA MAHSULOTLAR:</b>\n"]
    for product in products:
        state = "🟢 sotuvda" if product.is_available else "⚪ sotuvdan olingan"
        lines.append(
            f"<b>ID {product.id}</b> — {escape(product.model)} "
            f"{escape(product.color or '')}\n"
            f"    {format_price(product.price)} so'm, {product.quantity} ta, {state}"
        )
    return "\n".join(lines)
