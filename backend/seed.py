from datetime import datetime


def ensure_seed_data(db):
    if db.properties.count_documents({}) > 0:
        return

    now = datetime.utcnow()
    props = [
        {
            "legacy_id": 1,
            "type": "Пәтер",
            "status": "Сатылады",
            "title": "2 бөлмелі пәтер",
            "price": 38500000,
            "currency": "KZT",
            "city": "Алматы",
            "district": "Алмалы",
            "address": "Алматы, Алмалы ауданы",
            "area_m2": 56,
            "rooms": 2,
            "floor": 6,
            "description": "Жақсы жөндеуден өткен, қала орталығына жақын.",
            "tags": ["мектепке жақын", "қала орталығы"],
            "images": [
                "https://images.unsplash.com/photo-1502672260266-1c1ef2d93688?auto=format&fit=crop&w=1200&q=80"
            ],
            "created_at": now,
        },
        {
            "legacy_id": 2,
            "type": "Үй",
            "status": "Сатылады",
            "title": "Жеке тұрғын үй",
            "price": 74000000,
            "currency": "KZT",
            "city": "Алматы",
            "district": "Наурызбай",
            "address": "Алматы, Наурызбай ауданы",
            "area_m2": 142,
            "rooms": 5,
            "floor": 1,
            "description": "Кең ауласы бар, отбасылық үй.",
            "tags": ["тыныш аудан", "аулалы үй"],
            "images": [
                "https://images.unsplash.com/photo-1568605114967-8130f3a36994?auto=format&fit=crop&w=1200&q=80"
            ],
            "created_at": now,
        },
        {
            "legacy_id": 3,
            "type": "Коммерциялық нысан",
            "status": "Коммерциялық нысан",
            "title": "Кеңсе ғимараты",
            "price": 95000000,
            "currency": "KZT",
            "city": "Алматы",
            "district": "Медеу",
            "address": "Алматы, Медеу ауданы",
            "area_m2": 180,
            "rooms": 6,
            "floor": 2,
            "description": "Бизнеске арналған коммерциялық кеңістік.",
            "tags": ["инвестиция", "орталық"],
            "images": [
                "https://images.unsplash.com/photo-1460317442991-0ec209397118?auto=format&fit=crop&w=1200&q=80"
            ],
            "created_at": now,
        },
    ]

    db.properties.insert_many(props)

