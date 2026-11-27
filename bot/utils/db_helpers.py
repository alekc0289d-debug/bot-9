"""Firestore bilan ishlash uchun umumiy yordamchilar."""

import logging
from datetime import datetime, timedelta, timezone

from bot.config import ADMIN_TG_ID
from bot.locales.loader import set_user_lang
from firebase_client import db

log = logging.getLogger(__name__)

TASHKENT_TZ = timezone(timedelta(hours=5))


def get_student(student_id: str) -> dict | None:
    try:
        doc = db().collection("students").document(student_id).get()
        if doc.exists:
            d = doc.to_dict()
            d["id"] = doc.id
            return d
    except Exception as e:
        log.error("get_student xato: %s", e)
    return None


_resolve_cache: dict = {}
_RESOLVE_TTL = 15  # soniya


def invalidate_user_cache(tg_id: int) -> None:
    _resolve_cache.pop(tg_id, None)


def resolve_user(tg_id: int) -> dict | None:
    cached = _resolve_cache.get(tg_id)
    if cached and (datetime.now(timezone.utc) - cached[0]).total_seconds() < _RESOLVE_TTL:
        return cached[1]

    try:
        client = db()
        found = None
        for coll, field, role, lang_key in (
            ("students", "tgId", "student", "lang"),
            ("students", "parentTgId", "parent", "parentLang"),
            ("staff", "tgId", "teacher", "lang"),
            ("users", "tgId", "admin", "lang"),
        ):
            snap = list(
                client.collection(coll)
                .where(field, "==", tg_id)
                .limit(1)
                .stream()
            )
            if snap:
                found = snap[0].to_dict()
                found["id"] = snap[0].id
                found["_coll"] = coll
                if coll == "students":
                    found["role"] = role
                else:
                    found["role"] = found.get("role") or role
                if found.get(lang_key):
                    set_user_lang(tg_id, found[lang_key])
                break
        if found:
            _resolve_cache[tg_id] = (datetime.now(timezone.utc), found)
            return found
    except Exception as e:
        log.error("resolve_user xato: %s", e)

    if ADMIN_TG_ID and tg_id == ADMIN_TG_ID:
        return {
            "id": f"admin_{tg_id}",
            "fullName": "Admin",
            "role": "admin",
            "tgId": tg_id,
        }

    _resolve_cache[tg_id] = (datetime.now(timezone.utc), None)
    return None


def mark_bot_blocked(tg_id: int, blocked: bool) -> None:
    """
    Foydalanuvchi botni bloklaganda/blokdan chiqarganda Firestore'ga yozadi
    va oilaviy bot sharti buzilgan/tiklanganini darhol qayta tekshiradi.
    """
    affected_students = []
    try:
        client = db()
        for coll, field, flag in (
            ("students", "tgId", "botBlocked"),
            ("students", "parentTgId", "parentBotBlocked"),
            ("staff", "tgId", "botBlocked"),
            ("users", "tgId", "botBlocked"),
        ):
            for d in (
                client.collection(coll)
                .where(field, "==", tg_id)
                .limit(1)
                .stream()
            ):
                d.reference.set({flag: blocked}, merge=True)
                if coll == "students":
                    data = d.to_dict()
                    data["id"] = d.id
                    data[flag] = blocked
                    affected_students.append(data)
        invalidate_user_cache(tg_id)
    except Exception as e:
        log.error("mark_bot_blocked xato: %s", e)

    if affected_students:
        try:
            from bot.utils.quests import evaluate_quests

            for st in affected_students:
                evaluate_quests(st, attempt_advance=False)
        except Exception as e:
            log.warning("Quest qayta tekshirish xato: %s", e)


def save_user_lang(tg_id: int, lang: str) -> None:
    try:
        client = db()
        for coll, field, key in (
            ("students", "tgId", "lang"),
            ("students", "parentTgId", "parentLang"),
            ("staff", "tgId", "lang"),
            ("users", "tgId", "lang"),
        ):
            for d in (
                client.collection(coll)
                .where(field, "==", tg_id)
                .limit(1)
                .stream()
            ):
                d.reference.set({key: lang}, merge=True)
        invalidate_user_cache(tg_id)
    except Exception as e:
        log.error("save_user_lang xato: %s", e)


