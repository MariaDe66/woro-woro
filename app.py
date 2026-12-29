from __future__ import annotations

import json
import os
import secrets
from abc import ABC, abstractmethod
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from typing import Any, Callable

import click
from flask import Flask, Response, abort, jsonify, request, send_from_directory, session
from flask.views import MethodView
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash


BASE_DIR = Path(__file__).resolve().parent
PUBLIC_DIR = BASE_DIR / "public"
db = SQLAlchemy()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


# ENKAPSULASI DATA: model SQLAlchemy mengelompokkan data satu akun dalam objek.
# Field model tetap dapat diakses langsung; contoh atribut privat yang lebih tegas ada di BasePageView.
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(40), unique=True, nullable=False, index=True)
    email = db.Column(db.String(254), unique=True, nullable=True, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    name = db.Column(db.String(80), nullable=False)
    address = db.Column(db.String(120), nullable=False, default="")
    phone = db.Column(db.String(24), nullable=False, default="")
    role = db.Column(db.String(10), nullable=False, default="resident")
    status = db.Column(db.String(10), nullable=False, default="pending")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)

    def public_data(self) -> dict[str, Any]:
        # Abstraksikan data akun menjadi bentuk aman untuk API; password_hash dan data sensitif tidak ikut dibuka.
        return {
            "id": self.id,
            "username": self.username,
            "name": self.name,
            "role": self.role,
            "status": self.status,
            "address": self.address,
        }


class Complaint(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    ticket = db.Column(db.String(24), unique=True, nullable=False, index=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    title = db.Column(db.String(100), nullable=False)
    category = db.Column(db.String(40), nullable=False)
    location = db.Column(db.String(120), nullable=False)
    description = db.Column(db.String(1000), nullable=False)
    photo_name = db.Column(db.String(80), nullable=True)
    status = db.Column(db.String(20), nullable=False, default="Menunggu")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)
    owner = db.relationship("User")
    history = db.relationship("ComplaintHistory", backref="complaint", order_by="ComplaintHistory.created_at")

    def public_data(self, include_owner: bool = False) -> dict[str, Any]:
        # Sembunyikan detail penyimpanan dan pilih data yang boleh dikirim; identitas pemilik hanya untuk admin.
        data = {
            "ticket": self.ticket,
            "title": self.title,
            "category": self.category,
            "location": self.location,
            "description": self.description,
            "has_photo": self.photo_name is not None,
            "status": self.status,
            "created_at": self.created_at.isoformat(),
            "history": [entry.public_data() for entry in self.history],
        }
        if include_owner:
            data["owner"] = self.owner.name
        return data


class ComplaintHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey("complaint.id"), nullable=False)
    actor_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    status = db.Column(db.String(20), nullable=False)
    note = db.Column(db.String(500), nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)

    def public_data(self) -> dict[str, str]:
        # Sediakan representasi riwayat yang dibutuhkan API tanpa mengekspos seluruh kolom model.
        return {"status": self.status, "note": self.note, "created_at": self.created_at.isoformat()}


class Announcement(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)
    category = db.Column(db.String(40), nullable=False)
    body = db.Column(db.String(5000), nullable=False)
    status = db.Column(db.String(10), nullable=False, default="draft")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)

    def public_data(self) -> dict[str, Any]:
        # Sediakan representasi pengumuman untuk API, terpisah dari struktur tabel database.
        return {"id": self.id, "title": self.title, "category": self.category, "body": self.body,
                "status": self.status, "created_at": self.created_at.isoformat()}


class AgendaEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)
    event_date = db.Column(db.String(10), nullable=False)
    event_time = db.Column(db.String(5), nullable=False)
    location = db.Column(db.String(120), nullable=False)
    description = db.Column(db.String(1000), nullable=False, default="")

    def public_data(self) -> dict[str, Any]:
        # Sediakan representasi agenda untuk API, terpisah dari struktur tabel database.
        return {"id": self.id, "title": self.title, "date": self.event_date, "time": self.event_time,
                "location": self.location, "description": self.description}


