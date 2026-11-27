"""
Ketma-ket topshiriqlar tizimi.

Qoidalar:
1. O'quvchi topshiriqlarni faqat ketma-ketlikda (1 -> 2 -> 3 ...) bajarishi mumkin.
   1-ni bajarmasdan 2-ga o'ta olmaydi.
2. Agar oldin bajarilgan topshiriqning sharti buzilsa (masalan, 1-topshiriqda
   onasining boti bloklansa yoki o'quvchi o'zi botni bloklasa):
   - Faqat o'sha buzilgan topshiriq 'completed' dan olib tashlanadi (faqat
     uning balli olib qo'yiladi), qolgan bajarilgan topshiriqlar saqlanadi.
   - O'quvchi yana o'sha buzilgan topshiriqqa qaytadi va uni tuzatmaguncha
     keyingi topshiriqqa o'ta olmaydi.
3. Buzilgan topshiriq yana bajarilgach, uning balli qaytib beriladi va o'quvchi
   avval qaysi topshiriqqa kelgan bo'lsa, o'sha joydan davom etadi.
"""

import logging
from datetime import datetime, timezone

from firebase_client import db

log = logging.getLogger(__name__)


def _check_q1_family_bot(ctx: dict) -> bool:
    st = ctx["student"]
    return bool(
        st.get("tgId")
        and not st.get("botBlocked")
        and st.get("parentTgId")
        and not st.get("parentBotBlocked")
    )


def _check_q2_first_quiz(ctx: dict) -> bool:
    best = ctx["quiz"].get("bestByTopic") or {}
    return any((v.get("percent") or 0) >= 60 for v in best.values())


def _check_q3_math_9(ctx: dict) -> bool:
    for g in ctx["grades"]:
        subj = (g.get("subject") or "").lower()
        score = g.get("score")
        if not isinstance(score, (int, float)) or g.get("isPercent"):
            continue
        if ("algebra" in subj or "geometriya" in subj or "matematika" in subj) and score >= 9:
            return True
    return False


def _check_q4_ai_used(ctx: dict) -> bool:
    return bool(ctx["has_ai"])


def _check_q5_group_quiz(ctx: dict) -> bool:
    return (ctx["student"].get("groupQuizCorrect") or 0) >= 1


def _check_q6_lang_8(ctx: dict) -> bool:
    for g in ctx["grades"]:
        subj = (g.get("subject") or "").lower()
        score = g.get("score")
        if not isinstance(score, (int, float)) or g.get("isPercent"):
            continue
        if ("ingliz" in subj or "ona tili" in subj or "rus tili" in subj) and score >= 8:
            return True
    return False


def _check_q7_three_quizzes(ctx: dict) -> bool:
    best = ctx["quiz"].get("bestByTopic") or {}
    passed = sum(1 for v in best.values() if (v.get("percent") or 0) >= 70)
    return passed >= 3


def _check_q8_consistent_avg(ctx: dict) -> bool:
    stats = ctx["stats"]
    return stats["count"] >= 10 and stats["avg"] >= 7.5


def _check_q9_top5(ctx: dict) -> bool:
    return ctx["rank"] is not None and ctx["rank"] <= 5


def _check_q10_control_80(ctx: dict) -> bool:
    for g in ctx["grades"]:
        t = (g.get("markType") or "").upper()
        if "BSB" not in t and "CHSB" not in t:
            continue
        s = g.get("score")
        if not isinstance(s, (int, float)):
            continue
        pct = s * 10 if (not g.get("isPercent") and s <= 10) else s
        if pct >= 80:
            return True
    return False


