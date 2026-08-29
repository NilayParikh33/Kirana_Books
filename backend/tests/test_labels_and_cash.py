"""Backend tests for iter-4 features: barcode labels PDF + cash drawer + auto-log."""
import os
import pytest
import requests
from datetime import date, datetime, timezone
from pathlib import Path
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[2] / "frontend" / ".env")

BASE = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
API = f"{BASE}/api"

OWNER = {"identifier": "owner@kirana.local", "password": "owner123"}
STAFF = {"identifier": "staff@kirana.local", "password": "staff123"}


def _login(creds):
    r = requests.post(f"{API}/auth/login", json=creds, timeout=30)
    assert r.status_code == 200, r.text
    return r.json()["token"]


@pytest.fixture(scope="module")
def owner_h():
    return {"Authorization": f"Bearer {_login(OWNER)}"}


@pytest.fixture(scope="module")
def staff_h():
    return {"Authorization": f"Bearer {_login(STAFF)}"}


@pytest.fixture(scope="module")
def items(owner_h):
    r = requests.get(f"{API}/items", headers=owner_h, timeout=30)
    assert r.status_code == 200
    return r.json()


# ---------------- LABELS ---------------- #

class TestLabels:
    def test_labels_with_barcode(self, owner_h, items):
        rice = next((i for i in items if i["barcode"] == "8901234500011"), None)
        assert rice, "seed Rice item with barcode 8901234500011 not found"
        r = requests.get(f"{API}/items/{rice['id']}/labels?count=6", headers=owner_h, timeout=30)
        assert r.status_code == 200
        assert r.headers.get("content-type", "").startswith("application/pdf")
        assert r.content[:4] == b"%PDF"

    def test_labels_without_barcode(self, owner_h, items):
        jag = next((i for i in items if i["name_en"].lower().startswith("jaggery")), None)
        assert jag
        r = requests.get(f"{API}/items/{jag['id']}/labels?count=6", headers=owner_h, timeout=30)
        assert r.status_code == 200
        assert r.content[:4] == b"%PDF"

    def test_labels_requires_auth(self, items):
        r = requests.get(f"{API}/items/{items[0]['id']}/labels?count=6", timeout=30)
        assert r.status_code in (401, 403)

    def test_labels_cross_shop_404(self, owner_h, items):
        # Create a second shop, get its shop_id, switch back, then try labels for other-shop item
        s = requests.post(f"{API}/shops", json={"name": "TEST_Iter4Shop"}, headers=owner_h, timeout=30).json()
        # get original shop id
        me = requests.get(f"{API}/auth/me", headers=owner_h, timeout=30).json()
        orig = me["active_shop_id"]
        # switch to new shop
        requests.post(f"{API}/shops/{s['id']}/switch", headers=owner_h, timeout=30)
        # try label of an item that belongs to original shop
        r = requests.get(f"{API}/items/{items[0]['id']}/labels?count=6", headers=owner_h, timeout=30)
        assert r.status_code == 404
        # switch back and cleanup
        requests.post(f"{API}/shops/{orig}/switch", headers=owner_h, timeout=30)
        requests.delete(f"{API}/shops/{s['id']}", headers=owner_h, timeout=30)

    def test_labels_cap_and_min(self, owner_h, items):
        it = items[0]
        # count > 240 should still return 200 (capped inside label_gen)
        r = requests.get(f"{API}/items/{it['id']}/labels?count=9999", headers=owner_h, timeout=30)
        assert r.status_code == 200
        assert r.content[:4] == b"%PDF"
        # count < 1 defaults to 1
        r = requests.get(f"{API}/items/{it['id']}/labels?count=0", headers=owner_h, timeout=30)
        assert r.status_code == 200
        assert r.content[:4] == b"%PDF"


# ---------------- CASH DRAWER ---------------- #

