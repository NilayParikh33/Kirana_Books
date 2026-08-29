"""Tests for new features: barcode lookup, templates."""
import os
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://desi-retail-app.preview.emergentagent.com").rstrip("/")
API = f"{BASE_URL}/api"


def _hdr(t):
    return {"Authorization": f"Bearer {t}"}


@pytest.fixture(scope="module")
def owner_token():
    r = requests.post(f"{API}/auth/login", json={"identifier": "owner@kirana.local", "password": "owner123"})
    assert r.status_code == 200
    return r.json()["token"]


@pytest.fixture(scope="module")
def staff_token():
    r = requests.post(f"{API}/auth/login", json={"identifier": "staff@kirana.local", "password": "staff123"})
    assert r.status_code == 200
    return r.json()["token"]


# ---------------- BARCODE ---------------- #

class TestBarcode:
    def test_barcode_found_rice(self, owner_token):
        r = requests.get(f"{API}/items/by-barcode/8901234500011", headers=_hdr(owner_token))
        assert r.status_code == 200, r.text
        it = r.json()
        assert "Rice" in it["name_en"]
        assert "ચોખા" in it["name_gu"]
        assert it["barcode"] == "8901234500011"

    def test_barcode_not_found(self, owner_token):
        r = requests.get(f"{API}/items/by-barcode/NOT-EXIST", headers=_hdr(owner_token))
        assert r.status_code == 404

    def test_barcode_unauth(self):
        r = requests.get(f"{API}/items/by-barcode/8901234500011")
        assert r.status_code == 401

    def test_items_have_barcode_field(self, owner_token):
        r = requests.get(f"{API}/items", headers=_hdr(owner_token))
        assert r.status_code == 200
        items = r.json()
        # every item should have a 'barcode' key (may be empty string)
        for it in items:
            assert "barcode" in it
        # seed items with barcodes should have them populated
        rice = next(i for i in items if "Rice" in i["name_en"])
        assert rice["barcode"] == "8901234500011"
        sugar = next(i for i in items if i["name_en"] == "Sugar")
        assert sugar["barcode"] == "8901234500059"

    def test_create_and_update_item_with_barcode(self, owner_token):
        payload = {"name_en": "TEST_Barcode_Item", "name_gu": "ટેસ્ટ", "unit": "pcs",
                   "cost_price": 5.0, "selling_price": 10.0, "stock": 3.0,
                   "barcode": "TEST-BC-999"}
        r = requests.post(f"{API}/items", json=payload, headers=_hdr(owner_token))
        assert r.status_code == 200, r.text
        iid = r.json()["id"]
        assert r.json()["barcode"] == "TEST-BC-999"
        # lookup by new barcode
        r2 = requests.get(f"{API}/items/by-barcode/TEST-BC-999", headers=_hdr(owner_token))
        assert r2.status_code == 200
        assert r2.json()["id"] == iid
        # update barcode
        payload["barcode"] = "TEST-BC-888"
        r3 = requests.put(f"{API}/items/{iid}", json=payload, headers=_hdr(owner_token))
        assert r3.status_code == 200
        assert r3.json()["barcode"] == "TEST-BC-888"
        # verify via GET
        r4 = requests.get(f"{API}/items/by-barcode/TEST-BC-888", headers=_hdr(owner_token))
        assert r4.status_code == 200
        # cleanup
        requests.delete(f"{API}/items/{iid}", headers=_hdr(owner_token))


# ---------------- TEMPLATES ---------------- #