QUESTS = [
    {
        "id": "q1",
        "order": 1,
        "title": "👨‍👩‍👧 Oilaviy botga ulanish",
        "description": (
            "O'zingiz ham, ota-onangizdan biri ham Telegram botga ulangan "
            "bo'lishi kerak (va bloklamagan bo'lishi shart!)."
        ),
        "hint": (
            "Ota-onangiz botga kirib /start bosib, telefon raqamini yuborsin. "
            "Agar bot bloklansa, yana shu topshiriqqa qaytib qolasiz!"
        ),
        "points": 15,
        "can_break": True,
        "check": _check_q1_family_bot,
    },
    {
        "id": "q2",
        "order": 2,
        "title": "📝 Ilk bilim testi",
        "description": "Botdagi «📝 Testlar» bo'limidan istalgan 1 ta fandan test yechib kamida 60% natija oling.",
        "hint": "Menyudan «📝 Testlar» tugmasini bosing va birorta fan testini ishlang.",
        "points": 15,
        "can_break": False,
        "check": _check_q2_first_quiz,
    },
    {
        "id": "q3",
        "order": 3,
        "title": "📐 Matematikadan 9+ ball",
        "description": "eMaktab'da Algebra, Geometriya yoki Matematika fanidan kamida bitta 9 yoki 10 ball oling.",
        "hint": "Matematika darslarida faol qatnashib, 9 yoki 10 ball oling — tizim avtomatik tekshiradi.",
        "points": 20,
        "can_break": False,
        "check": _check_q3_math_9,
    },
    {
        "id": "q4",
        "order": 4,
        "title": "🤖 AI Yordamchi bilan suhbat",
        "description": "AI Yordamchiga darsga oid kamida 1 ta savol bering.",
        "hint": "Menyudan «🤖 AI Yordamchi» ni bosing yoki /ai buyrug'ini yuboring.",
        "points": 10,
        "can_break": False,
        "check": _check_q4_ai_used,
    },
    {
        "id": "q5",
        "order": 5,
        "title": "⚡ Guruh viktorinasi g'olibi",
        "description": "Sinf guruhidagi /viktorina savoliga kamida 1 marta to'g'ri javob bering.",
        "hint": "Sinf guruhida /viktorina buyrug'ini bosing va to'g'ri variantni tanlang.",
        "points": 15,
        "can_break": False,
        "check": _check_q5_group_quiz,
    },
    {
        "id": "q6",
        "order": 6,
        "title": "🗣 Tilshunos (8+ ball)",
        "description": "Ingliz tili, Ona tili yoki Rus tilidan kamida 8 ball oling.",
        "hint": "Til fanlaridan 8, 9 yoki 10 baho oling.",
        "points": 20,
        "can_break": False,
        "check": _check_q6_lang_8,
    },
    {
        "id": "q7",
        "order": 7,
        "title": "🎓 Test ustasi (3 ta fan)",
        "description": "«📝 Testlar» bo'limida kamida 3 ta har xil fandan 70%+ natija ko'rsating.",
        "hint": "3 ta alohida fan testini 70% va undan yuqori natija bilan yakunlang.",
        "points": 25,
        "can_break": False,
        "check": _check_q7_three_quizzes,
    },
    {
        "id": "q8",
        "order": 8,
        "title": "📈 Barqaror o'quvchi",
        "description": "Kamida 10 ta kunlik bahoga ega bo'ling va kunlik o'rtachangiz 7.5 dan kam bo'lmasin!",
        "hint": "Agar o'rtachangiz 7.5 dan tushib ketsa, bu topshiriq buziladi va balli vaqtincha yechiladi.",
        "points": 30,
        "can_break": True,
        "check": _check_q8_consistent_avg,
    },
    {
        "id": "q9",
        "order": 9,
        "title": "🏆 Sinf Top-5 ligiga kirish",
        "description": "Kompleks sinf reytingida kuchli 5 talikka kiring!",
        "hint": "Baholaringiz, testlaringiz va topshiriqlaringiz bilan Top-5 ga ko'tariling.",
        "points": 35,
        "can_break": True,
        "check": _check_q9_top5,
    },
    {
        "id": "q10",
        "order": 10,
        "title": "🔥 BSB / CHSB chempioni (80%+)",
        "description": "eMaktab'da BSB yoki CHSB nazorat ishidan kamida 80% natija oling.",
        "hint": "BSB yoki CHSB dan 80% va undan yuqori ball to'plang.",
        "points": 40,
        "can_break": False,
        "check": _check_q10_control_80,
    },
]

QUESTS_BY_ID = {q["id"]: q for q in QUESTS}


