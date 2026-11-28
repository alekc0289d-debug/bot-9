"""Guruh boshqaruvi — tanishtirish, 5 savolli lobby-viktorina (30 daqiqa cooldown), AI va bugungi darslar."""

import asyncio
import logging
import random
from datetime import datetime, timedelta, timezone

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.filters import (
    ChatMemberUpdatedFilter,
    Command,
    CommandObject,
    IS_MEMBER,
    IS_NOT_MEMBER,
)
from aiogram.types import (
    CallbackQuery,
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from firebase_admin import firestore

from bot.data.quizzes import GROUP_TRIVIA
from bot.keyboards import inline
from bot.utils.db_helpers import (
    get_all_students,
    get_schedule,
    get_settings,
    invalidate_user_cache,
    resolve_user,
)
from bot.utils.helpers import lesson_num, today_uz
from bot.utils.quests import evaluate_quests
from firebase_client import db

log = logging.getLogger(__name__)
router = Router()

COOLDOWN_MINUTES = 30
MIN_PARTICIPANTS = 5
QUESTIONS_PER_QUIZ = 5
QUESTION_SECONDS = 20
LOBBY_TIMEOUT_SECONDS = 300  # 5 daqiqa ichida 5 kishi yig'ilmasa yopiladi

_GROUP_QUIZZES: dict[int, dict] = {}
_COOLDOWN_CACHE: dict[int, datetime] = {}

INTRO_TEXT = """❄️ <b>Assalomu alaykum, hurmatli o'qituvchilar, o'quvchilar va ota-onalar!</b>

Men — <b>Maktab Boshqaruv Boti</b> 🤖 (Qishki mavsum)
Sizga maktab hayotini qiziqarli va qulay qilish uchun yaratilganman.

━━━━━━━━━━━━━━━━━━━━━━
<b>📚 MEN NIMA QILA OLAMAN?</b>
━━━━━━━━━━━━━━━━━━━━━━

📊 Kunlik, BSB va CHSB baholari
🎯 Ketma-ket topshiriqlar (zanjirli ball tizimi)
📝 Fanlardan bilim testlari va guruh viktorinalari
📅 Dars jadvali va kunlik eslatmalar
🏆 5 yo'nalishli sinf reytingi
🤖 AI o'qituvchi (guruhda /savol)

━━━━━━━━━━━━━━━━━━━━━━
<b>💰 OYLIK PUL MUKOFOTI</b>
━━━━━━━━━━━━━━━━━━━━━━

🏆 Har oy yakunida eng yuqori ball to'plagan o'quvchi <b>Pul mukofoti 💰</b> bilan taqdirlanadi!

━━━━━━━━━━━━━━━━━━━━━━
Pastdagi tugmani bosing yoki guruhda /help yozing 👇
"""


@router.my_chat_member(ChatMemberUpdatedFilter(IS_NOT_MEMBER >> IS_MEMBER))
async def bot_added(event: ChatMemberUpdated):
    from bot.instance import bot

    chat = event.chat
    added_by = event.from_user

    try:
        db().collection("bot_groups").document(str(chat.id)).set({
            "chatId": chat.id,
            "title": chat.title,
            "type": chat.type,
            "addedBy": added_by.id,
            "addedByName": added_by.full_name,
            "addedAt": datetime.now(timezone.utc),
            "active": True,
        }, merge=True)
    except Exception as e:
        log.error("Guruh saqlash xato: %s", e)

    try:
        me = await bot.get_me()
        kb = inline.intro_start_button(me.username)
        await bot.send_message(
            chat_id=chat.id,
            text=INTRO_TEXT,
            reply_markup=kb,
            disable_web_page_preview=True,
        )
    except Exception as e:
        log.error("Tanishtirish xato: %s", e)


@router.my_chat_member(ChatMemberUpdatedFilter(IS_MEMBER >> IS_NOT_MEMBER))
async def bot_removed(event: ChatMemberUpdated):
    try:
        db().collection("bot_groups").document(str(event.chat.id)).set(
            {"active": False}, merge=True
        )
    except Exception as e:
        log.error("Yangilash xato: %s", e)


# ============================================================
# BUGUNGI DARSLAR (/bugun)
# ============================================================
@router.message(Command("bugun"), F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
async def cmd_group_today(message: Message):
    s = get_settings()
    class_id = s.get("className", "9-A")
    today = today_uz()
    lessons = [
        l for l in get_schedule(class_id)
        if (l.get("dayOfWeek") or l.get("day")) == today
    ]
    if not lessons:
        await message.answer(
            f"❄️ Bugun <b>{today}</b> — dars jadvali bo'sh (dam olish kuni)."
        )
        return

    lessons.sort(key=lesson_num)
    text = f"❄️ <b>{class_id} — Bugungi darslar ({today})</b>\n\n"
    for l in lessons:
        num = lesson_num(l) or "—"
        subj = l.get("subject") or "—"
        room = l.get("room") or ""
        t_str = f" ({l['startTime']})" if l.get("startTime") else ""
        r_str = f" — 🚪 {room}" if room else ""
        text += f"<b>{num}.</b> {subj}{t_str}{r_str}\n"

    await message.answer(text)


# ============================================================
# GURUH VIKTORINASI: 30 DAQIQA CHEKLOV + 5 TA ISHTIROKCHI + 5 SAVOL
# ============================================================
def _is_bot_connected(tg_id: int) -> dict | None:
    user = resolve_user(tg_id)
    if not user or user.get("botBlocked"):
        return None
    return user


def _get_cooldown_remaining(chat_id: int) -> int:
    """Qolgan kutish vaqtini soniyalarda qaytaradi (0 bo'lsa ruxsat)."""
    now = datetime.now(timezone.utc)
    last_dt = _COOLDOWN_CACHE.get(chat_id)

    if last_dt is None:
        try:
            doc = db().collection("group_quiz_state").document(str(chat_id)).get()
            if doc.exists:
                ts = doc.to_dict().get("lastStartedAt")
                if isinstance(ts, datetime):
                    last_dt = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
                    _COOLDOWN_CACHE[chat_id] = last_dt
        except Exception as e:
            log.warning("Cooldown tekshirish xato: %s", e)

    if not last_dt:
        return 0

    diff = (now - last_dt).total_seconds()
    limit_sec = COOLDOWN_MINUTES * 60
    if diff < limit_sec:
        return int(limit_sec - diff)
    return 0


def _mark_cooldown(chat_id: int) -> None:
    now = datetime.now(timezone.utc)
    _COOLDOWN_CACHE[chat_id] = now
    try:
        db().collection("group_quiz_state").document(str(chat_id)).set(
            {"chatId": chat_id, "lastStartedAt": now},
            merge=True,
        )
    except Exception as e:
        log.warning("Cooldown yozish xato: %s", e)


def _lobby_text(session: dict, countdown: int | None = None) -> str:
    parts = session["participants"]
    cnt = len(parts)
    names = "\n".join(
        f"  {i}. {p['name']}" for i, p in enumerate(parts.values(), 1)
    )
    need = max(MIN_PARTICIPANTS - cnt, 0)

    if countdown is not None:
        status = f"🔥 Kamida {MIN_PARTICIPANTS} kishi yig'ildi! <b>{countdown} soniyadan</b> keyin boshlanadi..."
    elif need > 0:
        status = f"⏳ Boshlash uchun yana <b>{need} ta</b> botga ulangan ishtirokchi kerak."
    else:
        status = "✅ Tayyor! «🚀 Hozir boshlash» tugmasini bosing."

    return (
        f"❄️⚡ <b>Guruh Viktorinasi ({QUESTIONS_PER_QUIZ} ta savol)</b>\n\n"
        f"🔒 <i>Faqat botga ulangan foydalanuvchilar qatnasha oladi.</i>\n"
        f"👥 Ishtirokchilar (<b>{cnt}/{MIN_PARTICIPANTS}+</b>):\n"
        f"{names}\n\n"
        f"{status}"
    )


def _lobby_keyboard(chat_id: int, count: int) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"✅ Qatnashish ({count})",
                callback_data=f"gquiz:join:{chat_id}",
            )
        ]
    ]
    if count >= MIN_PARTICIPANTS:
        rows.append([
            InlineKeyboardButton(
                text="🚀 Hozir boshlash",
                callback_data=f"gquiz:start:{chat_id}",
            )
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _question_keyboard(chat_id: int, q_idx: int, options: list) -> InlineKeyboardMarkup:
    labels = ["A", "B", "C", "D"]
    rows = []
    for i, opt in enumerate(options):
        lbl = labels[i] if i < len(labels) else str(i + 1)
        rows.append([
            InlineKeyboardButton(
                text=f"{lbl}) {opt}",
                callback_data=f"gquiz:ans:{chat_id}:{q_idx}:{i}",
            )
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _lobby_expire_watcher(bot: Bot, chat_id: int):
    await asyncio.sleep(LOBBY_TIMEOUT_SECONDS)
    session = _GROUP_QUIZZES.get(chat_id)
    if not session or session["status"] != "lobby":
        return
    async with session["lock"]:
        if session["status"] != "lobby":
            return
        _GROUP_QUIZZES.pop(chat_id, None)
        try:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=session["lobby_msg_id"],
                text=(
                    f"⏳ 5 daqiqa ichida kamida {MIN_PARTICIPANTS} ta ishtirokchi "
                    "yig'ilmagani uchun viktorina bekor qilindi."
                ),
            )
        except Exception:
            pass


async def _auto_start_countdown(bot: Bot, chat_id: int, seconds: int = 15):
    await asyncio.sleep(seconds)
    session = _GROUP_QUIZZES.get(chat_id)
    if not session or session["status"] != "lobby":
        return
    async with session["lock"]:
        if session["status"] != "lobby":
            return
        if len(session["participants"]) < MIN_PARTICIPANTS:
            return
        session["status"] = "running"
        if session.get("expire_task"):
            session["expire_task"].cancel()
        session["quiz_task"] = asyncio.create_task(_run_quiz_loop(bot, chat_id))


async def _run_quiz_loop(bot: Bot, chat_id: int):
    session = _GROUP_QUIZZES.get(chat_id)
    if not session:
        return

    try:
        _mark_cooldown(chat_id)
        questions = random.sample(
            GROUP_TRIVIA, min(QUESTIONS_PER_QUIZ, len(GROUP_TRIVIA))
        )
        session["questions"] = questions

        try:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=session["lobby_msg_id"],
                text=(
                    f"🚀 <b>Viktorina boshlandi!</b>\n\n"
                    f"👥 Ishtirokchilar: <b>{len(session['participants'])}</b> ta\n"
                    f"❓ Savollar soni: <b>{len(questions)}</b> ta "
                    f"(har biri {QUESTION_SECONDS} soniya)"
                ),
            )
        except Exception:
            pass

        labels = ["A", "B", "C", "D"]
        total_q = len(questions)

        for idx, q in enumerate(questions):
            session["q_idx"] = idx
            session["answered"] = set()
            session["correct_users"] = []

            q_text = (
                f"❓ <b>Savol {idx + 1}/{total_q}</b> "
                f"(⏱ {QUESTION_SECONDS}s)\n\n"
                f"{q['question']}"
            )
            msg = await bot.send_message(
                chat_id=chat_id,
                text=q_text,
                reply_markup=_question_keyboard(chat_id, idx, q["options"]),
            )
            session["q_msg_id"] = msg.message_id

            # 20 soniyagacha kutamiz (agar hamma qatnashchi javob bersa ertaroq o'tadi)
            for _ in range(QUESTION_SECONDS * 2):
                await asyncio.sleep(0.5)
                if len(session["answered"]) >= len(session["participants"]):
                    await asyncio.sleep(0.8)
                    break

            session["q_idx"] = -1  # bu savol yopildi
            correct_lbl = labels[q["correct"]]
            correct_opt = q["options"][q["correct"]]
            winners_str = (
                ", ".join(session["correct_users"])
                if session["correct_users"]
                else "hech kim topolmadi"
            )

            reveal = (
                f"📌 <b>{idx + 1}-savol yakuni</b>\n\n"
                f"✅ To'g'ri javob: <b>{correct_lbl}) {correct_opt}</b>\n"
                f"💡 <i>{q['explain']}</i>\n"
                f"🎯 Topganlar: {winners_str}"
            )
            try:
                await bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=msg.message_id,
                    text=reveal,
                )
            except Exception:
                pass

            if idx + 1 < total_q:
                await asyncio.sleep(2.5)

        # Yakuniy natijalar
        ranked = sorted(
            session["participants"].items(),
            key=lambda kv: (-kv[1]["score"], kv[1]["name"]),
        )
        medals = ["🥇", "🥈", "🥉"]
        lines = [
            f"🏆 <b>Viktorina yakunlandi! ({total_q} ta savol)</b>\n"
        ]
        for i, (tg_id, info) in enumerate(ranked):
            prefix = medals[i] if i < 3 else f"{i + 1}."
            lines.append(
                f"{prefix} {info['name']} — <b>{info['score']}/{total_q}</b>"
            )

            # Student bo'lsa va kamida 1 ta to'g'ri topgan bo'lsa bazaga yozish
            user = info.get("user") or {}
            if user.get("role") == "student" and info["score"] > 0:
                try:
                    sid = user["id"]
                    db().collection("students").document(sid).set(
                        {"groupQuizCorrect": firestore.Increment(info["score"])},
                        merge=True,
                    )
                    invalidate_user_cache(tg_id)
                    user["groupQuizCorrect"] = (
                        (user.get("groupQuizCorrect") or 0) + info["score"]
                    )
                    await asyncio.to_thread(evaluate_quests, user, True)
                except Exception as qe:
                    log.warning("Quiz ball saqlash xato (%s): %s", tg_id, qe)

        lines.append(f"\n⏳ Keyingi viktorina {COOLDOWN_MINUTES} daqiqadan keyin ochiladi.")
        await bot.send_message(chat_id=chat_id, text="\n".join(lines))

    except Exception as e:
        log.exception("_run_quiz_loop xato")
        try:
            await bot.send_message(chat_id=chat_id, text=f"❌ Viktorina xatosi: {e}")
        except Exception:
            pass
    finally:
        _GROUP_QUIZZES.pop(chat_id, None)


@router.message(
    Command("viktorina", "quiz"),
    F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}),
)
async def cmd_group_trivia(message: Message):
    chat_id = message.chat.id
    tg_id = message.from_user.id

    user = await asyncio.to_thread(_is_bot_connected, tg_id)
    if not user:
        await message.reply(
            "❌ Viktorina boshlash uchun avval botga ulaning! "
            "Botning shaxsiy chatiga kirib /start bosing va telefon raqamingizni yuboring."
        )
        return

    if chat_id in _GROUP_QUIZZES:
        await message.reply("⚠️ Guruhda hozir viktorina jarayoni ketmoqda!")
        return

    rem = await asyncio.to_thread(_get_cooldown_remaining, chat_id)
    if rem > 0:
        mins, secs = divmod(rem, 60)
        await message.reply(
            f"⏳ Spamdan himoya: viktorinani har {COOLDOWN_MINUTES} daqiqada "
            f"1 marta o'tkazish mumkin.\n"
            f"Qolgan vaqt: <b>{mins} daqiqa {secs} soniya</b>."
        )
        return

    name = user.get("fullName") or message.from_user.full_name
    session = {
        "status": "lobby",
        "chat_id": chat_id,
        "starter_id": tg_id,
        "participants": {
            tg_id: {"name": name, "user": user, "score": 0}
        },
        "lobby_msg_id": None,
        "questions": [],
        "q_idx": -1,
        "answered": set(),
        "correct_users": [],
        "lock": asyncio.Lock(),
        "countdown_task": None,
        "expire_task": None,
        "quiz_task": None,
    }
    _GROUP_QUIZZES[chat_id] = session

    msg = await message.answer(
        _lobby_text(session),
        reply_markup=_lobby_keyboard(chat_id, 1),
    )
    session["lobby_msg_id"] = msg.message_id
    session["expire_task"] = asyncio.create_task(
        _lobby_expire_watcher(message.bot, chat_id)
    )