class TestCashDrawer:
    def test_add_valid_entry(self, owner_h):
        payload = {"type": "in", "amount": 123.45, "category": "opening", "note": "TEST_open"}
        r = requests.post(f"{API}/cash-drawer", json=payload, headers=owner_h, timeout=30)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["amount"] == 123.45 and d["type"] == "in" and d["ref_type"] == "manual"
        self.__class__.eid = d["id"]

    def test_add_zero_amount_400(self, owner_h):
        r = requests.post(f"{API}/cash-drawer",
                          json={"type": "in", "amount": 0, "category": "other"},
                          headers=owner_h, timeout=30)
        assert r.status_code == 400

    def test_add_negative_amount_400(self, owner_h):
        r = requests.post(f"{API}/cash-drawer",
                          json={"type": "in", "amount": -5, "category": "other"},
                          headers=owner_h, timeout=30)
        assert r.status_code == 400

    def test_get_today_totals(self, owner_h):
        r = requests.get(f"{API}/cash-drawer", headers=owner_h, timeout=30)
        assert r.status_code == 200
        d = r.json()
        assert "date" in d and "total_in" in d and "total_out" in d and "net" in d
        entries = d["entries"]
        ti = sum(e["amount"] for e in entries if e["type"] == "in")
        to = sum(e["amount"] for e in entries if e["type"] == "out")
        assert abs(d["total_in"] - ti) < 0.001
        assert abs(d["total_out"] - to) < 0.001
        assert abs(d["net"] - (ti - to)) < 0.001

    def test_get_by_date(self, owner_h):
        today = date.today().isoformat()
        r = requests.get(f"{API}/cash-drawer?date={today}", headers=owner_h, timeout=30)
        assert r.status_code == 200
        assert r.json()["date"] == today
        # Past day should be empty (well before today)
        r2 = requests.get(f"{API}/cash-drawer?date=2020-01-01", headers=owner_h, timeout=30)
        assert r2.status_code == 200
        assert r2.json()["entries"] == []

    def test_staff_cannot_delete_manual(self, owner_h, staff_h):
        # create a manual entry as owner
        r = requests.post(f"{API}/cash-drawer",
                          json={"type": "in", "amount": 10, "category": "other", "note": "TEST_staffdel"},
                          headers=owner_h, timeout=30)
        eid = r.json()["id"]
        r2 = requests.delete(f"{API}/cash-drawer/{eid}", headers=staff_h, timeout=30)
        assert r2.status_code == 403
        # cleanup
        requests.delete(f"{API}/cash-drawer/{eid}", headers=owner_h, timeout=30)

    def test_owner_delete_manual(self, owner_h):
        r = requests.post(f"{API}/cash-drawer",
                          json={"type": "out", "amount": 7, "category": "expense", "note": "TEST_ownerdel"},
                          headers=owner_h, timeout=30)
        eid = r.json()["id"]
        r2 = requests.delete(f"{API}/cash-drawer/{eid}", headers=owner_h, timeout=30)
        assert r2.status_code == 200


# ---------------- AUTO-LOG ---------------- #

