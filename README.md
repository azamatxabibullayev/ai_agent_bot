# TechShop AI Sales Bot

## About

TechShop AI Sales Bot is a Telegram bot that acts as a virtual salesperson for a smartphone store. It chats with customers in Uzbek, recommends phones that are actually in stock, collects the customer's name, phone number and address, and creates an order automatically.

Orders go through a two-step confirmation: the customer confirms the order first, then the admin accepts or rejects it, and stock is updated atomically. Admins manage the catalog directly from Telegram (add products, change price and quantity, take products off sale or put them back) and can broadcast a message to all users.

Built with Python, aiogram 3, Google Gemini, PostgreSQL, SQLAlchemy (async), Alembic and Docker.

## Screenshots

### User

<p align="center"><img width="400" alt="User chat" src="https://github.com/user-attachments/assets/a6642e23-68cf-4001-a379-09080540ce6e" /></p>

### Admin

<p align="center"><img width="400" alt="Admin panel" src="https://github.com/user-attachments/assets/625f0951-cca4-4807-9d74-0875fe0c3838" /></p>


## How to run

Create the environment file first:

```bash
cp .env.example .env
```

Fill in `BOT_TOKEN`, `ADMIN_ID`, `GEMINI_API_KEY` and the `POSTGRES_*` values. `GEMINI_MODEL` is optional.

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