class TestTemplates:
    def test_templates_unauth(self):
        r = requests.get(f"{API}/templates")
        assert r.status_code == 401
        r = requests.post(f"{API}/templates", json={"name": "x", "lines": []})
        assert r.status_code == 401

    def test_create_template(self, owner_token):
        # fetch a real item
        items = requests.get(f"{API}/items", headers=_hdr(owner_token)).json()
        rice = next(i for i in items if "Rice" in i["name_en"])
        body = {
            "name": "TEST_Weekly Bulk",
            "customer_name": "Bulk Cust",
            "lines": [{
                "item_id": rice["id"], "name_en": rice["name_en"],
                "name_gu": rice["name_gu"], "unit": rice["unit"],
                "quantity": 3.0, "rate": rice["selling_price"],
            }],
            "notes": "weekly",
        }
        r = requests.post(f"{API}/templates", json=body, headers=_hdr(owner_token))
        assert r.status_code == 200, r.text
        t = r.json()
        assert t["id"]
        assert t["name"] == "TEST_Weekly Bulk"
        assert len(t["lines"]) == 1
        line = t["lines"][0]
        assert line["item_id"] == rice["id"]
        assert line["name_en"] == rice["name_en"]
        assert line["name_gu"] == rice["name_gu"]
        assert line["unit"] == rice["unit"]
        assert line["quantity"] == 3.0
        assert line["rate"] == rice["selling_price"]
        pytest.tpl_id = t["id"]

    def test_empty_name_400(self, owner_token):
        r = requests.post(f"{API}/templates", json={"name": "  ", "lines": [
            {"name_en": "X", "quantity": 1}]}, headers=_hdr(owner_token))
        assert r.status_code == 400

    def test_empty_lines_400(self, owner_token):
        r = requests.post(f"{API}/templates", json={"name": "X", "lines": []},
                          headers=_hdr(owner_token))
        assert r.status_code == 400

    def test_list_templates_sorted(self, owner_token):
        r = requests.get(f"{API}/templates", headers=_hdr(owner_token))
        assert r.status_code == 200
        tmpls = r.json()
        assert any(t["id"] == pytest.tpl_id for t in tmpls)
        # sorted desc by created_at
        dates = [t["created_at"] for t in tmpls]
        assert dates == sorted(dates, reverse=True)

    def test_get_single_template(self, owner_token):
        r = requests.get(f"{API}/templates/{pytest.tpl_id}", headers=_hdr(owner_token))
        assert r.status_code == 200
        assert r.json()["id"] == pytest.tpl_id

    def test_staff_can_create_and_delete(self, staff_token, owner_token):
        # staff creates
        items = requests.get(f"{API}/items", headers=_hdr(owner_token)).json()
        it = items[0]
        body = {"name": "TEST_StaffTpl", "lines": [{
            "item_id": it["id"], "name_en": it["name_en"], "unit": it["unit"],
            "quantity": 1.0, "rate": 10.0}]}
        r = requests.post(f"{API}/templates", json=body, headers=_hdr(staff_token))
        assert r.status_code == 200, r.text
        sid = r.json()["id"]
        # staff deletes
        r = requests.delete(f"{API}/templates/{sid}", headers=_hdr(staff_token))
        assert r.status_code == 200
        r = requests.get(f"{API}/templates/{sid}", headers=_hdr(owner_token))
        assert r.status_code == 404

    def test_delete_template(self, owner_token):
        r = requests.delete(f"{API}/templates/{pytest.tpl_id}", headers=_hdr(owner_token))
        assert r.status_code == 200
        r = requests.get(f"{API}/templates/{pytest.tpl_id}", headers=_hdr(owner_token))
        assert r.status_code == 404


# ---------------- BILL STATUS credit (regression) ---------------- #

class TestBillCreditFromTemplate:
    def test_credit_when_paid_zero(self, owner_token):
        items = requests.get(f"{API}/items", headers=_hdr(owner_token)).json()
        it = items[0]
        body = {
            "customer_name": "TplCust",
            "lines": [{"item_id": it["id"], "name_en": it["name_en"],
                       "unit": it["unit"], "quantity": 1, "rate": 50, "total": 50}],
            "amount_paid": 0,
        }
        r = requests.post(f"{API}/bills", json=body, headers=_hdr(owner_token))
        assert r.status_code == 200
        assert r.json()["status"] == "credit"
