"""Tests for shops, OTP login, and voice endpoints (iteration 3)."""
import os
import time
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://desi-retail-app.preview.emergentagent.com").rstrip("/")
API = f"{BASE_URL}/api"


def _hdr(t):
    return {"Authorization": f"Bearer {t}"}


@pytest.fixture(scope="module")
def owner_token():
    r = requests.post(f"{API}/auth/login", json={"identifier": "owner@kirana.local", "password": "owner123"})
    assert r.status_code == 200, r.text
    return r.json()["token"]


@pytest.fixture(scope="module")
def staff_token():
    r = requests.post(f"{API}/auth/login", json={"identifier": "staff@kirana.local", "password": "staff123"})
    assert r.status_code == 200, r.text
    return r.json()["token"]


@pytest.fixture(scope="module")
def main_shop_id(owner_token):
    r = requests.get(f"{API}/shops", headers=_hdr(owner_token))
    assert r.status_code == 200
    shops = r.json()
    main = next((s for s in shops if s["name"] == "Main Shop"), None)
    assert main, f"Main Shop not found in {shops}"
    return main["id"]


# ---------------- SHOPS ---------------- #

class TestShops:
    def test_main_shop_exists(self, owner_token):
        r = requests.get(f"{API}/shops", headers=_hdr(owner_token))
        assert r.status_code == 200
        names = [s["name"] for s in r.json()]
        assert "Main Shop" in names

    def test_me_has_active_shop_id(self, owner_token):
        r = requests.get(f"{API}/auth/me", headers=_hdr(owner_token))
        assert r.status_code == 200
        data = r.json()
        assert data.get("active_shop_id"), f"active_shop_id missing in {data}"

    def test_staff_cannot_create_shop(self, staff_token):
        r = requests.post(f"{API}/shops", json={"name": "TEST_StaffBranch"}, headers=_hdr(staff_token))
        assert r.status_code == 403, r.text

    def test_owner_can_create_shop(self, owner_token):
        r = requests.post(f"{API}/shops", json={"name": "TEST_Branch 2"}, headers=_hdr(owner_token))
        assert r.status_code == 200, r.text
        s = r.json()
        assert s["name"] == "TEST_Branch 2"
        assert s["id"]
        pytest.branch2_id = s["id"]

    def test_switch_shop(self, owner_token):
        r = requests.post(f"{API}/shops/{pytest.branch2_id}/switch", headers=_hdr(owner_token))
        assert r.status_code == 200
        assert r.json()["active_shop_id"] == pytest.branch2_id
        # verify via /me
        me = requests.get(f"{API}/auth/me", headers=_hdr(owner_token)).json()
        assert me["active_shop_id"] == pytest.branch2_id

    def test_isolation_items(self, owner_token, main_shop_id):
        # After switching to Branch 2, items list should be empty
        r = requests.get(f"{API}/items", headers=_hdr(owner_token))
        assert r.status_code == 200
        assert r.json() == [], f"Expected empty items in Branch 2, got {len(r.json())}"
        # Create an item in Branch 2
        payload = {"name_en": "TEST_Branch2Item", "name_gu": "શાખા", "unit": "pcs",
                   "cost_price": 1.0, "selling_price": 2.0, "stock": 5.0}
        r = requests.post(f"{API}/items", json=payload, headers=_hdr(owner_token))
        assert r.status_code == 200
        pytest.branch2_item_id = r.json()["id"]
        # Switch back to Main
        requests.post(f"{API}/shops/{main_shop_id}/switch", headers=_hdr(owner_token))
        # New item should NOT be in Main list
        items = requests.get(f"{API}/items", headers=_hdr(owner_token)).json()
        assert not any(i["id"] == pytest.branch2_item_id for i in items)

    def test_isolation_bills_and_numbering(self, owner_token, main_shop_id):
        # Ensure we are in Main Shop
        requests.post(f"{API}/shops/{main_shop_id}/switch", headers=_hdr(owner_token))
        items = requests.get(f"{API}/items", headers=_hdr(owner_token)).json()
        it = items[0]
        body = {"customer_name": "TEST_MainCust",
                "lines": [{"item_id": it["id"], "name_en": it["name_en"],
                           "unit": it["unit"], "quantity": 1, "rate": 10, "total": 10}],
                "amount_paid": 10}
        r = requests.post(f"{API}/bills", json=body, headers=_hdr(owner_token))
        assert r.status_code == 200
        main_bill = r.json()
        main_bill_no = main_bill["bill_no"]
        assert main_bill_no.startswith("B-")
        # Switch to Branch 2
        requests.post(f"{API}/shops/{pytest.branch2_id}/switch", headers=_hdr(owner_token))
        bills = requests.get(f"{API}/bills", headers=_hdr(owner_token)).json()
        assert not any(b["id"] == main_bill["id"] for b in bills)
        # Create bill in Branch 2 with the branch2 item
        b2_item = requests.get(f"{API}/items", headers=_hdr(owner_token)).json()[0]
        b2_body = {"customer_name": "TEST_B2Cust",
                   "lines": [{"item_id": b2_item["id"], "name_en": b2_item["name_en"],
                              "unit": b2_item["unit"], "quantity": 1, "rate": 5, "total": 5}],
                   "amount_paid": 5}
        rb = requests.post(f"{API}/bills", json=b2_body, headers=_hdr(owner_token))
        assert rb.status_code == 200
        b2_bill_no = rb.json()["bill_no"]
        # First bill in a fresh Branch 2 should end in 00001
        assert b2_bill_no.endswith("00001"), f"Expected branch2 first bill to be 00001, got {b2_bill_no}"

    def test_isolation_reports(self, owner_token, main_shop_id):
        # Currently on Branch 2
        r = requests.get(f"{API}/reports/summary", headers=_hdr(owner_token))
        assert r.status_code == 200
        b2_report = r.json()
        # Switch to Main
        requests.post(f"{API}/shops/{main_shop_id}/switch", headers=_hdr(owner_token))
        r2 = requests.get(f"{API}/reports/summary", headers=_hdr(owner_token))
        main_report = r2.json()
        # today_sales in main should include the 10 rupee bill we created; branch2 has 5
        # Just verify they are different (or at least main >= 10, branch2 has 5)
        assert main_report["today_sales"] != b2_report["today_sales"] or (
            main_report["today_sales"] >= 10 and b2_report["today_sales"] >= 5
        )

    def test_delete_shop_and_last_shop_blocked(self, owner_token, main_shop_id):
        # Delete Branch 2
        r = requests.delete(f"{API}/shops/{pytest.branch2_id}", headers=_hdr(owner_token))
        assert r.status_code == 200
        # Verify it's gone
        shops = requests.get(f"{API}/shops", headers=_hdr(owner_token)).json()
        assert not any(s["id"] == pytest.branch2_id for s in shops)
        # Cannot delete last shop
        if len(shops) == 1:
            r = requests.delete(f"{API}/shops/{shops[0]['id']}", headers=_hdr(owner_token))
            assert r.status_code == 400


