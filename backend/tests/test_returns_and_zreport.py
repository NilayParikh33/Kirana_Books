"""Iteration 5 backend tests: Returns + Z-Report."""
import os
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://desi-retail-app.preview.emergentagent.com").rstrip("/")
API = f"{BASE_URL}/api"


# ---------- Fixtures ----------

@pytest.fixture(scope="module")
def owner_token():
    r = requests.post(f"{API}/auth/login", json={"identifier": "owner@kirana.local", "password": "owner123"})
    assert r.status_code == 200, f"Login failed: {r.text}"
    return r.json()["token"]


@pytest.fixture(scope="module")
def owner_headers(owner_token):
    return {"Authorization": f"Bearer {owner_token}", "Content-Type": "application/json"}


@pytest.fixture(scope="module")
def main_shop_id(owner_headers):
    r = requests.get(f"{API}/shops", headers=owner_headers)
    assert r.status_code == 200
    shops = r.json()
    assert shops, "No shops in system"
    # Prefer main / first shop
    main = shops[0]
    # switch owner to it
    requests.post(f"{API}/shops/{main['id']}/switch", headers=owner_headers)
    return main["id"]


@pytest.fixture(scope="module")
def branch_shop_id(owner_headers, main_shop_id):
    """Ensure a second shop exists for isolation test."""
    r = requests.get(f"{API}/shops", headers=owner_headers)
    shops = r.json()
    other = next((s for s in shops if s["id"] != main_shop_id), None)
    if other:
        return other["id"]
    r = requests.post(f"{API}/shops", headers=owner_headers, json={"name": "TEST_Iter5_Branch"})
    assert r.status_code == 200
    return r.json()["id"]


def _switch(headers, sid):
    r = requests.post(f"{API}/shops/{sid}/switch", headers=headers)
    assert r.status_code == 200


def _create_item(headers, name, stock=100.0, price=75.0):
    r = requests.post(f"{API}/items", headers=headers, json={
        "name_en": name, "name_gu": "", "unit": "kg",
        "cost_price": 50.0, "selling_price": price, "stock": stock, "barcode": ""
    })
    assert r.status_code == 200, r.text
    return r.json()


def _create_customer(headers, name="TEST_Iter5_Cust"):
    r = requests.post(f"{API}/customers", headers=headers, json={
        "name": name, "phone": "9999999999", "address": "", "language": "en", "is_bulk": False
    })
    assert r.status_code == 200
    return r.json()


def _create_bill(headers, item, qty=10.0, rate=75.0, amount_paid=None, customer=None):
    line = {"item_id": item["id"], "name_en": item["name_en"], "name_gu": item.get("name_gu",""),
            "unit": item.get("unit","kg"), "quantity": qty, "rate": rate, "total": qty * rate}
    body = {
        "lines": [line], "discount": 0, "amount_paid": qty*rate if amount_paid is None else amount_paid,
        "status": "paid", "notes": "TEST_Iter5", "language": "en",
        "customer_id": customer["id"] if customer else None,
        "customer_name": customer["name"] if customer else "",
    }
    r = requests.post(f"{API}/bills", headers=headers, json=body)
    assert r.status_code == 200, r.text
    return r.json()


# ---------- Tests ----------

