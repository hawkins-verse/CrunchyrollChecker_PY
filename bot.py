#!/usr/bin/env python3
"""
bot.py — Complete VIP Crunchyroll Telegram Bot (@hawkins_by_crunchyroll_bot)
- WELCOME_GIF / MP4 animation banner support on /start
- Direct TV Login (/crtv & QR) without requiring 1st-time DM /start
- Categorized Auto-Shayari (anime, love, sad, funny, attitude, custom, all) + timer
- 3-Way Funny Broadcast (direct, reply/swipe, or next message)
- Daily Auto-Schedule (IST) + 15-min pre-lock reminder + group notifications
- Smart Direct Upload with YES/NO confirmation, Personal Vault, 5-Layer Security & Live Export
"""

import os
import io
import sys
import html
import json
import time
import random
import zipfile
import asyncio
import logging
import threading
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Tuple

import uvicorn
from fastapi import FastAPI
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    BotCommand,
    BotCommandScopeChat,
    BotCommandScopeDefault,
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ChatMemberHandler,
    ContextTypes,
    filters,
)

from checker import (
    extract_items_from_upload,
    verify_vault_item,
    activate_tv_device,
    decode_qr_google_lens_style,
    extract_tv_code_from_text,
)

# ==============================================================================
# 1. CONFIGURATION & ATOMIC STORAGE
# ==============================================================================
BOT_TOKEN = os.environ.get("BOT_TOKEN", "YOUR_TELEGRAM_BOT_TOKEN_HERE").strip()
OWNER_ID = int(os.environ.get("OWNER_ID", "0"))
OWNER_USERNAME = os.environ.get("OWNER_USERNAME", "hawkins_verse").lstrip("@")
BOT_USERNAME = os.environ.get("BOT_USERNAME", "hawkins_by_crunchyroll_bot").lstrip("@")
SELF_VAULT_LIMIT = int(os.environ.get("SELF_VAULT_LIMIT", "100"))
DEFAULT_DAILY_LIMIT = int(os.environ.get("DEFAULT_DAILY_LIMIT", "3"))

WELCOME_GIF = os.environ.get(
    "WELCOME_GIF",
    os.environ.get("WELCOME_BANNER_URL", ""),
).strip()

IST = timezone(timedelta(hours=5, minutes=30))
DIVIDER = "✨ ━━━━━━━━━━━━━━━━━━━ ✨"
DIVIDER2 = "🔥 ━━━━━━━━━━━━━━━━━━━ 🔥"

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "bot_db.json"
LOG_FILE = BASE_DIR / "debug_tv.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(LOG_FILE, encoding="utf-8")],
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("telegram").setLevel(logging.WARNING)
log = logging.getLogger("CrunchyBot")

DB_LOCK = threading.RLock()
PENDING_UPLOADS: Dict[str, Dict] = {}

SHAYARI_BANK: Dict[str, List[str]] = {
    "anime": [
        "⚔️ <i>Naruto ki tarah kabhi haar mat maanna yaar,\nEk din tera bhi naam hoga poore sansaar!</i> 🔥🍥",
        "⚡ <i>Raat bhar jagte hain bas ek episode ke naam par,\nSubah aankh khulti hai direct alarm ke kaam par!</i> 😂📺",
        "🐉 <i>Goku jaisa junoon aur Luffy jaisa sapna rakho,\nAnime ki duniya mein har gham ko apna rakho!</i> ✨🎌",
        "🗡️ <i>Tanjiro ki tarah dil saaf aur irada pakka rakh,\nHar mushkil ko kaat de, bas himmat ka sikka rakh!</i> 🌸🔥",
    ],
    "love": [
        "❤️ <i>Teri ek muskurahat pe hum jaan waar dein,\nTu saath ho toh poori zindagi pyaar se guzaar dein!</i> ✨🌹",
        "💫 <i>Mohabbat mein shart nahi bas saath chahiye,\nHaathon mein hamesha bas tera hi haath chahiye!</i> 💕🌙",
        "🌹 <i>Aankhon mein teri khwabon ka jahan basta hai,\nTu paas ho toh har lamha haseen lagta hai!</i> ❤️✨",
    ],
    "sad": [
        "💔 <i>Khamosh rehna bhi ek ada hoti hai,\nHar muskurahat ke peeche ek wajah hoti hai!</i> 🥀🌧️",
        "🌙 <i>Waqt ke saath sab kuch badal jaata hai,\nJo sabse kareeb ho wahi sabse door ho jaata hai!</i> 💧💔",
        "🥀 <i>Toote hue khwabon ki awaaz nahi hoti,\nHar dard ki duniya mein dawa nahi hoti!</i> 🌧️😔",
    ],
    "funny": [
        "😂 <i>Padhai likhai mein kya rakha hai mere yaar,\nCrunchyroll pe naya episode aaya hai, ho jao taiyaar!</i> 🍿📺",
        "😜 <i>Neend aur WiFi dono jab dhokha de jaayein,\nTab samajh lo zindagi ke asli imtihaan aayein!</i> 🤣⚡",
        "🤣 <i>Diet kal se shuru hogi ye roz ka waada hai,\nAaj toh pizza aur anime dekhne ka irada hai!</i> 🍕🎬",
    ],
    "attitude": [
        "🔥 <i>Hum apni marzi ke maalik hain janab,\nKisi ke kehne pe apna andaaz nahi badalte!</i> 😎👑",
        "👑 <i>Sher ki khamoshi ko kamzori mat samajhna,\nJab dahaadta hai toh poora jungle kaanpta hai!</i> 🔥🦁",
        "⚡ <i>Na kisi se jalte hain na kisi se darte hain,\nHum apni mehnat se apni pehchaan banate hain!</i> 😎🚀",
    ],
}

SHAYARI_TYPE_LABELS = {
    "all": "All Mix (Anime + Love + Sad + Funny + Attitude)",
    "anime": "⚔️ Anime & Otaku",
    "love": "❤️ Love & Romantic",
    "sad": "💔 Sad & Emotional",
    "funny": "😂 Funny & Comedy",
    "attitude": "🔥 Attitude & Royal",
    "custom": "✍️ Only Custom Shayari",
}

FUNNY_BROADCAST_HEADERS = [
    "🚨 <b>BREAKING NEWS — SUNO SUNO SUNO!</b> 🚨",
    "📣 <b>AAJ KA TAJAA FARMAAN — DHYAN SE PADHO!</b> 📣",
    "🎭 <b>HAWKINS EXPRESS KI KHAS KHABAR!</b> 🎭",
    "⚡ <b>VIP ALERT — POPCORN LEKAR BAITH JAO!</b> ⚡",
]

FUNNY_BROADCAST_FOOTERS = [
    "😜 <i>Ab jaldi se reaction do warna agla episode buffer karega!</i>",
    "🍿 <i>Popcorn ready rakho, anime nonstop chalne wala hai!</i>",
    "😎 <i>Padh liya? Shabaash! Ab mast Crunchyroll enjoy karo!</i>",
]


def default_db() -> Dict:
    return {
        "global_vault": [],
        "personal_vaults": {},
        "admins": [OWNER_ID] if OWNER_ID else [],
        "approved_groups": {},
        "known_groups": {},
        "vip_dm_users": [],
        "dm_started_users": [],
        "daily_limit": DEFAULT_DAILY_LIMIT,
        "quotas": {},
        "locked": False,
        "pending_action": {},
        "schedule": {
            "enabled": True,
            "on_time": "05:00",
            "off_time": "00:00",
            "last_on_date": "",
            "last_off_date": "",
            "last_warn_date": "",
        },
        "shayari": {
            "enabled": True,
            "interval_minutes": 60,
            "last_sent_ts": 0,
            "category": "all",
            "custom_list": [],
        },
        "stats": {
            "checked": 0,
            "hits": 0,
            "burned": 0,
            "tokens_sent": 0,
            "tv_activated": 0,
        },
    }


def load_db() -> Dict:
    with DB_LOCK:
        if not DATA_FILE.exists():
            db = default_db()
            save_db(db)
            return db
        try:
            data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
            base = default_db()
            for k, v in base.items():
                if k in ("schedule", "shayari", "stats") and isinstance(data.get(k), dict):
                    merged = dict(v)
                    merged.update(data[k])
                    data[k] = merged
                else:
                    data.setdefault(k, v)
            if OWNER_ID and OWNER_ID not in data["admins"]:
                data["admins"].append(OWNER_ID)
            return data
        except Exception:
            return default_db()


def save_db(db: Dict):
    with DB_LOCK:
        tmp = DATA_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(db, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, DATA_FILE)


# ==============================================================================
# 2. UI HELPERS (CLICKABLE BLUE USERNAMES & BOTTOM FOOTER)
# ==============================================================================
def clickable_handle(user) -> str:
    if not user:
        return "<b>Unknown</b>"
    if user.username:
        uname = html.escape(user.username)
        return f'<a href="https://t.me/{uname}">@{uname}</a>'
    name = html.escape(user.full_name or user.first_name or "User")
    return f'<a href="tg://user?id={user.id}">{name}</a>'


def owner_tag_html() -> str:
    return f'<a href="https://t.me/{html.escape(OWNER_USERNAME)}">@{html.escape(OWNER_USERNAME)}</a>'


def footer_tag(user) -> str:
    return f"\n━━━━━━━━━━━━━━━━━━━━\n👤 <b>Request by</b> {clickable_handle(user)}"


def clickable_id_link(uid: int, label: str = None) -> str:
    txt = html.escape(label or str(uid))
    return f'<a href="tg://user?id={uid}">{txt}</a>'


def is_owner(uid: int) -> bool:
    return OWNER_ID != 0 and uid == OWNER_ID


def is_admin(uid: int, db: Dict) -> bool:
    return is_owner(uid) or (uid in db.get("admins", []))


def today_str() -> str:
    return datetime.now(IST).strftime("%Y-%m-%d")


def get_remaining_quota(uid: int, db: Dict) -> int:
    if is_admin(uid, db):
        return 999999
    limit = db.get("daily_limit", DEFAULT_DAILY_LIMIT)
    rec = db.get("quotas", {}).get(str(uid), {})
    if rec.get("date") != today_str():
        return limit
    return max(0, limit - rec.get("used", 0))


def consume_quota(uid: int, db: Dict):
    if is_admin(uid, db):
        return
    t = today_str()
    q = db.setdefault("quotas", {}).setdefault(str(uid), {"date": t, "used": 0})
    if q.get("date") != t:
        q["date"] = t
        q["used"] = 0
    q["used"] += 1


def total_vault_count(db: Dict) -> int:
    return len(db.get("global_vault", []))


def get_all_group_ids(db: Dict) -> List[int]:
    gids = set()
    for k in db.get("approved_groups", {}).keys():
        if str(k).lstrip("-").isdigit():
            gids.add(int(k))
    for k in db.get("known_groups", {}).keys():
        if str(k).lstrip("-").isdigit():
            gids.add(int(k))
    return list(gids)


