import enum
from typing import Optional

from sqlalchemy import delete, func, not_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from database.models import Conversation, Order, OrderStatus, Product, User


class TransitionResult(enum.Enum):
    OK = "ok"
    NOT_FOUND = "not_found"
    WRONG_STATUS = "wrong_status"
    OUT_OF_STOCK = "out_of_stock"


async def get_all_products(session: AsyncSession) -> list[Product]:
    result = await session.execute(select(Product).order_by(Product.id))
    return list(result.scalars())


async def get_available_products(session: AsyncSession) -> list[Product]:
    result = await session.execute(
        select(Product)
        .where(Product.is_available.is_(True), Product.quantity > 0)
        .order_by(Product.name, Product.id)
    )
    return list(result.scalars())


async def get_product_by_id(session: AsyncSession, product_id: int) -> Optional[Product]:
    return await session.get(Product, product_id)


async def create_product(
        session: AsyncSession,
        name: str,
        model: str,
        color: Optional[str],
        storage: Optional[str],
        price: int,
        quantity: int,
        description: Optional[str],
) -> Product:
    product = Product(
        name=name,
        model=model,
        color=color,
        storage=storage,
        price=price,
        quantity=quantity,
        description=description,
    )
    session.add(product)
    await session.commit()
    return product


async def set_product_price(session: AsyncSession, product_id: int, price: int) -> bool:
    result = await session.execute(
        update(Product).where(Product.id == product_id).values(price=price)
    )
    await session.commit()
    return result.rowcount > 0


async def set_product_quantity(session: AsyncSession, product_id: int, quantity: int) -> bool:
    result = await session.execute(
        update(Product).where(Product.id == product_id).values(quantity=quantity)
    )
    await session.commit()
    return result.rowcount > 0


async def toggle_product_availability(session: AsyncSession, product_id: int) -> Optional[Product]:
    result = await session.execute(
        update(Product)
        .where(Product.id == product_id)
        .values(is_available=not_(Product.is_available))
        .returning(Product)
    )
    product = result.scalar_one_or_none()
    await session.commit()
    return product


async def get_or_create_user(
        session: AsyncSession,
        telegram_id: int,
        username: Optional[str] = None,
        full_name: Optional[str] = None,
) -> User:
    await session.execute(
        pg_insert(User)
        .values(telegram_id=telegram_id, username=username, full_name=full_name)
        .on_conflict_do_nothing(index_elements=[User.telegram_id])
    )
    await session.commit()
    result = await session.execute(select(User).where(User.telegram_id == telegram_id))
    return result.scalar_one()


async def update_user_contact(
        session: AsyncSession,
        telegram_id: int,
        phone_number: Optional[str] = None,
        address: Optional[str] = None,
        full_name: Optional[str] = None,
) -> None:
    values = {
        key: value
        for key, value in (
            ("phone_number", phone_number),
            ("address", address),
            ("full_name", full_name),
        )
        if value
    }
    if not values:
        return
    await session.execute(update(User).where(User.telegram_id == telegram_id).values(**values))
    await session.commit()


async def get_user_telegram_ids(session: AsyncSession) -> list[int]:
    result = await session.execute(select(User.telegram_id).order_by(User.id))
    return list(result.scalars())


async def create_order(
        session: AsyncSession,
        user_id: int,
        product: Product,
        quantity: int,
        customer_name: str,
        customer_phone: str,
        customer_address: str,
        notes: Optional[str],
) -> Order:
    order = Order(
        user_id=user_id,
        product_id=product.id,
        product_name=product.model,
        quantity=quantity,
        status=OrderStatus.NEW,
        customer_name=customer_name,
        customer_phone=customer_phone,
        customer_address=customer_address,
        notes=notes,
    )
    session.add(order)
    await session.commit()
    return order