@router.callback_query(F.data.startswith("gquiz:join:"))
async def cb_group_quiz_join(callback: CallbackQuery):
    chat_id = int(callback.data.split(":")[2])
    tg_id = callback.from_user.id

    session = _GROUP_QUIZZES.get(chat_id)
    if not session or session["status"] != "lobby":
        await callback.answer("⏳ Bu viktorina yig'ilishi tugagan.", show_alert=True)
        return

    user = await asyncio.to_thread(_is_bot_connected, tg_id)
    if not user:
        await callback.answer(
            "❌ Siz botga ulanmagansiz! Avval botga kirib /start bosing.",
            show_alert=True,
        )
        return

    async with session["lock"]:
        if session["status"] != "lobby":
            await callback.answer("⏳ Viktorina allaqachon boshlandi.", show_alert=True)
            return

        if tg_id in session["participants"]:
            await callback.answer("✅ Siz allaqachon qo'shilgansiz!", show_alert=False)
            return

        name = user.get("fullName") or callback.from_user.full_name
        session["participants"][tg_id] = {"name": name, "user": user, "score": 0}
        cnt = len(session["participants"])

        countdown = None
        if cnt >= MIN_PARTICIPANTS and not session.get("countdown_task"):
            countdown = 15
            session["countdown_task"] = asyncio.create_task(
                _auto_start_countdown(callback.bot, chat_id, 15)
            )

        try:
            await callback.message.edit_text(
                _lobby_text(session, countdown=countdown),
                reply_markup=_lobby_keyboard(chat_id, cnt),
            )
        except Exception:
            pass

    await callback.answer("✅ Viktorinaga qo'shildingiz!")


