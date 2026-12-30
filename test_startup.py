import builtins
import importlib.util
import json
import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch


class StartupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = patch.dict(os.environ, {
            "KHATMA_DB": str(Path(self.temp.name) / "test.db"),
            "BOT_TOKEN": "123456:UNUSED_TEST_TOKEN",
            "PYTHONANYWHERE_DOMAIN": "example.invalid",
            "HTTPS_PROXY": "http://unreachable.invalid:3128",
        })
        env.start()
        self.addCleanup(env.stop)
        real_import = builtins.__import__

        def without_telegram(name, *args, **kwargs):
            if name == "telegram" or name.startswith("telegram."):
                raise ModuleNotFoundError("Telegram is no longer a dependency")
            return real_import(name, *args, **kwargs)

        imports = patch("builtins.__import__", side_effect=without_telegram)
        imports.start()
        self.addCleanup(imports.stop)
        network = patch.object(
            socket.socket, "connect",
            side_effect=AssertionError("External networking is forbidden in startup tests"),
        )
        network.start()
        self.addCleanup(network.stop)
        spec = importlib.util.spec_from_file_location(
            "startup_app", Path(__file__).with_name("app.py")
        )
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.client = self.module.app.test_client()

    def test_wsgi_web_routes_work_without_telegram_or_network(self):
        for path in ("/", "/sw.js", "/api/check_update"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)
        self.assertEqual(self.client.get("/missing-khatma").status_code, 404)
        self.assertEqual(self.client.get("/favicon.ico").status_code, 404)

    def test_web_khatma_creation_login_and_booking_still_work(self):
        response = self.client.post("/api/khatma/create", json={
            "name": "Startup test", "admin_name": "Test admin", "admin_pin": "1234",
        })
        self.assertEqual(response.status_code, 200)
        khatma_id = response.get_json()["khatma_id"]
        self.assertEqual(self.client.get("/" + khatma_id).status_code, 200)
        response = self.client.post("/api/login", json={
            "name": "Reader", "pin": "5678", "khatma_id": khatma_id,
        })
        self.assertEqual(response.status_code, 200)
        response = self.client.post("/api/join", json={
            "name": "Reader", "pin": "5678", "khatma_id": khatma_id, "hizb": 1,
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["success"])

    def test_retired_webhook_does_not_acknowledge_updates(self):
        response = self.client.post("/" + os.environ["BOT_TOKEN"], json={"update_id": 1})
        self.assertEqual(response.status_code, 405)

    def test_developer_deletion_removes_logs_and_plans_only_for_selected_khatmas(self):
        db = self.module.db
        conn = db.get_connection()
        try:
            for kid in ("single", "bulk", "keep"):
                conn.execute("INSERT INTO khatmas (id, name) VALUES (?, ?)", (kid, kid))
                conn.execute(
                    "INSERT INTO activity_log (khatma_id, action) VALUES (?, ?)",
                    (kid, "test"),
                )
                conn.execute(
                    "INSERT INTO rotation_plans VALUES (?, ?, ?, ?)",
                    (kid, 1, 1, "{}"),
                )
            conn.commit()
        finally:
            conn.close()

        headers = {"X-Dev-Key": self.module.DEV_ACCESS_KEY}
        for path, payload in (
            ("/api/dev/khatma/delete", {"khatma_id": "single"}),
            ("/api/dev/khatmas/bulk_delete", {"ids": ["bulk"]}),
        ):
            response = self.client.post(path, json=payload, headers=headers)
            self.assertEqual(response.status_code, 200)

        conn = db.get_connection()
        try:
            for table in ("activity_log", "rotation_plans"):
                with self.subTest(table=table):
                    ids = conn.execute(f"SELECT khatma_id FROM {table}").fetchall()
                    self.assertEqual(ids, [("keep",)])
        finally:
            conn.close()

    def test_developer_filters_before_pagination_and_history_requires_auth(self):
        db = self.module.db
        conn = db.get_connection()
        try:
            for kid, updated in (("a", "2024-01-01 12:00:00"), ("b", 1893499200), ("c", 1893499200)):
                conn.execute("INSERT INTO khatmas (id, name, updated_at) VALUES (?, ?, ?)", (kid, kid, updated))
            for kid in ("b", "c"):
                conn.execute("INSERT INTO completed_hizb (khatma_id, user_id, hizb_number) VALUES (?, 1, 1)", (kid,))
            conn.execute("INSERT INTO activity_log (khatma_id, action) VALUES (?, ?)", ("b", "test"))
            conn.commit()
        finally:
            conn.close()
        headers = {"X-Dev-Key": self.module.DEV_ACCESS_KEY}
        response = self.client.get(
            "/api/dev/khatmas?limit=1&page=2&min_progress=1&active_since=2029-01-01&sort=name",
            headers=headers,
        )
        self.assertEqual([k["id"] for k in response.get_json()["khatmas"]], ["c"])
        self.assertEqual(self.client.get("/api/dev/khatma/history?khatma_id=b").status_code, 401)
        history = self.client.get("/api/dev/khatma/history?khatma_id=b", headers=headers).get_json()
        self.assertEqual([log["action"] for log in history["logs"]], ["test"])
        self.assertEqual(history["schedule"]["mode"], "open")
        self.assertEqual(self.client.get("/api/dev/khatma/history?khatma_id=missing", headers=headers).status_code, 404)

    def test_developer_history_includes_rotation_assignments(self):
        created = self.client.post("/api/khatma/create", json={
            "name": "Rotation", "admin_name": "Organizer", "admin_pin": "1234",
            "rules": {"mode": "rotation"}, "participants": "Alice: 2",
        }).get_json()
        kid = created["khatma_id"]
        self.module.db.initialize_rotation(kid)
        response = self.client.get(
            "/api/dev/khatma/history", query_string={"khatma_id": kid},
            headers={"X-Dev-Key": self.module.DEV_ACCESS_KEY},
        )
        self.assertEqual(response.status_code, 200)
        schedule = response.get_json()["schedule"]
        self.assertEqual(schedule["mode"], "rotation")
        alice = next(entry for entry in schedule["rounds"][0]["entries"] if entry["name"] == "Alice")
        self.assertEqual(alice["hizbs"], [1, 2])

    def test_rotation_waits_for_explicit_start_and_keeps_individual_counts(self):
        response = self.client.post("/api/khatma/create", json={
            "name": "Rotation", "admin_name": "Organizer", "admin_pin": "1234",
            "rules": {"mode": "rotation", "rotation_start_date": "2020-01-01"},
            "participants": "Alice: 3\nBob: 2",
        })
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        kid = data["khatma_id"]
        db = self.module.db
        self.assertFalse(data["rotation_started"])
        self.assertEqual(db.get_status(kid)[1], 0)
        self.assertEqual(db.process_due_rounds(kid), [])
        self.assertEqual(db.get_khatma_rules(kid)["current_round"], 0)

        members = {m["name"]: m for m in db.get_khatma_members(kid)}
        db.update_khatma_member(kid, members["Alice"]["user_id"], per_person=4)
        db.initialize_rotation(kid)
        board = db.get_khatma_assignment_board(kid)
        counts = {u["name"]: u["active"] for u in board["users"]}
        self.assertEqual(counts["Alice"], 4)
        self.assertEqual(counts["Bob"], 2)
        self.assertEqual(counts["Organizer"], 0)
        response = self.client.post("/api/admin/member/update", json={
            "khatma_id": kid, "admin_uid": data["admin_uid"], "admin_pin": "1234",
            "uid": members["Alice"]["user_id"], "per_person": 5,
        })
        self.assertEqual(response.status_code, 200)
        board = db.get_khatma_assignment_board(kid)
        self.assertEqual(next(u["active"] for u in board["users"] if u["name"] == "Alice"), 4)

    def test_rotation_rejects_excess_capacity_before_clearing_assignments(self):
        data = self.client.post("/api/khatma/create", json={
            "name": "Rotation", "admin_name": "Organizer", "admin_pin": "1234",
            "rules": {"mode": "rotation"},
            "participants": "Alice: 40\nBob: 20",
        }).get_json()
        kid = data["khatma_id"]
        db = self.module.db
        bob = next(m for m in db.get_khatma_members(kid) if m["name"] == "Bob")
        with self.assertRaisesRegex(ValueError, "60"):
            db.update_khatma_member(kid, bob["user_id"], per_person=30)
        self.assertFalse(db.get_khatma_rules(kid)["rotation_started"])

    def test_rotation_catchup_and_history_use_only_completed_reading(self):
        data = self.client.post("/api/khatma/create", json={
            "name": "Rotation", "admin_name": "Organizer", "admin_pin": "1234",
            "rules": {"mode": "rotation", "auto_complete_eod": 0},
            "participants": "Alice: 10\nBob: 2",
        }).get_json()
        kid, db = data["khatma_id"], self.module.db
        members = {m["name"]: m["user_id"] for m in db.get_khatma_members(kid)}
        db.initialize_rotation(kid)

        def assigned():
            conn = db.get_connection()
            try:
                return {(int(u), int(h)) for u, h in conn.execute(
                    "SELECT user_id, hizb_number FROM hizb_assignments WHERE khatma_id = ?", (kid,))}
            finally:
                conn.close()

        def complete_all():
            for uid, h in assigned():
                self.assertTrue(db.mark_done(uid, h, kid))

        complete_all()
        db.close_round(kid, complete_pending=False)
        second = assigned()
        self.assertEqual({h for u, h in second if u == members["Alice"]}, set(range(11, 21)))
        self.assertEqual({h for u, h in second if u == members["Bob"]}, {21, 22})
        complete_all()
        db.close_round(kid, complete_pending=False)
        third = assigned()
        self.assertEqual({h for u, h in third if u == members["Bob"]}, {13, 14})
        history = db.get_rotation_schedule(kid)
        self.assertEqual([r["coverage"] for r in history["rounds"]], [12, 12, 0])
        self.assertEqual(next(m["total"] for m in history["members"] if m["name"] == "Bob"), 4)
        conn = db.get_connection()
        try:
            self.assertEqual(conn.execute("SELECT total_khatmas FROM khatmas WHERE id = ?", (kid,)).fetchone()[0], 0)
        finally:
            conn.close()

    def test_unfinished_assignment_is_offered_again(self):
        data = self.client.post("/api/khatma/create", json={
            "name": "Rotation", "admin_name": "Organizer", "admin_pin": "1234",
            "rules": {"mode": "rotation", "auto_complete_eod": 0},
            "participants": "Alice: 2",
        }).get_json()
        kid, db = data["khatma_id"], self.module.db
        db.initialize_rotation(kid)
        db.close_round(kid, complete_pending=False)
        conn = db.get_connection()
        try:
            actual = {h for (h,) in conn.execute(
                "SELECT hizb_number FROM hizb_assignments WHERE khatma_id = ?", (kid,))}
        finally:
            conn.close()
        self.assertEqual(actual, {1, 2})

    def test_full_round_repeats_are_recorded_and_catchup_wins(self):
        data = self.client.post("/api/khatma/create", json={
            "name": "Rotation", "admin_name": "Organizer", "admin_pin": "1234",
            "rules": {"mode": "rotation", "auto_complete_eod": 0},
            "participants": "Alice: 40\nBob: 20",
        }).get_json()
        kid, db = data["khatma_id"], self.module.db
        bob = next(m["user_id"] for m in db.get_khatma_members(kid) if m["name"] == "Bob")
        db.initialize_rotation(kid)
        for _ in range(2):
            conn = db.get_connection()
            try:
                pairs = conn.execute("SELECT user_id, hizb_number FROM hizb_assignments WHERE khatma_id = ?",
                                     (kid,)).fetchall()
            finally:
                conn.close()
            self.assertEqual(len(pairs), 60)
            for uid, h in pairs:
                self.assertTrue(db.mark_done(uid, h, kid))
            db.close_round(kid, complete_pending=False)
        history = db.get_rotation_schedule(kid)
        alice_round_two = next(e for e in history["rounds"][1]["entries"] if e["name"] == "Alice")
        self.assertEqual(len(alice_round_two["repeats"]), 20)
        conn = db.get_connection()
        try:
            bobs_reading = {h for (h,) in conn.execute(
                "SELECT hizb_number FROM hizb_assignments WHERE khatma_id = ? AND user_id = ?", (kid, bob))}
            count = conn.execute("SELECT total_khatmas FROM khatmas WHERE id = ?", (kid,)).fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(bobs_reading, set(range(1, 21)))
        self.assertEqual(count, 2)

    def test_fallback_skip_does_not_repeat(self):
        data = self.client.post("/api/khatma/create", json={
            "name": "Rotation", "admin_name": "Organizer", "admin_pin": "1234",
            "rules": {"mode": "rotation", "auto_complete_eod": 0},
            "participants": "Alice: 40\nBob: 20",
        }).get_json()
        kid, db = data["khatma_id"], self.module.db
        db.update_khatma_rules(kid, rotation_fallback="skip")
        db.initialize_rotation(kid)
        conn = db.get_connection()
        try:
            pairs = conn.execute("SELECT user_id, hizb_number FROM hizb_assignments WHERE khatma_id = ?",
                                 (kid,)).fetchall()
        finally:
            conn.close()
        for uid, h in pairs:
            self.assertTrue(db.mark_done(uid, h, kid))
        db.close_round(kid, complete_pending=False)
        history = db.get_rotation_schedule(kid)
        second = history["rounds"][1]
        self.assertTrue(all(not e["repeats"] for e in second["entries"]))
        self.assertLess(sum(len(e["hizbs"]) for e in second["entries"]), 60)

    def test_immediate_count_change_preserves_completed_and_other_assignments(self):
        data = self.client.post("/api/khatma/create", json={
            "name": "Rotation", "admin_name": "Organizer", "admin_pin": "1234",
            "rules": {"mode": "rotation"}, "participants": "Alice: 3\nBob: 2",
        }).get_json()
        kid, db = data["khatma_id"], self.module.db
        members = {m["name"]: m["user_id"] for m in db.get_khatma_members(kid)}
        db.update_khatma_rules(kid, rotation_count_timing="immediate")
        db.initialize_rotation(kid)
        self.assertTrue(db.mark_done(members["Alice"], 1, kid))
        db.update_khatma_member(kid, members["Alice"], per_person=4)
        conn = db.get_connection()
        try:
            pairs = {(uid, h) for uid, h in conn.execute(
                "SELECT user_id, hizb_number FROM hizb_assignments WHERE khatma_id = ?", (kid,))}
        finally:
            conn.close()
        self.assertEqual({h for u, h in pairs if u == members["Bob"]}, {4, 5})
        self.assertEqual(len([h for u, h in pairs if u == members["Alice"]]), 3)
        self.assertNotIn((members["Alice"], 1), pairs)

    def test_assigned_progress_and_group_cycle(self):
        data = self.client.post("/api/khatma/create", json={
            "name": "Rotation", "admin_name": "Organizer", "admin_pin": "1234",
            "rules": {"mode": "rotation"}, "participants": "Alice: 1\nBob: 1",
        }).get_json()
        kid, db = data["khatma_id"], self.module.db
        members = {m["name"]: m["user_id"] for m in db.get_khatma_members(kid)}
        db.update_khatma_rules(kid, rotation_read_mode="assigned", rotation_cycle_scope="group")
        db.initialize_rotation(kid)
        history = db.get_rotation_schedule(kid)
        self.assertEqual(next(m["total"] for m in history["members"] if m["name"] == "Alice"), 1)
        with self.assertRaises(ValueError):
            db.update_khatma_rules(kid, rotation_read_mode="completed")

    def test_group_cycle_waits_for_every_reader(self):
        data = self.client.post("/api/khatma/create", json={
            "name": "Rotation", "admin_name": "Organizer", "admin_pin": "1234",
            "rules": {"mode": "rotation"}, "participants": "Alice: 1\nBob: 1",
        }).get_json()
        kid, db = data["khatma_id"], self.module.db
        members = {m["name"]: m["user_id"] for m in db.get_khatma_members(kid)}
        db.update_khatma_rules(kid, rotation_read_mode="assigned", rotation_cycle_scope="group")
        conn = db.get_connection()
        try:
            for rnd in (1, 2):
                for name in ("Alice", "Bob"):
                    numbers = list(range(1, 61)) if (rnd, name) in ((1, "Alice"), (2, "Bob")) else []
                    plan = {"assigned": numbers, "wanted": numbers, "blocked": [], "next_cursor": 1}
                    conn.execute("INSERT INTO rotation_plans VALUES (?, ?, ?, ?)",
                                 (kid, rnd, members[name], json.dumps(plan)))
            conn.commit()
            after_one = db.rotation_progress(conn, kid, before_round=2)
            self.assertEqual(len(after_one[members["Alice"]]["read"]), 60)
            self.assertEqual(after_one[members["Alice"]]["cycles"], 0)
            after_two = db.rotation_progress(conn, kid)
            self.assertEqual(after_two[members["Alice"]]["cycles"], 1)
            self.assertEqual(after_two[members["Bob"]]["cycles"], 1)
            self.assertEqual(len(after_two[members["Alice"]]["read"]), 0)
        finally:
            conn.close()

    def test_adding_participants_over_capacity_is_rejected(self):
        data = self.client.post("/api/khatma/create", json={
            "name": "Rotation", "admin_name": "Organizer", "admin_pin": "1234",
            "rules": {"mode": "rotation"}, "participants": "Alice: 59",
        }).get_json()
        response = self.client.post("/api/admin/members/add", json={
            "khatma_id": data["khatma_id"], "admin_uid": data["admin_uid"], "admin_pin": "1234",
            "names": "Bob", "per_person": 2,
        })
        self.assertEqual(response.status_code, 400)
        names = {m["name"] for m in self.module.db.get_khatma_members(data["khatma_id"])}
        self.assertNotIn("Bob", names)


if __name__ == "__main__":
    unittest.main()
