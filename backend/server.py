"""Main FastAPI application for the Kirana bilingual billing app."""
from fastapi import FastAPI, APIRouter, HTTPException, Depends, UploadFile, File, Response, Query
from fastapi.responses import StreamingResponse, FileResponse
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import certifi
import os
import logging
import io
import tempfile
from pathlib import Path
from datetime import datetime, timezone
from typing import List, Optional
from pydantic import BaseModel

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

# Mongo (Atlas TLS: system CAs plus certifi bundle; never log MONGO_URL)
mongo_url = os.environ["MONGO_URL"]
client = AsyncIOMotorClient(mongo_url, tlsCAFile=certifi.where()) if mongo_url.startswith("mongodb+srv") else AsyncIOMotorClient(mongo_url)
db = client[os.environ["DB_NAME"]]

# App
app = FastAPI(title="Kirana Billing API")
api = APIRouter(prefix="/api")

# Imports that depend on `db` (post db init to avoid cycle):
from models import (
    User, UserPublic, RegisterInput, LoginInput,
    Item, ItemInput, Customer, CustomerInput, Supplier, SupplierInput,
    Bill, BillInput, BillLine, Purchase, PurchaseInput, PurchaseLine,
    BillTemplate, TemplateInput,
    Shop, ShopInput, OtpRequest, OtpVerify,
    CashEntry, CashEntryInput,
    BillReturn, ReturnInput, ReturnLine,
    PhotoReadResult, VoiceParseResult, now_iso,
)
from auth import hash_password, verify_password, make_token, get_current_user, require_owner
from photo_reader import read_image_or_pdf, parse_csv_bytes, parse_excel_bytes, parse_docx_bytes
from llm_client import engine_label
from pdf_gen import generate_bill_pdf, generate_purchase_pdf
from label_gen import generate_labels_pdf
from report_gen import generate_z_report_pdf, generate_return_pdf
from seed import seed_if_empty
from openpyxl import Workbook
import voice_parser
import random

logger = logging.getLogger("kirana")
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")


async def get_shop(user=Depends(get_current_user)) -> str:
    """Returns the user's active shop_id. Raises 400 if none set."""
    sid = user.get("active_shop_id")
    if not sid:
        raise HTTPException(400, "No active shop selected")
    return sid


# ---------------- SHOPS ---------------- #

@api.get("/shops")
async def list_shops(user=Depends(get_current_user)):
    """List all shops. Owners see all; staff see only their active shop."""
    if user.get("role") == "owner":
        return await db.shops.find({}, {"_id": 0}).sort("created_at", 1).to_list(100)
    sid = user.get("active_shop_id")
    if not sid:
        return []
    s = await db.shops.find_one({"id": sid}, {"_id": 0})
    return [s] if s else []


@api.post("/shops", response_model=Shop)
async def create_shop(body: ShopInput, user=Depends(require_owner)):
    if not body.name.strip():
        raise HTTPException(400, "Shop name required")
    shop = Shop(name=body.name.strip(), created_by=user["id"])
    await db.shops.insert_one(shop.model_dump())
    return shop


@api.post("/shops/{sid}/switch")
async def switch_shop(sid: str, user=Depends(get_current_user)):
    shop = await db.shops.find_one({"id": sid}, {"_id": 0})
    if not shop:
        raise HTTPException(404, "Shop not found")
    await db.users.update_one({"id": user["id"]}, {"$set": {"active_shop_id": sid}})
    return {"ok": True, "active_shop_id": sid, "shop": shop}


@api.delete("/shops/{sid}")
async def delete_shop(sid: str, user=Depends(require_owner)):
    total = await db.shops.count_documents({})
    if total <= 1:
        raise HTTPException(400, "Cannot delete the last shop")
    await db.shops.delete_one({"id": sid})
    # Any user who was on this shop is moved to another
    other = await db.shops.find_one({}, {"_id": 0})
    if other:
        await db.users.update_many({"active_shop_id": sid}, {"$set": {"active_shop_id": other["id"]}})
    return {"ok": True}


# ---------------- AUTH ---------------- #

class AuthResponse(BaseModel):
    token: str
    user: UserPublic


@api.post("/auth/register", response_model=AuthResponse)
async def register(body: RegisterInput):
    if not body.phone and not body.email:
        raise HTTPException(400, "Phone or email required")
    q = {"$or": []}
    if body.phone:
        q["$or"].append({"phone": body.phone})
    if body.email:
        q["$or"].append({"email": body.email})
    existing = await db.users.find_one(q, {"_id": 0}) if q["$or"] else None
    if existing:
        raise HTTPException(409, "User already exists")
    user = User(name=body.name, phone=body.phone, email=body.email,
                password_hash=hash_password(body.password), role=body.role)
    await db.users.insert_one(user.model_dump())
    return {"token": make_token(user.id), "user": UserPublic(**user.model_dump()).model_dump()}


