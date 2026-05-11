from __future__ import annotations

import re
from typing import Any


def detect_lang(text: str) -> str:
    t = (text or "").lower()
    if re.search(r"[әіңғүұқөһ]", t):
        return "kk"
    if re.search(r"[а-яё]", t):
        return "ru"
    return "kk"


def _money_to_int(text: str) -> int | None:
    t = (text or "").lower().replace(" ", "")
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(млн|млн\.|m|mio|миллион|million)?", t)
    if not m:
        return None
    val = float(m.group(1).replace(",", "."))
    unit = m.group(2)
    if unit:
        return int(val * 1_000_000)
    return int(val)


def _extract_room_count(text: str) -> int | None:
    t = (text or "").lower()
    # "2 бөлме", "2 бөлмелі", "2 комнат", "2-комнат"
    m = re.search(r"\b(\d{1,2})\s*[- ]?\s*(бөлме|бөлмелі|комнат|комн)\b", t)
    if not m:
        return None
    n = int(m.group(1))
    if 0 < n <= 20:
        return n
    return None


def _extract_area_range_m2(text: str) -> tuple[float | None, float | None]:
    t = (text or "").lower().replace(" ", "")
    # "56м2", "56м²", "56квм"
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:м2|м²|квм|кв\.м)\b", t)
    if m:
        v = float(m.group(1).replace(",", "."))
        return v, v
    # "50-70м2" or "50..70м2"
    m2 = re.search(r"(\d+(?:[.,]\d+)?)[-–.]{1,2}(\d+(?:[.,]\d+)?)\s*(?:м2|м²|квм|кв\.м)\b", t)
    if m2:
        a = float(m2.group(1).replace(",", "."))
        b = float(m2.group(2).replace(",", "."))
        lo, hi = (a, b) if a <= b else (b, a)
        return lo, hi
    return None, None


def _extract_price_range(text: str) -> tuple[int | None, int | None]:
    low = (text or "").lower()
    # "20-30 млн", "20..30 млн"
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*[-–.]{1,2}\s*(\d+(?:[.,]\d+)?)\s*(млн|млн\.|m|mio|миллион|million)", low)
    if m:
        a = float(m.group(1).replace(",", "."))
        b = float(m.group(2).replace(",", "."))
        lo, hi = (a, b) if a <= b else (b, a)
        return int(lo * 1_000_000), int(hi * 1_000_000)

    max_price = None
    min_price = None
    if any(k in low for k in ["дейін", "до", "<="]):
        max_price = _money_to_int(low)
    if any(k in low for k in ["кемінде", "от", ">="]):
        min_price = _money_to_int(low)
    return min_price, max_price


def _pick_from_db_list(text: str, candidates: list[str]) -> str | None:
    t = (text or "").lower()
    # choose longest match first to avoid partial collisions
    for c in sorted((c for c in candidates if c), key=lambda x: len(x), reverse=True):
        c_low = c.lower()
        if c_low and c_low in t:
            return c
    return None


def answer(db, text: str) -> dict[str, Any]:
    q = (text or "").strip()
    lang = detect_lang(q)
    low = q.lower()

    # Very small intent set for offline demo:
    # - "Алматыда 20 млн-ға дейін пәтер бар ма?"
    # - "квартиры до 20 млн в Алматы"
    city = None
    if "алматы" in low:
        city = "Алматы"

    wants_apartment = any(k in low for k in ["пәтер", "квартира"])
    wants_house = any(k in low for k in ["үй", "дом"])

    min_price, max_price = _extract_price_range(low)
    rooms = _extract_room_count(low)
    area_lo, area_hi = _extract_area_range_m2(low)

    # dynamic dictionaries from DB (demo-size)
    districts = db.properties.distinct("district")
    tags = db.properties.distinct("tags")
    district = _pick_from_db_list(low, [d for d in districts if isinstance(d, str)])
    picked_tags = []
    for t in (tags or []):
        if isinstance(t, str) and t.lower() in low:
            picked_tags.append(t)

    filters = {}
    if city:
        filters["city"] = city
    if wants_apartment:
        filters["type"] = "Пәтер"
    elif wants_house:
        filters["type"] = "Үй"
    if district:
        filters["district"] = district
    if rooms is not None:
        filters["rooms"] = rooms
    if area_lo is not None or area_hi is not None:
        area_q: dict[str, Any] = {}
        if area_lo is not None:
            area_q["$gte"] = float(area_lo)
        if area_hi is not None:
            area_q["$lte"] = float(area_hi)
        filters["area_m2"] = area_q
    if isinstance(min_price, int) or isinstance(max_price, int):
        price_q: dict[str, Any] = {}
        if isinstance(min_price, int):
            price_q["$gte"] = min_price
        if isinstance(max_price, int):
            price_q["$lte"] = max_price
        filters["price"] = price_q
    if picked_tags:
        # require all picked tags to be present
        filters["tags"] = {"$all": picked_tags}

    if not filters:
        if lang == "ru":
            return {
                "lang": "ru",
                "text": (
                    "Спросите, например: «квартиры до 20 млн в Алматы», "
                    "«2 комнат 50–70 м² Алмалы», «тыныш аудан үй»."
                )
            }
        return {
            "lang": "kk",
            "text": (
                "Мысалы: «Алматыда 20 млн-ға дейін пәтер бар ма?», "
                "«Алмалыда 2 бөлмелі 50–70 м²», «тыныш аудан үй» деп сұраңыз."
            )
        }

    items = list(db.properties.find(filters).limit(5))
    if not items:
        if lang == "ru":
            return {"lang": "ru", "text": "Сәйкес нұсқалар табылмады. Баға/қала/түрін өзгертіп көріңіз."}
        return {"lang": "kk", "text": "Сәйкес нұсқалар табылмады. Баға/қала/түрін өзгертіп көріңіз."}

    def fmt(p):
        rooms_txt = f"{p.get('rooms')} бөлме" if p.get("rooms") else ""
        area_txt = f"{p.get('area_m2')} м²" if p.get("area_m2") else ""
        meta = " • ".join(x for x in [p.get("district"), rooms_txt, area_txt] if x)
        meta = f" • {meta}" if meta else ""
        return f"- {p.get('title')} — {p.get('address')}{meta} — {int(p.get('price', 0)):,} ₸".replace(",", " ")

    if lang == "ru":
        return {
            "lang": "ru",
            "text": "Мына нұсқаларды ұсына аламын:\n" + "\n".join(fmt(p) for p in items),
        }
    return {
        "lang": "kk",
        "text": "Мына нұсқаларды ұсына аламын:\n" + "\n".join(fmt(p) for p in items),
    }

