"""Comprehensive backend tests for Kirana Bilingual Billing PWA."""
import io
import os
import time
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
API = f"{BASE_URL}/api"


# ---------------- Fixtures ---------------- #

@pytest.fixture(scope="session")
def owner_token():
    r = requests.post(f"{API}/auth/login", json={"identifier": "owner@kirana.local", "password": "owner123"})
    assert r.status_code == 200, f"Owner login failed: {r.status_code} {r.text}"
    data = r.json()
    assert data["user"]["role"] == "owner"
    return data["token"]


@pytest.fixture(scope="session")
def staff_token():
    r = requests.post(f"{API}/auth/login", json={"identifier": "staff@kirana.local", "password": "staff123"})
    assert r.status_code == 200
    data = r.json()
    assert data["user"]["role"] == "staff"
    return data["token"]


def _hdr(tok):
    return {"Authorization": f"Bearer {tok}"}


# ---------------- Auth ---------------- #

class TestAuth:
    def test_owner_login(self, owner_token):
        assert owner_token

    def test_staff_login(self, staff_token):
        assert staff_token

    def test_wrong_password(self):
        r = requests.post(f"{API}/auth/login", json={"identifier": "owner@kirana.local", "password": "wrong"})
        assert r.status_code == 401

    def test_me(self, owner_token):
        r = requests.get(f"{API}/auth/me", headers=_hdr(owner_token))
        assert r.status_code == 200
        assert r.json()["role"] == "owner"

    def test_me_unauth(self):
        r = requests.get(f"{API}/auth/me")
        assert r.status_code == 401

    def test_set_language(self, owner_token):
        r = requests.patch(f"{API}/auth/language", json={"language": "gu"}, headers=_hdr(owner_token))
        assert r.status_code == 200
        assert r.json()["language"] == "gu"
        # revert
        requests.patch(f"{API}/auth/language", json={"language": "en"}, headers=_hdr(owner_token))


# ---------------- Items ---------------- #

class TestItems:
    def test_seed_items_exist(self, owner_token):
        r = requests.get(f"{API}/items", headers=_hdr(owner_token))
        assert r.status_code == 200
        items = r.json()
        assert len(items) >= 20, f"expected 20+ seeded items, got {len(items)}"
        names_en = [i["name_en"] for i in items]
        # Verify bilingual seed
        rice = next((i for i in items if "Rice" in i["name_en"]), None)
        assert rice is not None
        assert "ચોખા" in rice["name_gu"]

    def test_staff_no_cost_price(self, staff_token):
        r = requests.get(f"{API}/items", headers=_hdr(staff_token))
        assert r.status_code == 200
        for it in r.json():
            assert it["cost_price"] is None, f"Staff saw cost_price on {it['name_en']}"

    def test_owner_sees_cost_price(self, owner_token):
        r = requests.get(f"{API}/items", headers=_hdr(owner_token))
        assert any((it["cost_price"] or 0) > 0 for it in r.json())

    def test_create_update_delete_item(self, owner_token, staff_token):
        payload = {"name_en": "TEST_Item", "name_gu": "ટેસ્ટ", "unit": "pcs",
                   "cost_price": 10.0, "selling_price": 15.0, "stock": 5.0}
        r = requests.post(f"{API}/items", json=payload, headers=_hdr(owner_token))
        assert r.status_code == 200, r.text
        iid = r.json()["id"]
        # Update
        payload["selling_price"] = 20.0
        r = requests.put(f"{API}/items/{iid}", json=payload, headers=_hdr(owner_token))
        assert r.status_code == 200
        assert r.json()["selling_price"] == 20.0
        # Staff cannot delete
        r = requests.delete(f"{API}/items/{iid}", headers=_hdr(staff_token))
        assert r.status_code == 403
        # Owner can delete
        r = requests.delete(f"{API}/items/{iid}", headers=_hdr(owner_token))
        assert r.status_code == 200


# ---------------- Customers / Suppliers ---------------- #

class TestCustSup:
    def test_create_list_customer(self, owner_token):
        r = requests.post(f"{API}/customers", json={"name": "TEST_Cust", "phone": "1231231234"},
                          headers=_hdr(owner_token))
        assert r.status_code == 200
        cid = r.json()["id"]
        r = requests.get(f"{API}/customers", headers=_hdr(owner_token))
        assert r.status_code == 200
        assert any(c["id"] == cid for c in r.json())
        pytest.customer_id = cid

    def test_create_supplier(self, owner_token):
        r = requests.post(f"{API}/suppliers", json={"name": "TEST_Sup", "phone": "999"},
                          headers=_hdr(owner_token))
        assert r.status_code == 200
        pytest.supplier_id = r.json()["id"]


# ---------------- Bills ---------------- #