def get_student_by_tg(tg_id: int) -> dict | None:
    try:
        snap = list(
            db().collection("students")
            .where("tgId", "==", tg_id)
            .limit(1)
            .stream()
        )
        if snap:
            d = snap[0].to_dict()
            d["id"] = snap[0].id
            return d
    except Exception as e:
        log.error("get_student_by_tg xato: %s", e)
    return None


def get_student_by_phone(phone: str) -> dict | None:
    try:
        client = db()
        for field, role in (
            ("phone", "student"),
            ("motherPhone", "parent"),
            ("fatherPhone", "parent"),
        ):
            snap = list(
                client.collection("students")
                .where(field, "==", phone)
                .limit(1)
                .stream()
            )
            if snap:
                d = snap[0].to_dict()
                d["id"] = snap[0].id
                d["_matched_as"] = role
                return d
    except Exception as e:
        log.error("get_student_by_phone xato: %s", e)
    return None


def get_all_students(class_id: str | None = None, limit: int = 200) -> list:
    try:
        q = db().collection("students")
        if class_id:
            q = q.where("classId", "==", class_id)
        return [{"id": s.id, **s.to_dict()} for s in q.limit(limit).stream()]
    except Exception as e:
        log.error("get_all_students xato: %s", e)
    return []


def get_grades(student_id: str, limit: int | None = 100) -> list:
    try:
        snap = (
            db().collection("grades")
            .where("studentId", "==", student_id)
            .stream()
        )
        grades = [{"id": g.id, **g.to_dict()} for g in snap]
        grades.sort(
            key=lambda x: (x.get("date", "") or "", x.get("id", "")),
            reverse=True,
        )
        return grades[:limit] if limit else grades
    except Exception as e:
        log.error("get_grades xato: %s", e)
    return []


def get_grades_by_subject(student_id: str, subject: str) -> list:
    return [
        g for g in get_grades(student_id, limit=None)
        if g.get("subject") == subject
    ]


def get_recent_grades(student_id: str, days: int = 7) -> list:
    cutoff = (datetime.now(TASHKENT_TZ) - timedelta(days=days)).strftime("%Y-%m-%d")
    return [
        g for g in get_grades(student_id, limit=None)
        if g.get("date", "") >= cutoff
    ]


def get_subjects(student_id: str) -> list:
    try:
        snap = (
            db().collection("subjects")
            .where("studentId", "==", student_id)
            .stream()
        )
        return [{"id": s.id, **s.to_dict()} for s in snap]
    except Exception as e:
        log.error("get_subjects xato: %s", e)
    return []


def get_schedule(class_id: str) -> list:
    try:
        client = db()
        doc = client.collection("schedule").document(class_id).get()
        if doc.exists:
            d = doc.to_dict()
            lessons = d.get("lessons") or d.get("items") or []
            if lessons:
                return lessons

        seen, out = set(), []
        for field in ("classId", "className"):
            snap = (
                client.collection("schedule")
                .where(field, "==", class_id)
                .stream()
            )
            for s in snap:
                row = {"id": s.id, **s.to_dict()}
                key = (
                    row.get("dayOfWeek"),
                    row.get("lessonNumber"),
                    row.get("subject"),
                    row.get("teacher"),
                    row.get("startTime"),
                )
                if key in seen:
                    continue
                seen.add(key)
                out.append(row)
        return out
    except Exception as e:
        log.error("get_schedule xato: %s", e)
    return []


def is_daily_mark(g: dict) -> bool:
    s = g.get("score")
    if not isinstance(s, (int, float)) or isinstance(s, bool):
        return False
    if g.get("isPercent") or s > 10:
        return False
    t = (g.get("markType") or "").upper()
    return "BSB" not in t and "CHSB" not in t


def _to_percent(g: dict) -> float | None:
    s = g.get("score")
    if not isinstance(s, (int, float)) or isinstance(s, bool):
        return None
    if not g.get("isPercent") and s <= 10:
        return float(s) * 10.0
    return float(s)


