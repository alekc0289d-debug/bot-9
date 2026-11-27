"""O'quvchi topshiriqlari (ketma-ket, buziladigan), testlar va 3 tilli 'Qanday ishlaydi?'."""

import logging
from datetime import datetime, timezone

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot.data.quizzes import QUIZ_TOPICS, TOPICS_BY_ID
from bot.keyboards.inline import (
    how_it_works_keyboard,
    quest_keyboard,
    quiz_question_keyboard,
    quiz_topics_keyboard,
)
from bot.locales.loader import get_user_lang
from bot.utils.btn_texts import variants
from bot.utils.db_helpers import get_student_by_tg, invalidate_user_cache
from bot.utils.quests import QUESTS, evaluate_quests
from bot.utils.role_guard import RoleIs
from firebase_client import db

log = logging.getLogger(__name__)
router = Router()

QUEST_BTNS = variants("btn_quests")
TEST_BTNS = variants("btn_tests")
HOW_BTNS = variants("btn_how")
_STUDENT = RoleIs("student")


class QuizStates(StatesGroup):
    answering = State()


def _tr(tg_id: int, uz: str, cyrl: str, ru: str) -> str:
    lang = get_user_lang(tg_id)
    if lang == "uz-cyrl":
        return cyrl
    if lang == "ru":
        return ru
    return uz


# ============================================================
# QANDAY ISHLAYDI? (3 tilda: uz / uz-cyrl / ru)
# ============================================================
def _how_intro(tg_id: int) -> str:
    return _tr(
        tg_id,
        uz="❄️ <b>Bot va Maktab tizimi qanday ishlaydi?</b>\n\nQuyidagi bo'limlardan birini tanlang:",
        cyrl="❄️ <b>Бот ва Мактаб тизими қандай ишлайди?</b>\n\nҚуйидаги бўлимлардан бирини танланг:",
        ru="❄️ <b>Как работает бот и школьная система?</b>\n\nВыберите один из разделов ниже:",
    )