def track_chat_and_user(update: Update, db: Dict) -> bool:
    changed = False
    user = update.effective_user
    chat = update.effective_chat
    if chat and chat.type in ("group", "supergroup"):
        gid_s = str(chat.id)
        if gid_s not in db.setdefault("known_groups", {}):
            db["known_groups"][gid_s] = {"title": chat.title or "Group"}
            changed = True
    if user and chat and chat.type == "private":
        if user.id not in db.setdefault("dm_started_users", []):
            db["dm_started_users"].append(user.id)
            changed = True
    return changed


async def broadcast_to_groups(bot, text_html: str) -> int:
    db = load_db()
    sent = 0
    for gid in get_all_group_ids(db):
        try:
            await bot.send_message(
                chat_id=gid,
                text=text_html,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
            sent += 1
        except Exception:
            pass
    return sent


def maintenance_locked_message(db: Dict) -> str:
    sched = db.get("schedule", {})
    on_t = sched.get("on_time", "05:00")
    sched_hint = (
        f"\n⏰ <b>Auto-Unlock Time:</b> <code>{html.escape(on_t)} IST</code>"
        if sched.get("enabled")
        else ""
    )
    return (
        f"🛠️ <b>BOT MAINTENANCE MODE ACTIVE</b> 🛠️\n"
        f"{DIVIDER2}\n\n"
        f"🚧 <i>System upgrade &amp; Crunchyroll vault maintenance chal raha hai.</i>\n"
        f"⏳ Normal user commands abhi temporarily paused hain.\n"
        f"🙏 Thodi der baad try karein — bot jaldi wapas live hoga!"
        f"{sched_hint}\n\n"
        f"👑 <b>Bot by</b> {owner_tag_html()}\n"
        f"{DIVIDER2}"
    )


def bot_unlocked_message() -> str:
    return (
        f"🚀 <b>CRUNCHYROLL BOT IS NOW LIVE!</b> 🚀\n"
        f"{DIVIDER2}\n\n"
        f"✅ <i>Maintenance complete ho chuka hai!</i>\n"
        f"📺 Ab aap <code>/crtv</code>, QR scan, ya <code>/gen</code> use kar sakte hain.\n\n"
        f"👑 <b>Bot by</b> {owner_tag_html()}\n"
        f"{DIVIDER2}"
    )


# ==============================================================================
# 3. 5-LAYER SECURITY GATEKEEPER
# ==============================================================================
async def check_security_layers(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    require_dm_started: bool = True,
    consume_check: bool = True,
) -> Tuple[bool, Dict]:
    db = load_db()
    if track_chat_and_user(update, db):
        save_db(db)

    user = update.effective_user
    chat = update.effective_chat
    msg = update.effective_message
    if not user or not chat or not msg:
        return False, db

    uid = user.id
    admin_flag = is_admin(uid, db)

    # Layer 1: Maintenance Lock
    if db.get("locked") and not admin_flag:
        await msg.reply_text(
            maintenance_locked_message(db) + footer_tag(user),
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return False, db

    # Layer 2: Approved Group Lock vs Private DM
    approved_groups = db.get("approved_groups", {})
    if chat.type in ("group", "supergroup"):
        if str(chat.id) not in approved_groups and not admin_flag:
            await msg.reply_text(
                "⛔ Yeh group approved nahi hai. Admin pehle <code>/addgroup</code> chalayein."
                f"{footer_tag(user)}",
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
            return False, db
    elif chat.type == "private":
        if not admin_flag and uid not in db.get("vip_dm_users", []):
            in_group = False
            grp_link = ""
            for gid_str, ginfo in approved_groups.items():
                if not grp_link and ginfo.get("link"):
                    grp_link = ginfo["link"]
                try:
                    member = await context.bot.get_chat_member(int(gid_str), uid)
                    if member.status in ("member", "administrator", "creator"):
                        in_group = True
                        break
                except Exception:
                    continue

            if not in_group:
                kb = []
                if grp_link:
                    kb.append([InlineKeyboardButton("📢 Join Group", url=grp_link)])
                await msg.reply_text(
                    "⛔ <b>Private DM Access Restricted!</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━\n"
                    "Normal users sirf approved group mein commands use kar sakte hain.\n"
                    "Group join karein ya Owner se VIP DM approval lein."
                    f"{footer_tag(user)}",
                    parse_mode=ParseMode.HTML,
                    reply_markup=InlineKeyboardMarkup(kb) if kb else None,
                    disable_web_page_preview=True,
                )
                return False, db

    # Layer 3: Live Group Membership Check
    if chat.type in ("group", "supergroup") and not admin_flag:
        try:
            member = await context.bot.get_chat_member(chat.id, uid)
            if member.status not in ("member", "administrator", "creator"):
                await msg.reply_text(
                    f"⛔ Pehle group join karein!{footer_tag(user)}",
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True,
                )
                return False, db
        except Exception:
            pass

    # Layer 4: 1st-Time DM Start Check (ONLY for /gen where cookie is sent in DM; skipped for /crtv!)
    if require_dm_started and chat.type != "private" and not admin_flag:
        if uid not in db.get("dm_started_users", []):
            bot_uname = context.bot.username or BOT_USERNAME
            kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔗 Start Bot", url=f"https://t.me/{bot_uname}?start=verify")]])
            await msg.reply_text(
                f"⚠️ Pehle bot ko Private DM mein <b>Start</b> karein taaki aapka login cookie DM mein bheja ja sake!"
                f"{footer_tag(user)}",
                parse_mode=ParseMode.HTML,
                reply_markup=kb,
                disable_web_page_preview=True,
            )
            return False, db

    # Layer 5: Daily Quota Check
    if consume_check and not admin_flag:
        rem = get_remaining_quota(uid, db)
        if rem <= 0:
            await msg.reply_text(
                f"⏳ Aapki aaj ki daily limit (<b>{db.get('daily_limit', 3)}/day</b>) poori ho gayi hai!\n"
                f"Kal reset hogi ya apna personal vault (<code>/aself</code>) use karein."
                f"{footer_tag(user)}",
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
            return False, db

    return True, db


# ==============================================================================
# 4. CORE VAULT SCANNER (THREAD-SAFE SNAPSHOTS)
# ==============================================================================
def pull_live_account_from_vaults(uid: int, preferred_plan: str = "Auto Best") -> Tuple[Optional[Dict], str, bool]:
    with DB_LOCK:
        db = load_db()
        admin_flag = is_admin(uid, db)
        p_snap = list(db.get("personal_vaults", {}).get(str(uid), []))
        g_snap = list(db.get("global_vault", []))

    def _scan_snapshot(snap_list: List[Dict], is_personal: bool) -> Optional[Tuple[Dict, str, bool]]:
        rate_limit_hits = 0
        for item in snap_list:
            item_id = item.get("id")
            status, info, _ = verify_vault_item(item)

            with DB_LOCK:
                cur_db = load_db()
                cur_db["stats"]["checked"] += 1
                target_vault = (
                    cur_db.setdefault("personal_vaults", {}).setdefault(str(uid), [])
                    if is_personal
                    else cur_db.setdefault("global_vault", [])
                )

                if status == "RATE_LIMITED":
                    save_db(cur_db)
                    rate_limit_hits += 1
                    if rate_limit_hits >= 3:
                        break
                    continue

                if status != "VALID" or not info:
                    cur_db["personal_vaults" if is_personal else "global_vault"] = (
                        cur_db["personal_vaults"] if is_personal else [x for x in target_vault if x.get("id") != item_id]
                    )
                    if is_personal:
                        cur_db["personal_vaults"][str(uid)] = [x for x in target_vault if x.get("id") != item_id]
                    save_db(cur_db)
                    continue

                cur_db["stats"]["hits"] += 1

                plan_got = info.get("plan", "").lower()
                pref = preferred_plan.lower()
                if pref != "auto best" and pref not in plan_got and len(target_vault) > 1:
                    save_db(cur_db)
                    continue

                burned = False
                if is_personal or not admin_flag:
                    if is_personal:
                        cur_db["personal_vaults"][str(uid)] = [x for x in target_vault if x.get("id") != item_id]
                    else:
                        cur_db["global_vault"] = [x for x in target_vault if x.get("id") != item_id]
                    burned = True
                    cur_db["stats"]["burned"] += 1

                save_db(cur_db)
                return info, ("Personal Vault" if is_personal else "Global Vault"), burned
        return None

    res_p = _scan_snapshot(p_snap, is_personal=True)
    if res_p:
        return res_p

    res_g = _scan_snapshot(g_snap, is_personal=False)
    if res_g:
        return res_g

    return None, "", False


# ==============================================================================
# 5. 2-MINUTE AUTO-EXPIRY TASK FOR PRIVATE DM
# ==============================================================================
async def schedule_dm_expiry(context: ContextTypes.DEFAULT_TYPE, chat_id: int, message_id: int, original_html: str):
    await asyncio.sleep(120)
    expired_html = (
        "❌ <b>TOKEN / SESSION EXPIRED (2 MIN LIMIT)</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"<s>{original_html}</s>\n\n"
        "⚠️ <i>Security ke liye yeh login session expire kar diya gaya hai. Naya generate karne ke liye group mein command use karein.</i>"
    )
    try:
        await context.bot.edit_message_text(
            chat_id=chat_id,
            message_id=message_id,
            text=expired_html,
            parse_mode=ParseMode.HTML,
        )
    except Exception as e:
        log.debug(f"[EXPIRY-EDIT] Note: {e}")


# ==============================================================================
# 6. COMMANDS: /start, /help, /gen, /crtv (WITH WELCOME_GIF + SHORT BUTTONS)
# ==============================================================================
async def setup_scoped_commands(bot, db: Dict):
    user_cmds = [
        BotCommand("start", "Start bot & check status"),
        BotCommand("gen", "Generate Crunchyroll Cookie (Plan Select)"),
        BotCommand("crtv", "Activate Smart TV via Code or QR"),
        BotCommand("self", "Check your Personal Vault"),
        BotCommand("aself", "Add cookies/combos to Personal Vault"),
        BotCommand("rself", "Clear your Personal Vault"),
        BotCommand("help", "Hindi + English User Guide"),
    ]
    admin_cmds = user_cmds + [
        BotCommand("upload", "Reply to ZIP/TXT/JSON for Zero-Scan Upload"),
        BotCommand("export", "Export live verified cookies ZIP"),
        BotCommand("stats", "Full Bot & Vault Statistics"),
        BotCommand("addgroup", "Approve current group (or pass Chat ID)"),
        BotCommand("delgroup", "Remove approved group"),
        BotCommand("groups", "List approved groups"),
        BotCommand("approve", "Grant VIP DM access to user"),
        BotCommand("unapprove", "Revoke VIP DM access"),
        BotCommand("addadmin", "Promote user to Admin"),
        BotCommand("deladmin", "Remove Admin"),
        BotCommand("admins", "List all Admins"),
        BotCommand("setlimit", "Set daily quota limit"),
        BotCommand("resetquota", "Reset daily user quotas"),
        BotCommand("schedule", "View or toggle auto ON/OFF schedule"),
        BotCommand("setschedule", "Set custom ON/OFF time HH:MM IST"),
        BotCommand("shayari", "Auto-shayari settings, type or send now"),
        BotCommand("addshayari", "Add custom shayari to auto-rotation"),
        BotCommand("setshayari", "Set shayari interval in minutes"),
        BotCommand("lock", "Enable Maintenance Lock & notify groups"),
        BotCommand("unlock", "Disable Maintenance Lock & notify groups"),
        BotCommand("backup", "Download bot_db.json backup"),
        BotCommand("restore", "Reply to backup JSON to restore"),
        BotCommand("broadcast", "Funny broadcast to users & groups"),
    ]
    try:
        await bot.set_my_commands(user_cmds, scope=BotCommandScopeDefault())
        for aid in db.get("admins", []):
            if aid:
                await bot.set_my_commands(admin_cmds, scope=BotCommandScopeChat(chat_id=int(aid)))
    except Exception as e:
        log.debug(f"[SCOPED-CMD] Note: {e}")


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    if track_chat_and_user(update, db):
        save_db(db)

    user = update.effective_user
    msg = update.effective_message

    await setup_scoped_commands(context.bot, db)

    rem = get_remaining_quota(user.id, db)
    rem_str = "Unlimited (Admin)" if is_admin(user.id, db) else f"{rem}/{db.get('daily_limit', 3)}"
    p_count = len(db.get("personal_vaults", {}).get(str(user.id), []))
    admin_flag = is_admin(user.id, db)

    kb = [
        [
            InlineKeyboardButton("🎯 Plans", callback_data="menu_plans"),
            InlineKeyboardButton("📺 TV Login", callback_data="help_crtv"),
        ],
        [
            InlineKeyboardButton("📊 Stats", callback_data="show_stats"),
            InlineKeyboardButton("📖 Help", callback_data="show_help"),
        ],
    ]
    if admin_flag:
        kb.append([
            InlineKeyboardButton("⏰ Schedule", callback_data="sched_view"),
            InlineKeyboardButton("✍️ Shayari", callback_data="shayari_view"),
        ])
        kb.append([
            InlineKeyboardButton("📢 Broadcast", callback_data="bc_ask"),
            InlineKeyboardButton("📖 Owner Guide", callback_data="owner_guide"),
        ])

    text = (
        f"🍿 <b>CRUNCHYROLL PREMIUM BOT</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 <b>Global Vault:</b> <code>{total_vault_count(db)}</code> items\n"
        f"🔐 <b>Personal Vault:</b> <code>{p_count}/{SELF_VAULT_LIMIT}</code>\n"
        f"⚡ <b>Daily Quota:</b> <code>{rem_str}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>Use <code>/crtv &lt;code&gt;</code> (ya QR photo bhejein) for TV login, or <code>/gen</code> for cookie.</i>"
        f"{footer_tag(user)}"
    )
    kb_markup = InlineKeyboardMarkup(kb)

    if WELCOME_GIF:
        try:
            await msg.reply_animation(
                animation=WELCOME_GIF,
                caption=text,
                parse_mode=ParseMode.HTML,
                reply_markup=kb_markup,
            )
            return
        except Exception as e:
            log.warning(f"[WELCOME_GIF] Fallback to text: {e}")

    await msg.reply_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=kb_markup,
        disable_web_page_preview=True,
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    msg = update.effective_message
    text = (
        "📖 <b>CRUNCHYROLL BOT — USER GUIDE</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "1️⃣ <b>Smart TV Login (<code>/crtv</code> &amp; QR Scan):</b>\n"
        "   • Seedha TV code likhein: <code>/crtv L8WK4J</code>\n"
        "   • Ya TV screen ke <b>QR Code ki Photo</b> bhej dein (bina DM start kiye direct kaam karega)!\n\n"
        "2️⃣ <b>Generate Cookie Login (<code>/gen</code>):</b>\n"
        "   • Group mein <code>/gen</code> chalayein aur plan chunein. Browser Netscape cookie file <b>Private DM</b> mein aayegi (2 min auto-expire).\n\n"
        "3️⃣ <b>Personal Vault (<code>/self</code>, <code>/aself</code>, <code>/rself</code>):</b>\n"
        "   • Apni cookies/combos <code>/aself</code> reply karke save karein (max 100).\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"👑 Powered by {owner_tag_html()}"
        f"{footer_tag(user)}"
    )
    await msg.reply_text(text, parse_mode=ParseMode.HTML, disable_web_page_preview=True)


async def cmd_gen_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ok, _ = await check_security_layers(update, context, require_dm_started=True, consume_check=True)
    if not ok:
        return
    user = update.effective_user
    kb = [
        [
            InlineKeyboardButton("👑 Mega Fan", callback_data="gen_Mega Fan"),
            InlineKeyboardButton("💎 Ultimate", callback_data="gen_Ultimate Fan"),
        ],
        [
            InlineKeyboardButton("⭐ Fan Plan", callback_data="gen_Fan"),
            InlineKeyboardButton("⚡ Auto Best", callback_data="gen_Auto Best"),
        ],
    ]
    await update.effective_message.reply_text(
        f"🎯 <b>Select Crunchyroll Plan:</b>\n"
        f"<i>Selected plan na milne par automatic fallback chalega.</i>"
        f"{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup(kb),
        disable_web_page_preview=True,
    )


async def execute_token_delivery(update: Update, context: ContextTypes.DEFAULT_TYPE, plan_pref: str, skip_security: bool = False):
    if not skip_security:
        ok, _ = await check_security_layers(update, context, require_dm_started=True, consume_check=True)
        if not ok:
            return

    user = update.effective_user
    msg = update.effective_message

    wait_msg = await msg.reply_text(
        f"🔍 <b>Scanning Vault ({html.escape(plan_pref)})...</b>{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )

    acc_info, source_vault, _ = await asyncio.to_thread(pull_live_account_from_vaults, user.id, plan_pref)

    if not acc_info:
        await wait_msg.edit_text(
            f"❌ <b>No Active Paid Account Available!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Vault mein abhi koi working paid Crunchyroll cookie ya ID:Pass nahi bacha hai."
            f"{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return

    with DB_LOCK:
        db = load_db()
        consume_quota(user.id, db)
        db["stats"]["tokens_sent"] += 1
        save_db(db)
        rem_vault = total_vault_count(db)
        rem_quota = "Unlimited" if is_admin(user.id, db) else f"{get_remaining_quota(user.id, db)}/{db.get('daily_limit', 3)}"

    dm_summary = (
        f"🍿 <b>CRUNCHYROLL PREMIUM LOGIN</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📧 <b>Email:</b> <code>{html.escape(acc_info['email'])}</code>\n"
        f"💎 <b>Plan:</b> <code>{html.escape(acc_info['plan'])}</code>\n"
        f"🌍 <b>Country:</b> {acc_info['country_display']}\n"
        f"📺 <b>Streams:</b> <code>{html.escape(acc_info['streams'])}</code>\n"
        f"📅 <b>Expiry:</b> <code>{acc_info['expiry']}</code> ({acc_info['days']}d left)\n"
        f"🔑 <b>Source:</b> <code>{acc_info['kind']} ({source_vault})</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"⏳ <i>Yeh message 2 minute mein auto-expire ho jayega!</i>"
    )
    if acc_info.get("password"):
        dm_summary += f"\n🔐 <b>Password:</b> <code>{html.escape(acc_info['password'])}</code>"

    try:
        cookie_bytes = acc_info["netscape_txt"].encode("utf-8")
        bio = io.BytesIO(cookie_bytes)
        bio.name = f"Crunchyroll_{acc_info['plan'].replace(' ', '_')}_@{OWNER_USERNAME}.txt"

        await context.bot.send_document(
            chat_id=user.id,
            document=bio,
            caption=f"🍪 Import this Netscape cookie file in browser extension to login ({acc_info['email']})",
        )
        dm_sent = await context.bot.send_message(chat_id=user.id, text=dm_summary, parse_mode=ParseMode.HTML)
        asyncio.create_task(schedule_dm_expiry(context, user.id, dm_sent.message_id, dm_summary))
    except Exception as e:
        await wait_msg.edit_text(
            f"⚠️ DM bhejne mein error aaya! Pehle bot ko DM mein <code>/start</code> karein.\n"
            f"<i>Error: {html.escape(str(e)[:60])}</i>"
            f"{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return

    group_card = (
        f"✅ <b>CRUNCHYROLL LOGIN GENERATED!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🌍 <b>Country:</b> {acc_info['country_display']}\n"
        f"💎 <b>Plan:</b> <code>{html.escape(acc_info['plan'])}</code>\n"
        f"👥 <b>Streams:</b> <code>{html.escape(acc_info['streams'])}</code>\n"
        f"📦 <b>Remaining cookies in vault:</b> <code>{rem_vault}</code>\n"
        f"⚡ <b>Remaining daily uses:</b> <code>{rem_quota}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📩 <i>Login cookie &amp; details Private DM mein bhej di gayi hain (2 min mein expire hoga).</i>"
        f"{footer_tag(user)}"
    )
    await wait_msg.edit_text(group_card, parse_mode=ParseMode.HTML, disable_web_page_preview=True)


# ==============================================================================
# 7. DIRECT SMART TV ACTIVATION (/crtv + QR PHOTO — NO 1ST-TIME DM START NEEDED)
# ==============================================================================
async def process_tv_activation(update: Update, context: ContextTypes.DEFAULT_TYPE, raw_code_or_url: str, skip_security: bool = False):
    if not skip_security:
        ok, _ = await check_security_layers(update, context, require_dm_started=False, consume_check=True)
        if not ok:
            return

    user = update.effective_user
    msg = update.effective_message
    clean_code = extract_tv_code_from_text(raw_code_or_url)

    if len(clean_code) < 5:
        await msg.reply_text(
            f"❌ <b>Invalid TV Code!</b>\n"
            f"Example: <code>/crtv L8WK4J</code> ya TV screen ke QR code ki clear photo bhejein."
            f"{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return

    status_msg = await msg.reply_text(
        f"📺 <b>Activating Smart TV Code:</b> <code>{clean_code}</code>\n"
        f"🔍 <i>Scanning live account from vault...</i>"
        f"{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )

    acc_info, _, burned = await asyncio.to_thread(pull_live_account_from_vaults, user.id, "Auto Best")

    if not acc_info:
        await status_msg.edit_text(
            f"❌ <b>Vault Exhausted!</b>\n"
            f"Koi bhi active paid account vault mein nahi mila."
            f"{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return

    tv_ok, tv_debug = await asyncio.to_thread(activate_tv_device, acc_info, clean_code)

    if tv_ok:
        with DB_LOCK:
            db = load_db()
            consume_quota(user.id, db)
            db["stats"]["tv_activated"] += 1
            save_db(db)
            rem_vault = total_vault_count(db)
            rem_quota = "Unlimited" if is_admin(user.id, db) else f"{get_remaining_quota(user.id, db)}/{db.get('daily_limit', 3)}"

        card = (
            f"✅ <b>TV ACTIVATED SUCCESSFULLY!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📺 <b>Code:</b> <code>{clean_code}</code>\n"
            f"🌍 <b>Country:</b> {acc_info['country_display']}\n"
            f"💎 <b>Plan:</b> <code>{html.escape(acc_info['plan'])}</code>\n"
            f"📦 <b>Remaining cookies in vault:</b> <code>{rem_vault}</code>\n"
            f"⚡ <b>Remaining daily uses:</b> <code>{rem_quota}</code>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🎉 <i>TV screen par rukein, 5 second mein automatically login ho jayega!</i>"
            f"{footer_tag(user)}"
        )
        await status_msg.edit_text(card, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
    else:
        if burned:
            with DB_LOCK:
                db = load_db()
                re_item = {
                    "id": f"re_{int(time.time())}_{random.randint(100, 999)}",
                    "kind": "combo" if acc_info.get("password") else "cookie",
                    "raw": f"{acc_info['email']}:{acc_info['password']}" if acc_info.get("password") else acc_info["netscape_txt"],
                    "label": acc_info["email"],
                }
                db.setdefault("global_vault", []).insert(0, re_item)
                save_db(db)

        fail_card = (
            f"❌ <b>Invalid or Expired TV Code</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📺 <b>Code:</b> <code>{clean_code}</code>\n"
            f"🌍 <b>Cookie Country:</b> {acc_info['country_display']}\n"
            f"🛠 <b>Reason:</b> <code>{html.escape(str(tv_debug.get('error', 'Code expired'))[:80])}</code>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"💡 <i>TV screen par naya code generate karein aur dobara <code>/crtv</code> bhejein.</i>"
            f"{footer_tag(user)}"
        )
        await status_msg.edit_text(fail_card, parse_mode=ParseMode.HTML, disable_web_page_preview=True)


async def cmd_crtv(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    user = update.effective_user
    if msg.reply_to_message and msg.reply_to_message.photo:
        await handle_qr_photo(update, context, target_msg=msg.reply_to_message)
        return

    if not context.args:
        await msg.reply_text(
            f"⚠️ <b>Usage:</b> <code>/crtv L8WK4J</code> ya TV ke QR code ki photo bhejein!"
            f"{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return

    await process_tv_activation(update, context, context.args[0])


async def handle_qr_photo(update: Update, context: ContextTypes.DEFAULT_TYPE, target_msg=None):
    msg = target_msg or update.effective_message
    reply_target = update.effective_message
    user = update.effective_user
    if not msg or not msg.photo:
        return

    ok, _ = await check_security_layers(update, context, require_dm_started=False, consume_check=True)
    if not ok:
        return

    status = await reply_target.reply_text(
        f"📷 <b>Scanning QR Image...</b>{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )
    photo = msg.photo[-1]
    tg_file = await photo.get_file()
    img_bytes = await tg_file.download_as_bytearray()

    qr_url = await asyncio.to_thread(decode_qr_google_lens_style, bytes(img_bytes))
    if not qr_url:
        await status.edit_text(
            f"❌ <b>QR Code Detect Nahi Hua!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"TV screen ke QR box ko zoom karke seedhi photo kheenchein, ya direct <code>/crtv CODE</code> likhein."
            f"{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return

    clean_code = extract_tv_code_from_text(qr_url)
    await status.edit_text(
        f"✅ <b>QR Decoded!</b> Code: <code>{clean_code}</code> — Activating TV..."
        f"{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )
    await process_tv_activation(update, context, qr_url, skip_security=True)


# ==============================================================================
# 8. SMART UPLOAD (AUTO YES/NO PROMPT + /upload) & PERSONAL VAULT
# ==============================================================================
async def handle_direct_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    msg = update.effective_message
    if not user or not msg or not msg.document:
        return

    doc = msg.document
    fname = doc.file_name or "upload.txt"
    if not fname.lower().endswith((".txt", ".zip", ".json", ".lce")):
        return

    if not is_admin(user.id, db):
        await msg.reply_text(
            f"💡 Apne Personal Vault mein add karne ke liye is file par reply karke <code>/aself</code> likhein."
            f"{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return

    status = await msg.reply_text(
        f"📦 <b>Reading <code>{html.escape(fname)}</code>...</b>{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )
    tg_file = await doc.get_file()
    raw_bytes = await tg_file.download_as_bytearray()
    items = await asyncio.to_thread(extract_items_from_upload, fname, bytes(raw_bytes))

    if not items:
        await status.edit_text(
            f"❌ <b>No Valid Cookies or ID:Pass Found!</b>\nFile <code>{html.escape(fname)}</code> mein koi valid entry nahi mili."
            f"{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return

    ck_count = sum(1 for x in items if x["kind"] == "cookie")
    acc_count = sum(1 for x in items if x["kind"] == "combo")
    up_id = f"{user.id}_{int(time.time())}"
    PENDING_UPLOADS[up_id] = {
        "user_id": user.id,
        "filename": fname,
        "items": items,
    }

    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Yes, Upload", callback_data=f"upyes_{up_id}"),
            InlineKeyboardButton("❌ No, Cancel", callback_data=f"upno_{up_id}"),
        ]
    ])
    await status.edit_text(
        f"📥 <b>SMART UPLOAD READY (ZERO-SCAN)</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📄 <b>File:</b> <code>{html.escape(fname)}</code>\n"
        f"🍪 <b>Cookies Detected:</b> <code>{ck_count}</code>\n"
        f"🔑 <b>ID:Pass Detected:</b> <code>{acc_count}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"❓ <b>Kya inhe Global Vault mein save kar doon?</b>"
        f"{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        reply_markup=kb,
        disable_web_page_preview=True,
    )


async def cmd_upload(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    msg = update.effective_message

    if not is_admin(user.id, db):
        await msg.reply_text(
            f"⛔ Sirf Owner/Admins global vault mein <code>/upload</code> kar sakte hain.{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return

    doc_msg = msg.reply_to_message if (msg.reply_to_message and msg.reply_to_message.document) else msg
    if not doc_msg.document:
        await msg.reply_text(
            f"⚠️ Seedha <code>.zip</code> / <code>.txt</code> file bhejein ya file par reply karke <code>/upload</code> likhein!"
            f"{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return

    doc = doc_msg.document
    fname = doc.file_name or "cookies.zip"
    anim = await msg.reply_text(
        f"📥 <b>Uploading <code>{html.escape(fname)}</code>...</b>\n<code>[██░░░░░░░░] 20%</code> Downloading..."
        f"{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )
    tg_file = await doc.get_file()
    raw_bytes = await tg_file.download_as_bytearray()
    items = await asyncio.to_thread(extract_items_from_upload, fname, bytes(raw_bytes))

    with DB_LOCK:
        db = load_db()
        existing_ids = {x["id"] for x in db.get("global_vault", [])}
        added_ck = added_acc = skipped = 0

        for it in items:
            if it["id"] in existing_ids:
                skipped += 1
                continue
            db["global_vault"].append(it)
            existing_ids.add(it["id"])
            if it["kind"] == "cookie":
                added_ck += 1
            else:
                added_acc += 1

        save_db(db)
        total_now = total_vault_count(db)

    await anim.edit_text(
        f"✅ <b>ZERO-SCAN UPLOAD COMPLETE!</b>\n"
        f"<code>[██████████] 100%</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🍪 <b>Cookies Added:</b> <code>{added_ck}</code>\n"
        f"🔑 <b>ID:Pass Added:</b> <code>{added_acc}</code>\n"
        f"⏭ <b>Duplicates Skipped:</b> <code>{skipped}</code>\n"
        f"📦 <b>Total Global Vault:</b> <code>{total_now}</code>"
        f"{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


async def cmd_self(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    p_list = db.get("personal_vaults", {}).get(str(user.id), [])
    ck = sum(1 for x in p_list if x.get("kind") == "cookie")
    acc = sum(1 for x in p_list if x.get("kind") == "combo")
    await update.effective_message.reply_text(
        f"🔐 <b>YOUR PERSONAL VAULT</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🍪 <b>Cookies:</b> <code>{ck}</code>\n"
        f"🔑 <b>ID:Pass:</b> <code>{acc}</code>\n"
        f"📊 <b>Capacity:</b> <code>{len(p_list)}/{SELF_VAULT_LIMIT}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>Use /aself (reply to file) to add &amp; /rself to clear.</i>"
        f"{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


async def cmd_aself(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ok, _ = await check_security_layers(update, context, require_dm_started=False, consume_check=False)
    if not ok:
        return
    user = update.effective_user
    msg = update.effective_message
    doc_msg = msg.reply_to_message if (msg.reply_to_message and msg.reply_to_message.document) else msg
    if not doc_msg.document:
        await msg.reply_text(
            f"⚠️ File par reply karke <code>/aself</code> likhein!{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return

    tg_file = await doc_msg.document.get_file()
    raw_bytes = await tg_file.download_as_bytearray()
    items = await asyncio.to_thread(extract_items_from_upload, doc_msg.document.file_name or "self.txt", bytes(raw_bytes))

    with DB_LOCK:
        db = load_db()
        p_list = db.setdefault("personal_vaults", {}).setdefault(str(user.id), [])
        existing = {x["id"] for x in p_list}
        added = 0
        for it in items:
            if len(p_list) >= SELF_VAULT_LIMIT:
                break
            if it["id"] not in existing:
                p_list.append(it)
                existing.add(it["id"])
                added += 1
        save_db(db)
        total_p = len(p_list)

    await msg.reply_text(
        f"✅ <b>Added to Personal Vault!</b>\n"
        f"➕ Added: <code>{added}</code> | Total: <code>{total_p}/{SELF_VAULT_LIMIT}</code>"
        f"{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


async def cmd_rself(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    uid = str(user.id)
    with DB_LOCK:
        db = load_db()
        count = len(db.get("personal_vaults", {}).get(uid, []))
        db.setdefault("personal_vaults", {})[uid] = []
        save_db(db)
    await update.effective_message.reply_text(
        f"🗑 <b>Personal Vault Cleared!</b> (Removed <code>{count}</code> items)"
        f"{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


# ==============================================================================
# 9. INTERACTIVE LIVE ZIP EXPORT (/export -> Export by @hawkins_verse.zip)
# ==============================================================================
async def cmd_export(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    msg = update.effective_message
    if not is_admin(user.id, db):
        await msg.reply_text(f"⛔ Admin only command.{footer_tag(user)}", parse_mode=ParseMode.HTML, disable_web_page_preview=True)
        return

    total = total_vault_count(db)
    if total == 0:
        await msg.reply_text(f"⚠️ Global vault khaali hai!{footer_tag(user)}", parse_mode=ParseMode.HTML, disable_web_page_preview=True)
        return

    db.setdefault("pending_action", {})[str(user.id)] = {"type": "export"}
    save_db(db)
    await msg.reply_text(
        f"📤 <b>LIVE COOKIE ZIP EXPORT</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Global Vault mein <code>{total}</code> items hain.\n"
        f"Kitne <b>LIVE</b> accounts export karne hain? Number likhein (e.g. <code>10</code>) ya <code>all</code> likhein:"
        f"{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


async def run_live_zip_export(update: Update, context: ContextTypes.DEFAULT_TYPE, target_count: int):
    db = load_db()
    user = update.effective_user
    msg = update.effective_message
    g_snap = list(db.get("global_vault", []))

    status = await msg.reply_text(
        f"🔍 <b>Verifying up to {target_count} LIVE Crunchyroll accounts...</b>\n"
        f"<i>Dead/Free accounts automatically clean honge.</i>"
        f"{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )

    live_hits = []
    dead_ids = set()
    cleaned = 0

    for item in g_snap:
        if len(live_hits) >= target_count:
            break
        st, info, _ = await asyncio.to_thread(verify_vault_item, item)
        if st == "RATE_LIMITED":
            continue
        if st != "VALID" or not info:
            dead_ids.add(item.get("id"))
            cleaned += 1
            continue
        live_hits.append(info)

    if dead_ids:
        with DB_LOCK:
            cur_db = load_db()
            cur_db["global_vault"] = [x for x in cur_db.get("global_vault", []) if x.get("id") not in dead_ids]
            save_db(cur_db)

    if not live_hits:
        await status.edit_text(
            f"❌ Koi bhi LIVE paid account nahi mila! (Cleaned <code>{cleaned}</code> dead/free items)."
            f"{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        summary_lines = [
            f"=== Export by @{OWNER_USERNAME} ===",
            f"Total Live Exported: {len(live_hits)}",
            f"Cleaned Dead/Free: {cleaned}",
            "=" * 40,
        ]
        for i, hit in enumerate(live_hits, 1):
            safe_em = hit["email"].replace("@", "_at_")
            fname = f"Export_by_@{OWNER_USERNAME}_{i}_{safe_em}_{hit['plan'].replace(' ', '_')}.txt"
            zf.writestr(fname, hit["netscape_txt"])
            summary_lines.append(f"{i}. {hit['email']} | {hit['plan']} | {hit['country_display']} | Exp: {hit['expiry']}")
        zf.writestr(f"Summary_Export_by_@{OWNER_USERNAME}.txt", "\n".join(summary_lines))

    zip_buf.seek(0)
    zip_buf.name = f"Export by @{OWNER_USERNAME}.zip"

    await msg.reply_document(
        document=zip_buf,
        caption=(
            f"📦 <b>Export by @{OWNER_USERNAME}</b>\n"
            f"✅ <b>Live Verified:</b> <code>{len(live_hits)}</code>\n"
            f"🧹 <b>Dead Cleaned:</b> <code>{cleaned}</code>"
            f"{footer_tag(user)}"
        ),
        parse_mode=ParseMode.HTML,
    )
    await status.delete()


# ==============================================================================
# 10. DAILY AUTO-SCHEDULE & CATEGORIZED AUTO-SHAYARI SYSTEM
# ==============================================================================
def _valid_hhmm(s: str) -> Optional[str]:
    import re
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", s.strip())
    if not m:
        return None
    return f"{int(m.group(1)):02d}:{int(m.group(2)):02d}"


def _schedule_status_text(db: Dict) -> str:
    sched = db.get("schedule", {})
    status_badge = "🟢 ENABLED" if sched.get("enabled") else "🔴 DISABLED"
    on_t = sched.get("on_time", "05:00")
    off_t = sched.get("off_time", "00:00")
    now_ist = datetime.now(IST).strftime("%H:%M IST")
    return (
        f"⏰ <b>DAILY AUTO-SCHEDULE &amp; REMINDER</b> ⏰\n"
        f"{DIVIDER2}\n\n"
        f"• 📌 <b>Status:</b> {status_badge}\n"
        f"• 🌅 <b>Auto-Unlock (ON):</b> <code>{html.escape(on_t)} IST</code>\n"
        f"• 🌙 <b>Auto-Lock (OFF):</b> <code>{html.escape(off_t)} IST</code>\n"
        f"• 🔔 <b>Pre-Lock Reminder:</b> 15 mins before lock\n"
        f"• 🕒 <b>Current Server Time:</b> <code>{now_ist}</code>\n\n"
        f"{DIVIDER}\n"
        f"⚙️ <b>Commands:</b>\n"
        f"• <code>/setschedule on 05:00</code> | <code>/setschedule off 00:00</code>\n"
        f"• <code>/schedule on</code> | <code>/schedule off</code>\n"
        f"{DIVIDER2}"
    )


async def cmd_schedule(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    msg = update.effective_message
    if not is_admin(user.id, db):
        return

    if context.args:
        sub = context.args[0].strip().lower()
        if sub in ("on", "enable", "start"):
            db["schedule"]["enabled"] = True
            save_db(db)
            on_t = db["schedule"].get("on_time", "05:00")
            off_t = db["schedule"].get("off_time", "00:00")
            notice = (
                f"⏰ <b>DAILY AUTO-SCHEDULE ENABLED!</b> ⏰\n"
                f"{DIVIDER2}\n\n"
                f"• 🌅 <b>Daily ON Time:</b> <code>{html.escape(on_t)} IST</code>\n"
                f"• 🌙 <b>Daily Lock Time:</b> <code>{html.escape(off_t)} IST</code>\n"
                f"• 🔔 Lock hone se 15 minute pehle reminder milega!\n\n"
                f"👑 <b>Bot by</b> {owner_tag_html()}\n"
                f"{DIVIDER2}"
            )
            sent = await broadcast_to_groups(context.bot, notice)
            await msg.reply_text(
                f"✅ Daily Auto-Schedule <b>ENABLED</b> &amp; <code>{sent}</code> group(s) notified!{footer_tag(user)}",
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
            return
        if sub in ("off", "disable", "stop"):
            db["schedule"]["enabled"] = False
            save_db(db)
            notice = (
                f"⚪ <b>DAILY AUTO-SCHEDULE PAUSED</b> ⚪\n"
                f"{DIVIDER2}\n\n"
                f"ℹ️ Automatic ON/OFF schedule abhi off kar diya gaya hai.\n\n"
                f"👑 <b>Bot by</b> {owner_tag_html()}\n"
                f"{DIVIDER2}"
            )
            sent = await broadcast_to_groups(context.bot, notice)
            await msg.reply_text(
                f"⚪ Daily Auto-Schedule <b>DISABLED</b> &amp; <code>{sent}</code> group(s) notified.{footer_tag(user)}",
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
            return

    await msg.reply_text(_schedule_status_text(db) + footer_tag(user), parse_mode=ParseMode.HTML, disable_web_page_preview=True)


async def cmd_setschedule(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    msg = update.effective_message
    if not is_admin(user.id, db):
        return

    if len(context.args) < 2:
        await msg.reply_text(
            "⏰ <b>Set Schedule Usage:</b>\n"
            "• <code>/setschedule on 05:00</code>\n"
            "• <code>/setschedule off 00:00</code>\n"
            "• <code>/setschedule 06:00 23:30</code>"
            f"{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return

    a1 = context.args[0].strip().lower()
    a2 = context.args[1].strip()

    if a1 in ("on", "unlock", "open"):
        t_on = _valid_hhmm(a2)
        if not t_on:
            await msg.reply_text("❌ Invalid time! Use <code>HH:MM</code> (e.g. <code>05:00</code>).", parse_mode=ParseMode.HTML)
            return
        db["schedule"]["on_time"] = t_on
        db["schedule"]["enabled"] = True
    elif a1 in ("off", "lock", "close"):
        t_off = _valid_hhmm(a2)
        if not t_off:
            await msg.reply_text("❌ Invalid time! Use <code>HH:MM</code> (e.g. <code>00:00</code>).", parse_mode=ParseMode.HTML)
            return
        db["schedule"]["off_time"] = t_off
        db["schedule"]["enabled"] = True
    else:
        t_on = _valid_hhmm(a1)
        t_off = _valid_hhmm(a2)
        if not t_on or not t_off:
            await msg.reply_text("❌ Usage: <code>/setschedule 05:00 00:00</code>", parse_mode=ParseMode.HTML)
            return
        db["schedule"]["on_time"] = t_on
        db["schedule"]["off_time"] = t_off
        db["schedule"]["enabled"] = True

    save_db(db)
    on_t = db["schedule"]["on_time"]
    off_t = db["schedule"]["off_time"]

    notice = (
        f"⏰ <b>BOT DAILY TIMING UPDATED!</b> ⏰\n"
        f"{DIVIDER2}\n\n"
        f"• 🌅 <b>Bot Daily ON Time:</b> <code>{html.escape(on_t)} IST</code>\n"
        f"• 🌙 <b>Bot Daily Lock Time:</b> <code>{html.escape(off_t)} IST</code>\n"
        f"• 🔔 Lock hone se 15 minute pehle group mein reminder milega!\n\n"
        f"👑 <b>Bot by</b> {owner_tag_html()}\n"
        f"{DIVIDER2}"
    )
    sent_groups = await broadcast_to_groups(context.bot, notice)
    await msg.reply_text(
        f"✅ <b>Schedule Updated &amp; Notified {sent_groups} Group(s)!</b>\n\n" + _schedule_status_text(db) + footer_tag(user),
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


def _pick_random_shayari(db: Dict) -> Tuple[str, str]:
    sh_cfg = db.get("shayari", {})
    cat = (sh_cfg.get("category") or "all").lower()
    custom = [c.strip() for c in sh_cfg.get("custom_list", []) if c.strip()]

    if cat == "custom":
        if custom:
            return random.choice(custom), "✍️ Custom Shayari"
        cat = "all"

    if cat in SHAYARI_BANK:
        return random.choice(SHAYARI_BANK[cat]), SHAYARI_TYPE_LABELS[cat]

    pool = list(custom)
    for items in SHAYARI_BANK.values():
        pool.extend(items)
    return random.choice(pool), "✨ Mix Shayari"


def _format_shayari_card(shayari_text: str, label: str) -> str:
    return (
        f"✍️ <b>MEHFIL-E-SHAYARI ({html.escape(label)})</b> ✨\n"
        f"{DIVIDER2}\n\n"
        f"{shayari_text}\n\n"
        f"{DIVIDER}\n"
        f"📺 <i>Crunchyroll TV activate karne ke liye use karein:</i> <code>/crtv CODE</code>\n"
        f"👑 <b>Bot by</b> {owner_tag_html()}\n"
        f"{DIVIDER2}"
    )


def _shayari_status_text(db: Dict) -> str:
    sh = db.get("shayari", {})
    badge = "🟢 ENABLED" if sh.get("enabled") else "🔴 DISABLED"
    mins = int(sh.get("interval_minutes", 60))
    cat = (sh.get("category") or "all").lower()
    cat_label = SHAYARI_TYPE_LABELS.get(cat, cat)
    custom_cnt = len(sh.get("custom_list", []))
    return (
        f"✍️ <b>AUTO-SHAYARI SETTINGS</b> ✍️\n"
        f"{DIVIDER2}\n\n"
        f"• 📌 <b>Status:</b> {badge}\n"
        f"• ⏱️ <b>Auto Interval:</b> Every <code>{mins}</code> minutes\n"
        f"• 🎭 <b>Selected Type:</b> <code>{html.escape(cat_label)}</code>\n"
        f"• 📝 <b>Custom Shayaris Saved:</b> <code>{custom_cnt}</code>\n\n"
        f"{DIVIDER}\n"
        f"📚 <b>Available Shayari Types:</b>\n"
        f"<code>anime</code> · <code>love</code> · <code>sad</code> · <code>funny</code> · <code>attitude</code> · <code>custom</code> · <code>all</code>\n\n"
        f"⚙️ <b>Commands:</b>\n"
        f"• <code>/shayari type anime</code> — Type badlein\n"
        f"• <code>/shayari on</code> / <code>/shayari off</code> — Enable / Disable\n"
        f"• <code>/shayari now</code> — Abhi sabhi groups mein bhejein\n"
        f"• <code>/setshayari 45</code> — Interval (minutes) set karein\n"
        f"• <code>/addshayari Aapki shayari</code> — Custom shayari add karein\n"
        f"{DIVIDER2}"
    )


async def cmd_shayari(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    msg = update.effective_message
    if not is_admin(user.id, db):
        return

    if context.args:
        sub = context.args[0].strip().lower()
        if sub in ("on", "enable"):
            db["shayari"]["enabled"] = True
            save_db(db)
            await msg.reply_text(f"🟢 Auto-Shayari <b>ENABLED</b>!{footer_tag(user)}", parse_mode=ParseMode.HTML, disable_web_page_preview=True)
            return
        if sub in ("off", "disable"):
            db["shayari"]["enabled"] = False
            save_db(db)
            await msg.reply_text(f"⚪ Auto-Shayari <b>DISABLED</b>!{footer_tag(user)}", parse_mode=ParseMode.HTML, disable_web_page_preview=True)
            return
        if sub in ("now", "send", "test"):
            sh_txt, lbl = _pick_random_shayari(db)
            card = _format_shayari_card(sh_txt, lbl)
            db["shayari"]["last_sent_ts"] = int(time.time())
            save_db(db)
            sent = await broadcast_to_groups(context.bot, card)
            await msg.reply_text(
                f"✍️ Shayari <code>{sent}</code> group(s) mein bhej di gayi hai!{footer_tag(user)}",
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
            return
        if sub == "type" and len(context.args) >= 2:
            chosen = context.args[1].strip().lower()
            if chosen not in SHAYARI_TYPE_LABELS:
                await msg.reply_text(
                    "❌ Valid types: <code>anime</code>, <code>love</code>, <code>sad</code>, <code>funny</code>, <code>attitude</code>, <code>custom</code>, <code>all</code>",
                    parse_mode=ParseMode.HTML,
                )
                return
            if chosen == "custom" and not db["shayari"].get("custom_list"):
                await msg.reply_text("⚠️ Pehle <code>/addshayari</code> se kam se kam 1 custom shayari add karein!", parse_mode=ParseMode.HTML)
                return
            db["shayari"]["category"] = chosen
            save_db(db)
            await msg.reply_text(
                f"✅ Shayari Type updated to: <b>{html.escape(SHAYARI_TYPE_LABELS[chosen])}</b>{footer_tag(user)}",
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
            return

    await msg.reply_text(_shayari_status_text(db) + footer_tag(user), parse_mode=ParseMode.HTML, disable_web_page_preview=True)


async def cmd_addshayari(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    msg = update.effective_message
    if not is_admin(user.id, db):
        return

    raw = " ".join(context.args).strip()
    if not raw and msg.reply_to_message and msg.reply_to_message.text:
        raw = msg.reply_to_message.text.strip()
    if not raw:
        await msg.reply_text(
            "✍️ <b>Add Shayari Usage:</b>\n"
            "• <code>/addshayari Dil ki baat anime ke saath...</code>\n"
            "• <code>/addshayari clear</code> (Custom list clear karne ke liye)"
            f"{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return

    if raw.lower() == "clear":
        db["shayari"]["custom_list"] = []
        if db["shayari"].get("category") == "custom":
            db["shayari"]["category"] = "all"
        save_db(db)
        await msg.reply_text(f"🗑️ Custom shayari list cleared!{footer_tag(user)}", parse_mode=ParseMode.HTML, disable_web_page_preview=True)
        return

    db["shayari"].setdefault("custom_list", []).append(f"<i>{html.escape(raw)}</i>")
    save_db(db)
    cnt = len(db["shayari"]["custom_list"])
    await msg.reply_text(
        f"✅ <b>Custom Shayari Added!</b> (Total Custom: <code>{cnt}</code>)\n\n"
        f"<i>{html.escape(raw)}</i>{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


async def cmd_setshayari(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    msg = update.effective_message
    if not is_admin(user.id, db):
        return

    if not context.args or not context.args[0].isdigit():
        await msg.reply_text("Usage: <code>/setshayari 60</code> (Minutes mein time dalein, min 5 mins)", parse_mode=ParseMode.HTML)
        return
    mins = max(5, int(context.args[0]))
    db["shayari"]["interval_minutes"] = mins
    db["shayari"]["enabled"] = True
    save_db(db)
    await msg.reply_text(
        f"⏱️ Auto-Shayari interval ab har <code>{mins} minutes</code> set kar diya gaya hai!{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


async def background_scheduler_worker(bot):
    """Runs Daily IST Auto-Lock/Unlock, 15-min reminder, and Auto-Shayari timer."""
    while True:
        try:
            db = load_db()
            now_ts = int(time.time())

            # 1. Daily Schedule (IST)
            sched = db.get("schedule", {})
            if sched.get("enabled"):
                now = datetime.now(IST)
                today_s = now.strftime("%Y-%m-%d")
                hhmm = now.strftime("%H:%M")

                on_time = sched.get("on_time", "05:00")
                off_time = sched.get("off_time", "00:00")

                off_h, off_m = map(int, off_time.split(":"))
                off_dt = now.replace(hour=off_h, minute=off_m, second=0, microsecond=0)
                warn_hhmm = (off_dt - timedelta(minutes=15)).strftime("%H:%M")

                if hhmm == warn_hhmm and sched.get("last_warn_date") != today_s and not db.get("locked"):
                    db["schedule"]["last_warn_date"] = today_s
                    save_db(db)
                    warn_txt = (
                        f"⏳ <b>SCHEDULE REMINDER — 15 MINS LEFT!</b> ⏳\n"
                        f"{DIVIDER2}\n\n"
                        f"🔔 Bot raat <code>{html.escape(off_time)} IST</code> par automatically lock ho jayega!\n"
                        f"⚡ Jisko <code>/crtv</code> ya <code>/gen</code> use karna hai, abhi kar lein.\n"
                        f"🌅 Kal subah <code>{html.escape(on_time)} IST</code> par bot wapas open hoga!\n\n"
                        f"👑 <b>Bot by</b> {owner_tag_html()}\n"
                        f"{DIVIDER2}"
                    )
                    await broadcast_to_groups(bot, warn_txt)

                if hhmm == off_time and sched.get("last_off_date") != today_s:
                    db["locked"] = True
                    db["schedule"]["last_off_date"] = today_s
                    save_db(db)
                    lock_txt = (
                        f"🌙 <b>DAILY AUTO-LOCK ACTIVATED</b> 🌙\n"
                        f"{DIVIDER2}\n\n"
                        f"🔒 Daily schedule ke mutabik bot ab lock ho gaya hai.\n"
                        f"🌅 <b>Next Auto-Open Time:</b> <code>{html.escape(on_time)} IST</code>\n"
                        f"🙏 Kal subah milte hain!\n\n"
                        f"👑 <b>Bot by</b> {owner_tag_html()}\n"
                        f"{DIVIDER2}"
                    )
                    await broadcast_to_groups(bot, lock_txt)

                if hhmm == on_time and sched.get("last_on_date") != today_s:
                    db["locked"] = False
                    db["schedule"]["last_on_date"] = today_s
                    save_db(db)
                    on_txt = (
                        f"🌅 <b>GOOD MORNING! CRUNCHYROLL BOT IS OPEN</b> 🌅\n"
                        f"{DIVIDER2}\n\n"
                        f"✅ Daily schedule ke mutabik bot ab ON ho gaya hai!\n"
                        f"📺 Use <code>/crtv CODE</code> or <code>/gen</code>\n"
                        f"🌙 <b>Tonight Auto-Lock Time:</b> <code>{html.escape(off_time)} IST</code>\n\n"
                        f"👑 <b>Bot by</b> {owner_tag_html()}\n"
                        f"{DIVIDER2}"
                    )
                    await broadcast_to_groups(bot, on_txt)

            # 2. Auto-Shayari Timer
            db = load_db()
            sh = db.get("shayari", {})
            if sh.get("enabled") and not db.get("locked"):
                interval_sec = max(300, int(sh.get("interval_minutes", 60)) * 60)
                last_sent = int(sh.get("last_sent_ts", 0))
                if last_sent == 0:
                    db["shayari"]["last_sent_ts"] = now_ts
                    save_db(db)
                elif (now_ts - last_sent) >= interval_sec:
                    db["shayari"]["last_sent_ts"] = now_ts
                    save_db(db)
                    sh_txt, lbl = _pick_random_shayari(db)
                    await broadcast_to_groups(bot, _format_shayari_card(sh_txt, lbl))
        except Exception as e:
            log.debug(f"[SCHEDULER] Note: {e}")
        await asyncio.sleep(20)


# ==============================================================================
# 11. ADMIN, /addgroup, QUOTA, BACKUP & 3-WAY FUNNY BROADCAST
# ==============================================================================
async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    st = db.get("stats", {})
    g_list = db.get("global_vault", [])
    ck = sum(1 for x in g_list if x.get("kind") == "cookie")
    acc = sum(1 for x in g_list if x.get("kind") == "combo")
    p_total = sum(len(v) for v in db.get("personal_vaults", {}).values())

    text = (
        f"📊 <b>BOT &amp; VAULT STATISTICS</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🍪 <b>Global Cookies:</b> <code>{ck}</code>\n"
        f"🔑 <b>Global ID:Pass:</b> <code>{acc}</code>\n"
        f"🔐 <b>Personal Vaults Total:</b> <code>{p_total}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🔍 <b>Total Checked:</b> <code>{st.get('checked', 0)}</code>\n"
        f"✅ <b>Live Hits:</b> <code>{st.get('hits', 0)}</code>\n"
        f"🔥 <b>Burned (User Uses):</b> <code>{st.get('burned', 0)}</code>\n"
        f"📩 <b>DM Logins Sent:</b> <code>{st.get('tokens_sent', 0)}</code>\n"
        f"📺 <b>TVs Activated:</b> <code>{st.get('tv_activated', 0)}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 <b>DM Users:</b> <code>{len(db.get('dm_started_users', []))}</code> | "
        f"🛡 <b>Admins:</b> <code>{len(db.get('admins', []))}</code>\n"
        f"📢 <b>Approved Groups:</b> <code>{len(db.get('approved_groups', {}))}</code> | "
        f"🔒 <b>Lock:</b> <code>{'ON' if db.get('locked') else 'OFF'}</code>"
        f"{footer_tag(user)}"
    )
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML, disable_web_page_preview=True)


async def cmd_addgroup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    chat = update.effective_chat
    msg = update.effective_message
    if not is_admin(user.id, db):
        return

    if context.args and context.args[0].lstrip("-").isdigit():
        target_id = int(context.args[0])
        try:
            target_chat = await context.bot.get_chat(target_id)
            title = target_chat.title or str(target_id)
            try:
                link = await context.bot.export_chat_invite_link(target_id)
            except Exception:
                link = f"https://t.me/{target_chat.username}" if target_chat.username else ""
        except Exception as e:
            await msg.reply_text(
                f"❌ Group ID <code>{target_id}</code> fetch nahi ho paya: <code>{html.escape(str(e)[:60])}</code>"
                f"{footer_tag(user)}",
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
            return
    elif chat.type in ("group", "supergroup"):
        target_id = chat.id
        title = chat.title or str(target_id)
        try:
            link = await context.bot.export_chat_invite_link(target_id)
        except Exception:
            link = f"https://t.me/{chat.username}" if chat.username else ""
    else:
        await msg.reply_text(
            f"⚠️ Group ke andar <code>/addgroup@{BOT_USERNAME}</code> chalayein ya DM mein <code>/addgroup -100xxxx</code> likhein."
            f"{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return

    db.setdefault("approved_groups", {})[str(target_id)] = {"title": title, "link": link}
    db.setdefault("known_groups", {})[str(target_id)] = {"title": title}
    save_db(db)
    await msg.reply_text(
        f"✅ <b>GROUP APPROVED!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🏷 <b>Group:</b> <code>{html.escape(title)}</code>\n"
        f"🆔 <b>Chat ID:</b> <code>{target_id}</code>"
        f"{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


async def cmd_delgroup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    if not is_admin(user.id, db):
        return
    cid = context.args[0] if context.args else str(update.effective_chat.id)
    if cid in db.get("approved_groups", {}):
        del db["approved_groups"][cid]
        save_db(db)
        await update.effective_message.reply_text(
            f"🗑 Group <code>{cid}</code> removed.{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )


async def cmd_groups(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    if not is_admin(user.id, db):
        return
    grps = db.get("approved_groups", {})
    if not grps:
        await update.effective_message.reply_text(f"Koi group approved nahi hai.{footer_tag(user)}", parse_mode=ParseMode.HTML, disable_web_page_preview=True)
        return
    lines = ["📢 <b>Approved Groups:</b>"]
    for gid, info in grps.items():
        lines.append(f"• <b>{html.escape(info.get('title', gid))}</b> (<code>{gid}</code>)")
    await update.effective_message.reply_text("\n".join(lines) + footer_tag(user), parse_mode=ParseMode.HTML, disable_web_page_preview=True)


async def _resolve_target_user_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> Optional[int]:
    msg = update.effective_message
    if msg.reply_to_message and msg.reply_to_message.from_user:
        return msg.reply_to_message.from_user.id
    if context.args:
        arg = context.args[0].lstrip("@")
        if arg.isdigit():
            return int(arg)
        try:
            chat_obj = await context.bot.get_chat(f"@{arg}")
            return chat_obj.id
        except Exception:
            pass
    return None


async def cmd_approve(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    if not is_admin(user.id, db):
        return
    tid = await _resolve_target_user_id(update, context)
    if not tid:
        await update.effective_message.reply_text(f"⚠️ Reply karein ya `@username` / `user_id` dein.{footer_tag(user)}", parse_mode=ParseMode.HTML, disable_web_page_preview=True)
        return
    if tid not in db.setdefault("vip_dm_users", []):
        db["vip_dm_users"].append(tid)
        save_db(db)
    await update.effective_message.reply_text(
        f"✅ {clickable_id_link(tid)} ko VIP DM access mil gaya!{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


async def cmd_unapprove(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    if not is_admin(user.id, db):
        return
    tid = await _resolve_target_user_id(update, context)
    if tid and tid in db.get("vip_dm_users", []):
        db["vip_dm_users"].remove(tid)
        save_db(db)
    await update.effective_message.reply_text(
        f"🚫 VIP DM access revoked for {clickable_id_link(tid or 0)}.{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


async def cmd_addadmin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    if not is_owner(user.id):
        return
    tid = await _resolve_target_user_id(update, context)
    if not tid:
        await update.effective_message.reply_text(f"⚠️ Reply karein ya `@username` / `user_id` dein.{footer_tag(user)}", parse_mode=ParseMode.HTML, disable_web_page_preview=True)
        return
    if tid not in db.setdefault("admins", []):
        db["admins"].append(tid)
        save_db(db)
        await setup_scoped_commands(context.bot, db)
    await update.effective_message.reply_text(
        f"🛡 {clickable_id_link(tid)} promoted to Admin!{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


async def cmd_deladmin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    if not is_owner(user.id):
        return
    tid = await _resolve_target_user_id(update, context)
    if tid and tid in db.get("admins", []) and tid != OWNER_ID:
        db["admins"].remove(tid)
        save_db(db)
    await update.effective_message.reply_text(
        f"🗑 Admin removed: {clickable_id_link(tid or 0)}{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


async def cmd_admins(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    if not is_admin(user.id, db):
        return
    lines = ["🛡 <b>Bot Admins:</b>"]
    for aid in db.get("admins", []):
        lines.append(f"• {clickable_id_link(aid)}")
    await update.effective_message.reply_text("\n".join(lines) + footer_tag(user), parse_mode=ParseMode.HTML, disable_web_page_preview=True)


async def cmd_setlimit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    if not is_admin(user.id, db) or not context.args or not context.args[0].isdigit():
        return
    db["daily_limit"] = int(context.args[0])
    save_db(db)
    await update.effective_message.reply_text(
        f"✅ Daily user limit set to <code>{db['daily_limit']}/day</code>.{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


async def cmd_resetquota(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    if not is_admin(user.id, db):
        return
    db["quotas"] = {}
    save_db(db)
    await update.effective_message.reply_text(
        f"♻️ All user daily quotas reset!{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


async def cmd_lock(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    if is_admin(user.id, db):
        db["locked"] = True
        save_db(db)
        sent = await broadcast_to_groups(context.bot, maintenance_locked_message(db))
        await update.effective_message.reply_text(
            f"🔒 Maintenance Lock ENABLED &amp; <code>{sent}</code> group(s) notified.{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )


async def cmd_unlock(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    if is_admin(user.id, db):
        db["locked"] = False
        save_db(db)
        sent = await broadcast_to_groups(context.bot, bot_unlocked_message())
        await update.effective_message.reply_text(
            f"🔓 Maintenance Lock DISABLED &amp; <code>{sent}</code> group(s) notified.{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )


async def cmd_backup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    if not is_admin(user.id, db):
        return
    save_db(db)
    buf = io.BytesIO(DATA_FILE.read_bytes())
    buf.name = f"CrunchyBot_Backup_{today_str()}.json"
    await update.effective_message.reply_document(
        document=buf,
        filename=buf.name,
        caption=f"💾 Full Vault & Settings Backup{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
    )


async def cmd_restore(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    user = update.effective_user
    if not is_owner(user.id) or not msg.reply_to_message or not msg.reply_to_message.document:
        return
    tg_file = await msg.reply_to_message.document.get_file()
    raw = await tg_file.download_as_bytearray()
    restored = json.loads(bytes(raw).decode("utf-8"))
    save_db(restored)
    await msg.reply_text(
        f"✅ Database & Vault Restored Successfully!{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


def _build_funny_broadcast_html(raw_msg: str, user) -> str:
    header = random.choice(FUNNY_BROADCAST_HEADERS)
    footer = random.choice(FUNNY_BROADCAST_FOOTERS)
    clean_body = "\n".join(f"✨ {html.escape(line.strip())}" for line in raw_msg.strip().splitlines() if line.strip())
    return (
        f"{header}\n"
        f"{DIVIDER2}\n\n"
        f"{clean_body}\n\n"
        f"{DIVIDER}\n"
        f"{footer}"
        f"{footer_tag(user)}"
    )


async def _execute_funny_broadcast(bot, reply_target, user, raw_text: str):
    db = load_db()
    formatted_html = _build_funny_broadcast_html(raw_text, user)

    sent_users = 0
    for uid in set(db.get("dm_started_users", [])):
        try:
            await bot.send_message(
                chat_id=int(uid),
                text=formatted_html,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
            sent_users += 1
        except Exception:
            pass

    sent_groups = 0
    for gid in get_all_group_ids(db):
        try:
            await bot.send_message(
                chat_id=gid,
                text=formatted_html,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
            sent_groups += 1
        except Exception:
            pass

    await reply_target.reply_text(
        f"✅ <b>FUNNY BROADCAST DELIVERED!</b> 🎉\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Users Reached:</b> <code>{sent_users}</code>\n"
        f"👥 <b>Groups Reached:</b> <code>{sent_groups}</code>"
        f"{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


async def cmd_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    user = update.effective_user
    msg = update.effective_message
    if not is_admin(user.id, db):
        return

    # Mode 1: Direct text after /broadcast
    raw_text = " ".join(context.args).strip()

    # Mode 2: Swipe / Reply to any message with /broadcast
    if not raw_text and msg.reply_to_message:
        raw_text = (msg.reply_to_message.text or msg.reply_to_message.caption or "").strip()

    if raw_text:
        await _execute_funny_broadcast(context.bot, msg, user, raw_text)
        return

    # Mode 3: Command sent first -> wait for next message from admin
    db.setdefault("pending_action", {})[str(user.id)] = {"type": "broadcast"}
    save_db(db)
    await msg.reply_text(
        f"📢 <b>FUNNY BROADCAST MODE READY!</b> 🎭\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"✍️ Ab apna message type karke bhejein — bot use ek mast funny card mein saja kar sabhi users aur groups mein bhej dega!\n"
        f"<i>(Cancel karne ke liye <code>cancel</code> likhein)</i>"
        f"{footer_tag(user)}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


# ==============================================================================
# 12. CALLBACK BUTTONS, TEXT ROUTER & GROUP JOIN GUARD
# ==============================================================================
async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.message:
        return
    await query.answer()
    data = query.data or ""
    user = query.from_user
    db = load_db()

    if data.startswith("upyes_"):
        up_id = data.split("_", 1)[1]
        info = PENDING_UPLOADS.pop(up_id, None)
        if not info or info["user_id"] != user.id:
            await query.message.edit_text(f"⚠️ Upload session expire ho gaya hai. File dobara bhejein.{footer_tag(user)}", parse_mode=ParseMode.HTML, disable_web_page_preview=True)
            return

        await query.message.edit_text(
            f"💾 <b>Saving <code>{html.escape(info['filename'])}</code>...</b>\n<code>[███████░░░] 75%</code> Writing to Global Vault...{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        with DB_LOCK:
            db = load_db()
            existing_ids = {x["id"] for x in db.get("global_vault", [])}
            added_ck = added_acc = skipped = 0
            for it in info["items"]:
                if it["id"] in existing_ids:
                    skipped += 1
                    continue
                db["global_vault"].append(it)
                existing_ids.add(it["id"])
                if it["kind"] == "cookie":
                    added_ck += 1
                else:
                    added_acc += 1
            save_db(db)
            total_now = total_vault_count(db)

        await query.message.edit_text(
            f"✅ <b>ZERO-SCAN UPLOAD COMPLETE!</b>\n"
            f"<code>[██████████] 100%</code>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🍪 <b>Cookies Added:</b> <code>{added_ck}</code>\n"
            f"🔑 <b>ID:Pass Added:</b> <code>{added_acc}</code>\n"
            f"⏭ <b>Duplicates Skipped:</b> <code>{skipped}</code>\n"
            f"📦 <b>Total Global Vault:</b> <code>{total_now}</code>"
            f"{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return

    if data.startswith("upno_"):
        up_id = data.split("_", 1)[1]
        PENDING_UPLOADS.pop(up_id, None)
        await query.message.edit_text(
            f"❌ <b>Upload Cancelled!</b> Vault mein kuch save nahi kiya gaya.{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return

    if data == "menu_plans":
        ok, _ = await check_security_layers(update, context, require_dm_started=True, consume_check=True)
        if not ok:
            return
        kb = [
            [
                InlineKeyboardButton("👑 Mega Fan", callback_data="gen_Mega Fan"),
                InlineKeyboardButton("💎 Ultimate", callback_data="gen_Ultimate Fan"),
            ],
            [
                InlineKeyboardButton("⭐ Fan Plan", callback_data="gen_Fan"),
                InlineKeyboardButton("⚡ Auto Best", callback_data="gen_Auto Best"),
            ],
        ]
        try:
            await query.message.edit_text(
                f"🎯 <b>Choose Crunchyroll Plan:</b>{footer_tag(user)}",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(kb),
                disable_web_page_preview=True,
            )
        except Exception:
            await query.message.reply_text(
                f"🎯 <b>Choose Crunchyroll Plan:</b>{footer_tag(user)}",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(kb),
                disable_web_page_preview=True,
            )
    elif data.startswith("gen_"):
        _, plan = data.split("_", 1)
        await execute_token_delivery(update, context, plan)
    elif data == "help_crtv":
        await query.message.reply_text(
            f"📺 <b>Smart TV Activation:</b>\n"
            f"• Type <code>/crtv L8WK4J</code>\n"
            f"• Or send a clear photo of your TV screen QR Code!"
            f"{footer_tag(user)}",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
    elif data == "show_stats":
        await cmd_stats(update, context)
    elif data == "show_help":
        await cmd_help(update, context)
    elif data == "sched_view":
        if is_admin(user.id, db):
            await query.message.reply_text(_schedule_status_text(db) + footer_tag(user), parse_mode=ParseMode.HTML, disable_web_page_preview=True)
    elif data == "shayari_view":
        if is_admin(user.id, db):
            await query.message.reply_text(_shayari_status_text(db) + footer_tag(user), parse_mode=ParseMode.HTML, disable_web_page_preview=True)
    elif data == "bc_ask":
        if is_admin(user.id, db):
            db.setdefault("pending_action", {})[str(user.id)] = {"type": "broadcast"}
            save_db(db)
            await query.message.reply_text(
                f"📢 <b>FUNNY BROADCAST MODE READY!</b> 🎭\n"
                f"✍️ Ab apna message type karke bhejein (ya <code>cancel</code> likhein){footer_tag(user)}",
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
    elif data == "owner_guide":
        if not is_admin(user.id, db):
            return
        guide = (
            f"📖 <b>OWNER &amp; ADMIN COMMANDS (A–Z)</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"• <code>/addadmin</code> — Promote user to Admin (Zero-burn)\n"
            f"• <code>/addgroup</code> — Approve group (in-group or <code>/addgroup -100xxx</code>)\n"
            f"• <code>/admins</code> — List all Admins\n"
            f"• <code>/approve</code> — Grant VIP DM access\n"
            f"• <code>/backup</code> — Download JSON vault backup\n"
            f"• <code>/broadcast</code> — 3-Way Funny Broadcast (direct, reply, or next msg)\n"
            f"• <code>/deladmin</code> — Remove Admin\n"
            f"• <code>/delgroup</code> — Remove approved group\n"
            f"• <code>/export</code> — Interactive LIVE ZIP export\n"
            f"• <code>/groups</code> — List approved groups\n"
            f"• <code>/lock</code> / <code>/unlock</code> — Maintenance mode + group alert\n"
            f"• <code>/resetquota</code> — Reset daily user quotas\n"
            f"• <code>/restore</code> — Reply to backup JSON to restore\n"
            f"• <code>/schedule</code> &amp; <code>/setschedule</code> — Daily IST auto ON/OFF + group alerts\n"
            f"• <code>/shayari</code>, <code>/addshayari</code>, <code>/setshayari</code> — Categorized auto-shayari\n"
            f"• <code>/setlimit &lt;n&gt;</code> — Change daily user limit\n"
            f"• <code>/stats</code> — View full metrics\n"
            f"• <code>/unapprove</code> — Revoke VIP DM access\n"
            f"• <code>/upload</code> — Or send any ZIP/TXT directly for Yes/No upload"
            f"{footer_tag(user)}"
        )
        await query.message.reply_text(guide, parse_mode=ParseMode.HTML, disable_web_page_preview=True)


async def handle_text_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    user = update.effective_user
    if not msg or not user or not msg.text:
        return

    text = msg.text.strip()
    db = load_db()
    if track_chat_and_user(update, db):
        save_db(db)

    uid_str = str(user.id)
    pending = db.get("pending_action", {}).get(uid_str)

    if pending and pending.get("type") == "broadcast" and is_admin(user.id, db):
        del db["pending_action"][uid_str]
        save_db(db)
        if text.lower() == "cancel":
            await msg.reply_text(f"❌ Broadcast cancelled.{footer_tag(user)}", parse_mode=ParseMode.HTML, disable_web_page_preview=True)
            return
        await _execute_funny_broadcast(context.bot, msg, user, text)
        return

    if pending and pending.get("type") == "export" and is_admin(user.id, db):
        del db["pending_action"][uid_str]
        save_db(db)
        if text.lower() == "all":
            await run_live_zip_export(update, context, total_vault_count(db))
        elif text.isdigit() and int(text) > 0:
            await run_live_zip_export(update, context, int(text))
        else:
            await msg.reply_text(f"❌ Export cancelled (invalid number).{footer_tag(user)}", parse_mode=ParseMode.HTML, disable_web_page_preview=True)
        return

    if "crunchyroll.com/activate" in text.lower() and "code=" in text.lower():
        await process_tv_activation(update, context, text)


async def on_my_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cmu = update.my_chat_member
    if not cmu:
        return
    chat = cmu.chat
    new_status = cmu.new_chat_member.status
    if chat.type in ("group", "supergroup") and new_status in ("member", "administrator"):
        db = load_db()
        db.setdefault("known_groups", {})[str(chat.id)] = {"title": chat.title or "Group"}
        save_db(db)
        adder_id = cmu.from_user.id if cmu.from_user else 0
        if str(chat.id) not in db.get("approved_groups", {}) and not is_admin(adder_id, db):
            try:
                await context.bot.send_message(chat.id, "⛔ Unapproved group. Leaving automatically.")
                await context.bot.leave_chat(chat.id)
            except Exception:
                pass


# ==============================================================================
# 13. HEALTH SERVER, SCHEDULER & MAIN POLLING
# ==============================================================================
web_app = FastAPI()


@web_app.get("/")
def health():
    return {"status": "online", "bot": BOT_USERNAME}


def run_health():
    port = int(os.environ.get("PORT", 8080))
    uvicorn.run(web_app, host="0.0.0.0", port=port, log_level="warning")


async def post_init(application: Application):
    asyncio.create_task(background_scheduler_worker(application.bot))


def main():
    if not BOT_TOKEN or BOT_TOKEN == "YOUR_TELEGRAM_BOT_TOKEN_HERE":
        log.error("❌ BOT_TOKEN is not set in environment variables!")
        sys.exit(1)

    threading.Thread(target=run_health, daemon=True).start()

    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("gen", cmd_gen_menu))
    app.add_handler(CommandHandler("crtv", cmd_crtv))
    app.add_handler(CommandHandler("self", cmd_self))
    app.add_handler(CommandHandler("aself", cmd_aself))
    app.add_handler(CommandHandler("rself", cmd_rself))

    app.add_handler(CommandHandler("upload", cmd_upload))
    app.add_handler(CommandHandler("export", cmd_export))
    app.add_handler(CommandHandler("stats", cmd_stats))
    app.add_handler(CommandHandler("addgroup", cmd_addgroup))
    app.add_handler(CommandHandler("delgroup", cmd_delgroup))
    app.add_handler(CommandHandler("groups", cmd_groups))
    app.add_handler(CommandHandler("approve", cmd_approve))
    app.add_handler(CommandHandler("unapprove", cmd_unapprove))
    app.add_handler(CommandHandler("addadmin", cmd_addadmin))
    app.add_handler(CommandHandler("deladmin", cmd_deladmin))
    app.add_handler(CommandHandler("admins", cmd_admins))
    app.add_handler(CommandHandler("setlimit", cmd_setlimit))
    app.add_handler(CommandHandler("resetquota", cmd_resetquota))
    app.add_handler(CommandHandler("schedule", cmd_schedule))
    app.add_handler(CommandHandler("setschedule", cmd_setschedule))
    app.add_handler(CommandHandler("shayari", cmd_shayari))
    app.add_handler(CommandHandler("addshayari", cmd_addshayari))
    app.add_handler(CommandHandler("setshayari", cmd_setshayari))
    app.add_handler(CommandHandler("lock", cmd_lock))
    app.add_handler(CommandHandler("unlock", cmd_unlock))
    app.add_handler(CommandHandler("backup", cmd_backup))
    app.add_handler(CommandHandler("restore", cmd_restore))
    app.add_handler(CommandHandler("broadcast", cmd_broadcast))

    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_direct_document))
    app.add_handler(MessageHandler(filters.PHOTO, handle_qr_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_messages))
    app.add_handler(ChatMemberHandler(on_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))

    log.info(f"🚀 @{BOT_USERNAME} polling started...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