class TestAutoLog:
    def test_bill_amount_paid_creates_cash_in(self, owner_h, items):
        it = items[0]
        line = {"item_id": it["id"], "name_en": it["name_en"], "name_gu": it.get("name_gu", ""),
                "unit": it.get("unit", "pcs"), "quantity": 1, "rate": 100, "total": 100}
        body = {"customer_name": "TEST_AutoLog", "lines": [line], "amount_paid": 100}
        r = requests.post(f"{API}/bills", json=body, headers=owner_h, timeout=30)
        assert r.status_code == 200, r.text
        bill = r.json()
        # verify cash entry exists
        cd = requests.get(f"{API}/cash-drawer", headers=owner_h, timeout=30).json()
        match = [e for e in cd["entries"] if e.get("ref_id") == bill["id"]]
        assert len(match) == 1
        e = match[0]
        assert e["type"] == "in" and e["amount"] == 100 and e["category"] == "sale" and e["ref_type"] == "bill"
        self.__class__.bill_id = bill["id"]

    def test_delete_bill_removes_cash_entry(self, owner_h):
        bid = self.__class__.bill_id
        r = requests.delete(f"{API}/bills/{bid}", headers=owner_h, timeout=30)
        assert r.status_code == 200
        cd = requests.get(f"{API}/cash-drawer", headers=owner_h, timeout=30).json()
        assert not any(e.get("ref_id") == bid for e in cd["entries"])

    def test_bill_credit_no_cash_entry(self, owner_h, items):
        it = items[0]
        line = {"item_id": it["id"], "name_en": it["name_en"], "name_gu": it.get("name_gu", ""),
                "unit": it.get("unit", "pcs"), "quantity": 1, "rate": 50, "total": 50}
        body = {"customer_name": "TEST_Credit", "lines": [line], "amount_paid": 0}
        r = requests.post(f"{API}/bills", json=body, headers=owner_h, timeout=30)
        assert r.status_code == 200
        bill = r.json()
        cd = requests.get(f"{API}/cash-drawer", headers=owner_h, timeout=30).json()
        assert not any(e.get("ref_id") == bill["id"] for e in cd["entries"])
        # cleanup
        requests.delete(f"{API}/bills/{bill['id']}", headers=owner_h, timeout=30)

    def test_purchase_auto_logs_cash_out(self, owner_h, items):
        it = items[0]
        line = {"item_id": it["id"], "name_en": it["name_en"], "name_gu": it.get("name_gu", ""),
                "unit": it.get("unit", "pcs"), "quantity": 1, "cost": 200, "total": 200}
        body = {"supplier_name": "TEST_Sup", "lines": [line], "amount_paid": 200}
        r = requests.post(f"{API}/purchases", json=body, headers=owner_h, timeout=30)
        assert r.status_code == 200, r.text
        p = r.json()
        cd = requests.get(f"{API}/cash-drawer", headers=owner_h, timeout=30).json()
        match = [e for e in cd["entries"] if e.get("ref_id") == p["id"]]
        assert len(match) == 1
        e = match[0]
        assert e["type"] == "out" and e["amount"] == 200 and e["category"] == "purchase" and e["ref_type"] == "purchase"
        self.__class__.autolog_eid = e["id"]

    def test_delete_autolog_400(self, owner_h):
        eid = self.__class__.autolog_eid
        r = requests.delete(f"{API}/cash-drawer/{eid}", headers=owner_h, timeout=30)
        assert r.status_code == 400
        assert "auto-logged" in r.json().get("detail", "").lower()


# ---------------- SHOP-SCOPING ---------------- #

class TestShopScope:
    def test_cash_entry_shop_scoped(self, owner_h):
        me = requests.get(f"{API}/auth/me", headers=owner_h, timeout=30).json()
        orig = me["active_shop_id"]
        # add entry in original
        r = requests.post(f"{API}/cash-drawer",
                          json={"type": "in", "amount": 555, "category": "other", "note": "TEST_shopA"},
                          headers=owner_h, timeout=30)
        eid = r.json()["id"]
        # create new shop, switch
        s = requests.post(f"{API}/shops", json={"name": "TEST_Iter4CashShop"}, headers=owner_h, timeout=30).json()
        requests.post(f"{API}/shops/{s['id']}/switch", headers=owner_h, timeout=30)
        cd = requests.get(f"{API}/cash-drawer", headers=owner_h, timeout=30).json()
        assert not any(e["id"] == eid for e in cd["entries"])
        # back and cleanup
        requests.post(f"{API}/shops/{orig}/switch", headers=owner_h, timeout=30)
        requests.delete(f"{API}/cash-drawer/{eid}", headers=owner_h, timeout=30)
        requests.delete(f"{API}/shops/{s['id']}", headers=owner_h, timeout=30)


# ---------------- REGRESSION ---------------- #

class TestRegression:
    def test_items(self, owner_h):
        assert requests.get(f"{API}/items", headers=owner_h, timeout=30).status_code == 200

    def test_bills(self, owner_h):
        assert requests.get(f"{API}/bills", headers=owner_h, timeout=30).status_code == 200

    def test_templates(self, owner_h):
        assert requests.get(f"{API}/templates", headers=owner_h, timeout=30).status_code == 200

    def test_reports(self, owner_h):
        assert requests.get(f"{API}/reports/summary", headers=owner_h, timeout=30).status_code == 200