def calc_student_stats(student_id: str) -> dict:
    grades = get_grades(student_id, limit=None)
    if not grades:
        return {
            "count": 0,
            "total": 0,
            "scored": 0,
            "avg": 0,
            "best": 0,
            "worst": 0,
            "by_subject": {},
            "by_type": {},
            "bsb_avg": 0,
            "chsb_avg": 0,
        }

    scores = []
    bsb_scores = []
    chsb_scores = []
    by_subject: dict = {}
    by_type: dict = {}

    for g in grades:
        s = g.get("score")
        if not isinstance(s, (int, float)) or isinstance(s, bool):
            continue
        mt = g.get("markType", "—")
        by_type.setdefault(mt, []).append(s)

        mt_up = str(mt).upper()
        if "BSB" in mt_up:
            pct = _to_percent(g)
            if pct is not None:
                bsb_scores.append(pct)
        elif "CHSB" in mt_up:
            pct = _to_percent(g)
            if pct is not None:
                chsb_scores.append(pct)
        elif is_daily_mark(g):
            scores.append(s)
            subj = g.get("subject", "—")
            by_subject.setdefault(subj, []).append(s)

    avg = round(sum(scores) / len(scores), 2) if scores else 0
    bsb_avg = round(sum(bsb_scores) / len(bsb_scores), 1) if bsb_scores else 0
    chsb_avg = round(sum(chsb_scores) / len(chsb_scores), 1) if chsb_scores else 0
    subj_avg = {k: round(sum(v) / len(v), 2) for k, v in by_subject.items()}
    type_avg = {k: round(sum(v) / len(v), 1) for k, v in by_type.items()}

    return {
        "count": len(scores),
        "total": len(grades),
        "scored": len(scores),
        "avg": avg,
        "best": max(scores) if scores else 0,
        "worst": min(scores) if scores else 0,
        "by_subject": subj_avg,
        "by_type": type_avg,
        "bsb_avg": bsb_avg,
        "chsb_avg": chsb_avg,
    }


def _load_quest_and_quiz_maps() -> tuple[dict, dict]:
    client = db()
    quest_map = {}
    try:
        for d in client.collection("student_quests").stream():
            quest_map[d.id] = d.to_dict()
    except Exception as e:
        log.warning("student_quests load xato: %s", e)

    quiz_map = {}
    try:
        for d in client.collection("quiz_results").stream():
            best = (d.to_dict() or {}).get("bestByTopic") or {}
            quiz_map[d.id] = sum(
                float(v.get("points") or 0) for v in best.values()
            )
    except Exception as e:
        log.warning("quiz_results load xato: %s", e)

    return quest_map, quiz_map


def calc_complex_rating(
    student_id: str,
    quest_data: dict | None = None,
    quiz_pts: float | None = None,
) -> dict:
    """
    Yangi 5 qismli reyting formulasi (Sayt bilan 100% bir xil):
    1) Kunlik o'rtacha * 10 (max 100)
    2) BSB o'rtacha % * 0.5 (max 50)
    3) CHSB o'rtacha % * 0.7 (max 70)
    4) Topshiriqlar (Quests) ballari yig'indisi
    5) Testlar (Quizzes) eng yaxshi natijalari yig'indisi
    """
    stats = calc_student_stats(student_id)
    daily_points = round(stats["avg"] * 10, 1)
    bsb_points = round(stats["bsb_avg"] * 0.5, 1)
    chsb_points = round(stats["chsb_avg"] * 0.7, 1)

    if quest_data is None:
        qdoc = db().collection("student_quests").document(student_id).get()
        quest_data = qdoc.to_dict() if qdoc.exists else {}
    quest_points = round(float((quest_data or {}).get("totalPoints") or 0), 1)

    if quiz_pts is None:
        zdoc = db().collection("quiz_results").document(student_id).get()
        best = (zdoc.to_dict() if zdoc.exists else {}).get("bestByTopic") or {}
        quiz_pts = sum(float(v.get("points") or 0) for v in best.values())
    quiz_points = round(float(quiz_pts), 1)

    total_points = round(
        daily_points + bsb_points + chsb_points + quest_points + quiz_points,
        1,
    )

    return {
        "avg": stats["avg"],
        "count": stats["count"],
        "dailyPoints": daily_points,
        "bsbPoints": bsb_points,
        "chsbPoints": chsb_points,
        "questPoints": quest_points,
        "quizPoints": quiz_points,
        "totalPoints": total_points,
    }