@api.post("/auth/login", response_model=AuthResponse)
async def login(body: LoginInput):
    ident = body.identifier.strip()
    user = await db.users.find_one({"$or": [{"phone": ident}, {"email": ident}]}, {"_id": 0})
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(401, "Invalid credentials")
    return {"token": make_token(user["id"]), "user": UserPublic(**user).model_dump()}


@api.get("/auth/me", response_model=UserPublic)
async def me(user=Depends(get_current_user)):
    return UserPublic(**user).model_dump()


@api.patch("/auth/language")
async def set_language(body: dict, user=Depends(get_current_user)):
    lang = body.get("language", "en")
    if lang not in ("en", "gu"):
        raise HTTPException(400, "Invalid language")
    await db.users.update_one({"id": user["id"]}, {"$set": {"language": lang}})
    return {"ok": True, "language": lang}


# ---------------- OTP (Demo mode) ---------------- #

@api.post("/auth/otp/send")
async def otp_send(body: OtpRequest):
    ident = body.identifier.strip()
    user = await db.users.find_one({"$or": [{"phone": ident}, {"email": ident}]}, {"_id": 0})
    if not user:
        raise HTTPException(404, "No account with this phone/email")
    code = f"{random.randint(0, 999999):06d}"
    from datetime import datetime as _dt, timedelta as _td, timezone as _tz
    expires = (_dt.now(_tz.utc) + _td(minutes=5)).isoformat()
    await db.otps.update_one(
        {"identifier": ident},
        {"$set": {"identifier": ident, "code": code, "expires_at": expires, "user_id": user["id"]}},
        upsert=True,
    )
    logger.info(f"[DEMO OTP] {ident} -> {code}")
    # Demo mode: return the code so the UI can display it. Swap to SMS provider later.
    return {"ok": True, "demo_mode": True, "otp": code, "expires_in": 300}


@api.post("/auth/otp/verify", response_model=AuthResponse)
async def otp_verify(body: OtpVerify):
    ident = body.identifier.strip()
    rec = await db.otps.find_one({"identifier": ident}, {"_id": 0})
    if not rec:
        raise HTTPException(400, "No OTP requested for this identifier")
    from datetime import datetime as _dt, timezone as _tz
    if _dt.fromisoformat(rec["expires_at"]) < _dt.now(_tz.utc):
        raise HTTPException(400, "OTP expired")
    if rec["code"] != body.code.strip():
        raise HTTPException(401, "Invalid OTP")
    await db.otps.delete_one({"identifier": ident})
    user = await db.users.find_one({"id": rec["user_id"]}, {"_id": 0})
    if not user:
        raise HTTPException(404, "User not found")
    return {"token": make_token(user["id"]), "user": UserPublic(**user).model_dump()}


# ---------------- ITEMS ---------------- #

def _strip_cost(item: dict, user: dict) -> dict:
    """Staff cannot see cost_price."""
    if user.get("role") != "owner":
        item = {**item, "cost_price": None}
    return item


@api.get("/items")
async def list_items(user=Depends(get_current_user), shop_id: str = Depends(get_shop), q: Optional[str] = None):
    query = {"shop_id": shop_id}
    if q:
        query = {"$and": [{"shop_id": shop_id}, {"$or": [{"name_en": {"$regex": q, "$options": "i"}},
                         {"name_gu": {"$regex": q, "$options": "i"}}]}]}
    items = await db.items.find(query, {"_id": 0}).sort("name_en", 1).to_list(1000)
    return [_strip_cost(i, user) for i in items]


