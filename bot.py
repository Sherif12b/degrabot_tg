import asyncio
import os
import io
import random
import sqlite3
import logging
import asyncio
from collections import Counter

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, Update
from PIL import Image, ImageDraw, ImageFont


# ============================================================
# НАСТРОЙКИ
# ============================================================

BOT_TOKEN = os.getenv("8816593001:AAE4YYYqWvSky4e1favng99p6RY_ASirYYw")
WEBHOOK_URL = os.getenv("WEBHOOK_URL")
PORT = int(os.getenv("PORT", "8000"))

DB_NAME = "memes.db"

logging.basicConfig(level=logging.INFO)


# ============================================================
# ПРОВЕРКА
# ============================================================

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN не задан")

if not WEBHOOK_URL:
    raise RuntimeError("WEBHOOK_URL не задан")


# ============================================================
# TELEGRAM
# ============================================================

bot = Bot(BOT_TOKEN)
dp = Dispatcher()


# ============================================================
# DATABASE
# ============================================================

db = sqlite3.connect(DB_NAME, check_same_thread=False)
cursor = db.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    user_id INTEGER,
    username TEXT,
    text TEXT NOT NULL
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS images (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    file_id TEXT NOT NULL
)
""")

db.commit()


# ============================================================
# DATABASE FUNCTIONS
# ============================================================

def save_message(message: Message):
    if not message.text:
        return

    if message.text.startswith("/"):
        return

    user_id = None
    username = None

    if message.from_user:
        user_id = message.from_user.id
        username = message.from_user.username

    cursor.execute("""
        INSERT INTO messages
        (chat_id, user_id, username, text)
        VALUES (?, ?, ?, ?)
    """, (
        message.chat.id,
        user_id,
        username,
        message.text
    ))

    db.commit()


def save_image(message: Message):
    if not message.photo:
        return

    photo = message.photo[-1]

    cursor.execute("""
        INSERT INTO images
        (chat_id, file_id)
        VALUES (?, ?)
    """, (
        message.chat.id,
        photo.file_id
    ))

    db.commit()


def random_image(chat_id):
    cursor.execute("""
        SELECT file_id
        FROM images
        WHERE chat_id = ?
        ORDER BY RANDOM()
        LIMIT 1
    """, (chat_id,))

    result = cursor.fetchone()

    return result[0] if result else None


def random_messages(chat_id, amount=2):
    cursor.execute("""
        SELECT text
        FROM messages
        WHERE chat_id = ?
        ORDER BY RANDOM()
        LIMIT ?
    """, (chat_id, amount))

    return [row[0] for row in cursor.fetchall()]


def random_user_message(chat_id, username):
    username = username.lstrip("@").lower()

    cursor.execute("""
        SELECT text
        FROM messages
        WHERE chat_id = ?
        AND LOWER(username) = ?
        ORDER BY RANDOM()
        LIMIT 1
    """, (
        chat_id,
        username
    ))

    result = cursor.fetchone()

    return result[0] if result else None


def top_messages(chat_id, amount=2):
    cursor.execute("""
        SELECT text
        FROM messages
        WHERE chat_id = ?
    """, (chat_id,))

    rows = cursor.fetchall()

    if not rows:
        return []

    texts = [
        row[0].strip()
        for row in rows
        if row[0].strip()
    ]

    counter = Counter(texts)

    # Берём 20 самых популярных
    popular = counter.most_common(20)

    if not popular:
        return []

    selected = random.sample(
        popular,
        min(amount, len(popular))
    )

    return [text for text, count in selected]


# ============================================================
# FONT
# ============================================================

def get_font(size):
    fonts = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"
    ]

    for path in fonts:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)

    return ImageFont.load_default()


# ============================================================
# TEXT DRAWING
# ============================================================

def draw_centered_text(draw, image_width, y, text, font):
    draw.text(
        (image_width // 2, y),
        text,
        font=font,
        fill="white",
        stroke_width=5,
        stroke_fill="black",
        anchor="mm"
    )


# ============================================================
# MEME GENERATOR
# ============================================================

def create_meme(image_bytes, texts):
    image = Image.open(
        io.BytesIO(image_bytes)
    ).convert("RGB")

    image.thumbnail((1200, 1200))

    width, height = image.size

    draw = ImageDraw.Draw(image)

    font_size = max(30, width // 12)

    font = get_font(font_size)

    processed = []

    for text in texts:
        text = text.strip()

        if len(text) > 100:
            text = text[:100] + "..."

        processed.append(text)

    if len(processed) == 1:
        draw_centered_text(
            draw,
            width,
            height // 2,
            processed[0],
            font
        )

    else:
        draw_centered_text(
            draw,
            width,
            int(height * 0.15),
            processed[0],
            font
        )

        draw_centered_text(
            draw,
            width,
            int(height * 0.85),
            processed[1],
            font
        )

    output = io.BytesIO()

    image.save(
        output,
        format="JPEG",
        quality=95
    )

    output.seek(0)

    return output


async def generate_meme(chat_id, texts):
    file_id = random_image(chat_id)

    if not file_id:
        return None

    telegram_file = await bot.get_file(file_id)

    file_data = await bot.download_file(
        telegram_file.file_path
    )

    return create_meme(
        file_data.read(),
        texts
    )


# ============================================================
# PHOTO
# ============================================================

@dp.message(F.photo)
async def photo_handler(message: Message):
    save_image(message)

    # Сохраняем подпись фотографии
    if message.caption:
        cursor.execute("""
            INSERT INTO messages
            (chat_id, user_id, username, text)
            VALUES (?, ?, ?, ?)
        """, (
            message.chat.id,
            message.from_user.id,
            message.from_user.username,
            message.caption
        ))

        db.commit()


# ============================================================
# TEXT
# ============================================================

@dp.message(F.text)
async def text_handler(message: Message):
    save_message(message)


# ============================================================
# /mem
# ============================================================

@dp.message(Command("mem"))
async def mem_command(message: Message):
    texts = random_messages(
        message.chat.id,
        2
    )

    if len(texts) < 2:
        await message.answer(
            "😭 Пока недостаточно сообщений."
        )
        return

    meme = await generate_meme(
        message.chat.id,
        texts
    )

    if meme is None:
        await message.answer(
            "🖼️ Пока нет сохранённых картинок."
        )
        return

    await message.answer_photo(
        photo=meme,
        caption="🎲 Случайный мем"
    )


# ============================================================
# /topmem
# ============================================================

@dp.message(Command("topmem"))
async def topmem_command(message: Message):
    texts = top_messages(
        message.chat.id,
        2
    )

    if len(texts) < 2:
        await message.answer(
            "😭 Пока недостаточно сообщений для топа."
        )
        return

    meme = await generate_meme(
        message.chat.id,
        texts
    )

    if meme is None:
        await message.answer(
            "🖼️ Пока нет сохранённых картинок."
        )
        return

    await message.answer_photo(
        photo=meme,
        caption="🔥 Мем из топовых фраз"
    )


# ============================================================
# /meme @username
# ============================================================

@dp.message(Command("meme"))
async def user_meme_command(message: Message):
    parts = message.text.split()

    if len(parts) < 2:
        await message.answer(
            "Использование:\n"
            "/meme @username"
        )
        return

    username = parts[1]

    text = random_user_message(
        message.chat.id,
        username
    )

    if not text:
        await message.answer(
            f"🤷 Не нашёл сообщений от {username}"
        )
        return

    meme = await generate_meme(
        message.chat.id,
        [text]
    )

    if meme is None:
        await message.answer(
            "🖼️ Пока нет сохранённых картинок."
        )
        return

    await message.answer_photo(
        photo=meme,
        caption=f"😂 Мем из сообщений {username}"
    )


# ============================================================
# /random
# ============================================================

@dp.message(Command("random"))
async def random_command(message: Message):
    texts = random_messages(
        message.chat.id,
        1
    )

    if not texts:
        await message.answer(
            "😭 Пока нет сообщений."
        )
        return

    meme = await generate_meme(
        message.chat.id,
        texts
    )

    if meme is None:
        await message.answer(
            "🖼️ Пока нет сохранённых картинок."
        )
        return

    await message.answer_photo(
        photo=meme,
        caption="🎰 Рандом"
    )


# ============================================================
# /stats
# ============================================================

@dp.message(Command("stats"))
async def stats_command(message: Message):
    chat_id = message.chat.id

    cursor.execute("""
        SELECT COUNT(*)
        FROM messages
        WHERE chat_id = ?
    """, (chat_id,))

    messages_count = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*)
        FROM images
        WHERE chat_id = ?
    """, (chat_id,))

    images_count = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(DISTINCT user_id)
        FROM messages
        WHERE chat_id = ?
    """, (chat_id,))

    users_count = cursor.fetchone()[0]

    await message.answer(
        "📊 Статистика\n\n"
        f"💬 Сообщений: {messages_count}\n"
        f"🖼️ Картинок: {images_count}\n"
        f"👥 Участников: {users_count}"
    )


# ============================================================
# /clear
# ============================================================

@dp.message(Command("clear"))
async def clear_command(message: Message):
    member = await bot.get_chat_member(
        message.chat.id,
        message.from_user.id
    )

    if member.status not in (
        "administrator",
        "creator"
    ):
        await message.answer(
            "❌ Только администратор может очистить память."
        )
        return

    cursor.execute("""
        DELETE FROM messages
        WHERE chat_id = ?
    """, (message.chat.id,))

    cursor.execute("""
        DELETE FROM images
        WHERE chat_id = ?
    """, (message.chat.id,))

    db.commit()

    await message.answer(
        "🧹 Память этой беседы очищена."
    )


# ============================================================
# HEALTH CHECK
# ============================================================

async def health(request):
    return web.Response(
        text="OK"
    )


# ============================================================
# WEBHOOK
# ============================================================

async def webhook(request):
    try:
        data = await request.json()

        update = Update.model_validate(data)

        await dp.feed_update(
            bot,
            update
        )

        return web.Response(
            text="OK"
        )

    except Exception:
        logging.exception(
            "Webhook error"
        )

        return web.Response(
            status=500,
            text="ERROR"
        )


# ============================================================
# START SERVER
# ============================================================

async def main():
    # Устанавливаем webhook
    await bot.set_webhook(
        url=WEBHOOK_URL,
        drop_pending_updates=True
    )

    app = web.Application()

    app.router.add_get(
        "/",
        health
    )

    app.router.add_get(
        "/health",
        health
    )

    app.router.add_post(
        "/webhook",
        webhook
    )

    runner = web.AppRunner(app)

    await runner.setup()

    site = web.TCPSite(
        runner,
        "0.0.0.0",
        PORT
    )

    await site.start()

    logging.info(
        f"Server started on port {PORT}"
    )

    while True:
        await asyncio.sleep(3600)


if __name__ == "__main__":
    asyncio.run(main())