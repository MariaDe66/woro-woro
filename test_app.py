import unittest
from datetime import date, timedelta
from pathlib import Path

from werkzeug.security import generate_password_hash

from app import Complaint, Poll, PollOption, User, create_app, db


class ApiTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "test-key-not-for-production",
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
        })
        self.demo_credentials_path = Path(self.app.instance_path) / f"demo-credentials-test-{id(self)}.json"
        self.app.config["DEMO_CREDENTIALS_PATH"] = self.demo_credentials_path
        self.client = self.app.test_client()
        with self.app.app_context():
            db.create_all()
            self.admin = User(
                username="pengurus", name="Pengurus RT",
                password_hash=generate_password_hash("password-admin-123"),
                role="admin", status="active",
            )
            self.resident = User(
                username="warga1", name="Warga Satu", address="Melati 1",
                password_hash=generate_password_hash("password-warga-123"),
                role="resident", status="active",
            )
            self.other_resident = User(
                username="warga2", name="Warga Dua",
                password_hash=generate_password_hash("password-warga-456"),
                role="resident", status="active",
            )
            db.session.add_all([self.admin, self.resident, self.other_resident])
            db.session.commit()
            self.resident_id = self.resident.id
            self.other_id = self.other_resident.id
            self.admin_id = self.admin.id

    def tearDown(self):
        if self.demo_credentials_path.exists():
            self.demo_credentials_path.unlink()

    def login(self, username, password, role):
        response = self.client.post("/api/auth/login", json={
            "identity": username, "password": password, "role": role,
        })
        self.assertEqual(response.status_code, 200, response.get_json())
        self.csrf = response.get_json()["csrf_token"]

    def post_json(self, path, data):
        return self.client.post(path, json=data, headers={"X-CSRF-Token": self.csrf})

    def patch_json(self, path, data):
        return self.client.patch(path, json=data, headers={"X-CSRF-Token": self.csrf})

    def test_login_rejects_bad_credentials_and_wrong_role(self):
        self.assertEqual(self.client.post("/api/auth/login", json={
            "identity": "warga1", "password": "wrong-password", "role": "resident",
        }).status_code, 401)
        self.assertEqual(self.client.post("/api/auth/login", json={
            "identity": "warga1", "password": "password-warga-123", "role": "admin",
        }).status_code, 401)

    def test_resident_only_sees_own_complaints(self):
        self.login("warga1", "password-warga-123", "resident")
        created = self.post_json("/api/complaints", {
            "title": "Lampu mati", "category": "Penerangan",
            "location": "Gang Melati", "description": "Lampu jalan padam.",
        })
        self.assertEqual(created.status_code, 201)
        ticket = created.get_json()["complaint"]["ticket"]
        with self.app.app_context():
            db.session.add(Complaint(
                ticket="WR-2026-OTHER", owner_id=self.other_id,
                title="Laporan tetangga", category="Lainnya",
                location="Gang Anggrek", description="Data privat",
            ))
            db.session.commit()
        response = self.client.get("/api/complaints")
        self.assertEqual(response.status_code, 200)
        items = response.get_json()["items"]
        self.assertEqual([item["ticket"] for item in items], [ticket])
        self.assertNotIn("owner", items[0])

    def test_only_admin_can_change_complaint_status_and_terminal_status_requires_note(self):
        with self.app.app_context():
            complaint = Complaint(
                ticket="WR-2026-001", owner_id=self.resident_id,
                title="Lampu", category="Penerangan", location="Melati", description="Padam",
            )
            db.session.add(complaint)
            db.session.commit()
        self.login("warga1", "password-warga-123", "resident")
        self.assertEqual(self.patch_json("/api/complaints/WR-2026-001", {
            "status": "Selesai", "note": "Sudah diperbaiki",
        }).status_code, 403)
        self.login("pengurus", "password-admin-123", "admin")
        response = self.patch_json("/api/complaints/WR-2026-001", {"status": "Selesai", "note": ""})
        self.assertEqual(response.status_code, 400)
        response = self.patch_json("/api/complaints/WR-2026-001", {
            "status": "Selesai", "note": "Lampu sudah diperbaiki.",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["complaint"]["history"][-1]["note"], "Lampu sudah diperbaiki.")

    def test_pending_user_cannot_login_until_admin_verifies(self):
        with self.app.app_context():
            pending = User(
                username="baru", name="Warga Baru", address="Jalan Baru", phone="0812",
                password_hash=generate_password_hash("password-baru-123"),
                role="resident", status="pending",
            )
            db.session.add(pending)
            db.session.commit()
            pending_id = pending.id
        denied = self.client.post("/api/auth/login", json={
            "identity": "baru", "password": "password-baru-123", "role": "resident",
        })
        self.assertEqual(denied.status_code, 401)
        self.login("pengurus", "password-admin-123", "admin")
        self.assertEqual(self.patch_json(f"/api/admin/users/{pending_id}/verify", {}).status_code, 200)
        accepted = self.client.post("/api/auth/login", json={
            "identity": "baru", "password": "password-baru-123", "role": "resident",
        })
        self.assertEqual(accepted.status_code, 200)

    def test_poll_vote_is_limited_to_one_per_account(self):
        with self.app.app_context():
            poll = Poll(question="Kapan rapat?", end_date=(date.today() + timedelta(days=30)).isoformat())
            poll.options = [PollOption(text="Rabu"), PollOption(text="Jumat")]
            db.session.add(poll)
            db.session.commit()
            poll_id = poll.id
            option_id = poll.options[0].id
        self.login("warga1", "password-warga-123", "resident")
        path = f"/api/polls/{poll_id}/votes"
        self.assertEqual(self.post_json(path, {"option_id": option_id}).status_code, 200)
        self.assertEqual(self.post_json(path, {"option_id": option_id}).status_code, 409)

    def test_draft_announcement_is_hidden_from_residents(self):
        self.login("pengurus", "password-admin-123", "admin")
        created = self.post_json("/api/announcements", {
            "title": "Draf internal", "category": "Informasi",
            "body": "Belum boleh tampil.", "status": "draft",
        })
        self.assertEqual(created.status_code, 201)
        announcement_id = created.get_json()["announcement"]["id"]
        self.assertEqual(len(self.client.get("/api/announcements").get_json()["items"]), 1)
        self.login("warga1", "password-warga-123", "resident")
        self.assertEqual(self.client.get("/api/announcements").get_json()["items"], [])
        self.login("pengurus", "password-admin-123", "admin")
        self.assertEqual(self.patch_json(f"/api/announcements/{announcement_id}", {
            "status": "published",
        }).status_code, 200)
        self.login("warga1", "password-warga-123", "resident")
        self.assertEqual(len(self.client.get("/api/announcements").get_json()["items"]), 1)

    def test_unverified_contact_is_hidden_from_residents(self):
        self.login("pengurus", "password-admin-123", "admin")
        created = self.post_json("/api/contacts", {
            "name": "Posko RT", "phone": "08123456789", "description": "Jam layanan",
        })
        self.assertEqual(created.status_code, 201)
        contact_id = created.get_json()["id"]
        self.assertEqual(self.client.get("/api/contacts").get_json()["items"][0]["verified"], False)
        self.login("warga1", "password-warga-123", "resident")
        self.assertEqual(self.client.get("/api/contacts").get_json()["items"], [])
        self.login("pengurus", "password-admin-123", "admin")
        self.assertEqual(self.patch_json(f"/api/contacts/{contact_id}/verify", {}).status_code, 200)
        self.login("warga1", "password-warga-123", "resident")
        self.assertEqual(len(self.client.get("/api/contacts").get_json()["items"]), 1)

    def test_mutation_requires_csrf_token(self):
        self.login("warga1", "password-warga-123", "resident")
        response = self.client.post("/api/complaints", json={
            "title": "Lampu mati", "category": "Penerangan",
            "location": "Melati", "description": "Padam",
        })
        self.assertEqual(response.status_code, 403)

    def test_seed_demo_command_creates_login_ready_accounts(self):
        result = self.app.test_cli_runner().invoke(
            args=["seed-demo"],
            input="qwerty\nqwerty\n12345678\n12345678\n",
        )
        self.assertEqual(result.exit_code, 0, result.output)
        credential_lines = [line for line in result.output.splitlines() if line.startswith("Username: ")]
        self.assertEqual(len(credential_lines), 2)
        displayed_accounts = {
            account["username"]: account
            for account in self.client.get("/api/demo-accounts").get_json()["accounts"]
        }
        for line in credential_lines:
            username, password = line.removeprefix("Username: ").split(" | Kata sandi: ")
            self.assertEqual(displayed_accounts[username]["password"], password)
            response = self.client.post("/api/auth/login", json={
                "identity": username, "password": password,
                "role": "admin" if username.lower() == "lusono@gmail.com" else "resident",
            })
            self.assertEqual(response.status_code, 200, response.get_json())


if __name__ == "__main__":
    unittest.main()