class TestBills:
    def test_create_bill_calculations_and_stock_decrement(self, owner_token):
        # Fetch a seeded item
        items = requests.get(f"{API}/items", headers=_hdr(owner_token)).json()
        rice = next(i for i in items if "Rice" in i["name_en"])
        orig_stock = rice["stock"]
        body = {
            "customer_name": "Walk-in",
            "lines": [{
                "item_id": rice["id"], "name_en": rice["name_en"], "name_gu": rice["name_gu"],
                "unit": rice["unit"], "quantity": 2.0, "rate": rice["selling_price"],
                "total": 2.0 * rice["selling_price"],
            }],
            "discount": 10.0, "amount_paid": 100.0, "language": "gu",
        }
        r = requests.post(f"{API}/bills", json=body, headers=_hdr(owner_token))
        assert r.status_code == 200, r.text
        bill = r.json()
        assert bill["bill_no"].startswith("B-")
        assert bill["subtotal"] == pytest.approx(2.0 * rice["selling_price"])
        assert bill["total"] == pytest.approx(bill["subtotal"] - 10.0)
        # Status logic
        expected_status = "paid" if 100.0 >= bill["total"] else "partial"
        assert bill["status"] == expected_status
        # Verify stock decrement
        items2 = requests.get(f"{API}/items", headers=_hdr(owner_token)).json()
        rice2 = next(i for i in items2 if i["id"] == rice["id"])
        assert rice2["stock"] == pytest.approx(orig_stock - 2.0)
        pytest.bill_id = bill["id"]
        pytest.bill_item_id = rice["id"]
        pytest.bill_orig_stock = orig_stock

    def test_bill_status_credit(self, owner_token):
        items = requests.get(f"{API}/items", headers=_hdr(owner_token)).json()
        item = items[0]
        body = {
            "customer_name": "Credit-Cust",
            "lines": [{"item_id": item["id"], "name_en": item["name_en"],
                       "unit": item["unit"], "quantity": 1, "rate": 100, "total": 100}],
            "amount_paid": 0.0,
        }
        r = requests.post(f"{API}/bills", json=body, headers=_hdr(owner_token))
        assert r.status_code == 200
        assert r.json()["status"] == "credit"

    def test_bill_pdf_gu(self, owner_token):
        r = requests.get(f"{API}/bills/{pytest.bill_id}/pdf", headers=_hdr(owner_token))
        assert r.status_code == 200
        assert r.headers.get("content-type", "").startswith("application/pdf")
        assert r.content[:5] == b"%PDF-"
        assert len(r.content) > 500

    def test_delete_bill_restores_stock_and_owner_only(self, owner_token, staff_token):
        # staff cannot delete
        r = requests.delete(f"{API}/bills/{pytest.bill_id}", headers=_hdr(staff_token))
        assert r.status_code == 403
        # owner deletes
        r = requests.delete(f"{API}/bills/{pytest.bill_id}", headers=_hdr(owner_token))
        assert r.status_code == 200
        # verify stock restored
        items = requests.get(f"{API}/items", headers=_hdr(owner_token)).json()
        rice = next(i for i in items if i["id"] == pytest.bill_item_id)
        assert rice["stock"] == pytest.approx(pytest.bill_orig_stock)


# ---------------- Purchases ---------------- #

class TestPurchases:
    def test_create_purchase_updates_stock_and_cost(self, owner_token, staff_token):
        items = requests.get(f"{API}/items", headers=_hdr(owner_token)).json()
        item = next(i for i in items if "Sugar" in i["name_en"])
        orig_stock = item["stock"]
        body = {
            "supplier_name": "TEST_Sup",
            "lines": [{"item_id": item["id"], "name_en": item["name_en"],
                       "unit": item["unit"], "quantity": 5, "cost": 42.0, "total": 210.0}],
            "amount_paid": 210.0,
        }
        # Staff cannot create purchase
        r = requests.post(f"{API}/purchases", json=body, headers=_hdr(staff_token))
        assert r.status_code == 403
        # Owner can
        r = requests.post(f"{API}/purchases", json=body, headers=_hdr(owner_token))
        assert r.status_code == 200
        assert r.json()["purchase_no"].startswith("P-")
        items2 = requests.get(f"{API}/items", headers=_hdr(owner_token)).json()
        item2 = next(i for i in items2 if i["id"] == item["id"])
        assert item2["stock"] == pytest.approx(orig_stock + 5)
        assert item2["cost_price"] == pytest.approx(42.0)
        pid = r.json()["id"]
        pdf = requests.get(f"{API}/purchases/{pid}/pdf", headers=_hdr(owner_token))
        assert pdf.status_code == 200
        assert pdf.headers.get("content-type", "").startswith("application/pdf")
        xls = requests.get(f"{API}/purchases/{pid}/excel", headers=_hdr(owner_token))
        assert xls.status_code == 200
        assert "spreadsheet" in xls.headers.get("content-type", "") or xls.content[:2] == b"PK"


# ---------------- Reports ---------------- #

