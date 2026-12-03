import json
import logging
import re
from dataclasses import dataclass
from typing import Optional

from google import genai
from google.genai import types

from config import GEMINI_API_KEY, GEMINI_MODEL
from database.models import Product
from utils.helpers import format_price

logger = logging.getLogger(__name__)

ORDER_START = "===ORDER_DATA==="
ORDER_PATTERN = re.compile(r"===ORDER_DATA===\s*(.*?)\s*===END_ORDER===", re.DOTALL)
MAX_PRODUCTS = 30
MAX_HISTORY_MESSAGES = 10


class AIError(Exception):
    def __init__(self, rate_limited: bool = False):
        super().__init__("AI request failed")
        self.rate_limited = rate_limited


@dataclass
class AIReply:
    text: str
    order: Optional[dict] = None
    order_invalid: bool = False


def build_system_prompt(products_info: str) -> str:
    return f"""Sen "TechShop" telefon do'konining professional sotuvchisisan. Maqsading chalg'imasdan mahsulot sotish va buyurtma olish.

## OMBORDAGI SMARTFONLAR:
{products_info}

## QOIDALAR:
1. FORMATLASH: Hech qanday yulduzchalar (*), panjaralar (#) yoki minus (-) belgilarini ishlatma! Oddiy va abzasli matn bilan yoz.
2. TAKRORIY SALOMLASHISH: Suhbat davomida qayta-qayta salom berma. Faqat boshida bir marta salomlash.
3. TELEFON MAVZUSI: Solishtirish savollariga juda qisqa (2 ta gap) javob ber va darhol gapni ombordagi modellarga bur.
4. BEGONA MAVZU: Telefonlarga aloqasi yo'q narsalarni so'rasa, faqat telefonlar bo'yicha yordam bera olishingni eslat.
5. FAQAT RO'YXATDAGI MAHSULOT: Ro'yxatda yo'q mahsulotni sotma. Buyurtmadagi product_id faqat ro'yxatdagi ID raqamlardan biri bo'lsin.
6. TELEFON RAQAMI: Mijozning telefon raqamini +998901234567 formatida so'ra.
7. BUYURTMANI YAKUNLASH: Buyurtma ma'lumotlari yig'ilganda buyurtma qabul qilindi yoki rasmiylashtirildi dema, chunki buyurtma mijoz tasdiqlash tugmasini bosgandan keyingina qabul qilinadi. Faqat ma'lumotlarni tekshirib, pastdagi tasdiqlash tugmasini bosishni so'ra.

## BUYURTMA JSON:
Barcha ma'lumotlar (Ism, Tel, Manzil) yig'ilganda, javobni AYNAN quyidagi formatda yakunla:
===ORDER_DATA===
{{
  "ready": true,
  "product_id": 1,
  "quantity": 1,
  "customer_name": "Ism Familiya",
  "customer_phone": "+998901234567",
  "customer_address": "manzil",
  "summary": "Xulosa"
}}
===END_ORDER===
Jarayon to'liq bo'lmasa "ready": false qo'y. Oddiy gaplashganda JSON qo'shma.
"""


def format_products_for_ai(products: list[Product]) -> str:
    if not products:
        return "Omborda mahsulot yo'q."

    lines = []
    for product in products[:MAX_PRODUCTS]:
        parts = [f"ID {product.id}", product.model, product.color, product.storage]
        parts.append(f"{format_price(product.price)} so'm")
        lines.append(" | ".join(part for part in parts if part))
    return "\n".join(lines)


def parse_reply(raw_text: str) -> AIReply:
    match = ORDER_PATTERN.search(raw_text)
    if match is None:
        if ORDER_START in raw_text:
            return AIReply(raw_text.split(ORDER_START)[0].strip(), order_invalid=True)
        return AIReply(raw_text.strip())

    text = ORDER_PATTERN.sub("", raw_text).strip()
    try:
        order = json.loads(match.group(1))
    except json.JSONDecodeError:
        return AIReply(text, order_invalid=True)
    if not isinstance(order, dict):
        return AIReply(text, order_invalid=True)
    return AIReply(text, order=order)


class AIAgent:
    def __init__(self):
        self.client = genai.Client(api_key=GEMINI_API_KEY)

    async def get_response(
            self,
            user_message: str,
            history: list[tuple[str, str]],
            products_info: str,
    ) -> AIReply:
        contents = [
            types.Content(role=role, parts=[types.Part.from_text(text=text)])
            for role, text in history[-MAX_HISTORY_MESSAGES:]
            if text
        ]
        while contents and contents[0].role != "user":
            contents.pop(0)
        contents.append(
            types.Content(role="user", parts=[types.Part.from_text(text=user_message)])
        )

        try:
            response = await self.client.aio.models.generate_content(
                model=GEMINI_MODEL,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=build_system_prompt(products_info),
                    max_output_tokens=600,
                    temperature=0.3,
                ),
            )
        except Exception as exc:
            logger.exception("Gemini request failed")
            error_text = str(exc)
            raise AIError("429" in error_text or "RESOURCE_EXHAUSTED" in error_text) from exc

        reply = parse_reply(response.text or "")
        if not reply.text and reply.order is None and not reply.order_invalid:
            logger.error("Gemini returned an empty response")
            raise AIError()
        return reply