@router.callback_query(F.data.startswith("gquiz:start:"))
async def cb_group_quiz_start(callback: CallbackQuery):
    chat_id = int(callback.data.split(":")[2])
    tg_id = callback.from_user.id

    session = _GROUP_QUIZZES.get(chat_id)
    if not session or session["status"] != "lobby":
        await callback.answer("⏳ Bu lobby faol emas.", show_alert=True)
        return

    async with session["lock"]:
        if session["status"] != "lobby":
            await callback.answer("Allaqaсhon boshlandi.", show_alert=False)
            return

        if tg_id not in session["participants"]:
            await callback.answer(
                "❌ Avval «✅ Qatnashish» tugmasini bosing.",
                show_alert=True,
            )
            return

        if len(session["participants"]) < MIN_PARTICIPANTS:
            await callback.answer(
                f"⏳ Kamida {MIN_PARTICIPANTS} ta ishtirokchi kerak! "
                f"Hozir: {len(session['participants'])}/{MIN_PARTICIPANTS}",
                show_alert=True,
            )
            return

        session["status"] = "running"
        if session.get("countdown_task"):
            session["countdown_task"].cancel()
        if session.get("expire_task"):
            session["expire_task"].cancel()
        session["quiz_task"] = asyncio.create_task(
            _run_quiz_loop(callback.bot, chat_id)
        )

    await callback.answer("🚀 Boshlandi!")


