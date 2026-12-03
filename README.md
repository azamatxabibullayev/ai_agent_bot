# TechShop AI Sales Bot

## About

TechShop AI Sales Bot is a Telegram bot that acts as a virtual salesperson for a smartphone store. It chats with customers in Uzbek, recommends phones that are actually in stock, collects the customer's name, phone number and address, and creates an order automatically.

Orders go through a two-step confirmation: the customer confirms the order first, then the admin accepts or rejects it, and stock is updated atomically. Admins manage the catalog directly from Telegram (add products, change price and quantity, take products off sale or put them back) and can broadcast a message to all users.

Built with Python, aiogram 3, Google Gemini, PostgreSQL, SQLAlchemy (async), Alembic and Docker.

## Screenshots

### User

<p align="center"><img src="https://github.com/user-attachments/assets/8b73058f-1033-489c-91ea-1de94735df67" width="300"></p>
<p align="center"><img src="https://github.com/user-attachments/assets/68fa527b-4b93-436d-a4ac-c3c92251770b" width="300"></p>
<p align="center"><img src="https://github.com/user-attachments/assets/36a13d08-f9cd-4b4c-ac4b-53f79d9578f7" width="300"></p>

### Admin

<p align="center"><img src="https://github.com/user-attachments/assets/944fdc8f-fd0f-41c5-9235-9775a4591c82" width="300"></p>

## How to run

Create the environment file first:

```bash
cp .env.example .env
```

Fill in `BOT_TOKEN`, `ADMIN_ID`, `GEMINI_API_KEY` and the `POSTGRES_*` values. `GEMINI_MODEL` is optional and defaults to `gemini-3.5-flash-lite`.

### Docker (recommended)

```bash
docker compose up -d --build
docker compose logs -f bot
```

The bot container connects to the `postgres` service on its own and applies migrations on start.

### Local

Requires Python 3.12 and a running PostgreSQL server. Set `POSTGRES_HOST` and `POSTGRES_PORT` in `.env` to point at it.

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
python main.py
```