def get_rating(class_id: str, evaluate: bool = False) -> list:
    students = get_all_students(class_id)
    quest_map, quiz_map = _load_quest_and_quiz_maps()
    result = []
    for st in students:
        sid = st["id"]
        if evaluate:
            try:
                from bot.utils.quests import evaluate_quests

                qstate = evaluate_quests(st, attempt_advance=False)
                quest_map[sid] = qstate
            except Exception:
                pass
        r = calc_complex_rating(
            sid,
            quest_map.get(sid, {}),
            quiz_map.get(sid, 0.0),
        )
        result.append({
            "id": sid,
            "fullName": st.get("fullName", "—"),
            **r,
        })
    result.sort(
        key=lambda x: (-x["totalPoints"], -x["avg"], -x["count"], (x["fullName"] or ""))
    )
    return result


def get_settings() -> dict:
    try:
        doc = db().collection("settings").document("general").get()
        if doc.exists:
            return doc.to_dict()
    except Exception as e:
        log.error("get_settings xato: %s", e)
    return {}


def get_class_group_id(class_id: str) -> int | None:
    s = get_settings()
    gid = s.get("classGroupId")
    if gid and s.get("className") == class_id:
        try:
            return int(gid)
        except Exception:
            return None
    return None


def week_start(dt=None) -> "datetime":
    dt = dt or datetime.now(TASHKENT_TZ)
    dt = dt.astimezone(TASHKENT_TZ)
    monday = dt - timedelta(days=dt.weekday())
    return monday.replace(hour=0, minute=0, second=0, microsecond=0)


def weekly_ranking(class_id: str, min_grades: int = 1) -> list:
    start = week_start().strftime("%Y-%m-%d")
    today = datetime.now(TASHKENT_TZ).strftime("%Y-%m-%d")
    quest_map, quiz_map = _load_quest_and_quiz_maps()

    students = get_all_students(class_id)
    result = []
    for st in students:
        sid = st["id"]
        week_grades = [
            g for g in get_grades(sid, limit=None)
            if start <= g.get("date", "") <= today and is_daily_mark(g)
        ]
        if len(week_grades) < min_grades and not quiz_map.get(sid):
            continue
        daily_avg = (
            round(sum(g["score"] for g in week_grades) / len(week_grades), 2)
            if week_grades else 0
        )
        week_score = round(
            daily_avg * 10
            + float((quest_map.get(sid) or {}).get("totalPoints") or 0) * 0.2
            + float(quiz_map.get(sid) or 0) * 0.2,
            1,
        )
        result.append({
            "id": sid,
            "fullName": st.get("fullName", "—"),
            "avg": daily_avg,
            "totalPoints": week_score,
            "count": len(week_grades),
        })
    result.sort(key=lambda x: (-x["totalPoints"], -x["avg"], -x["count"]))
    return result


WEEKLY_BONUS = (10, 5, 1)


def award_weekly_bonus(ranking: list) -> list:
    month = datetime.now(TASHKENT_TZ).strftime("%Y-%m")
    week_label = week_start().strftime("%Y-%m-%d")
    awarded = []
    for i, bonus in enumerate(WEEKLY_BONUS):
        if i >= len(ranking):
            break
        r = ranking[i]
        doc_id = f"{r['id']}_{month}"
        try:
            ref = db().collection("premium_points").document(doc_id)
            doc = ref.get()
            data = doc.to_dict() if doc.exists else {}
            weeks = data.get("weeks", [])
            if any(w.get("week") == week_label for w in weeks):
                continue
            weeks.append({
                "week": week_label,
                "rank": i + 1,
                "points": bonus,
                "avg": r["avg"],
            })
            ref.set({
                "studentId": r["id"],
                "fullName": r["fullName"],
                "month": month,
                "points": data.get("points", 0) + bonus,
                "weeks": weeks[-8:],
                "updatedAt": datetime.now(timezone.utc),
            }, merge=True)
            awarded.append({**r, "rank": i + 1, "bonus": bonus})
        except Exception as e:
            log.error("award_weekly_bonus xato (%s): %s", r["id"], e)
    return awarded


def get_monthly_points(month: str | None = None) -> list:
    month = month or datetime.now(TASHKENT_TZ).strftime("%Y-%m")
    try:
        snap = (
            db().collection("premium_points")
            .where("month", "==", month)
            .stream()
        )
        rows = [{"id": d.id.rsplit("_", 1)[0], **d.to_dict()} for d in snap]
        rows.sort(key=lambda x: (-x.get("points", 0), x.get("fullName", "")))
        return rows
    except Exception as e:
        log.error("get_monthly_points xato: %s", e)
        return []