class TestReturnsCore:
    def test_create_return_happy_path(self, owner_headers, main_shop_id):
        _switch(owner_headers, main_shop_id)
        item = _create_item(owner_headers, "TEST_Iter5_Rice", stock=100.0, price=75.0)
        bill = _create_bill(owner_headers, item, qty=10.0, rate=75.0, amount_paid=750.0)

        # Check stock after bill
        r = requests.get(f"{API}/items", headers=owner_headers)
        it_after_bill = next(i for i in r.json() if i["id"] == item["id"])
        assert it_after_bill["stock"] == 90.0

        # Return 2 kg, refund 150
        rl = {"item_id": item["id"], "name_en": item["name_en"], "name_gu": "",
              "unit": "kg", "quantity": 2.0, "rate": 75.0, "total": 150.0}
        r = requests.post(f"{API}/bills/{bill['id']}/return", headers=owner_headers,
                          json={"lines": [rl], "refund_amount": 150.0, "notes": "TEST", "language": "en"})
        assert r.status_code == 200, r.text
        ret = r.json()
        assert ret["return_no"].startswith("R-")
        assert ret["bill_id"] == bill["id"]
        assert ret["bill_no"] == bill["bill_no"]
        assert ret["total"] == 150.0
        assert ret["refund_amount"] == 150.0
        assert len(ret["lines"]) == 1

        # Stock restored
        r = requests.get(f"{API}/items", headers=owner_headers)
        it2 = next(i for i in r.json() if i["id"] == item["id"])
        assert it2["stock"] == 92.0, f"stock expected 92 got {it2['stock']}"

        # Cash entry inserted with ref_type='return'
        r = requests.get(f"{API}/cash-drawer", headers=owner_headers)
        entries = r.json()["entries"]
        matching = [e for e in entries if e.get("ref_type") == "return" and e.get("ref_id") == ret["id"]]
        assert len(matching) == 1
        assert matching[0]["type"] == "out"
        assert matching[0]["amount"] == 150.0
        assert matching[0]["category"] == "sale"

        # GET single return
        r = requests.get(f"{API}/returns/{ret['id']}", headers=owner_headers)
        assert r.status_code == 200
        assert r.json()["id"] == ret["id"]

        # GET returns for bill
        r = requests.get(f"{API}/bills/{bill['id']}/returns", headers=owner_headers)
        assert r.status_code == 200
        assert any(x["id"] == ret["id"] for x in r.json())

        # PDF
        r = requests.get(f"{API}/returns/{ret['id']}/pdf", headers=owner_headers)
        assert r.status_code == 200
        assert r.headers.get("content-type", "").startswith("application/pdf")
        assert r.content[:4] == b"%PDF"

    def test_no_cash_entry_when_refund_zero(self, owner_headers, main_shop_id):
        _switch(owner_headers, main_shop_id)
        item = _create_item(owner_headers, "TEST_Iter5_Sugar_NoRefund", stock=50.0, price=50.0)
        bill = _create_bill(owner_headers, item, qty=5.0, rate=50.0, amount_paid=250.0)
        rl = {"item_id": item["id"], "name_en": item["name_en"], "unit": "kg",
              "quantity": 1.0, "rate": 50.0, "total": 50.0}
        r = requests.post(f"{API}/bills/{bill['id']}/return", headers=owner_headers,
                          json={"lines": [rl], "refund_amount": 0, "notes": "no refund"})
        assert r.status_code == 200
        ret = r.json()
        assert ret["refund_amount"] == 0
        r = requests.get(f"{API}/cash-drawer", headers=owner_headers)
        assert not any(e.get("ref_id") == ret["id"] for e in r.json()["entries"])

    def test_customer_balance_reduces_on_return(self, owner_headers, main_shop_id):
        _switch(owner_headers, main_shop_id)
        item = _create_item(owner_headers, "TEST_Iter5_Dal", stock=20.0, price=100.0)
        cust = _create_customer(owner_headers, "TEST_Iter5_CustBal")
        # Credit bill: total=1000, paid=0 → customer balance +1000
        bill = _create_bill(owner_headers, item, qty=10.0, rate=100.0, amount_paid=0, customer=cust)

        r = requests.get(f"{API}/customers", headers=owner_headers)
        c1 = next(c for c in r.json() if c["id"] == cust["id"])
        bal_before = c1["balance"]
        assert bal_before >= 1000.0

        # Return 2 kg total=200, refund=0 → balance should reduce by 200
        rl = {"item_id": item["id"], "name_en": item["name_en"], "unit": "kg",
              "quantity": 2.0, "rate": 100.0, "total": 200.0}
        r = requests.post(f"{API}/bills/{bill['id']}/return", headers=owner_headers,
                          json={"lines": [rl], "refund_amount": 0})
        assert r.status_code == 200
        r = requests.get(f"{API}/customers", headers=owner_headers)
        c2 = next(c for c in r.json() if c["id"] == cust["id"])
        assert abs(c2["balance"] - (bal_before - 200)) < 0.01, f"bal {c2['balance']} vs expected {bal_before-200}"