_HOW_TOPICS = {
    "rating": {
        "uz": (
            "🏆 <b>Reyting qanday hisoblanadi?</b>\n\n"
            "Endi reyting faqat kunlik baho emas, <b>5 ta yo'nalish</b> yig'indisidan tuziladi:\n"
            "1️⃣ <b>Kunlik baholar:</b> o'rtacha × 10 (maks. 100 ball)\n"
            "2️⃣ <b>BSB:</b> o'rtacha foiz × 0.5 (maks. 50 ball)\n"
            "3️⃣ <b>CHSB:</b> o'rtacha foiz × 0.7 (maks. 70 ball)\n"
            "4️⃣ <b>Topshiriqlar:</b> bajarilgan topshiriqlar ballari\n"
            "5️⃣ <b>Testlar:</b> har bir fan testidagi eng yaxshi ballaringiz\n\n"
            "💡 Faol bo'lsangiz, test va topshiriqlar orqali Top-1 ga chiqishingiz mumkin!"
        ),
        "uz-cyrl": (
            "🏆 <b>Рейтинг қандай ҳисобланади?</b>\n\n"
            "Энди рейтинг фақат кунлик баҳо эмас, <b>5 та йўналиш</b> йиғиндисидан тузилади:\n"
            "1️⃣ <b>Кунлик баҳолар:</b> ўртача × 10 (макс. 100 балл)\n"
            "2️⃣ <b>БСБ:</b> ўртача фоиз × 0.5 (макс. 50 балл)\n"
            "3️⃣ <b>ЧСБ:</b> ўртача фоиз × 0.7 (макс. 70 балл)\n"
            "4️⃣ <b>Топшириқлар:</b> бажарилган топшириқлар баллари\n"
            "5️⃣ <b>Тестлар:</b> ҳар бир фан тестидаги энг яхши балларингиз\n\n"
            "💡 Фаол бўлсангиз, тест ва топшириқлар орқали 1-ўринга чиқишингиз мумкин!"
        ),
        "ru": (
            "🏆 <b>Как считается рейтинг?</b>\n\n"
            "Рейтинг складывается из <b>5 направлений</b>:\n"
            "1️⃣ <b>Текущие оценки:</b> средний балл × 10 (макс. 100)\n"
            "2️⃣ <b>BSB (СОР):</b> средний % × 0.5 (макс. 50)\n"
            "3️⃣ <b>CHSB (СОЧ):</b> средний % × 0.7 (макс. 70)\n"
            "4️⃣ <b>Задания:</b> баллы за выполненные квесты\n"
            "5️⃣ <b>Тесты:</b> лучшие результаты по каждому предмету\n\n"
            "💡 Решая тесты и задания, можно подняться на 1-е место!"
        ),
    },
    "quests": {
        "uz": (
            "🎯 <b>Topshiriqlar va ketma-ketlik qoidasi</b>\n\n"
            "• Topshiriqlar <b>1 → 2 → 3 ...</b> tartibida bajariladi "
            "(1-ni tugatmasdan 2-ga o'tib bo'lmaydi).\n"
            "• <b>Qayta qaytish qoidasi:</b> agar bajarilgan topshiriq sharti buzilsa "
            "(masalan, 1-topshiriqdan keyin onangiz botni bloklasa), faqat o'sha topshiriqning balli "
            "olib qo'yiladi va siz yana o'sha topshiriqqa qaytasiz.\n"
            "• Buzilgan topshiriqni qayta bajargach, ball qaytadi va siz "
            "<b>avval kelgan joyingizdan</b> davom etasiz!"
        ),
        "uz-cyrl": (
            "🎯 <b>Топшириқлар ва кетма-кетлик қоидаси</b>\n\n"
            "• Топшириқлар <b>1 → 2 → 3 ...</b> тартибида бажарилади "
            "(1-ни тугатмасдан 2-га ўтиб бўлмайди).\n"
            "• <b>Қайта қайтиш қоидаси:</b> агар бажарилган топшириқ шарти бузилса "
            "(масалан, 1-топшириқдан кейин онангиз ботни блокласа), фақат ўша топшириқнинг балли "
            "олиб қўйилади ва сиз яна ўша топшириққа қайтасиз.\n"
            "• Бузилган топшириқни қайта бажаргач, балл қайтади ва сиз "
            "<b>аввал келган жойингиздан</b> давом этасиз!"
        ),
        "ru": (
            "🎯 <b>Задания и правило последовательности</b>\n\n"
            "• Задания выполняются строго по порядку: <b>1 → 2 → 3 ...</b>\n"
            "• <b>Правило отката:</b> если условие выполненного задания нарушено "
            "(например, родитель заблокировал бота после 1-го задания), снимаются баллы "
            "только за это задание и вы возвращаетесь к нему.\n"
            "• После исправления баллы возвращаются, и вы продолжаете с того места, "
            "на котором остановились!"
        ),
    },
    "prize": {
        "uz": (
            "💰 <b>Pul mukofoti va Oylik to'lov (2 000 so'm)</b>\n\n"
            "• Har yakshanba haftaning eng yaxshi 3 o'quvchisiga (+10, +5, +1) oylik bonus ball yoziladi.\n"
            "• Oy oxirida eng ko'p ball to'plagan g'olibga <b>Pul mukofoti 💰</b> beriladi!\n"
            "• Platforma serverlari, 24/7 bot va mukofot jamg'armasi uchun oylik to'lov atigi <b>2 000 so'm</b>."
        ),
        "uz-cyrl": (
            "💰 <b>Пул мукофоти ва Ойлик тўлов (2 000 сўм)</b>\n\n"
            "• Ҳар якшанба ҳафтанинг энг яхши 3 ўқувчисига (+10, +5, +1) ойлик бонус балл ёзилади.\n"
            "• Ой охирида энг кўп балл тўплаган ғолибга <b>Пул мукофоти 💰</b> берилади!\n"
            "• Платформа серверлари, 24/7 бот ва мукофот жамғармаси учун ойлик тўлов атиги <b>2 000 сўм</b>."
        ),
        "ru": (
            "💰 <b>Денежный приз и ежемесячная оплата (2 000 сум)</b>\n\n"
            "• Каждое воскресенье лучшим 3 ученикам недели начисляются бонусные баллы (+10, +5, +1).\n"
            "• В конце месяца победитель получает <b>Денежный приз 💰</b>!\n"
            "• Ежемесячный взнос за сервер, бота 24/7 и призовой фонд составляет всего <b>2 000 сум</b>."
        ),
    },
    "tests": {
        "uz": (
            "📝 <b>Testlar va Guruh viktorinalari</b>\n\n"
            "• Shaxsiy chatda «📝 Testlar» orqali 6 ta fandan test ishlashingiz mumkin.\n"
            "• Har bir fan uchun eng yuqori natijangiz reytingga qo'shiladi (maks. 20 balldan).\n"
            "• Sinf guruhida /viktorina buyrug'i orqali tezkor savollarga javob berib topshiriq bajarishingiz mumkin."
        ),
        "uz-cyrl": (
            "📝 <b>Тестлар ва Гуруҳ викториналари</b>\n\n"
            "• Шахсий чатда «📝 Тестлар» орқали 6 та фандан тест ишлашингиз мумкин.\n"
            "• Ҳар бир фан учун энг юқори натижангиз рейтингга қўшилади (макс. 20 баллдан).\n"
            "• Синф гуруҳида /viktorina буйруғи орқали тезкор саволларга жавоб бериб топшириқ бажаришингиз мумкин."
        ),
        "ru": (
            "📝 <b>Тесты и групповые викторины</b>\n\n"
            "• В личном чате в разделе «📝 Тесты» доступны тесты по 6 предметам.\n"
            "• В рейтинг идёт лучший результат по каждому предмету (до 20 баллов).\n"
            "• В группе класса команда /viktorina запускает викторину, засчитывающуюся в задания."
        ),
    },
    "system": {
        "uz": (
            "🤖 <b>eMaktab, Bildirishnomalar va AI</b>\n\n"
            "• Baholaringiz va dars jadvalingiz eMaktab'dan avtomatik yangilanadi.\n"
            "• Har kuni soat 13:00 da bugungi darslar bo'yicha baholar (yoki «baho yo'q») yuboriladi.\n"
            "• «🤖 AI Yordamchi» dars va uy vazifalarini tushuntirib beradi (guruhda /savol orqali)."
        ),
        "uz-cyrl": (
            "🤖 <b>eMaktab, Билдиришномалар ва AI</b>\n\n"
            "• Баҳоларингиз ва дарс жадвалингиз eMaktab'дан автоматик янгиланади.\n"
            "• Ҳар куни соат 13:00 да бугунги дарслар бўйича баҳолар (ёки «баҳо йўқ») юборилади.\n"
            "• «🤖 AI Ёрдамчи» дарс ва уй вазифаларини тушунтириб беради (гуруҳда /savol орқали)."
        ),
        "ru": (
            "🤖 <b>eMaktab, Уведомления и AI</b>\n\n"
            "• Оценки и расписание автоматически синхронизируются с eMaktab.\n"
            "• Каждый день в 13:00 приходят оценки за сегодняшние уроки.\n"
            "• «🤖 AI Помощник» помогает с уроками и домашними заданиями (в группе через /savol)."
        ),
    },
}


