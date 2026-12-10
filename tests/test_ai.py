import os
import secrets
import tempfile
import unittest
import uuid

fd, db_path = tempfile.mkstemp()
os.close(fd)
os.environ.setdefault("WARBRIDGE_DB", db_path)
os.environ.setdefault("SECRET_KEY", "test-secret")
os.environ.setdefault("WARBRIDGE_ENV", "test")
os.environ["WARBRIDGE_AI_PROVIDER"] = "local"

from app import app, get_db, utcnow


class WarBridgeAiIntegrationTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        self.client = app.test_client()
        csrf = self.client.get("/api/csrf").get_json()["csrfToken"]
        self.csrf = {"X-CSRF-Token": csrf}
        with app.app_context():
            get_db().execute("DELETE FROM rate_limit_events")
            get_db().commit()

    def create_user(self, role, verified=True, name=None):
        suffix = uuid.uuid4().hex[:8]
        with app.app_context():
            cur = get_db().execute(
                """INSERT INTO users(name,email,password_hash,role,verified,created_at)
                   VALUES(?,?,?,?,?,?)""",
                (name or f"Test {role} {suffix}", f"{suffix}@example.test", "unused", role, int(verified), utcnow()),
            )
            get_db().commit()
            return cur.lastrowid

    def authenticate(self, user_id):
        token = secrets.token_urlsafe(32)
        with self.client.session_transaction() as session:
            session.clear()
            session["user_id"] = user_id
            session["csrf_token"] = token
        self.csrf = {"X-CSRF-Token": token}

    def test_ai_status_and_public_civilian_ai_endpoints(self):
        status = self.client.get("/api/ai/status")
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.get_json()["status"], "ready")

        ngo_id = self.create_user("NGO", verified=True, name="Relief Partner")
        with app.app_context():
            db = get_db()
            db.execute(
                """INSERT INTO shelters(ngo_id,name,city,area,beds_available,women_safe,family_friendly,verified,updated_at)
                   VALUES(?,?,?,?,5,1,1,1,?)""",
                (ngo_id, "Safe Haven Jaipur", "Jaipur", "Central", utcnow()),
            )
            db.execute(
                """INSERT INTO services(ngo_id,name,category,city,opening_hours,verified,updated_at)
                   VALUES(?,?,?,?,?,1,?)""",
                (ngo_id, "Jaipur Medical Aid", "Medical", "Jaipur", "24/7", utcnow()),
            )
            db.execute(
                """INSERT INTO alerts(ngo_id,title,message,type,updated_at,created_at)
                   VALUES(?,?,?,?,?,?)""",
                (ngo_id, "Water Distribution", "Clean drinking water trucks at Central Ward.", "Food", utcnow(), utcnow()),
            )
            db.commit()

        finder = self.client.post(
            "/api/ai/resource-finder",
            headers=self.csrf,
            json={"query": "women-safe shelter in Jaipur for family"},
        )
        self.assertEqual(finder.status_code, 200)
        finder_json = finder.get_json()
        self.assertTrue(finder_json["recommendations"])
        self.assertEqual(finder_json["recommendations"][0]["title"], "Safe Haven Jaipur")

        first_aid = self.client.post(
            "/api/ai/first-aid",
            headers=self.csrf,
            json={"situation": "child burned hand with boiling water", "language": "hi"},
        )
        self.assertEqual(first_aid.status_code, 200)
        fa_json = first_aid.get_json()
        self.assertEqual(fa_json["matched_guides"][0]["id"], "burns")
        self.assertTrue(fa_json["matched_guides"][0]["medically_reviewed"])
        self.assertTrue(fa_json["matched_guides"][0]["localized_summary"])

        alert_summary = self.client.get("/api/ai/alerts/summary?language=en")
        self.assertEqual(alert_summary.status_code, 200)
        self.assertIn("Water Distribution", alert_summary.get_json()["summary"])

        simplified = self.client.post(
            "/api/ai/simplify",
            headers=self.csrf,
            json={"text": "Clean drinking water trucks are available at Central Ward from 09:00 to 18:00 daily.", "target_language": "en"},
        )
        self.assertEqual(simplified.status_code, 200)
        self.assertTrue(simplified.get_json()["simplified"])

    def test_sms_command_parsing_and_resource_request_dedup(self):
        sms_food = self.client.post(
            "/api/sms/incoming",
            headers=self.csrf,
            json={"message": "FOOD 04 Jaipur urgent", "phone": "+919876543210"},
        )
        self.assertEqual(sms_food.status_code, 201)
        sms_json = sms_food.get_json()
        self.assertEqual(sms_json["intent"], "resource_request")
        self.assertEqual(sms_json["extracted"]["category"], "food")
        self.assertEqual(sms_json["extracted"]["quantity"], 4)
        self.assertTrue(sms_json["created_id"])

        civilian_id = self.create_user("DISPLACED", verified=True)
        self.authenticate(civilian_id)
        req1 = self.client.post(
            "/api/resource-requests",
            headers=self.csrf,
            json={"raw_text": "Need 10 liters of drinking water in North Ward urgent"},
        )
        self.assertEqual(req1.status_code, 201)
        self.assertEqual(req1.get_json()["request"]["category"], "drinking_water")
        self.assertEqual(req1.get_json()["request"]["quantity"], 10)
        self.assertEqual(req1.get_json()["request"]["urgency"], "high")

        req2 = self.client.post(
            "/api/resource-requests",
            headers=self.csrf,
            json={"raw_text": "Need 10 liters of drinking water in North Ward urgent"},
        )
        self.assertEqual(req2.status_code, 201)
        self.assertEqual(req2.get_json()["request"]["duplicate_of_id"], req1.get_json()["request"]["id"])

    def test_inventory_ai_analysis_and_matching_allocation_workflow(self):
        civilian_id = self.create_user("DISPLACED")
        self.authenticate(civilian_id)
        res_req = self.client.post(
            "/api/resource-requests",
            headers=self.csrf,
            json={"raw_text": "Urgent need 6 liters drinking water in Jaipur", "city": "Jaipur"},
        )
        self.assertEqual(res_req.status_code, 201)
        req_id = res_req.get_json()["request"]["id"]

        ngo_id = self.create_user("NGO", verified=True)
        self.authenticate(ngo_id)
        created_item = self.client.post(
            "/api/inventory",
            headers=self.csrf,
            json={
                "name": "Bottled Water",
                "category": "Drinking water",
                "unit": "liters",
                "available_quantity": 10,
                "low_stock_threshold": 5,
                "city": "Jaipur",
            },
        )
        self.assertEqual(created_item.status_code, 201)
        item_id = created_item.get_json()["item"]["id"]

        consume = self.client.patch(
            f"/api/inventory/{item_id}",
            headers=self.csrf,
            json={"action": "consume", "quantity": 2},
        )
        self.assertEqual(consume.status_code, 200)
        self.assertEqual(consume.get_json()["item"]["available_quantity"], 8)

        inv_ai = self.client.post("/api/inventory/ai-analysis", headers=self.csrf, json={})
        self.assertEqual(inv_ai.status_code, 200)
        self.assertEqual(inv_ai.get_json()["total_items"], 1)

        suggest = self.client.post("/api/allocations/suggest", headers=self.csrf, json={})
        self.assertEqual(suggest.status_code, 200)
        self.assertGreaterEqual(suggest.get_json()["created_count"], 1)

        allocs = self.client.get("/api/allocations").get_json()["allocations"]
        self.assertTrue(allocs)
        alloc_id = allocs[0]["id"]
        self.assertEqual(allocs[0]["status"], "Suggested")

        approve = self.client.post(f"/api/allocations/{alloc_id}/approve", headers=self.csrf, json={})
        self.assertEqual(approve.status_code, 200)
        self.assertEqual(approve.get_json()["status"], "Approved")

        dispatch = self.client.post(f"/api/allocations/{alloc_id}/dispatch", headers=self.csrf, json={})
        self.assertEqual(dispatch.status_code, 200)
        self.assertEqual(dispatch.get_json()["status"], "Dispatched")

        inv_after = self.client.get("/api/inventory").get_json()["items"][0]
        self.assertEqual(inv_after["available_quantity"], 2)
        self.assertEqual(inv_after["consumed_quantity"], 8)

        cap = self.client.get("/api/provider/capacity-analysis")
        self.assertEqual(cap.status_code, 200)
        referral = self.client.post(
            "/api/provider/intake-referral",
            headers=self.csrf,
            json={"intake_text": "Need medical support in Jaipur"},
        )
        self.assertEqual(referral.status_code, 200)
        self.assertIn("recommended_facilities", referral.get_json())

    def test_verification_ai_admin_assistant_anomalies_and_reports(self):
        ngo_id = self.create_user("NGO", verified=False, name="Hope Relief Society")
        self.authenticate(ngo_id)
        doc_resp = self.client.post(
            "/api/verification/documents",
            headers=self.csrf,
            json={
                "document_type": "Registration Certificate",
                "document_name": "hope-reg.txt",
                "submitted_reg_number": "NGO-2026-991",
                "submitted_address": "12 Relief Road, Jaipur",
                "document_text": "Organization: Hope Relief Society\nRegistration No: NGO-2026-991\nAddress: 12 Relief Road, Jaipur",
            },
        )
        self.assertEqual(doc_resp.status_code, 201)
        self.assertEqual(doc_resp.get_json()["ai_analysis"]["extracted_registration_number"], "NGO-2026-991")

        # Non-admin blocked from admin AI endpoints
        self.assertEqual(self.client.get("/api/admin/intelligence").status_code, 403)
        self.assertEqual(self.client.get("/api/admin/anomalies").status_code, 403)
        self.assertEqual(self.client.post("/api/admin/assistant", headers=self.csrf, json={"question": "Show SOS"}).status_code, 403)

        admin_id = self.create_user("ADMIN", verified=True)
        self.authenticate(admin_id)

        ai_ver = self.client.get(f"/api/admin/verifications/{ngo_id}/ai-summary")
        self.assertEqual(ai_ver.status_code, 200)
        self.assertTrue(ai_ver.get_json()["has_documents"])
        self.assertEqual(ai_ver.get_json()["extracted_org_name"], "Hope Relief Society")

        intel = self.client.get("/api/admin/intelligence")
        self.assertEqual(intel.status_code, 200)
        self.assertIn("supply_demand_gaps", intel.get_json())

        anomalies = self.client.get("/api/admin/anomalies")
        self.assertEqual(anomalies.status_code, 200)
        self.assertIn("anomalies", anomalies.get_json())

        for q in (
            "Which areas have the highest demand for food?",
            "Show pending SOS requests.",
            "Which shelters are nearing capacity?",
            "Which NGOs have not updated inventory?",
            "Summarise today's unfulfilled requests.",
        ):
            ans = self.client.post("/api/admin/assistant", headers=self.csrf, json={"question": q})
            self.assertEqual(ans.status_code, 200)
            self.assertTrue(ans.get_json()["read_only"])
            self.assertTrue(ans.get_json()["answer"])

        rep = self.client.post(
            "/api/admin/reports/generate",
            headers=self.csrf,
            json={"date_range": "daily", "report_type": "Summary"},
        )
        self.assertEqual(rep.status_code, 200)
        self.assertIn("# WarBridge Summary Report", rep.get_json()["markdown"])

    def test_incognito_cookieless_bearer_session_and_csrf_protection(self):
        # Simulate a browser blocking third-party cookies completely
        cookieless = app.test_client(use_cookies=False)
        csrf_resp = cookieless.get("/api/csrf")
        self.assertEqual(csrf_resp.status_code, 200)
        csrf_token = csrf_resp.get_json()["csrfToken"]

        # Invalid CSRF must still be rejected
        bad_reg = cookieless.post(
            "/api/auth/register",
            headers={"X-CSRF-Token": "forged-token"},
            json={
                "name": "Forged Partner",
                "email": f"forged-{uuid.uuid4().hex[:6]}@example.test",
                "password": "ValidPassword123!",
                "role": "HOST",
            },
        )
        self.assertEqual(bad_reg.status_code, 403)

        # Valid signed CSRF succeeds even without session cookie and issues sessionToken
        reg = cookieless.post(
            "/api/auth/register",
            headers={"X-CSRF-Token": csrf_token},
            json={
                "name": f"Incognito Host {uuid.uuid4().hex[:6]}",
                "email": f"incognito-{uuid.uuid4().hex[:6]}@example.test",
                "password": "ValidPassword123!",
                "role": "HOST",
            },
        )
        self.assertEqual(reg.status_code, 200)
        reg_json = reg.get_json()
        self.assertIn("sessionToken", reg_json)
        bearer = reg_json["sessionToken"]

        # Verify Bearer sessionToken authenticates /api/auth/me & /api/inventory without cookies
        me_resp = cookieless.get("/api/auth/me", headers={"Authorization": f"Bearer {bearer}"})
        self.assertEqual(me_resp.status_code, 200)
        self.assertEqual(me_resp.get_json()["user"]["role"], "HOST")

        inv_resp = cookieless.get("/api/inventory", headers={"Authorization": f"Bearer {bearer}"})
        self.assertEqual(inv_resp.status_code, 200)

    def test_service_provider_type_persistence_service_publishing_and_missed_call_api(self):
        # Register a Service Provider (HOST) with explicit provider_type
        reg = self.client.post(
            "/api/auth/register",
            headers=self.csrf,
            json={
                "name": f"City Medical Centre {uuid.uuid4().hex[:6]}",
                "email": f"smc-{uuid.uuid4().hex[:6]}@example.test",
                "password": "ValidPassword123!",
                "role": "HOST",
                "provider_type": "Hospital / Medical Organisation",
            },
        )
        self.assertEqual(reg.status_code, 200)
        host_user = reg.get_json()["user"]
        self.assertEqual(host_user["role"], "HOST")
        self.assertEqual(host_user["provider_type"], "Hospital / Medical Organisation")
        host_id = host_user["id"]

        # Verify HOST via admin
        admin_id = self.create_user("ADMIN", verified=True)
        self.authenticate(admin_id)
        verify_resp = self.client.post(
            f"/api/admin/users/{host_id}/verify",
            headers=self.csrf,
            json={},
        )
        self.assertEqual(verify_resp.status_code, 200)

        # Authenticate as HOST and create/manage a service listing
        self.authenticate(host_id)
        me_resp = self.client.get("/api/auth/me")
        self.assertEqual(me_resp.get_json()["user"]["provider_type"], "Hospital / Medical Organisation")

        svc_resp = self.client.post(
            "/api/services",
            headers=self.csrf,
            json={
                "name": "Mobile Trauma Clinic",
                "category": "Medical",
                "city": "Jaipur",
                "opening_hours": "24 hours",
                "contact": "9876543210",
                "address": "MI Road, Jaipur",
            },
        )
        self.assertEqual(svc_resp.status_code, 201)
        svc_id = svc_resp.get_json()["id"]

        upd_resp = self.client.patch(
            f"/api/listings/service/{svc_id}",
            headers=self.csrf,
            json={
                "name": "Mobile Trauma Clinic Updated",
                "category": "Healthcare",
                "city": "Jaipur",
                "opening_hours": "08:00-22:00",
                "contact": "9876543210",
                "address": "MI Road, Jaipur",
            },
        )
        self.assertEqual(upd_resp.status_code, 200)

        close_resp = self.client.post(
            f"/api/listings/service/{svc_id}/close",
            headers=self.csrf,
            json={},
        )
        self.assertEqual(close_resp.status_code, 200)

        # Missed-call incoming lookup (with city & topic)
        mc_resp = self.client.post(
            "/api/missed-call/incoming",
            headers=self.csrf,
            json={
                "phone": "9988776655",
                "city": "Jaipur",
                "topic": "medical",
            },
        )
        self.assertEqual(mc_resp.status_code, 201)
        mc_json = mc_resp.get_json()
        self.assertEqual(mc_json["topic"], "medical")
        self.assertIn("WarBridge Missed-Call Info", mc_json["callback_message"])

        # Non-NGO/Admin cannot read missed-call logs
        self.assertEqual(self.client.get("/api/missed-call/logs").status_code, 403)
        self.authenticate(admin_id)
        logs_resp = self.client.get("/api/missed-call/logs")
        self.assertEqual(logs_resp.status_code, 200)
        self.assertGreaterEqual(len(logs_resp.get_json()["logs"]), 1)

    def test_sample_ai_data_endpoint_populates_ml_analysis_workflows(self):
        displaced_id = self.create_user("DISPLACED")
        self.authenticate(displaced_id)
        self.assertEqual(self.client.post("/api/ai/sample-data", headers=self.csrf, json={}).status_code, 403)

        unverified_host_id = self.create_user("HOST", verified=False)
        self.authenticate(unverified_host_id)
        self.assertEqual(self.client.post("/api/ai/sample-data", headers=self.csrf, json={}).status_code, 403)

        ngo_id = self.create_user("NGO", verified=True)
        self.authenticate(ngo_id)
        partner_seed = self.client.post("/api/ai/sample-data", headers=self.csrf, json={})
        self.assertEqual(partner_seed.status_code, 200)
        self.assertEqual(partner_seed.get_json()["added_inventory"], 60)

        # Idempotent for partner if inventory already exists
        partner_seed_again = self.client.post("/api/ai/sample-data", headers=self.csrf, json={})
        self.assertEqual(partner_seed_again.status_code, 200)
        self.assertEqual(partner_seed_again.get_json()["added_inventory"], 0)

        inv_ai = self.client.post("/api/inventory/ai-analysis", headers=self.csrf, json={})
        self.assertEqual(inv_ai.status_code, 200)
        inv_json = inv_ai.get_json()
        self.assertGreaterEqual(len(inv_json["low_stock_risks"]), 3)
        self.assertGreaterEqual(len(inv_json["replenishment_needs"]), 3)

        alloc_resp = self.client.get("/api/allocations")
        self.assertEqual(alloc_resp.status_code, 200)
        self.assertGreaterEqual(len(alloc_resp.get_json()["allocations"]), 1)

        admin_id = self.create_user("ADMIN", verified=True)
        self.authenticate(admin_id)
        admin_seed = self.client.post("/api/ai/sample-data", headers=self.csrf, json={})
        self.assertEqual(admin_seed.status_code, 200)

        intel = self.client.get("/api/admin/intelligence").get_json()
        self.assertGreaterEqual(len(intel["supply_demand_gaps"]), 1)
        self.assertGreaterEqual(len(intel["duplicate_candidates"]), 1)

        anomalies = self.client.get("/api/admin/anomalies").get_json()
        self.assertGreaterEqual(len(anomalies["anomalies"]), 3)




if __name__ == "__main__":
    unittest.main()