class TestReports:
    def test_summary_owner(self, owner_token):
        r = requests.get(f"{API}/reports/summary", headers=_hdr(owner_token))
        assert r.status_code == 200
        d = r.json()
        for k in ("today_sales", "month_sales", "pending_credit", "stock_valuation", "low_stock_count", "low_stock_items"):
            assert k in d
        assert d["stock_valuation"] is not None

    def test_summary_staff_no_stock_val(self, staff_token):
        r = requests.get(f"{API}/reports/summary", headers=_hdr(staff_token))
        assert r.status_code == 200
        assert r.json()["stock_valuation"] is None

    def test_sales_series(self, owner_token):
        r = requests.get(f"{API}/reports/sales?days=30", headers=_hdr(owner_token))
        assert r.status_code == 200
        assert "series" in r.json()


# ---------------- Photo to Bill ---------------- #

class TestPhotoToBill:
    def test_csv_simple_format(self, owner_token):
        csv_data = "item,unit,qty\nRice,kg,2\nSugar,kg,1\nOil,L,3\n"
        files = {"file": ("order.csv", csv_data.encode(), "text/csv")}
        r = requests.post(f"{API}/photo-to-bill/read", files=files, headers=_hdr(owner_token))
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["engine"] == "csv"
        assert d["returned_lines"] == 3
        assert d["expected_lines"] == 3
        # matching
        rice_row = next((r for r in d["rows"] if r["name_en"].lower() == "rice"), None)
        assert rice_row is not None
        # should have matched Rice (Basmati) via fuzzy
        assert rice_row.get("matched_item_id"), "Rice row should match seeded Rice item"

    def test_csv_matrix_format(self, owner_token):
        # first col item, other cols customers
        csv_data = "item,custA,custB,custC\nRice,1,2,3\nSugar,5,,2\n"
        files = {"file": ("matrix.csv", csv_data.encode(), "text/csv")}
        r = requests.post(f"{API}/photo-to-bill/read", files=files, headers=_hdr(owner_token))
        assert r.status_code == 200
        d = r.json()
        assert d["engine"] == "csv"
        rice_row = next(r for r in d["rows"] if r["name_en"] == "Rice")
        assert rice_row["quantity"] == pytest.approx(6.0)
        sugar_row = next(r for r in d["rows"] if r["name_en"] == "Sugar")
        assert sugar_row["quantity"] == pytest.approx(7.0)

    def test_docx_parsing(self, owner_token):
        from docx import Document
        doc = Document()
        doc.add_paragraph("2 kg ચોખા")
        doc.add_paragraph("1 L Oil")
        doc.add_paragraph("500 gm Sugar")
        buf = io.BytesIO()
        doc.save(buf)
        buf.seek(0)
        files = {"file": ("order.docx", buf.getvalue(),
                          "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}
        r = requests.post(f"{API}/photo-to-bill/read", files=files, headers=_hdr(owner_token))
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["engine"] == "docx"
        assert d["returned_lines"] >= 3
        first = d["rows"][0]
        assert first["quantity"] == pytest.approx(2.0)

    def test_low_confidence_needs_check(self, owner_token):
        # CSV with missing quantity → needs_check=True
        csv_data = "item,unit,qty\nMysteryItem,kg,\n"
        files = {"file": ("bad.csv", csv_data.encode(), "text/csv")}
        r = requests.post(f"{API}/photo-to-bill/read", files=files, headers=_hdr(owner_token))
        assert r.status_code == 200
        row = r.json()["rows"][0]
        assert row["needs_check"] is True

    def test_image_via_gemini(self, owner_token):
        """Verify Gemini path is wired. Generate a tiny image with PIL."""
        try:
            from PIL import Image, ImageDraw, ImageFont
        except ImportError:
            pytest.skip("PIL not available")
        img = Image.new("RGB", (600, 400), "white")
        d = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("/app/backend/fonts/NotoSansGujarati-Regular.ttf", 28)
        except Exception:
            font = ImageFont.load_default()
        d.text((20, 20), "2 kg Rice", fill="black", font=font)
        d.text((20, 80), "1 L Oil", fill="black", font=font)
        d.text((20, 140), "500 gm Sugar", fill="black", font=font)
        buf = io.BytesIO()
        img.save(buf, format="JPEG")
        buf.seek(0)
        files = {"file": ("order.jpg", buf.getvalue(), "image/jpeg")}
        r = requests.post(f"{API}/photo-to-bill/read", files=files,
                          headers=_hdr(owner_token), timeout=90)
        if r.status_code == 500 and "API key" in r.text:
            pytest.skip("No GEMINI_API_KEY / OPENAI_API_KEY / EMERGENT_LLM_KEY configured")
        assert r.status_code == 200, f"Vision call failed: {r.status_code} {r.text[:500]}"
        d = r.json()
        assert d["engine"] in ("gemini", "openai", "gemini-3.1-pro")
        # We accept any rows count (the vision path is wired is what matters)
        assert isinstance(d["rows"], list)