class TestReturnsValidation:
    def test_empty_lines_400(self, owner_headers, main_shop_id):
        _switch(owner_headers, main_shop_id)
        item = _create_item(owner_headers, "TEST_Iter5_V1")
        bill = _create_bill(owner_headers, item, qty=5.0, rate=10.0, amount_paid=50.0)
        r = requests.post(f"{API}/bills/{bill['id']}/return", headers=owner_headers, json={"lines": []})
        assert r.status_code == 400

    def test_item_not_on_bill_400(self, owner_headers, main_shop_id):
        _switch(owner_headers, main_shop_id)
        item = _create_item(owner_headers, "TEST_Iter5_V2")
        bill = _create_bill(owner_headers, item, qty=5.0, rate=10.0, amount_paid=50.0)
        rl = {"item_id": None, "name_en": "TotallyDifferentGhostItem_XYZ", "unit": "pcs",
              "quantity": 1.0, "rate": 10.0, "total": 10.0}
        r = requests.post(f"{API}/bills/{bill['id']}/return", headers=owner_headers,
                          json={"lines": [rl]})
        assert r.status_code == 400
        assert "not on bill" in r.text.lower() or "not on" in r.text.lower()

    def test_partial_then_over_then_full(self, owner_headers, main_shop_id):
        _switch(owner_headers, main_shop_id)
        item = _create_item(owner_headers, "TEST_Iter5_Seq", stock=100.0, price=50.0)
        bill = _create_bill(owner_headers, item, qty=10.0, rate=50.0, amount_paid=500.0)

        # 1) Return 2 → OK
        rl = {"item_id": item["id"], "name_en": item["name_en"], "unit": "kg",
              "quantity": 2.0, "rate": 50.0, "total": 100.0}
        r = requests.post(f"{API}/bills/{bill['id']}/return", headers=owner_headers,
                          json={"lines": [rl], "refund_amount": 100})
        assert r.status_code == 200

        # 2) Return 9 → should fail (only 8 remaining)
        rl2 = {"item_id": item["id"], "name_en": item["name_en"], "unit": "kg",
               "quantity": 9.0, "rate": 50.0, "total": 450.0}
        r = requests.post(f"{API}/bills/{bill['id']}/return", headers=owner_headers,
                          json={"lines": [rl2], "refund_amount": 0})
        assert r.status_code == 400
        assert "exceeds remaining" in r.text.lower()

        # 3) Return 8 → OK
        rl3 = {"item_id": item["id"], "name_en": item["name_en"], "unit": "kg",
               "quantity": 8.0, "rate": 50.0, "total": 400.0}
        r = requests.post(f"{API}/bills/{bill['id']}/return", headers=owner_headers,
                          json={"lines": [rl3], "refund_amount": 0})
        assert r.status_code == 200

    def test_return_404_not_found(self, owner_headers, main_shop_id):
        _switch(owner_headers, main_shop_id)
        r = requests.get(f"{API}/returns/does-not-exist-xyz", headers=owner_headers)
        assert r.status_code == 404


class TestReturnsListingAndShopScope:
    def test_list_returns_sorted(self, owner_headers, main_shop_id):
        _switch(owner_headers, main_shop_id)
        r = requests.get(f"{API}/returns", headers=owner_headers)
        assert r.status_code == 200
        rets = r.json()
        assert isinstance(rets, list)
        if len(rets) >= 2:
            ts = [x["created_at"] for x in rets]
            assert ts == sorted(ts, reverse=True), "returns not sorted desc"

    def test_returns_are_shop_scoped(self, owner_headers, main_shop_id, branch_shop_id):
        # Grab returns visible in main shop
        _switch(owner_headers, main_shop_id)
        main_rets = requests.get(f"{API}/returns", headers=owner_headers).json()
        main_ids = {r["id"] for r in main_rets}

        # Switch to branch
        _switch(owner_headers, branch_shop_id)
        branch_rets = requests.get(f"{API}/returns", headers=owner_headers).json()
        branch_ids = {r["id"] for r in branch_rets}

        # main returns must not appear in branch
        overlap = main_ids & branch_ids
        assert not overlap, f"Returns leaked across shops: {overlap}"

        # switch back
        _switch(owner_headers, main_shop_id)