@api.post("/items", response_model=Item)
async def create_item(body: ItemInput, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    if user.get("role") != "owner" and (body.cost_price or 0) > 0:
        body.cost_price = 0
    item = Item(**body.model_dump(), shop_id=shop_id)
    await db.items.insert_one(item.model_dump())
    return item


@api.put("/items/{item_id}", response_model=Item)
async def update_item(item_id: str, body: ItemInput, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    existing = await db.items.find_one({"id": item_id, "shop_id": shop_id}, {"_id": 0})
    if not existing:
        raise HTTPException(404, "Item not found")
    updated = {**existing, **body.model_dump()}
    if user.get("role") != "owner":
        updated["cost_price"] = existing.get("cost_price", 0)
    updated["shop_id"] = shop_id
    await db.items.update_one({"id": item_id}, {"$set": updated})
    return Item(**updated)


@api.delete("/items/{item_id}")
async def delete_item(item_id: str, user=Depends(require_owner), shop_id: str = Depends(get_shop)):
    await db.items.delete_one({"id": item_id, "shop_id": shop_id})
    return {"ok": True}


@api.get("/items/by-barcode/{code}")
async def item_by_barcode(code: str, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    it = await db.items.find_one({"barcode": code, "shop_id": shop_id}, {"_id": 0})
    if not it:
        raise HTTPException(404, "No item with this barcode")
    return _strip_cost(it, user)


@api.get("/items/{item_id}/labels")
async def item_labels_pdf(item_id: str, count: int = 24, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    it = await db.items.find_one({"id": item_id, "shop_id": shop_id}, {"_id": 0})
    if not it:
        raise HTTPException(404, "Item not found")
    shop = await db.shops.find_one({"id": shop_id}, {"_id": 0})
    pdf = generate_labels_pdf(it, count=count, shop_name=(shop or {}).get("name", "Kirana Store"))
    fname = (it.get("name_en") or "item").replace(" ", "-")
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="labels-{fname}.pdf"'})


# ---------------- TEMPLATES ---------------- #

@api.get("/templates")
async def list_templates(user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    return await db.templates.find({"shop_id": shop_id}, {"_id": 0}).sort("created_at", -1).to_list(500)


@api.get("/templates/{tid}")
async def get_template(tid: str, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    tmpl = await db.templates.find_one({"id": tid, "shop_id": shop_id}, {"_id": 0})
    if not tmpl:
        raise HTTPException(404, "Template not found")
    return tmpl


@api.post("/templates", response_model=BillTemplate)
async def create_template(body: TemplateInput, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    if not body.name.strip():
        raise HTTPException(400, "Template name required")
    if not body.lines:
        raise HTTPException(400, "Template has no lines")
    tmpl = BillTemplate(**body.model_dump(), created_by=user["id"], shop_id=shop_id)
    await db.templates.insert_one(tmpl.model_dump())
    return tmpl


@api.delete("/templates/{tid}")
async def delete_template(tid: str, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    await db.templates.delete_one({"id": tid, "shop_id": shop_id})
    return {"ok": True}


# ---------------- CUSTOMERS ---------------- #

@api.get("/customers")
async def list_customers(user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    return await db.customers.find({"shop_id": shop_id}, {"_id": 0}).sort("name", 1).to_list(1000)


@api.post("/customers", response_model=Customer)
async def create_customer(body: CustomerInput, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    c = Customer(**body.model_dump(), shop_id=shop_id)
    await db.customers.insert_one(c.model_dump())
    return c


@api.put("/customers/{cid}", response_model=Customer)
async def update_customer(cid: str, body: CustomerInput, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    existing = await db.customers.find_one({"id": cid, "shop_id": shop_id}, {"_id": 0})
    if not existing:
        raise HTTPException(404, "Customer not found")
    updated = {**existing, **body.model_dump(), "shop_id": shop_id}
    await db.customers.update_one({"id": cid}, {"$set": updated})
    return Customer(**updated)


@api.delete("/customers/{cid}")
async def delete_customer(cid: str, user=Depends(require_owner), shop_id: str = Depends(get_shop)):
    await db.customers.delete_one({"id": cid, "shop_id": shop_id})
    return {"ok": True}


# ---------------- SUPPLIERS ---------------- #

@api.get("/suppliers")
async def list_suppliers(user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    return await db.suppliers.find({"shop_id": shop_id}, {"_id": 0}).sort("name", 1).to_list(1000)


@api.post("/suppliers", response_model=Supplier)
async def create_supplier(body: SupplierInput, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    s = Supplier(**body.model_dump(), shop_id=shop_id)
    await db.suppliers.insert_one(s.model_dump())
    return s


@api.delete("/suppliers/{sid}")
async def delete_supplier(sid: str, user=Depends(require_owner), shop_id: str = Depends(get_shop)):
    await db.suppliers.delete_one({"id": sid, "shop_id": shop_id})
    return {"ok": True}


# ---------------- BILLS ---------------- #

async def _next_bill_no(shop_id: str):
    c = await db.bills.count_documents({"shop_id": shop_id}) + 1
    yr = datetime.now(timezone.utc).year
    return f"B-{yr}-{c:05d}"


@api.get("/bills")
async def list_bills(user=Depends(get_current_user), shop_id: str = Depends(get_shop), limit: int = 200):
    return await db.bills.find({"shop_id": shop_id}, {"_id": 0}).sort("created_at", -1).to_list(limit)


@api.get("/bills/{bid}")
async def get_bill(bid: str, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    b = await db.bills.find_one({"id": bid, "shop_id": shop_id}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Bill not found")
    return b


@api.post("/bills", response_model=Bill)
async def create_bill(body: BillInput, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    if not body.lines:
        raise HTTPException(400, "Bill has no lines")
    for line in body.lines:
        if not line.name_en or line.quantity is None or line.quantity <= 0:
            raise HTTPException(400, "Every line must have name and quantity > 0")
    subtotal = sum(l.total for l in body.lines)
    total = max(0.0, subtotal - body.discount)
    if body.amount_paid >= total:
        status = "paid"
    elif body.amount_paid <= 0:
        status = "credit"
    else:
        status = "partial"
    bill = Bill(
        bill_no=await _next_bill_no(shop_id),
        shop_id=shop_id,
        customer_id=body.customer_id, customer_name=body.customer_name,
        lines=body.lines, subtotal=subtotal, discount=body.discount, total=total,
        amount_paid=body.amount_paid, status=status, notes=body.notes,
        language=body.language, created_by=user["id"],
    )
    await db.bills.insert_one(bill.model_dump())
    for line in body.lines:
        if line.item_id:
            await db.items.update_one({"id": line.item_id, "shop_id": shop_id}, {"$inc": {"stock": -float(line.quantity)}})
    if body.customer_id and (total - body.amount_paid) > 0:
        await db.customers.update_one({"id": body.customer_id, "shop_id": shop_id}, {"$inc": {"balance": total - body.amount_paid}})
    # Cash-drawer auto-log: any amount paid on a bill is treated as cash-in
    if body.amount_paid > 0:
        ce = CashEntry(shop_id=shop_id, type="in", amount=float(body.amount_paid),
                       category="sale", note=f"Bill {bill.bill_no}",
                       ref_type="bill", ref_id=bill.id, created_by=user["id"])
        await db.cash_entries.insert_one(ce.model_dump())
    return bill


@api.delete("/bills/{bid}")
async def delete_bill(bid: str, user=Depends(require_owner), shop_id: str = Depends(get_shop)):
    b = await db.bills.find_one({"id": bid, "shop_id": shop_id}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Bill not found")
    for line in b.get("lines", []):
        if line.get("item_id"):
            await db.items.update_one({"id": line["item_id"], "shop_id": shop_id}, {"$inc": {"stock": float(line.get("quantity", 0))}})
    if b.get("customer_id"):
        outstanding = b.get("total", 0) - b.get("amount_paid", 0)
        if outstanding > 0:
            await db.customers.update_one({"id": b["customer_id"], "shop_id": shop_id}, {"$inc": {"balance": -outstanding}})
    # Remove any cash entries tied to this bill
    await db.cash_entries.delete_many({"ref_type": "bill", "ref_id": bid, "shop_id": shop_id})
    await db.bills.delete_one({"id": bid, "shop_id": shop_id})
    return {"ok": True}


@api.get("/bills/{bid}/pdf")
async def bill_pdf(bid: str, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    b = await db.bills.find_one({"id": bid, "shop_id": shop_id}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Bill not found")
    shop = await db.shops.find_one({"id": shop_id}, {"_id": 0})
    pdf_bytes = generate_bill_pdf(b, shop_name=(shop or {}).get("name", "Kirana Store"))
    return Response(content=pdf_bytes, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="bill-{b["bill_no"]}.pdf"'})


# ---------------- PURCHASES ---------------- #

async def _next_purchase_no(shop_id: str):
    c = await db.purchases.count_documents({"shop_id": shop_id}) + 1
    yr = datetime.now(timezone.utc).year
    return f"P-{yr}-{c:05d}"


@api.get("/purchases")
async def list_purchases(user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    return await db.purchases.find({"shop_id": shop_id}, {"_id": 0}).sort("created_at", -1).to_list(200)


@api.post("/purchases", response_model=Purchase)
async def create_purchase(body: PurchaseInput, user=Depends(require_owner), shop_id: str = Depends(get_shop)):
    if not body.lines:
        raise HTTPException(400, "Purchase has no lines")
    total = sum(l.total for l in body.lines)
    status = "paid" if body.amount_paid >= total else ("partial" if body.amount_paid > 0 else "credit")
    p = Purchase(
        purchase_no=await _next_purchase_no(shop_id),
        shop_id=shop_id,
        supplier_id=body.supplier_id, supplier_name=body.supplier_name,
        lines=body.lines, total=total, amount_paid=body.amount_paid, status=status,
        notes=body.notes, created_by=user["id"],
    )
    await db.purchases.insert_one(p.model_dump())
    for line in body.lines:
        if line.item_id:
            await db.items.update_one({"id": line.item_id, "shop_id": shop_id}, {
                "$inc": {"stock": float(line.quantity)},
                "$set": {"cost_price": float(line.cost)},
            })
    if body.supplier_id and (total - body.amount_paid) > 0:
        await db.suppliers.update_one({"id": body.supplier_id, "shop_id": shop_id}, {"$inc": {"balance": total - body.amount_paid}})
    # Cash-drawer auto-log: amount paid on a purchase is cash-out
    if body.amount_paid > 0:
        ce = CashEntry(shop_id=shop_id, type="out", amount=float(body.amount_paid),
                       category="purchase", note=f"Purchase {p.purchase_no}",
                       ref_type="purchase", ref_id=p.id, created_by=user["id"])
        await db.cash_entries.insert_one(ce.model_dump())
    return p


async def _get_purchase(pid: str, shop_id: str):
    p = await db.purchases.find_one({"id": pid, "shop_id": shop_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Purchase not found")
    return p


def _purchases_xlsx(purchases: list) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Purchases"
    ws.append(["Date", "Purchase No", "Supplier", "Status", "Item EN", "Item GU", "Qty", "Unit", "Cost", "Line Total", "Purchase Total", "Paid"])
    for p in purchases:
        lines = p.get("lines") or []
        if not lines:
            ws.append([
                str(p.get("created_at", ""))[:10], p.get("purchase_no"), p.get("supplier_name"),
                p.get("status"), "", "", "", "", "", "", p.get("total"), p.get("amount_paid"),
            ])
            continue
        for idx, line in enumerate(lines):
            ws.append([
                str(p.get("created_at", ""))[:10] if idx == 0 else "",
                p.get("purchase_no") if idx == 0 else "",
                p.get("supplier_name") if idx == 0 else "",
                p.get("status") if idx == 0 else "",
                line.get("name_en", ""),
                line.get("name_gu", ""),
                line.get("quantity"),
                line.get("unit"),
                line.get("cost"),
                line.get("total"),
                p.get("total") if idx == 0 else "",
                p.get("amount_paid") if idx == 0 else "",
            ])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@api.get("/purchases/export.xlsx")
async def export_purchases_xlsx(
    from_date: Optional[str] = Query(None, alias="from"),
    to_date: Optional[str] = Query(None, alias="to"),
    user=Depends(require_owner),
    shop_id: str = Depends(get_shop),
):
    q = {"shop_id": shop_id}
    created = {}
    if from_date:
        created["$gte"] = from_date
    if to_date:
        created["$lte"] = to_date + "T23:59:59"
    if created:
        q["created_at"] = created
    purchases = await db.purchases.find(q, {"_id": 0}).sort("created_at", -1).to_list(2000)
    data = _purchases_xlsx(purchases)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="purchases.xlsx"'},
    )


@api.get("/purchases/{pid}")
async def get_purchase(pid: str, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    return await _get_purchase(pid, shop_id)


@api.get("/purchases/{pid}/pdf")
async def purchase_pdf(pid: str, lang: str = "en", user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    p = await _get_purchase(pid, shop_id)
    shop = await db.shops.find_one({"id": shop_id}, {"_id": 0})
    pdf_bytes = generate_purchase_pdf(p, shop_name=(shop or {}).get("name", "Kirana Store"), lang=lang if lang in ("en", "gu") else "en")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="purchase-{p.get("purchase_no", pid)}.pdf"'},
    )


@api.get("/purchases/{pid}/excel")
async def purchase_excel(pid: str, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    p = await _get_purchase(pid, shop_id)
    data = _purchases_xlsx([p])
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="purchase-{p.get("purchase_no", pid)}.xlsx"'},
    )


# ---------------- CASH DRAWER ---------------- #

@api.get("/cash-drawer")
async def cash_drawer(date: Optional[str] = None, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    """Get today's (or a given date's) cash entries + totals for the active shop."""
    from datetime import date as _date
    day = date or _date.today().isoformat()
    q = {"shop_id": shop_id, "created_at": {"$gte": day, "$lt": day + "T99"}}
    entries = await db.cash_entries.find(q, {"_id": 0}).sort("created_at", -1).to_list(500)
    total_in = sum(e["amount"] for e in entries if e["type"] == "in")
    total_out = sum(e["amount"] for e in entries if e["type"] == "out")
    return {
        "date": day,
        "total_in": total_in,
        "total_out": total_out,
        "net": total_in - total_out,
        "entries": entries,
    }


@api.post("/cash-drawer", response_model=CashEntry)
async def cash_add(body: CashEntryInput, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    if body.amount <= 0:
        raise HTTPException(400, "Amount must be > 0")
    ce = CashEntry(shop_id=shop_id, type=body.type, amount=float(body.amount),
                   category=body.category, note=body.note,
                   ref_type="manual", created_by=user["id"])
    await db.cash_entries.insert_one(ce.model_dump())
    return ce


@api.delete("/cash-drawer/{eid}")
async def cash_delete(eid: str, user=Depends(require_owner), shop_id: str = Depends(get_shop)):
    entry = await db.cash_entries.find_one({"id": eid, "shop_id": shop_id}, {"_id": 0})
    if not entry:
        raise HTTPException(404, "Entry not found")
    if entry.get("ref_type") in ("bill", "purchase", "return"):
        raise HTTPException(400, "Cannot delete auto-logged entry. Delete the source bill/purchase/return instead.")
    await db.cash_entries.delete_one({"id": eid, "shop_id": shop_id})
    return {"ok": True}


# ---------------- RETURNS ---------------- #

async def _next_return_no(shop_id: str):
    c = await db.returns.count_documents({"shop_id": shop_id}) + 1
    yr = datetime.now(timezone.utc).year
    return f"R-{yr}-{c:05d}"


@api.get("/returns")
async def list_returns(user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    return await db.returns.find({"shop_id": shop_id}, {"_id": 0}).sort("created_at", -1).to_list(200)


@api.get("/returns/{rid}")
async def get_return(rid: str, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    r = await db.returns.find_one({"id": rid, "shop_id": shop_id}, {"_id": 0})
    if not r:
        raise HTTPException(404, "Return not found")
    return r


@api.get("/bills/{bid}/returns")
async def list_returns_for_bill(bid: str, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    return await db.returns.find({"bill_id": bid, "shop_id": shop_id}, {"_id": 0}).sort("created_at", -1).to_list(50)


@api.post("/bills/{bid}/return", response_model=BillReturn)
async def create_return(bid: str, body: ReturnInput, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    bill = await db.bills.find_one({"id": bid, "shop_id": shop_id}, {"_id": 0})
    if not bill:
        raise HTTPException(404, "Bill not found")
    if not body.lines:
        raise HTTPException(400, "Return has no lines")

    # Validate each return line qty <= original bill line qty (net of prior returns)
    prior_returns = await db.returns.find({"bill_id": bid, "shop_id": shop_id}, {"_id": 0}).to_list(50)
    already_returned = {}
    for pr in prior_returns:
        for pl in pr.get("lines", []):
            key = pl.get("item_id") or pl.get("name_en")
            already_returned[key] = already_returned.get(key, 0) + float(pl.get("quantity", 0))

    for rl in body.lines:
        if not rl.name_en or rl.quantity <= 0:
            raise HTTPException(400, "Every return line must have a name and quantity > 0")
        # find matching bill line
        key = rl.item_id or rl.name_en
        orig = next((bl for bl in bill.get("lines", []) if (bl.get("item_id") or bl.get("name_en")) == key), None)
        if orig is None:
            raise HTTPException(400, f"Item '{rl.name_en}' is not on bill {bill['bill_no']}")
        remaining = float(orig.get("quantity", 0)) - already_returned.get(key, 0)
        if rl.quantity > remaining + 1e-6:
            raise HTTPException(400, f"Return quantity for '{rl.name_en}' exceeds remaining ({remaining:g})")

    total = sum(l.total for l in body.lines)
    refund = max(0.0, min(float(body.refund_amount or 0), total))

    ret = BillReturn(
        return_no=await _next_return_no(shop_id),
        shop_id=shop_id,
        bill_id=bid, bill_no=bill.get("bill_no", ""),
        customer_id=bill.get("customer_id"), customer_name=bill.get("customer_name", ""),
        lines=body.lines, total=total, refund_amount=refund,
        notes=body.notes, language=body.language, created_by=user["id"],
    )
    await db.returns.insert_one(ret.model_dump())

    # 1. Restore stock
    for line in body.lines:
        if line.item_id:
            await db.items.update_one({"id": line.item_id, "shop_id": shop_id},
                                      {"$inc": {"stock": float(line.quantity)}})

    # 2. Cash refund (if any) → cash-out entry
    if refund > 0:
        ce = CashEntry(shop_id=shop_id, type="out", amount=refund,
                       category="sale", note=f"Refund for Bill {bill.get('bill_no','')}",
                       ref_type="return", ref_id=ret.id, created_by=user["id"])
        await db.cash_entries.insert_one(ce.model_dump())

    # 3. Adjust customer balance — reduce outstanding by (total - refund)
    #    (they owed us `total` less; refund reduces cash but not their credit.)
    outstanding_reduction = total - refund
    if bill.get("customer_id") and outstanding_reduction > 0:
        await db.customers.update_one({"id": bill["customer_id"], "shop_id": shop_id},
                                      {"$inc": {"balance": -outstanding_reduction}})

    return ret


@api.get("/returns/{rid}/pdf")
async def return_pdf(rid: str, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    r = await db.returns.find_one({"id": rid, "shop_id": shop_id}, {"_id": 0})
    if not r:
        raise HTTPException(404, "Return not found")
    shop = await db.shops.find_one({"id": shop_id}, {"_id": 0})
    pdf = generate_return_pdf(r, shop_name=(shop or {}).get("name", "Kirana Store"))
    rn = r.get("return_no", "return")
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="return-{rn}.pdf"'})


# ---------------- Z-REPORT ---------------- #

async def _aggregate_z_report(shop_id: str, day: str, shop_name: str) -> dict:
    """Aggregate one day of activity for a Z-Report."""
    day_lo = day
    day_hi = day + "T99"

    bills = await db.bills.find({"shop_id": shop_id, "created_at": {"$gte": day_lo, "$lt": day_hi}}, {"_id": 0}).to_list(5000)
    all_bills = await db.bills.find({"shop_id": shop_id}, {"_id": 0}).to_list(20000)
    purchases = await db.purchases.find({"shop_id": shop_id, "created_at": {"$gte": day_lo, "$lt": day_hi}}, {"_id": 0}).to_list(2000)
    returns = await db.returns.find({"shop_id": shop_id, "created_at": {"$gte": day_lo, "$lt": day_hi}}, {"_id": 0}).to_list(2000)
    cash = await db.cash_entries.find({"shop_id": shop_id, "created_at": {"$gte": day_lo, "$lt": day_hi}}, {"_id": 0}).to_list(2000)

    total_sales = sum(b["total"] for b in bills)
    paid_count = sum(1 for b in bills if b.get("status") == "paid")
    partial_count = sum(1 for b in bills if b.get("status") == "partial")
    credit_count = sum(1 for b in bills if b.get("status") == "credit")

    return_amount = sum(r.get("total", 0) for r in returns)
    net_sales = total_sales - return_amount

    total_purchases = sum(p.get("total", 0) for p in purchases)
    cash_in = sum(c["amount"] for c in cash if c["type"] == "in")
    cash_out = sum(c["amount"] for c in cash if c["type"] == "out")
    pending_credit = sum(max(0, b["total"] - b.get("amount_paid", 0)) for b in all_bills)

    # Top items — aggregate across today's bill lines
    agg = {}
    for b in bills:
        for l in b.get("lines", []):
            key = l.get("item_id") or l.get("name_en")
            e = agg.setdefault(key, {"name_en": l.get("name_en"), "name_gu": l.get("name_gu",""),
                                     "unit": l.get("unit"), "quantity": 0, "amount": 0})
            e["quantity"] += float(l.get("quantity", 0))
            e["amount"] += float(l.get("total", 0))
    # Subtract returned items
    for r in returns:
        for l in r.get("lines", []):
            key = l.get("item_id") or l.get("name_en")
            if key in agg:
                agg[key]["quantity"] -= float(l.get("quantity", 0))
                agg[key]["amount"] -= float(l.get("total", 0))
    items_list = [v for v in agg.values() if v["quantity"] > 0]
    top_by_qty = sorted(items_list, key=lambda x: -x["quantity"])[:5]
    top_by_amount = sorted(items_list, key=lambda x: -x["amount"])[:5]

    return {
        "date": day,
        "shop_name": shop_name,
        "total_sales": total_sales,
        "bill_count": len(bills),
        "paid_count": paid_count,
        "partial_count": partial_count,
        "credit_count": credit_count,
        "return_count": len(returns),
        "return_amount": return_amount,
        "net_sales": net_sales,
        "cash_in": cash_in,
        "cash_out": cash_out,
        "net_cash": cash_in - cash_out,
        "total_purchases": total_purchases,
        "purchase_count": len(purchases),
        "pending_credit": pending_credit,
        "top_by_qty": top_by_qty,
        "top_by_amount": top_by_amount,
        "generated_at": now_iso(),
    }


@api.get("/reports/z-report")
async def z_report_json(date: Optional[str] = None, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    from datetime import date as _date
    day = date or _date.today().isoformat()
    shop = await db.shops.find_one({"id": shop_id}, {"_id": 0})
    return await _aggregate_z_report(shop_id, day, (shop or {}).get("name", "Kirana Store"))


@api.get("/reports/z-report/pdf")
async def z_report_pdf(date: Optional[str] = None, user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    from datetime import date as _date
    day = date or _date.today().isoformat()
    shop = await db.shops.find_one({"id": shop_id}, {"_id": 0})
    z = await _aggregate_z_report(shop_id, day, (shop or {}).get("name", "Kirana Store"))
    pdf = generate_z_report_pdf(z, shop_name=z["shop_name"])
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="z-report-{day}.pdf"'})


# ---------------- REPORTS ---------------- #

@api.get("/reports/summary")
async def report_summary(user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    from datetime import date
    today = date.today().isoformat()
    month = today[:7]
    all_bills = await db.bills.find({"shop_id": shop_id}, {"_id": 0}).to_list(5000)
    today_sales = sum(b["total"] for b in all_bills if b["created_at"][:10] == today)
    month_sales = sum(b["total"] for b in all_bills if b["created_at"][:7] == month)
    pending_credit = sum(max(0, b["total"] - b["amount_paid"]) for b in all_bills)
    items = await db.items.find({"shop_id": shop_id}, {"_id": 0}).to_list(2000)
    stock_valuation = sum((it.get("cost_price") or 0) * it.get("stock", 0) for it in items) if user["role"] == "owner" else None
    low_stock = [i for i in items if i.get("stock", 0) < 5]
    return {
        "today_sales": today_sales,
        "month_sales": month_sales,
        "pending_credit": pending_credit,
        "stock_valuation": stock_valuation,
        "low_stock_count": len(low_stock),
        "low_stock_items": low_stock[:10],
        "bill_count_today": sum(1 for b in all_bills if b["created_at"][:10] == today),
    }


@api.get("/reports/sales")
async def report_sales(user=Depends(get_current_user), shop_id: str = Depends(get_shop), days: int = 30):
    from datetime import date, timedelta
    since = (date.today() - timedelta(days=days)).isoformat()
    bills = await db.bills.find({"shop_id": shop_id, "created_at": {"$gte": since}}, {"_id": 0}).to_list(5000)
    by_day = {}
    for b in bills:
        d = b["created_at"][:10]
        by_day[d] = by_day.get(d, 0) + b["total"]
    days_list = sorted(by_day.keys())
    return {"series": [{"date": d, "amount": by_day[d]} for d in days_list]}


# ---------------- PHOTO / DOC READER ---------------- #

@api.post("/photo-to-bill/read", response_model=PhotoReadResult)
async def photo_to_bill_read(file: UploadFile = File(...), user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    content = await file.read()
    filename = (file.filename or "").lower()
    mime = file.content_type or ""

    warnings = []
    engine = "unknown"
    result = None

    try:
        if filename.endswith(".csv") or mime == "text/csv":
            result = parse_csv_bytes(content)
            engine = "csv"
        elif filename.endswith((".xlsx", ".xls")) or "spreadsheet" in mime or "excel" in mime:
            result = parse_excel_bytes(content)
            engine = "excel"
        elif filename.endswith(".docx") or "wordprocessingml" in mime:
            result = parse_docx_bytes(content)
            engine = "docx"
        elif filename.endswith((".jpg", ".jpeg", ".png", ".webp")) or mime.startswith("image/") or filename.endswith(".pdf") or mime == "application/pdf":
            # Write to temp, call Gemini
            suffix = Path(filename).suffix or (".pdf" if "pdf" in mime else ".jpg")
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(content)
                tmp_path = tmp.name
            try:
                # infer mime
                if not mime or mime == "application/octet-stream":
                    if suffix in (".jpg", ".jpeg"): mime = "image/jpeg"
                    elif suffix == ".png": mime = "image/png"
                    elif suffix == ".webp": mime = "image/webp"
                    elif suffix == ".pdf": mime = "application/pdf"
                result = await read_image_or_pdf(tmp_path, mime, session_id=f"read-{user['id']}-{datetime.now(timezone.utc).timestamp()}")
                engine = engine_label()
            finally:
                try:
                    os.unlink(tmp_path)
                except Exception:
                    pass
        else:
            raise HTTPException(400, f"Unsupported file type: {filename}")
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Read failed")
        raise HTTPException(500, f"Failed to read file: {e}")

    # Match rows to catalog items (best-effort)
    catalog = await db.items.find({"shop_id": shop_id}, {"_id": 0}).to_list(2000)

    def match(row):
        name = (row.get("name_en") or "").strip().lower()
        gu = (row.get("name_gu") or "").strip()
        for it in catalog:
            if name and it["name_en"].lower() == name:
                return it
            if gu and it.get("name_gu") == gu:
                return it
        # fuzzy contains
        for it in catalog:
            if name and (name in it["name_en"].lower() or it["name_en"].lower() in name):
                return it
        return None

    for row in result.get("rows", []):
        m = match(row)
        if m:
            row["matched_item_id"] = m["id"]
            if not row.get("name_en"):
                row["name_en"] = m["name_en"]
            if not row.get("name_gu"):
                row["name_gu"] = m.get("name_gu", "")
            if not row.get("unit"):
                row["unit"] = m.get("unit", "pcs")

    expected = int(result.get("expected_lines", len(result.get("rows", []))))
    returned = len(result.get("rows", []))
    if expected != returned:
        warnings.append(f"AI reported {expected} lines but returned {returned}. Review carefully.")

    return PhotoReadResult(
        engine=engine, expected_lines=expected, returned_lines=returned,
        rows=result.get("rows", []), warnings=warnings,
    )


# ---------------- VOICE → LINES ---------------- #

@api.post("/voice/parse", response_model=VoiceParseResult)
async def voice_parse(file: UploadFile = File(...), user=Depends(get_current_user), shop_id: str = Depends(get_shop)):
    content = await file.read()
    if not content:
        raise HTTPException(400, "Empty audio")
    suffix = Path(file.filename or "").suffix or ".webm"
    if suffix not in (".webm", ".mp3", ".wav", ".m4a", ".mp4", ".mpeg", ".mpga"):
        suffix = ".webm"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(content)
        tmp_path = tmp.name
    try:
        audio_mime = file.content_type or "audio/webm"
        transcript = await voice_parser.transcribe(tmp_path, audio_mime)
        parsed = await voice_parser.parse_transcript(
            transcript, session_id=f"voice-{user['id']}-{datetime.now(timezone.utc).timestamp()}"
        )
        catalog = await db.items.find({"shop_id": shop_id}, {"_id": 0}).to_list(2000)
        lines = await voice_parser.match_to_catalog(parsed.get("lines", []), catalog)
        return VoiceParseResult(
            transcript=transcript,
            language_detected=parsed.get("language_detected"),
            lines=lines,
        )
    except Exception as e:
        logger.exception("voice parse failed")
        raise HTTPException(500, f"Voice parse failed: {e}")
    finally:
        try: os.unlink(tmp_path)
        except Exception: pass


# ---------------- MISC ---------------- #

@api.get("/")
async def root():
    return {"message": "Kirana API", "status": "ok"}


app.include_router(api)

_cors = [
    o.strip()
    for o in os.environ.get(
        "CORS_ORIGINS",
        "https://bhartiyamasalacentre.com,https://www.bhartiyamasalacentre.com",
    ).split(",")
    if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=_cors,
    allow_methods=["*"],
    allow_headers=["*"],
)

_frontend_dir = Path(
    os.environ.get("FRONTEND_BUILD_DIR", str(ROOT_DIR.parent / "frontend" / "build"))
)


def _mount_spa():
    if not (_frontend_dir / "index.html").is_file():
        logger.warning("No frontend build at %s — API only", _frontend_dir)
        return

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        root = _frontend_dir.resolve()
        candidate = (root / full_path).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            return FileResponse(root / "index.html")
        if candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(root / "index.html")


_mount_spa()


@app.on_event("startup")
async def _startup():
    await seed_if_empty(db)
    logger.info("Kirana API started, seed complete.")


@app.on_event("shutdown")
async def _shutdown():
    client.close()