@router.callback_query(F.data.startswith("gquiz:ans:"))
async def cb_group_quiz_answer(callback: CallbackQuery):
    parts = callback.data.split(":")
    chat_id = int(parts[2])
    q_idx = int(parts[3])
    chosen = int(parts[4])
    tg_id = callback.from_user.id

    session = _GROUP_QUIZZES.get(chat_id)
    if not session or session["status"] != "running" or session["q_idx"] != q_idx:
        await callback.answer("⏳ Bu savol vaqti tugagan!", show_alert=False)
        return

    if tg_id not in session["participants"]:
        await callback.answer(
            "❌ Faqat viktorinaga qo'shilgan (botga ulangan) foydalanuvchilar javob bera oladi!",
            show_alert=True,
        )
        return

    if tg_id in session["answered"]:
        await callback.answer("Siz bu savolga javob berdingiz!", show_alert=False)
        return

    session["answered"].add(tg_id)
    q = session["questions"][q_idx]
    if chosen == q["correct"]:
        session["participants"][tg_id]["score"] += 1
        session["correct_users"].append(session["participants"][tg_id]["name"])
        await callback.answer("✅ To'g'ri javob!", show_alert=False)
    else:
        await callback.answer("❌ Noto'g'ri!", show_alert=False)


# ============================================================
# GURUHDA TOPSHIRIQLAR PESHQADAMLARI (/topshiriqlar)
# ============================================================
@router.message(Command("topshiriqlar"), F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
async def cmd_group_quests(message: Message):
    s = get_settings()
    class_id = s.get("className", "9-A")
    students = get_all_students(class_id)
    quests_snap = {
        d.id: d.to_dict() for d in db().collection("student_quests").stream()
    }

    rows = []
    for st in students:
        qd = quests_snap.get(st["id"]) or {}
        pts = int(qd.get("totalPoints") or 0)
        cnt = len(qd.get("completed") or {})
        if pts > 0 or cnt > 0:
            rows.append((pts, cnt, st.get("fullName", "—")))

    rows.sort(key=lambda x: (-x[0], -x[1], x[2]))
    if not rows:
        await message.answer(
            "🎯 Hali hech kim topshiriq bajarmagan. "
            "Botga o'tib «🎯 Topshiriqlar»ni boshlang!"
        )
        return

    medals = ["🥇", "🥈", "🥉"]
    lines = ["🎯 <b>Topshiriqlar bo'yicha peshqadamlar</b>\n"]
    for i, (pts, cnt, name) in enumerate(rows[:10]):
        prefix = medals[i] if i < 3 else f"{i + 1}."
        lines.append(f"{prefix} {name} — <b>{pts} ball</b> ({cnt} ta)")
    await message.answer("\n".join(lines))


# ============================================================
# GURUHDA AI SAVOL (/savol matn)
# ============================================================
@router.message(Command("savol"), F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
async def cmd_group_ai(message: Message, command: CommandObject):
    if not command.args or not command.args.strip():
        await message.answer(
            "🤖 Savolingizni buyruqdan keyin yozing.\n"
            "Misol: <code>/savol Pifagor teoremasi nima?</code>"
        )
        return
    from bot.handlers.ai import _ask_ai
    await _ask_ai(message, command.args.strip())