@router.message(Command("qanday", "how"))
@router.message(F.text.in_(HOW_BTNS))
async def cmd_how_it_works(message: Message):
    tg_id = message.from_user.id
    await message.answer(
        _how_intro(tg_id),
        reply_markup=how_it_works_keyboard(tg_id),
    )


@router.callback_query(F.data.startswith("how:"))
async def cb_how_topic(callback: CallbackQuery):
    tg_id = callback.from_user.id
    topic = callback.data.split(":", 1)[1]
    lang = get_user_lang(tg_id)
    text = (
        (_HOW_TOPICS.get(topic) or {}).get(lang)
        or (_HOW_TOPICS.get(topic) or {}).get("uz")
    )
    if text:
        await callback.message.edit_text(
            text,
            reply_markup=how_it_works_keyboard(tg_id),
        )
    await callback.answer()


# ============================================================
# KETMA-KET TOPSHIRIQLAR
# ============================================================
def _format_quest_screen(tg_id: int, res: dict) -> str:
    done_cnt = len(res["completed"])
    total_cnt = len(QUESTS)
    pts = res["totalPoints"]

    header = _tr(
        tg_id,
        uz=f"🎯 <b>Topshiriqlar ({done_cnt}/{total_cnt})</b> · 💰 Ball: <b>{pts}</b>\n\n",
        cyrl=f"🎯 <b>Топшириқлар ({done_cnt}/{total_cnt})</b> · 💰 Балл: <b>{pts}</b>\n\n",
        ru=f"🎯 <b>Задания ({done_cnt}/{total_cnt})</b> · 💰 Баллы: <b>{pts}</b>\n\n",
    )

    alerts = ""
    if res["newlyBroken"]:
        names = ", ".join(q["title"] for q in res["newlyBroken"])
        alerts += _tr(
            tg_id,
            uz=(
                f"⚠️ <b>Shart buzildi:</b> {names}\n"
                "Ushbu topshiriq balli olib qo'yildi. Tuzatmaguningizcha keyingisiga o'ta olmaysiz!\n\n"
            ),
            cyrl=(
                f"⚠️ <b>Шарт бузилди:</b> {names}\n"
                "Ушбу топшириқ балли олиб қўйилди. Тузатмагунингизча кейингисига ўта олмайсиз!\n\n"
            ),
            ru=(
                f"⚠️ <b>Условие нарушено:</b> {names}\n"
                "Баллы за это задание сняты. Исправьте, чтобы продолжить!\n\n"
            ),
        )
    if res["newlyRepaired"]:
        names = ", ".join(q["title"] for q in res["newlyRepaired"])
        alerts += _tr(
            tg_id,
            uz=f"🔄 <b>Tiklandi:</b> {names}\nBall qaytib berildi, kelgan joyingizdan davom etasiz!\n\n",
            cyrl=f"🔄 <b>Тикланди:</b> {names}\nБалл қайтиб берилди, келган жойингиздан давом этасиз!\n\n",
            ru=f"🔄 <b>Восстановлено:</b> {names}\nБаллы возвращены, продолжайте с прежнего места!\n\n",
        )
    if res["newlyCompleted"]:
        q = res["newlyCompleted"]
        alerts += _tr(
            tg_id,
            uz=f"🎉 <b>Bajarildi:</b> {q['title']} (+{q['points']} ball)!\n\n",
            cyrl=f"🎉 <b>Бажарилди:</b> {q['title']} (+{q['points']} балл)!\n\n",
            ru=f"🎉 <b>Выполнено:</b> {q['title']} (+{q['points']} б.)!\n\n",
        )

    active = res["active"]
    if not active:
        body = _tr(
            tg_id,
            uz="🏆 <b>Tabriklaymiz!</b> Barcha topshiriqlarni muvaffaqiyatli bajardingiz!",
            cyrl="🏆 <b>Табриклаймиз!</b> Барча топшириқларни муваффақиятли бажардингиз!",
            ru="🏆 <b>Поздравляем!</b> Вы выполнили все задания!",
        )
        return header + alerts + body

    status_tag = (
        _tr(tg_id, "🔴 Qayta tuzatish kerak", "🔴 Қайта тузатиш керак", "🔴 Нужно исправить")
        if res["isBroken"]
        else _tr(tg_id, "🟡 Joriy topshiriq", "🟡 Жорий топшириқ", "🟡 Текущее задание")
    )

    body = (
        f"{status_tag}\n"
        f"<b>{active['order']}-topshiriq: {active['title']}</b> (+{active['points']} ball)\n\n"
        f"📌 {active['description']}\n\n"
        f"💡 <i>{active['hint']}</i>"
    )
    return header + alerts + body


