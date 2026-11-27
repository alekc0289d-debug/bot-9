"""Inline keyboards — kontekstli tugmalar (3 tilda)."""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.locales.loader import get_user_lang, t


def _tr(tg_id: int | None, uz: str, cyrl: str, ru: str) -> str:
    lang = get_user_lang(tg_id) if tg_id is not None else "uz"
    if lang == "uz-cyrl":
        return cyrl
    if lang == "ru":
        return ru
    return uz


def language_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🇺🇿 O'zbekcha (lotin)",
                    callback_data="lang:uz",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🇺🇿 Ўзбекча (кирилл)",
                    callback_data="lang:uz-cyrl",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🇷🇺 Русский",
                    callback_data="lang:ru",
                )
            ],
        ]
    )


def main_menu(tg_id: int):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("btn_grades", tg_id=tg_id),
                    callback_data="grades:view",
                )
            ],
            [
                InlineKeyboardButton(
                    text=t("btn_schedule", tg_id=tg_id),
                    callback_data="schedule:view",
                )
            ],
            [
                InlineKeyboardButton(
                    text=t("btn_rating", tg_id=tg_id),
                    callback_data="rating:view",
                )
            ],
            [
                InlineKeyboardButton(
                    text=t("btn_ai", tg_id=tg_id),
                    callback_data="ai:start",
                )
            ],
        ]
    )


def grades_keyboard(tg_id: int):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📈 Grafik", callback_data="grades:chart"),
                InlineKeyboardButton(text="📅 Tarix", callback_data="grades:history"),
            ],
            [InlineKeyboardButton(text="📥 PDF", callback_data="grades:pdf")],
        ]
    )


def schedule_keyboard(tg_id: int):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📅 Haftalik", callback_data="schedule:week"),
                InlineKeyboardButton(text="🗓 Ertaga", callback_data="schedule:tomorrow"),
            ],
        ]
    )


def admin_broadcast_confirm():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Ha, yuborish", callback_data="intro:send")],
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="intro:cancel")],
        ]
    )


def intro_start_button(bot_username: str):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="❄️ Botni ishga tushirish",
                    url=f"https://t.me/{bot_username}?start=true",
                )
            ],
        ]
    )


def prize_actions(student_id: str):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="💰 Pul mukofoti berdim",
                    callback_data=f"prize:given:{student_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="⏭ O'tkazib yuborish",
                    callback_data=f"prize:skip:{student_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="📊 To'liq reyting",
                    callback_data="rating:full",
                )
            ],
        ]
    )


premium_actions = prize_actions


def day_picker():
    from bot.utils.helpers import days_uz

    days = days_uz()[:6]
    rows = []
    for i in range(0, len(days), 2):
        row = [InlineKeyboardButton(text=days[i], callback_data=f"dgrades:{i}")]
        if i + 1 < len(days):
            row.append(
                InlineKeyboardButton(text=days[i + 1], callback_data=f"dgrades:{i + 1}")
            )
        rows.append(row)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def how_it_works_keyboard(tg_id: int | None = None):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=_tr(
                        tg_id,
                        "🏆 Reyting qanday hisoblanadi?",
                        "🏆 Рейтинг қандай ҳисобланади?",
                        "🏆 Как считается рейтинг?",
                    ),
                    callback_data="how:rating",
                )
            ],
            [
                InlineKeyboardButton(
                    text=_tr(
                        tg_id,
                        "🎯 Topshiriqlar va ketma-ketlik",
                        "🎯 Топшириқлар ва кетма-кетлик",
                        "🎯 Задания и порядок",
                    ),
                    callback_data="how:quests",
                )
            ],
            [
                InlineKeyboardButton(
                    text=_tr(
                        tg_id,
                        "💰 Pul mukofoti va 2 000 so'm to'lov",
                        "💰 Пул мукофоти ва 2 000 сўм тўлов",
                        "💰 Денежный приз и оплата 2 000 сум",
                    ),
                    callback_data="how:prize",
                )
            ],
            [
                InlineKeyboardButton(
                    text=_tr(
                        tg_id,
                        "📝 Testlar va Guruh viktorinalari",
                        "📝 Тестлар ва Гуруҳ викториналари",
                        "📝 Тесты и групповые викторины",
                    ),
                    callback_data="how:tests",
                )
            ],
            [
                InlineKeyboardButton(
                    text=_tr(
                        tg_id,
                        "🤖 eMaktab va AI qanday ishlaydi?",
                        "🤖 eMaktab ва AI қандай ишлайди?",
                        "🤖 Как работают eMaktab и AI?",
                    ),
                    callback_data="how:system",
                )
            ],
        ]
    )


def quest_keyboard(tg_id: int | None = None):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=_tr(
                        tg_id,
                        "✅ Topshiriqni tekshirish",
                        "✅ Топшириқни текшириш",
                        "✅ Проверить задание",
                    ),
                    callback_data="quest:check",
                )
            ],
            [
                InlineKeyboardButton(
                    text=_tr(
                        tg_id,
                        "📋 Barcha topshiriqlar ro'yxati",
                        "📋 Барча топшириқлар рўйхати",
                        "📋 Список всех заданий",
                    ),
                    callback_data="quest:list",
                )
            ],
        ]
    )


def quiz_topics_keyboard(topics: list, best_by_topic: dict):
    rows = []
    for topic in topics:
        tid = topic["id"]
        best = best_by_topic.get(tid)
        badge = f" (✅ {best['percent']}%)" if best else ""
        rows.append([
            InlineKeyboardButton(
                text=f"{topic['icon']} {topic['title']}{badge}",
                callback_data=f"quiz:start:{tid}",
            )
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def quiz_question_keyboard(
    topic_id: str,
    q_idx: int,
    options: list,
    tg_id: int | None = None,
):
    labels = ["A", "B", "C", "D"]
    rows = []
    for i, opt in enumerate(options):
        lbl = labels[i] if i < len(labels) else str(i + 1)
        rows.append([
            InlineKeyboardButton(
                text=f"{lbl}) {opt}",
                callback_data=f"quiz:ans:{topic_id}:{q_idx}:{i}",
            )
        ])
    rows.append([
        InlineKeyboardButton(
            text=_tr(
                tg_id,
                "❌ Testni to'xtatish",
                "❌ Тестни тўхтатиш",
                "❌ Остановить тест",
            ),
            callback_data="quiz:cancel",
        )
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)
