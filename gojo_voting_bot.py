"""
Gojo Voting Bot — single-file Telegram voting bot
Install: pip install python-telegram-bot==21.10
Run:     set BOT_TOKEN=9183249105:AAF5SvVQqwRUKJKc3d0Kz3s8ySo8Gkjt5CQ       (Windows CMD)
         python gojo_voting_bot.py

Features:
- CONNECT: save a channel where the bot is an administrator
- CREATE: create a voting giveaway with a title and options
- MANAGE: view and close your own votes
- HOW TO USE: built-in instructions
- One vote per Telegram account per poll; vote changes are allowed until the poll closes.
- SQLite storage survives restarts.
"""

import os
import sqlite3
import logging
from datetime import datetime, timezone

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
)
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, filters,
)

TOKEN = os.getenv("BOT_TOKEN", "PASTE_BOT_TOKEN_HERE")
DB_NAME = "gojo_voting.db"

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
log = logging.getLogger(__name__)


def db():
    return sqlite3.connect(DB_NAME)


def init_db():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY, channel TEXT
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS polls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            options TEXT NOT NULL,
            is_open INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS votes (
            poll_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            option_index INTEGER NOT NULL,
            PRIMARY KEY (poll_id, user_id)
        )""")


def ensure_user(user_id):
    with db() as con:
        con.execute("INSERT OR IGNORE INTO users(user_id) VALUES(?)", (user_id,))


def get_channel(user_id):
    with db() as con:
        row = con.execute("SELECT channel FROM users WHERE user_id=?", (user_id,)).fetchone()
    return row[0] if row else None


def set_channel(user_id, channel):
    with db() as con:
        con.execute(
            "INSERT INTO users(user_id, channel) VALUES(?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET channel=excluded.channel",
            (user_id, channel),
        )


def get_poll(poll_id):
    with db() as con:
        row = con.execute(
            "SELECT id, owner_id, title, options, is_open FROM polls WHERE id=?",
            (poll_id,),
        ).fetchone()
    if not row:
        return None
    return {
        "id": row[0], "owner": row[1], "title": row[2],
        "options": row[3].split("\n"), "open": bool(row[4]),
    }


def main_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📨 CONNECT", callback_data="connect")],
        [
            InlineKeyboardButton("➕ CREATE", callback_data="create"),
            InlineKeyboardButton("⚡ MANAGE", callback_data="manage"),
        ],
        [InlineKeyboardButton("🦄 HOW TO USE", callback_data="howto")],
    ])


WELCOME = (
    "😎 <b>WELCOME TO GOJO VOTING BOT</b>\n\n"
    "🗳️ <i>Create Powerful Vote Giveaways</i>\n"
    "📊 <i>Real Time Vote System</i>\n"
    "🛠️ <i>Advanced Management Tools</i>\n"
    "🏆 <i>Leaderboard & Analytics</i>\n\n"
    "🚀 <b>START CREATING NOW!</b>"
)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    ensure_user(user.id)

    # Deep-link format: /start vote_123
    if context.args and context.args[0].startswith("vote_"):
        try:
            poll_id = int(context.args[0].split("_", 1)[1])
        except ValueError:
            await update.message.reply_text("Invalid voting link.")
            return
        await show_poll(update, context, poll_id)
        return

    context.user_data.clear()
    await update.message.reply_text(
        WELCOME, reply_markup=main_keyboard(), parse_mode="HTML"
    )


async def show_poll(update, context, poll_id):
    poll = get_poll(poll_id)
    target = update.effective_message
    if not poll:
        await target.reply_text("This voting giveaway does not exist.")
        return
    if not poll["open"]:
        await target.reply_text("⛔ This voting giveaway is closed.")
        return

    with db() as con:
        counts = dict(con.execute(
            "SELECT option_index, COUNT(*) FROM votes WHERE poll_id=? GROUP BY option_index",
            (poll_id,),
        ).fetchall())

    lines = [f"🗳️ <b>{escape_html(poll['title'])}</b>", "", "Choose one option:"]
    buttons = []
    for i, option in enumerate(poll["options"]):
        lines.append(f"{i + 1}. {escape_html(option)} — {counts.get(i, 0)} votes")
        buttons.append([InlineKeyboardButton(option[:60], callback_data=f"vote:{poll_id}:{i}")])
    await target.reply_text(
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(buttons),
        parse_mode="HTML",
    )


def escape_html(value):
    return (value.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


async def menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    ensure_user(uid)

    if q.data == "connect":
        context.user_data["flow"] = "connect"
        await q.message.reply_text(
            "📨 Send your channel username (example: @mychannel).\n"
            "Make sure this bot is already an administrator in that channel."
        )

    elif q.data == "create":
        context.user_data.clear()
        context.user_data["flow"] = "title"
        await q.message.reply_text("➕ Send the voting giveaway title:")

    elif q.data == "manage":
        with db() as con:
            rows = con.execute(
                "SELECT id, title, is_open FROM polls WHERE owner_id=? ORDER BY id DESC LIMIT 20",
                (uid,),
            ).fetchall()
        if not rows:
            await q.message.reply_text("You haven't created any voting giveaways yet.")
            return
        buttons = []
        for pid, title, is_open in rows:
            status = "🟢" if is_open else "🔒"
            buttons.append([InlineKeyboardButton(
                f"{status} {title[:35]}",
                callback_data=f"pollmanage:{pid}",
            )])
        await q.message.reply_text(
            "⚡ <b>Your voting giveaways</b>",
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode="HTML",
        )

    elif q.data == "howto":
        await q.message.reply_text(
            "🦄 <b>HOW TO USE</b>\n\n"
            "1. Tap CONNECT and add a channel where this bot is admin.\n"
            "2. Tap CREATE and enter a title.\n"
            "3. Enter 2–10 options separated by commas.\n"
            "4. Confirm to create your voting link.\n"
            "5. Share the link with voters or publish it to your connected channel.\n"
            "6. Open MANAGE to see results or close a vote.\n\n"
            "Each Telegram account can cast one vote per giveaway. "
            "A voter may change their choice while voting is open.",
            parse_mode="HTML",
        )


async def manage_poll_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    poll_id = int(q.data.split(":")[1])
    poll = get_poll(poll_id)
    if not poll or poll["owner"] != q.from_user.id:
        await q.message.reply_text("You can't manage this voting giveaway.")
        return

    with db() as con:
        counts = dict(con.execute(
            "SELECT option_index, COUNT(*) FROM votes WHERE poll_id=? GROUP BY option_index",
            (poll_id,),
        ).fetchall())
        total = con.execute(
            "SELECT COUNT(*) FROM votes WHERE poll_id=?", (poll_id,)
        ).fetchone()[0]

    text = [f"📊 <b>{escape_html(poll['title'])}</b>", f"Total votes: <b>{total}</b>", ""]
    for i, option in enumerate(poll["options"]):
        text.append(f"{i + 1}. {escape_html(option)} — {counts.get(i, 0)}")
    buttons = []
    if poll["open"]:
        buttons.append([InlineKeyboardButton("🔒 CLOSE VOTING", callback_data=f"close:{poll_id}")])
    buttons.append([InlineKeyboardButton("🔗 GET VOTING LINK", callback_data=f"link:{poll_id}")])
    await q.message.reply_text(
        "\n".join(text), reply_markup=InlineKeyboardMarkup(buttons), parse_mode="HTML"
    )


async def close_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    poll_id = int(q.data.split(":")[1])
    poll = get_poll(poll_id)
    if not poll or poll["owner"] != q.from_user.id:
        await q.message.reply_text("You can't close this voting giveaway.")
        return
    with db() as con:
        con.execute("UPDATE polls SET is_open=0 WHERE id=?", (poll_id,))
    await q.message.reply_text("🔒 Voting has been closed.")


async def link_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    poll_id = int(q.data.split(":")[1])
    poll = get_poll(poll_id)
    if not poll or poll["owner"] != q.from_user.id:
        await q.message.reply_text("You can't access this voting giveaway.")
        return
    me = await context.bot.get_me()
    link = f"https://t.me/{me.username}?start=vote_{poll_id}"
    await q.message.reply_text(f"🔗 Your voting link:\n{link}")


async def vote_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    try:
        _, raw_id, raw_option = q.data.split(":")
        poll_id, option_index = int(raw_id), int(raw_option)
    except (ValueError, TypeError):
        await q.answer("Invalid vote.", show_alert=True)
        return

    poll = get_poll(poll_id)
    if not poll or not poll["open"]:
        await q.answer("This voting giveaway is closed.", show_alert=True)
        return
    if option_index < 0 or option_index >= len(poll["options"]):
        await q.answer("Invalid option.", show_alert=True)
        return

    with db() as con:
        con.execute(
            "INSERT INTO votes(poll_id, user_id, option_index) VALUES(?, ?, ?) "
            "ON CONFLICT(poll_id, user_id) DO UPDATE SET option_index=excluded.option_index",
            (poll_id, q.from_user.id, option_index),
        )
    await q.answer("Your vote has been recorded!")
    await show_poll_from_callback(q, context, poll_id)


async def show_poll_from_callback(q, context, poll_id):
    poll = get_poll(poll_id)
    if not poll:
        return
    with db() as con:
        counts = dict(con.execute(
            "SELECT option_index, COUNT(*) FROM votes WHERE poll_id=? GROUP BY option_index",
            (poll_id,),
        ).fetchall())
    lines = [f"🗳️ <b>{escape_html(poll['title'])}</b>", "", "Vote updated. Current results:"]
    buttons = []
    for i, option in enumerate(poll["options"]):
        lines.append(f"{i + 1}. {escape_html(option)} — {counts.get(i, 0)} votes")
        if poll["open"]:
            buttons.append([InlineKeyboardButton(option[:60], callback_data=f"vote:{poll_id}:{i}")])
    try:
        await q.message.edit_text(
            "\n".join(lines),
            reply_markup=InlineKeyboardMarkup(buttons) if buttons else None,
            parse_mode="HTML",
        )
    except Exception:
        pass


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    flow = context.user_data.get("flow")
    text = (update.message.text or "").strip()
    uid = update.effective_user.id

    if flow == "connect":
        channel = text
        if not channel.startswith("@") and "t.me/" not in channel:
            await update.message.reply_text("Send a public channel username like @mychannel.")
            return
        try:
            chat = await context.bot.get_chat(channel)
            member = await context.bot.get_chat_member(chat.id, context.bot.id)
            if member.status not in ("administrator", "creator"):
                await update.message.reply_text("Please make this bot an admin in that channel first.")
                return
            set_channel(uid, chat.username and f"@{chat.username}" or str(chat.id))
            context.user_data.clear()
            await update.message.reply_text(
                f"✅ Connected: {chat.title}\nNow create a vote to publish it there.",
                reply_markup=main_keyboard(),
            )
        except Exception as e:
            log.info("Channel connection failed: %s", e)
            await update.message.reply_text(
                "Couldn't verify that channel. Check the username and make sure the bot is an admin."
            )

    elif flow == "title":
        if len(text) < 3 or len(text) > 150:
            await update.message.reply_text("Title must be between 3 and 150 characters.")
            return
        context.user_data["poll_title"] = text
        context.user_data["flow"] = "options"
        await update.message.reply_text(
            "Now send 2–10 options separated by commas.\nExample: Option A, Option B, Option C"
        )

    elif flow == "options":
        options = [x.strip() for x in text.split(",") if x.strip()]
        if not 2 <= len(options) <= 10 or len(set(x.casefold() for x in options)) != len(options):
            await update.message.reply_text("Please send 2–10 different options separated by commas.")
            return
        context.user_data["poll_options"] = options
        context.user_data["flow"] = "confirm"
        preview = "\n".join(f"{i+1}. {escape_html(x)}" for i, x in enumerate(options))
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton("✅ CREATE VOTE", callback_data="confirm_create"),
            InlineKeyboardButton("❌ CANCEL", callback_data="cancel_create"),
        ]])
        await update.message.reply_text(
            f"🗳️ <b>{escape_html(context.user_data['poll_title'])}</b>\n\n{preview}\n\nCreate this vote?",
            reply_markup=keyboard, parse_mode="HTML",
        )
    else:
        await update.message.reply_text("Use the menu below to get started.", reply_markup=main_keyboard())


async def create_confirm_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    if q.data == "cancel_create":
        context.user_data.clear()
        await q.message.reply_text("Creation cancelled.", reply_markup=main_keyboard())
        return

    if context.user_data.get("flow") != "confirm":
        await q.message.reply_text("Please start again using CREATE.")
        return

    title = context.user_data["poll_title"]
    options = context.user_data["poll_options"]
    with db() as con:
        cur = con.execute(
            "INSERT INTO polls(owner_id, title, options, created_at) VALUES(?, ?, ?, ?)",
            (uid, title, "\n".join(options), datetime.now(timezone.utc).isoformat()),
        )
        poll_id = cur.lastrowid

    context.user_data.clear()
    me = await context.bot.get_me()
    link = f"https://t.me/{me.username}?start=vote_{poll_id}"
    await q.message.reply_text(
        f"🎉 <b>Voting giveaway created!</b>\n\n"
        f"🗳️ {escape_html(title)}\n\n"
        f"🔗 <code>{link}</code>\n\n"
        "Share this link so people can vote.",
        parse_mode="HTML",
        reply_markup=main_keyboard(),
    )

    channel = get_channel(uid)
    if channel:
        try:
            await context.bot.send_message(
                chat_id=channel,
                text=f"🗳️ <b>{escape_html(title)}</b>\n\nTap below to cast your vote.",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton("🗳️ VOTE NOW", url=link)
                ]]),
            )
            await q.message.reply_text("📢 Published in your connected channel.")
        except Exception as e:
            log.warning("Channel publish failed: %s", e)
            await q.message.reply_text(
                "The vote was created, but channel publishing failed. Check the bot's channel permissions."
            )


def main():
    if TOKEN == "PASTE_BOT_TOKEN_HERE":
        raise SystemExit("Set BOT_TOKEN environment variable or replace PASTE_BOT_TOKEN_HERE.")
    init_db()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(menu_callback, pattern=r"^(connect|create|manage|howto)$"))
    app.add_handler(CallbackQueryHandler(create_confirm_callback, pattern=r"^(confirm_create|cancel_create)$"))
    app.add_handler(CallbackQueryHandler(manage_poll_callback, pattern=r"^pollmanage:\d+$"))
    app.add_handler(CallbackQueryHandler(close_callback, pattern=r"^close:\d+$"))
    app.add_handler(CallbackQueryHandler(link_callback, pattern=r"^link:\d+$"))
    app.add_handler(CallbackQueryHandler(vote_callback, pattern=r"^vote:\d+:\d+$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    log.info("Gojo Voting Bot is running.")
    app.run_polling()


if __name__ == "__main__":
    main()