class Poll(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    question = db.Column(db.String(160), nullable=False)
    start_date = db.Column(db.String(10), nullable=False, default=lambda: utc_now().date().isoformat())
    end_date = db.Column(db.String(10), nullable=False)
    active = db.Column(db.Boolean, nullable=False, default=True)
    options = db.relationship("PollOption", backref="poll", cascade="all, delete-orphan")


class PollOption(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    poll_id = db.Column(db.Integer, db.ForeignKey("poll.id"), nullable=False)
    text = db.Column(db.String(120), nullable=False)
    votes = db.relationship("PollVote", backref="option", cascade="all, delete-orphan")


class PollVote(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    poll_id = db.Column(db.Integer, db.ForeignKey("poll.id"), nullable=False)
    option_id = db.Column(db.Integer, db.ForeignKey("poll_option.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    __table_args__ = (db.UniqueConstraint("poll_id", "user_id", name="one_vote_per_user_per_poll"),)


class Suggestion(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    title = db.Column(db.String(100), nullable=False)
    body = db.Column(db.String(2000), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)
    owner = db.relationship("User")


class EmergencyContact(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    phone = db.Column(db.String(24), nullable=False)
    description = db.Column(db.String(120), nullable=False)
    verified = db.Column(db.Boolean, nullable=False, default=False)


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    app = Flask(__name__)
    database_path = BASE_DIR / "instance" / "woroworo.sqlite3"
    database_path.parent.mkdir(parents=True, exist_ok=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("WOROWORO_SECRET_KEY") or secrets.token_hex(32),
        SQLALCHEMY_DATABASE_URI=os.environ.get("WOROWORO_DATABASE_URL", f"sqlite:///{database_path.as_posix()}"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("WOROWORO_COOKIE_SECURE", "").lower() == "true",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        MAX_CONTENT_LENGTH=5 * 1024 * 1024 + 128 * 1024,
        DEMO_CREDENTIALS_PATH=database_path.parent / "demo_credentials.json",
    )
    if test_config:
        app.config.update(test_config)
    db.init_app(app)

    with app.app_context():
        db.create_all()

    @app.before_request
    def enforce_csrf() -> Response | None:
        if request.path.startswith("/api/") and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            if request.path != "/api/auth/login" and "user_id" in session:
                token = request.headers.get("X-CSRF-Token", "")
                if not token or not secrets.compare_digest(token, session.get("csrf_token", "")):
                    return jsonify(error="Token keamanan tidak valid. Muat ulang halaman."), 403
        return None

    @app.errorhandler(413)
    def request_too_large(error: Exception) -> tuple[Response, int]:
        if request.path.startswith("/api/"):
            return jsonify(error="Ukuran permintaan terlalu besar (maksimal foto 5 MB)."), 413
        return jsonify(error="Permintaan terlalu besar."), 413

    def current_user() -> User | None:
        user_id = session.get("user_id")
        return db.session.get(User, user_id) if user_id else None

    def require_auth(*roles: str) -> Callable:
        def decorator(function: Callable) -> Callable:
            @wraps(function)
            def wrapped(*args: Any, **kwargs: Any) -> Any:
                user = current_user()
                if user is None or user.status != "active":
                    session.clear()
                    return jsonify(error="Autentikasi diperlukan."), 401
                if roles and user.role not in roles:
                    return jsonify(error="Anda tidak memiliki izin untuk tindakan ini."), 403
                return function(user, *args, **kwargs)
            return wrapped
        return decorator

    def json_body() -> dict[str, Any]:
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else {}

    def required_text(data: dict[str, Any], key: str, max_length: int) -> str | None:
        value = data.get(key)
        if not isinstance(value, str):
            return None
        value = value.strip()
        return value if value and len(value) <= max_length else None

    @app.get("/api/auth/session")
    def auth_session() -> Response:
        user = current_user()
        if user is None or user.status != "active":
            session.clear()
            return jsonify(user=None)
        token = session.setdefault("csrf_token", secrets.token_urlsafe(32))
        return jsonify(user=user.public_data(), csrf_token=token)

    @app.get("/api/demo-accounts")
    def demo_accounts() -> tuple[Response, int] | Response:
        credentials_path = Path(app.config["DEMO_CREDENTIALS_PATH"])
        if not credentials_path.is_file():
            return jsonify(accounts=[])
        try:
            data = json.loads(credentials_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            app.logger.exception("Could not read local demo account credentials.")
            return jsonify(error="Kredensial demo lokal tidak dapat dibaca."), 500
        accounts = data.get("accounts") if isinstance(data, dict) else None
        if not isinstance(accounts, list):
            return jsonify(error="Format kredensial demo lokal tidak valid."), 500
        return jsonify(accounts=accounts)

    @app.post("/api/auth/login")
    def login() -> tuple[Response, int] | Response:
        data = json_body()
        identity = data.get("identity", "")
        password = data.get("password", "")
        role = data.get("role")
        if not isinstance(identity, str) or not isinstance(password, str):
            return jsonify(error="Username/email dan kata sandi wajib diisi."), 400
        identity = identity.strip().lower()
        user = db.session.scalar(select(User).where(
            db.or_(db.func.lower(User.username) == identity, db.func.lower(User.email) == identity)
        ))
        if (user is None or user.status != "active" or not check_password_hash(user.password_hash, password)
                or role not in (None, user.role)):
            return jsonify(error="Identitas atau kata sandi salah, atau akun belum aktif."), 401
        session.clear()
        session["user_id"] = user.id
        session["csrf_token"] = secrets.token_urlsafe(32)
        session.permanent = True
        return jsonify(user=user.public_data(), csrf_token=session["csrf_token"])

    @app.post("/api/auth/logout")
    @require_auth()
    def logout(user: User) -> Response:
        session.clear()
        return jsonify(ok=True)

    @app.get("/api/complaints")
    @require_auth()
    def list_complaints(user: User) -> Response:
        query = select(Complaint).order_by(Complaint.created_at.desc())
        if user.role != "admin":
            query = query.where(Complaint.owner_id == user.id)
        return jsonify(items=[item.public_data(include_owner=user.role == "admin")
                              for item in db.session.scalars(query)])

    @app.post("/api/complaints")
    @require_auth("resident")
    def create_complaint(user: User) -> tuple[Response, int]:
        data = request.form.to_dict() if request.mimetype == "multipart/form-data" else json_body()
        fields = {key: required_text(data, key, limit) for key, limit in
                  (("title", 100), ("category", 40), ("location", 120), ("description", 1000))}
        if any(value is None for value in fields.values()):
            return jsonify(error="Judul, kategori, lokasi, dan uraian wajib diisi dengan batas panjang yang valid."), 400
        image = request.files.get("photo")
        photo_name = None
        if image and image.filename:
            contents = image.read(5 * 1024 * 1024 + 1)
            if len(contents) > 5 * 1024 * 1024:
                return jsonify(error="Ukuran foto maksimal 5 MB."), 413
            if contents.startswith(b"\xff\xd8\xff"):
                extension = ".jpg"
            elif contents.startswith(b"\x89PNG\r\n\x1a\n"):
                extension = ".png"
            else:
                return jsonify(error="Foto harus berupa gambar JPG atau PNG yang valid."), 400
            photo_name = f"{secrets.token_hex(16)}{extension}"
        ticket = f"WR-{utc_now().year}-{secrets.token_hex(4).upper()}"
        complaint = Complaint(ticket=ticket, owner_id=user.id, photo_name=photo_name, **fields)
        complaint.history.append(ComplaintHistory(actor_id=user.id, status="Menunggu", note="Laporan dibuat."))
        db.session.add(complaint)
        db.session.commit()
        if photo_name:
            upload_dir = Path(app.instance_path) / "private_uploads"
            upload_dir.mkdir(parents=True, exist_ok=True)
            (upload_dir / photo_name).write_bytes(contents)
        return jsonify(complaint=complaint.public_data()), 201

    @app.get("/api/complaints/<ticket>/photo")
    @require_auth()
    def complaint_photo(user: User, ticket: str) -> Response:
        complaint = db.session.scalar(select(Complaint).where(Complaint.ticket == ticket))
        if complaint is None or complaint.photo_name is None:
            abort(404)
        if user.role != "admin" and complaint.owner_id != user.id:
            return jsonify(error="Pengaduan tidak ditemukan."), 404
        return send_from_directory(Path(app.instance_path) / "private_uploads", complaint.photo_name)

    @app.patch("/api/complaints/<ticket>")
    @require_auth("admin")
    def update_complaint(user: User, ticket: str) -> tuple[Response, int] | Response:
        complaint = db.session.scalar(select(Complaint).where(Complaint.ticket == ticket))
        if complaint is None:
            return jsonify(error="Pengaduan tidak ditemukan."), 404
        data = json_body()
        status = data.get("status")
        note = data.get("note", "")
        allowed = {"Menunggu", "Diproses", "Selesai", "Ditolak"}
        if status not in allowed or not isinstance(note, str) or len(note.strip()) > 500:
            return jsonify(error="Status atau catatan tidak valid."), 400
        note = note.strip()
        if status in {"Selesai", "Ditolak"} and not note:
            return jsonify(error="Catatan wajib diisi saat pengaduan selesai atau ditolak."), 400
        complaint.status = status
        db.session.add(ComplaintHistory(complaint=complaint, actor_id=user.id, status=status, note=note))
        db.session.commit()
        return jsonify(complaint=complaint.public_data(include_owner=True))

    @app.get("/api/announcements")
    @require_auth()
    def list_announcements(user: User) -> Response:
        query = select(Announcement).order_by(Announcement.created_at.desc())
        if user.role != "admin":
            query = query.where(Announcement.status == "published")
        return jsonify(items=[item.public_data() for item in db.session.scalars(query)])

    @app.post("/api/announcements")
    @require_auth("admin")
    def create_announcement(user: User) -> tuple[Response, int]:
        data = json_body()
        title = required_text(data, "title", 100)
        category = required_text(data, "category", 40)
        body = required_text(data, "body", 5000)
        status = data.get("status", "published")
        if not title or not category or not body or status not in {"draft", "published"}:
            return jsonify(error="Judul, kategori, isi, atau status pengumuman tidak valid."), 400
        announcement = Announcement(title=title, category=category, body=body, status=status)
        db.session.add(announcement)
        db.session.commit()
        return jsonify(announcement=announcement.public_data()), 201

    @app.patch("/api/announcements/<int:announcement_id>")
    @require_auth("admin")
    def update_announcement(user: User, announcement_id: int) -> tuple[Response, int] | Response:
        announcement = db.session.get(Announcement, announcement_id)
        if announcement is None:
            return jsonify(error="Pengumuman tidak ditemukan."), 404
        status = json_body().get("status")
        if status not in {"draft", "published"}:
            return jsonify(error="Status pengumuman tidak valid."), 400
        announcement.status = status
        db.session.commit()
        return jsonify(announcement=announcement.public_data())

    @app.get("/api/agenda")
    @require_auth()
    def list_agenda(user: User) -> Response:
        return jsonify(items=[item.public_data() for item in db.session.scalars(
            select(AgendaEvent).order_by(AgendaEvent.event_date, AgendaEvent.event_time))])

    @app.post("/api/agenda")
    @require_auth("admin")
    def create_agenda(user: User) -> tuple[Response, int]:
        data = json_body()
        fields = {key: required_text(data, key, limit) for key, limit in
                  (("title", 100), ("date", 10), ("time", 5), ("location", 120))}
        description = data.get("description", "")
        if any(value is None for value in fields.values()) or not isinstance(description, str) or len(description) > 1000:
            return jsonify(error="Data agenda tidak valid."), 400
        item = AgendaEvent(title=fields["title"], event_date=fields["date"], event_time=fields["time"],
                           location=fields["location"], description=description.strip())
        db.session.add(item)
        db.session.commit()
        return jsonify(event=item.public_data()), 201

    @app.get("/api/polls")
    @require_auth()
    def list_polls(user: User) -> Response:
        polls = db.session.scalars(select(Poll).where(Poll.active.is_(True)).order_by(Poll.id.desc()))
        items = []
        for poll in polls:
            has_voted = db.session.scalar(select(PollVote.id).where(
                PollVote.poll_id == poll.id, PollVote.user_id == user.id
            )) is not None
            items.append({"id": poll.id, "question": poll.question, "start_date": poll.start_date,
                          "end_date": poll.end_date,
                          "has_voted": has_voted,
                          "options": [{"id": option.id, "text": option.text, "votes": len(option.votes)}
                                      for option in poll.options]})
        return jsonify(items=items)

    @app.post("/api/polls")
    @require_auth("admin")
    def create_poll(user: User) -> tuple[Response, int]:
        data = json_body()
        question = required_text(data, "question", 160)
        start_date = required_text(data, "start_date", 10)
        end_date = required_text(data, "end_date", 10)
        options = data.get("options")
        if not question or not start_date or not end_date or not isinstance(options, list) or not 2 <= len(options) <= 10:
            return jsonify(error="Polling memerlukan pertanyaan, tanggal akhir, dan 2-10 pilihan."), 400
        try:
            starts = date.fromisoformat(start_date)
            ends = date.fromisoformat(end_date)
        except ValueError:
            return jsonify(error="Tanggal polling tidak valid."), 400
        if starts > ends or ends < utc_now().date():
            return jsonify(error="Rentang polling tidak valid atau tanggal akhirnya sudah lewat."), 400
        clean_options = [option.strip() for option in options if isinstance(option, str) and option.strip()]
        if len(clean_options) != len(options) or any(len(option) > 120 for option in clean_options):
            return jsonify(error="Pilihan polling tidak valid."), 400
        poll = Poll(question=question, start_date=start_date, end_date=end_date,
                    options=[PollOption(text=text) for text in clean_options])
        db.session.add(poll)
        db.session.commit()
        return jsonify(id=poll.id), 201

    @app.post("/api/polls/<int:poll_id>/votes")
    @require_auth("resident")
    def vote(user: User, poll_id: int) -> tuple[Response, int] | Response:
        data = json_body()
        option_id = data.get("option_id")
        poll = db.session.get(Poll, poll_id)
        option = db.session.get(PollOption, option_id) if isinstance(option_id, int) else None
        today = utc_now().date().isoformat()
        if (poll is None or not poll.active or poll.start_date > today or poll.end_date < today
                or option is None or option.poll_id != poll.id):
            return jsonify(error="Polling atau pilihan tidak valid."), 400
        db.session.add(PollVote(poll_id=poll.id, option_id=option.id, user_id=user.id))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            if db.session.scalar(select(PollVote.id).where(
                    PollVote.poll_id == poll.id, PollVote.user_id == user.id)) is not None:
                return jsonify(error="Akun KK ini sudah memberikan suara."), 409
            raise
        return jsonify(ok=True)

    @app.post("/api/suggestions")
    @require_auth("resident")
    def create_suggestion(user: User) -> tuple[Response, int]:
        data = json_body()
        title = required_text(data, "title", 100)
        body = required_text(data, "body", 2000)
        if not title or not body:
            return jsonify(error="Judul dan uraian aspirasi wajib diisi."), 400
        item = Suggestion(user_id=user.id, title=title, body=body)
        db.session.add(item)
        db.session.commit()
        return jsonify(id=item.id), 201

    @app.get("/api/suggestions")
    @require_auth("admin")
    def list_suggestions(user: User) -> Response:
        items = db.session.scalars(select(Suggestion).order_by(Suggestion.created_at.desc()))
        return jsonify(items=[{"id": item.id, "title": item.title, "body": item.body,
                               "owner": item.owner.name, "created_at": item.created_at.isoformat()}
                              for item in items])

    @app.get("/api/contacts")
    @require_auth()
    def list_contacts(user: User) -> Response:
        query = select(EmergencyContact).order_by(EmergencyContact.id.desc())
        if user.role != "admin":
            query = query.where(EmergencyContact.verified.is_(True))
        return jsonify(items=[{"id": item.id, "name": item.name, "phone": item.phone,
                               "description": item.description, "verified": item.verified}
                              for item in db.session.scalars(query)])

    @app.post("/api/contacts")
    @require_auth("admin")
    def create_contact(user: User) -> tuple[Response, int]:
        data = json_body()
        name = required_text(data, "name", 80)
        phone = required_text(data, "phone", 24)
        description = required_text(data, "description", 120)
        if not name or not phone or not description:
            return jsonify(error="Nama, telepon, dan keterangan kontak wajib diisi."), 400
        item = EmergencyContact(name=name, phone=phone, description=description)
        db.session.add(item)
        db.session.commit()
        return jsonify(id=item.id, verified=False), 201

    @app.patch("/api/contacts/<int:contact_id>/verify")
    @require_auth("admin")
    def verify_contact(user: User, contact_id: int) -> tuple[Response, int] | Response:
        item = db.session.get(EmergencyContact, contact_id)
        if item is None:
            return jsonify(error="Kontak tidak ditemukan."), 404
        item.verified = True
        db.session.commit()
        return jsonify(ok=True)

    @app.get("/api/admin/users")
    @require_auth("admin")
    def list_users(user: User) -> Response:
        users = db.session.scalars(select(User).where(User.role == "resident").order_by(User.created_at.desc()))
        return jsonify(items=[{**item.public_data(), "phone": item.phone} for item in users])

    @app.post("/api/admin/users")
    @require_auth("admin")
    def create_resident(user: User) -> tuple[Response, int]:
        data = json_body()
        username = required_text(data, "username", 40)
        name = required_text(data, "name", 80)
        address = required_text(data, "address", 120)
        phone = required_text(data, "phone", 24)
        password = data.get("password")
        email = data.get("email")
        if not username or not name or not address or not phone or not isinstance(password, str) or len(password) < 12:
            return jsonify(error="Data wajib lengkap dan kata sandi awal minimal 12 karakter."), 400
        if email is not None and (not isinstance(email, str) or len(email) > 254):
            return jsonify(error="Email tidak valid."), 400
        resident = User(username=username.lower(), name=name, address=address, phone=phone,
                        email=email.strip().lower() if email else None,
                        password_hash=generate_password_hash(password), role="resident", status="pending")
        db.session.add(resident)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify(error="Username atau email sudah digunakan."), 409
        return jsonify(user=resident.public_data()), 201

    @app.patch("/api/admin/users/<int:user_id>/verify")
    @require_auth("admin")
    def verify_user(user: User, user_id: int) -> tuple[Response, int] | Response:
        resident = db.session.get(User, user_id)
        if resident is None or resident.role != "resident":
            return jsonify(error="Akun warga tidak ditemukan."), 404
        resident.status = "active"
        db.session.commit()
        return jsonify(user=resident.public_data())

    @app.cli.command("create-admin")
    @click.option("--username", prompt=True)
    @click.option("--name", prompt="Nama pengurus")
    @click.option("--email", prompt="Email (opsional)", default="", show_default=False)
    @click.password_option(confirmation_prompt=True)
    def create_admin(username: str, name: str, email: str, password: str) -> None:
        """Create an active administrator account without a hard-coded password."""
        if len(password) < 12:
            raise click.ClickException("Kata sandi harus minimal 12 karakter.")
        admin = User(username=username.strip().lower(), name=name.strip(), email=email.strip().lower() or None,
                     password_hash=generate_password_hash(password), role="admin", status="active")
        db.session.add(admin)
        try:
            db.session.commit()
        except IntegrityError as error:
            db.session.rollback()
            raise click.ClickException("Username atau email sudah digunakan.") from error
        click.echo(f"Akun pengurus {admin.username} berhasil dibuat.")

    @app.cli.command("seed-demo")
    @click.option("--resident-password", prompt="Kata sandi akun Nadya", hide_input=True,
                  confirmation_prompt=True)
    @click.option("--rt-password", prompt="Kata sandi akun RT/Pengurus", hide_input=True,
                  confirmation_prompt=True)
    def seed_demo(resident_password: str, rt_password: str) -> None:
        """Create temporary coursework accounts and ask for their demo passwords."""
        demo_accounts = (
            ("nadya", "Nadya", "resident", "nadya@gmail.com", resident_password),
            ("lusono", "Lusono", "admin", "Lusono@gmail.com", rt_password),
        )
        usernames = [username for username, _, _, _, _ in demo_accounts]
        emails = [email.lower() for _, _, _, email, _ in demo_accounts]
        existing = db.session.scalar(select(User.id).where(
            db.or_(User.username.in_(usernames), db.func.lower(User.email).in_(emails))
        ))
        if existing is not None:
            raise click.ClickException(
                "Akun uji coba sudah ada. Perintah ini tidak mereset kata sandi yang tersimpan."
            )

        credentials = []
        for username, name, role, email, password in demo_accounts:
            account = User(
                username=username,
                email=email,
                name=name,
                address="Alamat uji coba" if role == "resident" else "",
                phone="0800000000" if role == "resident" else "",
                password_hash=generate_password_hash(password),
                role=role,
                status="active",
            )
            db.session.add(account)
            credentials.append((email, password))

        try:
            db.session.commit()
        except IntegrityError as error:
            db.session.rollback()
            raise click.ClickException("Akun uji coba gagal dibuat karena terjadi konflik data.") from error

        credentials_path = Path(app.config["DEMO_CREDENTIALS_PATH"])
        try:
            credentials_path.parent.mkdir(parents=True, exist_ok=True)
            credentials_path.write_text(
                json.dumps({
                    "accounts": [
                        {"name": name, "role": role, "username": email, "password": password}
                        for _, name, role, email, password in demo_accounts
                    ],
                }, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError as error:
            for username, password in credentials:
                click.echo(f"Username: {username} | Kata sandi: {password}")
            raise click.ClickException(
                "Akun dibuat, tetapi kredensial tidak dapat disimpan untuk ditampilkan di halaman login."
            ) from error

        click.echo("Akun uji coba untuk tugas kuliah (simpan kredensial ini sementara):")
        for username, password in credentials:
            click.echo(f"Username: {username} | Kata sandi: {password}")
        click.echo("Kredensial demo tersedia di halaman login lokal; jangan gunakan di server publik.")

    # ABSTRAKSI: kelas dasar mendefinisikan kontrak umum, bukan detail untuk setiap halaman.
    class BasePageView(MethodView, ABC):
        """Kontrak umum untuk view yang menyajikan file dari direktori public."""
        # ENKAPSULASI: __public_dir adalah atribut privat; pemakai kelas menggunakan helper, bukan mengaksesnya langsung.
        __public_dir = PUBLIC_DIR

        @abstractmethod
        def get(self, filename: str | None = None) -> Response:
            # Kontrak abstrak: setiap kelas konkret wajib menentukan respons GET-nya sendiri.
            raise NotImplementedError

        def _serve_public_file(self, filename: str) -> Response:
            # Operasi internal bersama untuk menyajikan file dari lokasi yang disimpan oleh kelas.
            return send_from_directory(self.__public_dir, filename)

    # PEWARISAN: kedua view memperoleh kontrak get() dan helper _serve_public_file() dari BasePageView.
    class IndexPageView(BasePageView):
        def get(self, filename: str | None = None) -> Response:
            # POLIMORFISME: implementasi get() untuk URL utama selalu menyajikan halaman indeks.
            return self._serve_public_file("index.html")

    class StaticFileView(BasePageView):
        def get(self, filename: str | None = None) -> Response:
            # POLIMORFISME: implementasi get() yang sama namanya punya perilaku berbeda untuk file statis.
            if filename is None:
                abort(404)
            return self._serve_public_file(filename)

    # POLIMORFISME: Flask memakai get() berbeda sesuai kelas view pada URL.
    app.add_url_rule("/", view_func=IndexPageView.as_view("index"))
    app.add_url_rule("/<path:filename>", view_func=StaticFileView.as_view("static_files"))
    return app


app = create_app()



if __name__ == "__main__":
    port = int(os.environ.get("PORT", os.environ.get("WOROWORO_PORT", "5000")))
    app.run(
        host="0.0.0.0",
        port=port,
        debug=os.environ.get("FLASK_DEBUG") == "1"
    )