@router.message(Command("topshiriqlar"), F.chat.type == ChatType.PRIVATE, _STUDENT)
@router.message(F.text.in_(QUEST_BTNS), F.chat.type == ChatType.PRIVATE, _STUDENT)
async def show_quests(message: Message):
    tg_id = message.from_user.id
    st = get_student_by_tg(tg_id)
    if not st:
        await message.answer("❌ /start")
        return
    res = evaluate_quests(st, attempt_advance=True)
    await message.answer(
        _format_quest_screen(tg_id, res),
        reply_markup=quest_keyboard(tg_id),
    )


@router.callback_query(F.data == "quest:check")
async def cb_quest_check(callback: CallbackQuery):
    tg_id = callback.from_user.id
    st = get_student_by_tg(tg_id)
    if not st:
        await callback.answer("❌", show_alert=True)
        return
    res = evaluate_quests(st, attempt_advance=True)
    text = _format_quest_screen(tg_id, res)
    try:
        await callback.message.edit_text(text, reply_markup=quest_keyboard(tg_id))
    except Exception:
        pass
    if res["newlyCompleted"] or res["newlyRepaired"]:
        await callback.answer("🎉 Muvaffaqiyat!", show_alert=False)
    elif res["isBroken"]:
        await callback.answer(
            _tr(
                tg_id,
                "⚠️ Avval buzilgan topshiriqni tuzating!",
                "⚠️ Аввал бузилган топшириқни тузатинг!",
                "⚠️ Сначала исправьте нарушенное задание!",
            ),
            show_alert=True,
        )
    else:
        await callback.answer(
            _tr(
                tg_id,
                "⏳ Shart hali bajarilmagan",
                "⏳ Шарт ҳали бажарилмаган",
                "⏳ Условие пока не выполнено",
            ),
            show_alert=False,
        )


