"""O'quvchi topshiriqlari, Himoyalangan Mini App Testlar va 3 tilli 'Qanday ishlaydi?'."""

import logging

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    WebAppInfo,
)

from bot.config import MINI_APP_URL
from bot.keyboards.inline import how_it_works_keyboard, quest_keyboard
from bot.locales.loader import get_user_lang
from bot.utils.btn_texts import variants
from bot.utils.db_helpers import get_student_by_tg
from bot.utils.quests import QUESTS, evaluate_quests
from bot.utils.role_guard import RoleIs
from firebase_client import db

log = logging.getLogger(__name__)
router = Router()

QUEST_BTNS = variants("btn_quests")
TEST_BTNS = variants("btn_tests")
HOW_BTNS = variants("btn_how")
_STUDENT = RoleIs("student")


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
            "5️⃣ <b>Testlar:</b> Mini App orqali har bir fandan eng yaxshi ballaringiz\n\n"
            "💡 Faol bo'lsangiz, test va topshiriqlar orqali Top-1 ga chiqishingiz mumkin!"
        ),
        "uz-cyrl": (
            "🏆 <b>Рейтинг қандай ҳисобланади?</b>\n\n"
            "Энди рейтинг фақат кунлик баҳо эмас, <b>5 та йўналиш</b> йиғиндисидан тузилади:\n"
            "1️⃣ <b>Кунлик баҳолар:</b> ўртача × 10 (макс. 100 балл)\n"
            "2️⃣ <b>БСБ:</b> ўртача фоиз × 0.5 (макс. 50 балл)\n"
            "3️⃣ <b>ЧСБ:</b> ўртача фоиз × 0.7 (макс. 70 балл)\n"
            "4️⃣ <b>Топшириқлар:</b> бажарилган топшириқлар баллари\n"
            "5️⃣ <b>Тестлар:</b> Mini App орқали ҳар бир фандан энг яхши балларингиз\n\n"
            "💡 Фаол бўлсангиз, тест ва топшириқлар орқали 1-ўринга чиқишингиз мумкин!"
        ),
        "ru": (
            "🏆 <b>Как считается рейтинг?</b>\n\n"
            "Рейтинг складывается из <b>5 направлений</b>:\n"
            "1️⃣ <b>Текущие оценки:</b> средний балл × 10 (макс. 100)\n"
            "2️⃣ <b>BSB (СОР):</b> средний % × 0.5 (макс. 50)\n"
            "3️⃣ <b>CHSB (СОЧ):</b> средний % × 0.7 (макс. 70)\n"
            "4️⃣ <b>Задания:</b> баллы за выполненные квесты\n"
            "5️⃣ <b>Тесты:</b> лучшие результаты в защищённом Mini App\n\n"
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
            "🔒 <b>Himoyalangan Mini App Testlar</b>\n\n"
            "• Testlar Telegram Mini App ichida maxsus nazorat ostida o'tkaziladi.\n"
            "• Savollar nusxalanmaydigan Canvas rasm va suv belgisi bilan chiqadi.\n"
            "• Har bir savolga <b>20 soniya</b> beriladi.\n"
            "• Ilovadan chiqish, ekranni bo'lish (split-screen) yoki AI oynasini ochish "
            "urinishni <b>darhol 0 ball bilan bekor qiladi</b>!"
        ),
        "uz-cyrl": (
            "🔒 <b>Ҳимояланган Mini App Тестлар</b>\n\n"
            "• Тестлар Telegram Mini App ичида махсус назорат остида ўтказилади.\n"
            "• Саволлар нусхаланмайдиган Canvas расм ва сув белгиси билан чиқади.\n"
            "• Ҳар бир саволга <b>20 сония</b> берилади.\n"
            "• Иловадан чиқиш, экранни бўлиш ёки AI ойнасини очиш уринишни "
            "<b>дарҳол 0 балл билан бекор қилади</b>!"
        ),
        "ru": (
            "🔒 <b>Защищённые тесты Mini App</b>\n\n"
            "• Тесты проходят внутри Telegram Mini App под строгим контролем.\n"
            "• Вопросы рисуются на защищённом Canvas с водяным знаком (копирование отключено).\n"
            "• На каждый вопрос даётся <b>20 секунд</b>.\n"
            "• Выход из приложения, разделение экрана или открытие AI "
            "<b>немедленно аннулируют попытку (0 баллов)</b>!"
        ),
    },
    "system": {
        "uz": (
            "🤖 <b>eMaktab, Bildirishnomalar va AI</b>\n\n"
            "• Baholaringiz va dars jadvalingiz eMaktab'dan avtomatik yangilanadi.\n"
            "• Har kuni soat 13:00 da bugungi darslar bo'yicha baholar yuboriladi.\n"
            "• «🤖 AI Yordamchi» dars va uy vazifalarini tushuntirib beradi (guruhda /savol orqali)."
        ),
        "uz-cyrl": (
            "🤖 <b>eMaktab, Билдиришномалар ва AI</b>\n\n"
            "• Баҳоларингиз ва дарс жадвалингиз eMaktab'дан автоматик янгиланади.\n"
            "• Ҳар куни соат 13:00 да бугунги дарслар бўйича баҳолар юборилади.\n"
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
        protect_content=True,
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
# HIMOYALANGAN MINI APP TESTLAR
# ============================================================
@router.message(Command("testlar"), F.chat.type == ChatType.PRIVATE, _STUDENT)
@router.message(F.text.in_(TEST_BTNS), F.chat.type == ChatType.PRIVATE, _STUDENT)
async def show_tests_menu(message: Message, state: FSMContext):
    await state.clear()
    tg_id = message.from_user.id
    st = get_student_by_tg(tg_id)
    if not st:
        await message.answer("❌ /start")
        return

    doc = db().collection("quiz_results").document(st["id"]).get()
    best = (doc.to_dict() if doc.exists else {}).get("bestByTopic") or {}
    total_pts = round(sum(float(v.get("points") or 0) for v in best.values()), 1)

    text = _tr(
        tg_id,
        uz=(
            f"🔒 <b>Himoyalangan Testlar (Telegram Mini App)</b>\n\n"
            f"💰 Joriy test ballingiz: <b>{total_pts}</b>\n\n"
            "⚠️ <b>Qoidalar:</b>\n"
            "• Har bir savolga 20 soniya beriladi.\n"
            "• Nusxa ko'chirish (Copy) va matn belgilash o'chirilgan.\n"
            "• Test paytida boshqa ilovaga chiqish, ekranni bo'lish yoki AI ochish "
            "urinishni darhol bekor qiladi (0 ball)!\n\n"
            "Boshlash uchun pastdagi tugmani bosing 👇"
        ),
        cyrl=(
            f"🔒 <b>Ҳимояланган Тестлар (Telegram Mini App)</b>\n\n"
            f"💰 Жорий тест баллингиз: <b>{total_pts}</b>\n\n"
            "⚠️ <b>Қоидалар:</b>\n"
            "• Ҳар бир саволга 20 сония берилади.\n"
            "• Нусха кўчириш (Copy) ва матн белгилаш ўчирилган.\n"
            "• Тест пайтида бошқа иловага чиқиш, экранни бўлиш ёки AI очиш "
            "уринишни дарҳол бекор қилади (0 балл)!\n\n"
            "Бошлаш учун пастдаги тугмани босинг 👇"
        ),
        ru=(
            f"🔒 <b>Защищённые тесты (Telegram Mini App)</b>\n\n"
            f"💰 Ваши баллы за тесты: <b>{total_pts}</b>\n\n"
            "⚠️ <b>Правила:</b>\n"
            "• На каждый вопрос даётся 20 секунд.\n"
            "• Копирование и выделение текста отключены.\n"
            "• Выход из приложения, разделение экрана или открытие AI "
            "немедленно аннулируют попытку (0 баллов)!\n\n"
            "Нажмите кнопку ниже для старта 👇"
        ),
    )

    btn_label = _tr(
        tg_id,
        "🔒 Himoyalangan testni ochish",
        "🔒 Ҳимояланган тестни очиш",
        "🔒 Открыть защищённый тест",
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=btn_label, web_app=WebAppInfo(url=MINI_APP_URL))]
    ])
    await message.answer(text, reply_markup=kb, protect_content=True)


@router.callback_query(F.data.startswith("quiz:"))
async def cb_legacy_quiz_disabled(callback: CallbackQuery):
    tg_id = callback.from_user.id
    await callback.answer(
        _tr(
            tg_id,
            "🔒 Eski testlar yopildi! Menyudan «📝 Testlar» orqali himoyalangan Mini App'ni oching.",
            "🔒 Эски тестлар ёпилди! Менюдан «📝 Тестлар» орқали ҳимояланган Mini App'ни очинг.",
            "🔒 Старые тесты закрыты! Откройте защищённый Mini App через «📝 Тесты».",
        ),
        show_alert=True,
    )