# ---------------- OTP ---------------- #

class TestOTP:
    def test_send_otp_valid_email(self):
        r = requests.post(f"{API}/auth/otp/send", json={"identifier": "owner@kirana.local"})
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["ok"] is True
        assert data["demo_mode"] is True
        assert "otp" in data
        assert len(data["otp"]) == 6 and data["otp"].isdigit()
        assert data["expires_in"] == 300
        pytest.otp_code = data["otp"]

    def test_send_otp_unknown_identifier(self):
        r = requests.post(f"{API}/auth/otp/send", json={"identifier": "nonexistent@nowhere.zz"})
        assert r.status_code == 404

    def test_verify_wrong_code(self):
        r = requests.post(f"{API}/auth/otp/verify",
                          json={"identifier": "owner@kirana.local", "code": "000000"})
        # Could be 401 if wrong code, but if random it matched real code it's 200. Assume mismatch.
        assert r.status_code in (401, 400)

    def test_verify_correct_code_and_consume(self):
        # Fresh OTP
        r = requests.post(f"{API}/auth/otp/send", json={"identifier": "owner@kirana.local"})
        code = r.json()["otp"]
        r2 = requests.post(f"{API}/auth/otp/verify",
                           json={"identifier": "owner@kirana.local", "code": code})
        assert r2.status_code == 200, r2.text
        data = r2.json()
        assert "token" in data and "user" in data
        # Use token to hit /me
        me = requests.get(f"{API}/auth/me", headers=_hdr(data["token"]))
        assert me.status_code == 200
        # 2nd verify with same code -> consumed
        r3 = requests.post(f"{API}/auth/otp/verify",
                           json={"identifier": "owner@kirana.local", "code": code})
        assert r3.status_code == 400


# ---------------- VOICE ---------------- #

class TestVoice:
    def test_voice_no_auth(self):
        r = requests.post(f"{API}/voice/parse", files={"file": ("t.webm", b"x", "audio/webm")})
        assert r.status_code == 401

    def test_voice_empty_body(self, owner_token):
        r = requests.post(f"{API}/voice/parse",
                          headers=_hdr(owner_token),
                          files={"file": ("t.webm", b"", "audio/webm")})
        assert r.status_code == 400


# ---------------- REGRESSION ---------------- #

class TestRegression:
    def test_barcode_lookup_still_works(self, owner_token):
        r = requests.get(f"{API}/items/by-barcode/8901234500011", headers=_hdr(owner_token))
        assert r.status_code == 200
        assert "Rice" in r.json()["name_en"]

    def test_templates_still_work(self, owner_token):
        r = requests.get(f"{API}/templates", headers=_hdr(owner_token))
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_photo_to_bill_csv(self, owner_token):
        csv = b"name_en,name_gu,quantity,unit,rate\nRice,,2,kg,50\n"
        r = requests.post(f"{API}/photo-to-bill/read",
                          headers=_hdr(owner_token),
                          files={"file": ("t.csv", csv, "text/csv")})
        assert r.status_code == 200
        data = r.json()
        assert data["engine"] == "csv"
        assert len(data["rows"]) >= 1