@router.callback_query(F.data == "quest:list")
async def cb_quest_list(callback: CallbackQuery):
    tg_id = callback.from_user.id
    st = get_student_by_tg(tg_id)
    if not st:
        await callback.answer("❌", show_alert=True)
        return
    res = evaluate_quests(st, attempt_advance=False)
    active_id = res["active"]["id"] if res["active"] else None

    lines = [
        _tr(
            tg_id,
            "📋 <b>Barcha topshiriqlar ro'yxati</b>\n",
            "📋 <b>Барча топшириқлар рўйхати</b>\n",
            "📋 <b>Список всех заданий</b>\n",
        )
    ]
    for q in QUESTS:
        qid = q["id"]
        if qid in res["broken"]:
            icon = "🔴"
        elif qid in res["completed"]:
            icon = "✅"
        elif qid == active_id:
            icon = "▶️"
        else:
            icon = "🔒"
        lines.append(f"{icon} {q['order']}. {q['title']} (+{q['points']})")

    await callback.message.edit_text(
        "\n".join(lines),
        reply_markup=quest_keyboard(tg_id),
    )
    await callback.answer()


# ============================================================
# TESTLAR (Shaxsiy chat)
# ============================================================
def _get_student_quiz_best(student_id: str) -> dict:
    doc = db().collection("quiz_results").document(student_id).get()
    if doc.exists:
        return (doc.to_dict() or {}).get("bestByTopic") or {}
    return {}


@router.message(Command("testlar"), F.chat.type == ChatType.PRIVATE, _STUDENT)
@router.message(F.text.in_(TEST_BTNS), F.chat.type == ChatType.PRIVATE, _STUDENT)
async def show_tests_menu(message: Message, state: FSMContext):
    await state.clear()
    tg_id = message.from_user.id
    st = get_student_by_tg(tg_id)
    if not st:
        await message.answer("❌ /start")
        return

    best = _get_student_quiz_best(st["id"])
    total_pts = round(sum(float(v.get("points") or 0) for v in best.values()), 1)
    text = _tr(
        tg_id,
        uz=(
            f"📝 <b>Bilim testlari</b>\n\n"
            f"To'plangan test ballingiz: <b>{total_pts}</b>\n"
            "Fanni tanlang (har bir fan 5 savol, maks. 20 ball):"
        ),
        cyrl=(
            f"📝 <b>Билим тестлари</b>\n\n"
            f"Тўпланган тест баллингиз: <b>{total_pts}</b>\n"
            "Фанни танланг (ҳар бир фан 5 савол, макс. 20 балл):"
        ),
        ru=(
            f"📝 <b>Тесты по предметам</b>\n\n"
            f"Ваши баллы за тесты: <b>{total_pts}</b>\n"
            "Выберите предмет (по 5 вопросов, макс. 20 баллов):"
        ),
    )
    await message.answer(text, reply_markup=quiz_topics_keyboard(QUIZ_TOPICS, best))


async def _send_quiz_question(message: Message, topic: dict, q_idx: int, tg_id: int):
    q = topic["questions"][q_idx]
    total = len(topic["questions"])
    label = _tr(tg_id, "Savol", "Савол", "Вопрос")
    text = (
        f"{topic['icon']} <b>{topic['title']}</b>\n"
        f"❓ {label} {q_idx + 1}/{total}:\n\n"
        f"<b>{q['q']}</b>"
    )
    await message.edit_text(
        text,
        reply_markup=quiz_question_keyboard(topic["id"], q_idx, q["options"], tg_id),
    )


@router.callback_query(F.data.startswith("quiz:start:"))
async def cb_quiz_start(callback: CallbackQuery, state: FSMContext):
    topic_id = callback.data.split(":")[2]
    topic = TOPICS_BY_ID.get(topic_id)
    if not topic:
        await callback.answer("Topilmadi", show_alert=True)
        return
    await state.set_state(QuizStates.answering)
    await state.update_data(topic_id=topic_id, q_idx=0, correct_cnt=0, log_lines=[])
    await _send_quiz_question(callback.message, topic, 0, callback.from_user.id)
    await callback.answer()


