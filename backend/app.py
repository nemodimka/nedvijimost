from __future__ import annotations

import os
from datetime import datetime
from functools import wraps
from typing import Any

from bson import ObjectId
from dotenv import load_dotenv
from flask import Flask, jsonify, request, session, send_from_directory
from werkzeug.security import check_password_hash, generate_password_hash

from .chatbot import answer as chatbot_answer
from .db import get_db
from .ml import train_price_model_from_properties
from .seed import ensure_seed_data


load_dotenv()


def create_app():
    app = Flask(
        __name__,
        static_folder=os.path.abspath(os.path.join(os.path.dirname(__file__), "..")),
        static_url_path="",
    )
    app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-secret-change-me")

    db = get_db()
    ensure_seed_data(db)

    # Train a tiny model from seeded properties (demo)
    props_for_ml = list(db.properties.find({}, {"price": 1, "area_m2": 1, "floor": 1, "district": 1}))
    price_model = train_price_model_from_properties(props_for_ml)

    def oid(x: str) -> ObjectId:
        return ObjectId(x)

    def to_json(doc: dict[str, Any]) -> dict[str, Any]:
        d = dict(doc)
        if "_id" in d:
            d["id"] = str(d.pop("_id"))
        for k in ("created_at", "updated_at"):
            if isinstance(d.get(k), datetime):
                d[k] = d[k].isoformat() + "Z"
        return d

    def current_user():
        uid = session.get("uid")
        if not uid:
            return None
        user = db.users.find_one({"_id": oid(uid)}, {"password_hash": 0})
        return user

    def require_auth(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not session.get("uid"):
                return jsonify({"error": "unauthorized"}), 401
            return fn(*args, **kwargs)

        return wrapper

    def require_role(role: str):
        def deco(fn):
            @wraps(fn)
            def wrapper(*args, **kwargs):
                u = current_user()
                if not u:
                    return jsonify({"error": "unauthorized"}), 401
                if u.get("role") != role:
                    return jsonify({"error": "forbidden"}), 403
                return fn(*args, **kwargs)

            return wrapper

        return deco

    @app.get("/")
    def root():
        return send_from_directory(app.static_folder, "guest.html")

    @app.get("/guest.html")
    @app.get("/user.html")
    @app.get("/admin.html")
    def static_pages():
        return send_from_directory(app.static_folder, request.path.lstrip("/"))

    # ---- Auth ----
    @app.post("/api/auth/register")
    def register():
        body = request.get_json(force=True, silent=True) or {}
        name = (body.get("name") or "").strip()
        email = (body.get("email") or "").strip().lower()
        password = (body.get("password") or "").strip()

        if not name or not email or not password:
            return jsonify({"error": "missing_fields"}), 400

        if db.users.find_one({"email": email}):
            return jsonify({"error": "email_taken"}), 409

        user = {
            "name": name,
            "email": email,
            "password_hash": generate_password_hash(password),
            "role": "user",
            "favorites": [],
            "created_at": datetime.utcnow(),
        }
        res = db.users.insert_one(user)
        session["uid"] = str(res.inserted_id)
        return jsonify({"user": to_json(db.users.find_one({"_id": res.inserted_id}, {"password_hash": 0}))})

    @app.post("/api/auth/login")
    def login():
        body = request.get_json(force=True, silent=True) or {}
        email = (body.get("email") or "").strip().lower()
        password = (body.get("password") or "").strip()

        if not email or not password:
            return jsonify({"error": "missing_fields"}), 400

        # Demo admin shortcut (kept for compatibility with current UI expectations)
        admin_email = os.environ.get("ADMIN_EMAIL", "admin@mail.kz").lower()
        admin_password = os.environ.get("ADMIN_PASSWORD", "12345")

        if email == admin_email and password == admin_password:
            admin = db.users.find_one({"email": admin_email})
            if not admin:
                admin_id = db.users.insert_one(
                    {
                        "name": "administrator",
                        "email": admin_email,
                        "password_hash": generate_password_hash(admin_password),
                        "role": "admin",
                        "favorites": [],
                        "created_at": datetime.utcnow(),
                    }
                ).inserted_id
                admin = db.users.find_one({"_id": admin_id})
            session["uid"] = str(admin["_id"])
            return jsonify({"user": to_json(db.users.find_one({"_id": admin["_id"]}, {"password_hash": 0}))})

        user = db.users.find_one({"email": email})
        if not user or not check_password_hash(user.get("password_hash", ""), password):
            return jsonify({"error": "invalid_credentials"}), 401

        session["uid"] = str(user["_id"])
        return jsonify({"user": to_json(db.users.find_one({"_id": user["_id"]}, {"password_hash": 0}))})

    @app.post("/api/auth/logout")
    def logout():
        session.clear()
        return jsonify({"ok": True})

    @app.get("/api/me")
    def me():
        u = current_user()
        return jsonify({"user": to_json(u) if u else None})

    # ---- Properties ----
    @app.get("/api/properties")
    def list_properties():
        q = (request.args.get("q") or "").strip().lower()
        p_type = request.args.get("type")
        status = request.args.get("status")
        city = request.args.get("city")
        district = request.args.get("district")
        tags = request.args.getlist("tag")

        flt: dict[str, Any] = {}
        if p_type and p_type != "all":
            flt["type"] = p_type
        if status and status != "all":
            flt["status"] = status
        if city:
            flt["city"] = city
        if district:
            flt["district"] = district
        if tags:
            flt["tags"] = {"$all": tags}
        if q:
            flt["$or"] = [{"title": {"$regex": q, "$options": "i"}}, {"address": {"$regex": q, "$options": "i"}}]

        items = [to_json(x) for x in db.properties.find(flt).sort("created_at", -1).limit(200)]
        return jsonify({"items": items})

    @app.get("/api/properties/<pid>")
    def get_property(pid: str):
        p = db.properties.find_one({"_id": oid(pid)})
        if not p:
            return jsonify({"error": "not_found"}), 404
        return jsonify({"item": to_json(p)})

    @app.post("/api/properties")
    @require_role("admin")
    def create_property():
        body = request.get_json(force=True, silent=True) or {}
        now = datetime.utcnow()
        doc = {
            "title": (body.get("title") or "").strip(),
            "type": body.get("type") or "Пәтер",
            "status": body.get("status") or "Сатылады",
            "price": int(body.get("price") or 0),
            "currency": body.get("currency") or "KZT",
            "city": (body.get("city") or "").strip() or "Алматы",
            "district": (body.get("district") or "").strip(),
            "address": (body.get("address") or "").strip(),
            "area_m2": float(body.get("area_m2") or 0),
            "rooms": int(body.get("rooms") or 0),
            "floor": int(body.get("floor") or 0),
            "description": (body.get("description") or "").strip(),
            "tags": body.get("tags") or [],
            "images": body.get("images") or [],
            "created_at": now,
            "updated_at": now,
        }
        res = db.properties.insert_one(doc)
        return jsonify({"item": to_json(db.properties.find_one({"_id": res.inserted_id}))})

    @app.patch("/api/properties/<pid>")
    @require_role("admin")
    def update_property(pid: str):
        body = request.get_json(force=True, silent=True) or {}
        updates = {k: v for k, v in body.items() if k in {
            "title",
            "type",
            "status",
            "price",
            "currency",
            "city",
            "district",
            "address",
            "area_m2",
            "rooms",
            "floor",
            "description",
            "tags",
            "images",
        }}
        if "price" in updates:
            updates["price"] = int(updates["price"] or 0)
        if "rooms" in updates:
            updates["rooms"] = int(updates["rooms"] or 0)
        if "floor" in updates:
            updates["floor"] = int(updates["floor"] or 0)
        if "area_m2" in updates:
            updates["area_m2"] = float(updates["area_m2"] or 0)
        updates["updated_at"] = datetime.utcnow()

        db.properties.update_one({"_id": oid(pid)}, {"$set": updates})
        p = db.properties.find_one({"_id": oid(pid)})
        if not p:
            return jsonify({"error": "not_found"}), 404
        return jsonify({"item": to_json(p)})

    @app.delete("/api/properties/<pid>")
    @require_role("admin")
    def delete_property(pid: str):
        db.properties.delete_one({"_id": oid(pid)})
        return jsonify({"ok": True})

    @app.post("/api/properties/<pid>/view")
    @require_auth
    def track_view(pid: str):
        u = current_user()
        if not db.properties.find_one({"_id": oid(pid)}):
            return jsonify({"error": "not_found"}), 404
        db.user_views.insert_one(
            {"user_id": str(u["_id"]), "property_id": pid, "ts": datetime.utcnow()}
        )
        return jsonify({"ok": True})

    @app.get("/api/recommendations")
    @require_auth
    def recommendations():
        u = current_user()
        last_views = list(
            db.user_views.find({"user_id": str(u["_id"])}).sort("ts", -1).limit(10)
        )
        viewed_ids = [oid(v["property_id"]) for v in last_views if ObjectId.is_valid(v.get("property_id", ""))]
        viewed_props = list(db.properties.find({"_id": {"$in": viewed_ids}}))

        tag_counts: dict[str, int] = {}
        for p in viewed_props:
            for t in (p.get("tags") or []):
                tag_counts[t] = tag_counts.get(t, 0) + 1

        top_tags = sorted(tag_counts, key=lambda k: (-tag_counts[k], k))[:3]
        flt: dict[str, Any] = {}
        if top_tags:
            flt["tags"] = {"$in": top_tags}
        if viewed_ids:
            flt["_id"] = {"$nin": viewed_ids}

        items = [to_json(x) for x in db.properties.find(flt).limit(9)]
        return jsonify({"tags": top_tags, "items": items})

    # ---- Favorites ----
    @app.get("/api/favorites")
    @require_role("user")
    def list_favorites():
        u = current_user()
        fav_ids = [x for x in (u.get("favorites") or []) if isinstance(x, str) and ObjectId.is_valid(x)]
        obj_ids = [oid(x) for x in fav_ids]
        rows = list(db.properties.find({"_id": {"$in": obj_ids}}))
        by_id = {str(r["_id"]): to_json(r) for r in rows}
        ordered = [by_id[x] for x in fav_ids if x in by_id]
        return jsonify({"items": ordered, "ids": fav_ids})

    @app.post("/api/favorites/<pid>")
    @require_role("user")
    def add_favorite(pid: str):
        if not ObjectId.is_valid(pid):
            return jsonify({"error": "bad_property_id"}), 400
        if not db.properties.find_one({"_id": oid(pid)}):
            return jsonify({"error": "not_found"}), 404
        u = current_user()
        db.users.update_one({"_id": oid(str(u["_id"]))}, {"$addToSet": {"favorites": pid}})
        return jsonify({"ok": True})

    @app.delete("/api/favorites/<pid>")
    @require_role("user")
    def remove_favorite(pid: str):
        if not ObjectId.is_valid(pid):
            return jsonify({"error": "bad_property_id"}), 400
        u = current_user()
        db.users.update_one({"_id": oid(str(u["_id"]))}, {"$pull": {"favorites": pid}})
        return jsonify({"ok": True})

    # ---- Requests ----
    REQUEST_STATUSES = ["Жаңа", "Қаралуда", "Қабылданды", "Хабарланды", "Жабылды"]

    @app.post("/api/requests")
    @require_role("user")
    def create_request():
        body = request.get_json(force=True, silent=True) or {}
        u = current_user()

        property_id = body.get("property_id")
        property_title = (body.get("property_title") or "").strip()
        phone = (body.get("phone") or "").strip()
        message = (body.get("message") or "").strip()

        p = None
        if property_id and ObjectId.is_valid(str(property_id)):
            p = db.properties.find_one({"_id": oid(str(property_id))})
        else:
            # support legacy numeric ids from the static HTML (1/2/3)
            legacy_id = None
            try:
                legacy_id = int(str(property_id))
            except Exception:
                legacy_id = None
            if legacy_id is not None:
                p = db.properties.find_one({"legacy_id": legacy_id})
            if not p and property_title:
                p = db.properties.find_one({"title": property_title})

        if not p:
            return jsonify({"error": "bad_property_id"}), 400
        if not phone:
            return jsonify({"error": "missing_phone"}), 400

        now = datetime.utcnow()
        doc = {
            "user_id": str(u["_id"]),
            "user_name": u.get("name"),
            "property_id": str(p["_id"]),
            "property_title": p.get("title"),
            "date": body.get("date"),  # optional client-side string
            "phone": phone,
            "message": message,
            "status": "Жаңа",
            "created_at": now,
            "updated_at": now,
        }
        rid = db.requests.insert_one(doc).inserted_id
        return jsonify({"item": to_json(db.requests.find_one({"_id": rid}))})

    @app.get("/api/requests/mine")
    @require_role("user")
    def my_requests():
        u = current_user()
        items = [
            to_json(x)
            for x in db.requests.find({"user_id": str(u["_id"])}).sort("created_at", -1).limit(200)
        ]
        return jsonify({"items": items})

    @app.get("/api/requests")
    @require_role("admin")
    def list_requests():
        items = [to_json(x) for x in db.requests.find({}).sort("created_at", -1).limit(500)]
        return jsonify({"items": items, "statuses": REQUEST_STATUSES})

    @app.patch("/api/requests/<rid>")
    @require_role("admin")
    def update_request(rid: str):
        body = request.get_json(force=True, silent=True) or {}
        status = body.get("status")
        if status not in REQUEST_STATUSES:
            return jsonify({"error": "bad_status", "allowed": REQUEST_STATUSES}), 400
        db.requests.update_one(
            {"_id": oid(rid)}, {"$set": {"status": status, "updated_at": datetime.utcnow()}}
        )
        item = db.requests.find_one({"_id": oid(rid)})
        if not item:
            return jsonify({"error": "not_found"}), 404
        return jsonify({"item": to_json(item)})

    # ---- Chatbot ----
    @app.post("/api/chat")
    def chat():
        body = request.get_json(force=True, silent=True) or {}
        text = (body.get("text") or "").strip()
        return jsonify(chatbot_answer(db, text))

    # ---- Price prediction ----
    @app.post("/api/price/predict")
    def predict_price():
        body = request.get_json(force=True, silent=True) or {}
        area_m2 = float(body.get("area_m2") or 0)
        floor = body.get("floor")
        floor_val = int(floor) if floor is not None and str(floor).strip() != "" else None
        district = body.get("district")

        if not price_model:
            return jsonify({"error": "model_not_ready"}), 503
        pred = price_model.predict(area_m2=area_m2, floor=floor_val, district=district)
        return jsonify({"price": pred, "currency": "KZT"})

    return app


app = create_app()