def _load_context(student: dict, include_rank: bool = True) -> dict:
    from bot.utils.db_helpers import calc_student_stats, get_grades, get_rating

    sid = student["id"]
    client = db()
    grades = get_grades(sid, limit=None)
    stats = calc_student_stats(sid)

    quiz_doc = client.collection("quiz_results").document(sid).get()
    quiz_data = quiz_doc.to_dict() if quiz_doc.exists else {}

    has_ai = False
    tg_id = student.get("tgId")
    if tg_id:
        ai_doc = client.collection("ai_history").document(str(tg_id)).get()
        if ai_doc.exists and (ai_doc.to_dict().get("messages") or []):
            has_ai = True

    rank = None
    if include_rank:
        rating = get_rating(student.get("classId", "9-A"), evaluate=False)
        for idx, r in enumerate(rating, 1):
            if r["id"] == sid:
                rank = idx
                break

    return {
        "student": student,
        "grades": grades,
        "stats": stats,
        "quiz": quiz_data,
        "has_ai": has_ai,
        "rank": rank,
    }


def evaluate_quests(student: dict, attempt_advance: bool = False) -> dict:
    """
    Topshiriqlar holatini tekshiradi, buzilganini qaytaradi, tuzatilganini
    tiklaydi va (attempt_advance=True bo'lsa) joriy bosqichni tekshirib ochadi.
    """
    sid = student["id"]
    client = db()
    ref = client.collection("student_quests").document(sid)
    snap = ref.get()
    state = snap.to_dict() if snap.exists else {}

    completed: dict = dict(state.get("completed") or {})
    broken: list = list(state.get("broken") or [])

    ctx = _load_context(student, include_rank=True)
    now_iso = datetime.now(timezone.utc).isoformat()

    newly_broken = []
    newly_repaired = []
    newly_completed = None

    # 1. Ilgari bajarilgan topshiriqlar buzilgan-buzilmaganini tekshirish
    for qid in list(completed.keys()):
        qdef = QUESTS_BY_ID.get(qid)
        if not qdef or not qdef["can_break"]:
            continue
        try:
            ok = qdef["check"](ctx)
        except Exception as e:
            log.warning("Quest %s check xato: %s", qid, e)
            ok = True
        if not ok:
            completed.pop(qid, None)
            if qid not in broken:
                broken.append(qid)
            newly_broken.append(qdef)

    # 2. Buzilgan topshiriqlar tuzatilgan-tuzatilmaganini tekshirish
    for qid in list(broken):
        qdef = QUESTS_BY_ID.get(qid)
        if not qdef:
            broken.remove(qid)
            continue
        try:
            ok = qdef["check"](ctx)
        except Exception:
            ok = False
        if ok:
            broken.remove(qid)
            completed[qid] = {
                "points": qdef["points"],
                "completedAt": now_iso,
                "repaired": True,
            }
            newly_repaired.append(qdef)

    # 3. Joriy faol topshiriqni aniqlash
    def _find_active():
        for q in QUESTS:
            if q["id"] in broken:
                return q, True
        for q in QUESTS:
            if q["id"] not in completed:
                return q, False
        return None, False

    active_q, is_broken_active = _find_active()

    # 4. Buzilgan topshiriq bo'lmasa va tekshirish so'ralgan bo'lsa, faqat JORIY bosqichni ochamiz
    if attempt_advance and active_q and not is_broken_active and not newly_repaired:
        try:
            if active_q["check"](ctx):
                completed[active_q["id"]] = {
                    "points": active_q["points"],
                    "completedAt": now_iso,
                }
                newly_completed = active_q
                active_q, is_broken_active = _find_active()
        except Exception as e:
            log.warning("Quest advance %s xato: %s", active_q["id"], e)

    total_points = sum(int(v.get("points") or 0) for v in completed.values())

    ref.set({
        "studentId": sid,
        "completed": completed,
        "broken": broken,
        "totalPoints": total_points,
        "activeQuestId": active_q["id"] if active_q else None,
        "updatedAt": datetime.now(timezone.utc),
    }, merge=True)

    return {
        "completed": completed,
        "broken": broken,
        "totalPoints": total_points,
        "active": active_q,
        "isBroken": is_broken_active,
        "newlyBroken": newly_broken,
        "newlyRepaired": newly_repaired,
        "newlyCompleted": newly_completed,
        "allDone": active_q is None and not broken,
    }