@router.callback_query(F.data == "quiz:cancel")
async def cb_quiz_cancel(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text(
        _tr(
            callback.from_user.id,
            "❌ Test bekor qilindi.",
            "❌ Тест бекор қилинди.",
            "❌ Тест отменён.",
        )
    )
    await callback.answer()


@router.callback_query(F.data.startswith("quiz:ans:"))
async def cb_quiz_answer(callback: CallbackQuery, state: FSMContext):
    tg_id = callback.from_user.id
    parts = callback.data.split(":")
    topic_id, q_idx, chosen = parts[2], int(parts[3]), int(parts[4])

    data = await state.get_data()
    if data.get("topic_id") != topic_id or data.get("q_idx") != q_idx:
        await callback.answer(
            _tr(
                tg_id,
                "Test eskirgan, /testlar orqali qayta boshlang.",
                "Тест эскирган, /testlar орқали қайта бошланг.",
                "Тест устарел, начните заново через /testlar.",
            ),
            show_alert=True,
        )
        return

    topic = TOPICS_BY_ID.get(topic_id)
    if not topic:
        await state.clear()
        return

    q = topic["questions"][q_idx]
    is_ok = chosen == q["correct"]
    correct_cnt = data.get("correct_cnt", 0) + (1 if is_ok else 0)
    log_lines = list(data.get("log_lines") or [])
    mark = "✅" if is_ok else "❌"
    log_lines.append(f"{mark} {q_idx + 1}. {q['explain']}")

    next_idx = q_idx + 1
    if next_idx < len(topic["questions"]):
        await state.update_data(q_idx=next_idx, correct_cnt=correct_cnt, log_lines=log_lines)
        await callback.answer("✅" if is_ok else "❌")
        await _send_quiz_question(callback.message, topic, next_idx, tg_id)
        return

    await state.clear()
    total_q = len(topic["questions"])
    percent = round(correct_cnt / total_q * 100)
    points = round(correct_cnt / total_q * topic["max_points"], 1)

    st = get_student_by_tg(tg_id)
    if st:
        ref = db().collection("quiz_results").document(st["id"])
        snap = ref.get()
        existing = snap.to_dict() if snap.exists else {}
        best_map = dict(existing.get("bestByTopic") or {})
        prev = best_map.get(topic_id) or {}
        if points >= float(prev.get("points") or 0):
            best_map[topic_id] = {
                "percent": percent,
                "points": points,
                "correct": correct_cnt,
                "total": total_q,
                "updatedAt": datetime.now(timezone.utc).isoformat(),
            }
        ref.set({
            "studentId": st["id"],
            "bestByTopic": best_map,
            "attemptsCount": int(existing.get("attemptsCount") or 0) + 1,
            "updatedAt": datetime.now(timezone.utc),
        }, merge=True)
        invalidate_user_cache(tg_id)
        try:
            evaluate_quests(st, attempt_advance=True)
        except Exception as e:
            log.warning("Quizdan keyin quest tekshirish xato: %s", e)

    summary = _tr(
        tg_id,
        uz=(
            f"❄️ <b>{topic['icon']} {topic['title']} — Natija</b>\n\n"
            f"✅ To'g'ri javoblar: <b>{correct_cnt}/{total_q}</b> ({percent}%)\n"
            f"💰 Ball: <b>+{points}</b>\n\n"
        ),
        cyrl=(
            f"❄️ <b>{topic['icon']} {topic['title']} — Натижа</b>\n\n"
            f"✅ Тўғри жавоблар: <b>{correct_cnt}/{total_q}</b> ({percent}%)\n"
            f"💰 Балл: <b>+{points}</b>\n\n"
        ),
        ru=(
            f"❄️ <b>{topic['icon']} {topic['title']} — Результат</b>\n\n"
            f"✅ Правильных ответов: <b>{correct_cnt}/{total_q}</b> ({percent}%)\n"
            f"💰 Баллы: <b>+{points}</b>\n\n"
        ),
    ) + "\n".join(log_lines)

    await callback.message.edit_text(summary)
    await callback.answer("🏁")