class TestReturnPdfLanguage:
    def test_gujarati_pdf(self, owner_headers, main_shop_id):
        _switch(owner_headers, main_shop_id)
        item = _create_item(owner_headers, "TEST_Iter5_GuPdf", stock=20.0, price=30.0)
        bill = _create_bill(owner_headers, item, qty=4.0, rate=30.0, amount_paid=120.0)
        rl = {"item_id": item["id"], "name_en": item["name_en"], "name_gu": "ટેસ્ટ",
              "unit": "kg", "quantity": 1.0, "rate": 30.0, "total": 30.0}
        r = requests.post(f"{API}/bills/{bill['id']}/return", headers=owner_headers,
                          json={"lines": [rl], "refund_amount": 30, "language": "gu"})
        assert r.status_code == 200
        ret = r.json()
        assert ret.get("language") == "gu"
        p = requests.get(f"{API}/returns/{ret['id']}/pdf", headers=owner_headers)
        assert p.status_code == 200
        assert p.content[:4] == b"%PDF"
        assert len(p.content) > 500


class TestZReport:
    def test_z_report_json_shape(self, owner_headers, main_shop_id):
        _switch(owner_headers, main_shop_id)
        r = requests.get(f"{API}/reports/z-report", headers=owner_headers)
        assert r.status_code == 200
        z = r.json()
        required = ["date", "shop_name", "total_sales", "bill_count", "paid_count",
                    "partial_count", "credit_count", "return_count", "return_amount",
                    "net_sales", "cash_in", "cash_out", "net_cash",
                    "total_purchases", "purchase_count", "pending_credit",
                    "top_by_qty", "top_by_amount", "generated_at"]
        for k in required:
            assert k in z, f"missing {k}"
        assert abs(z["net_sales"] - (z["total_sales"] - z["return_amount"])) < 0.01
        assert abs(z["net_cash"] - (z["cash_in"] - z["cash_out"])) < 0.01

    def test_z_report_specific_date(self, owner_headers, main_shop_id):
        _switch(owner_headers, main_shop_id)
        # Pick a date that likely has no data (2020-01-01)
        r = requests.get(f"{API}/reports/z-report?date=2020-01-01", headers=owner_headers)
        assert r.status_code == 200
        z = r.json()
        assert z["date"] == "2020-01-01"
        assert z["bill_count"] == 0
        assert z["total_sales"] == 0
        assert z["return_count"] == 0

    def test_z_report_pdf(self, owner_headers, main_shop_id):
        _switch(owner_headers, main_shop_id)
        r = requests.get(f"{API}/reports/z-report/pdf", headers=owner_headers)
        assert r.status_code == 200
        assert r.headers.get("content-type", "").startswith("application/pdf")
        assert r.content[:4] == b"%PDF"
        assert 500 < len(r.content) < 200000

    def test_z_report_subtracts_returns_from_top(self, owner_headers, main_shop_id):
        _switch(owner_headers, main_shop_id)
        # Create fresh item, bill 10, return 3 all today
        item = _create_item(owner_headers, "TEST_Iter5_TopItem", stock=50.0, price=20.0)
        bill = _create_bill(owner_headers, item, qty=10.0, rate=20.0, amount_paid=200.0)
        rl = {"item_id": item["id"], "name_en": item["name_en"], "unit": "kg",
              "quantity": 3.0, "rate": 20.0, "total": 60.0}
        rr = requests.post(f"{API}/bills/{bill['id']}/return", headers=owner_headers,
                           json={"lines": [rl], "refund_amount": 60})
        assert rr.status_code == 200
        z = requests.get(f"{API}/reports/z-report", headers=owner_headers).json()
        # Find our test item in top lists
        matches_qty = [x for x in z["top_by_qty"] if x["name_en"] == item["name_en"]]
        matches_amt = [x for x in z["top_by_amount"] if x["name_en"] == item["name_en"]]
        # Should be qty 7 and amount 140 (net of returns)
        if matches_qty:
            assert abs(matches_qty[0]["quantity"] - 7.0) < 0.01, matches_qty
        if matches_amt:
            assert abs(matches_amt[0]["amount"] - 140.0) < 0.01, matches_amt


class TestRegression:
    def test_bills_and_items_still_work(self, owner_headers, main_shop_id):
        _switch(owner_headers, main_shop_id)
        assert requests.get(f"{API}/items", headers=owner_headers).status_code == 200
        assert requests.get(f"{API}/bills", headers=owner_headers).status_code == 200
        assert requests.get(f"{API}/templates", headers=owner_headers).status_code == 200
        assert requests.get(f"{API}/cash-drawer", headers=owner_headers).status_code == 200
        assert requests.get(f"{API}/reports/summary", headers=owner_headers).status_code == 200