async def get_order(session: AsyncSession, order_id: int) -> Optional[Order]:
    result = await session.execute(
        select(Order)
        .options(selectinload(Order.user))
        .where(Order.id == order_id)
        .execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


async def get_user_orders(session: AsyncSession, telegram_id: int, limit: int = 10) -> list[Order]:
    result = await session.execute(
        select(Order)
        .join(User, Order.user_id == User.id)
        .where(User.telegram_id == telegram_id)
        .order_by(Order.id.desc())
        .limit(limit)
    )
    return list(result.scalars())


async def get_recent_orders(session: AsyncSession, limit: int = 20) -> list[Order]:
    result = await session.execute(select(Order).order_by(Order.id.desc()).limit(limit))
    return list(result.scalars())


async def get_order_stats(session: AsyncSession) -> dict:
    status_rows = await session.execute(select(Order.status, func.count(Order.id)).group_by(Order.status))
    by_status = {status: count for status, count in status_rows}
    users = await session.scalar(select(func.count(User.id)))
    stock = await session.scalar(
        select(func.coalesce(func.sum(Product.quantity), 0)).where(Product.is_available.is_(True))
    )
    return {"by_status": by_status, "users": users or 0, "stock": stock or 0}


async def _transition(
        session: AsyncSession,
        order_id: int,
        source: OrderStatus,
        target: OrderStatus,
        telegram_id: Optional[int] = None,
        take_stock: bool = False,
        return_stock: bool = False,
) -> tuple[TransitionResult, Optional[Order]]:
    query = select(Order).where(Order.id == order_id)
    if telegram_id is not None:
        query = query.join(User, Order.user_id == User.id).where(User.telegram_id == telegram_id)
    order = (await session.execute(query)).scalar_one_or_none()
    if order is None:
        return TransitionResult.NOT_FOUND, None

    product_id, quantity = order.product_id, order.quantity

    changed = await session.execute(
        update(Order).where(Order.id == order_id, Order.status == source).values(status=target)
    )
    if changed.rowcount == 0:
        await session.rollback()
        return TransitionResult.WRONG_STATUS, await get_order(session, order_id)

    if take_stock:
        taken = await session.execute(
            update(Product)
            .where(Product.id == product_id, Product.is_available.is_(True), Product.quantity >= quantity)
            .values(quantity=Product.quantity - quantity)
        )
        if taken.rowcount == 0:
            await session.rollback()
            await session.execute(
                update(Order)
                .where(Order.id == order_id, Order.status == source)
                .values(status=OrderStatus.CANCELLED)
            )
            await session.commit()
            return TransitionResult.OUT_OF_STOCK, await get_order(session, order_id)

    if return_stock:
        await session.execute(
            update(Product).where(Product.id == product_id).values(quantity=Product.quantity + quantity)
        )

    await session.commit()
    return TransitionResult.OK, await get_order(session, order_id)


async def customer_confirm_order(session: AsyncSession, order_id: int, telegram_id: int):
    return await _transition(
        session, order_id, OrderStatus.NEW, OrderStatus.PENDING, telegram_id=telegram_id, take_stock=True
    )


async def customer_cancel_order(session: AsyncSession, order_id: int, telegram_id: int):
    return await _transition(
        session, order_id, OrderStatus.NEW, OrderStatus.CANCELLED, telegram_id=telegram_id
    )


async def admin_confirm_order(session: AsyncSession, order_id: int):
    return await _transition(session, order_id, OrderStatus.PENDING, OrderStatus.CONFIRMED)


async def admin_cancel_order(session: AsyncSession, order_id: int):
    return await _transition(
        session, order_id, OrderStatus.PENDING, OrderStatus.CANCELLED, return_stock=True
    )


async def get_conversation_history(
        session: AsyncSession, telegram_id: int, limit: int
) -> list[Conversation]:
    result = await session.execute(
        select(Conversation)
        .where(Conversation.telegram_id == telegram_id)
        .order_by(Conversation.id.desc())
        .limit(limit)
    )
    return list(reversed(result.scalars().all()))


async def save_exchange(
        session: AsyncSession, telegram_id: int, user_text: str, model_text: str
) -> None:
    session.add(Conversation(telegram_id=telegram_id, role="user", message=user_text))
    session.add(Conversation(telegram_id=telegram_id, role="model", message=model_text))
    await session.commit()


async def clear_conversation_history(session: AsyncSession, telegram_id: int) -> None:
    await session.execute(delete(Conversation).where(Conversation.telegram_id == telegram_id))
    await session.commit()
