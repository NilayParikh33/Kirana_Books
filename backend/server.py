"""Main FastAPI application for the Kirana bilingual billing app."""
from fastapi import FastAPI, APIRouter, HTTPException, Depends, UploadFile, File, Response
from fastapi.responses import StreamingResponse
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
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

# Mongo
mongo_url = os.environ["MONGO_URL"]
client = AsyncIOMotorClient(mongo_url)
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
    PhotoReadResult, now_iso,
)
from auth import hash_password, verify_password, make_token, get_current_user, require_owner
from photo_reader import read_image_or_pdf, parse_csv_bytes, parse_excel_bytes, parse_docx_bytes
from pdf_gen import generate_bill_pdf
from seed import seed_if_empty

logger = logging.getLogger("kirana")
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")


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


# ---------------- ITEMS ---------------- #

def _strip_cost(item: dict, user: dict) -> dict:
    """Staff cannot see cost_price."""
    if user.get("role") != "owner":
        item = {**item, "cost_price": None}
    return item


@api.get("/items")
async def list_items(user=Depends(get_current_user), q: Optional[str] = None):
    query = {}
    if q:
        query = {"$or": [{"name_en": {"$regex": q, "$options": "i"}},
                         {"name_gu": {"$regex": q, "$options": "i"}}]}
    items = await db.items.find(query, {"_id": 0}).sort("name_en", 1).to_list(1000)
    return [_strip_cost(i, user) for i in items]


@api.post("/items", response_model=Item)
async def create_item(body: ItemInput, user=Depends(get_current_user)):
    if user.get("role") != "owner" and (body.cost_price or 0) > 0:
        # staff cannot set cost_price
        body.cost_price = 0
    item = Item(**body.model_dump())
    await db.items.insert_one(item.model_dump())
    return item


@api.put("/items/{item_id}", response_model=Item)
async def update_item(item_id: str, body: ItemInput, user=Depends(get_current_user)):
    existing = await db.items.find_one({"id": item_id}, {"_id": 0})
    if not existing:
        raise HTTPException(404, "Item not found")
    updated = {**existing, **body.model_dump()}
    if user.get("role") != "owner":
        updated["cost_price"] = existing.get("cost_price", 0)
    await db.items.update_one({"id": item_id}, {"$set": updated})
    return Item(**updated)


@api.delete("/items/{item_id}")
async def delete_item(item_id: str, user=Depends(require_owner)):
    await db.items.delete_one({"id": item_id})
    return {"ok": True}


@api.get("/items/by-barcode/{code}")
async def item_by_barcode(code: str, user=Depends(get_current_user)):
    it = await db.items.find_one({"barcode": code}, {"_id": 0})
    if not it:
        raise HTTPException(404, "No item with this barcode")
    return _strip_cost(it, user)


# ---------------- TEMPLATES ---------------- #

@api.get("/templates")
async def list_templates(user=Depends(get_current_user)):
    return await db.templates.find({}, {"_id": 0}).sort("created_at", -1).to_list(500)


@api.get("/templates/{tid}")
async def get_template(tid: str, user=Depends(get_current_user)):
    tmpl = await db.templates.find_one({"id": tid}, {"_id": 0})
    if not tmpl:
        raise HTTPException(404, "Template not found")
    return tmpl


@api.post("/templates", response_model=BillTemplate)
async def create_template(body: TemplateInput, user=Depends(get_current_user)):
    if not body.name.strip():
        raise HTTPException(400, "Template name required")
    if not body.lines:
        raise HTTPException(400, "Template has no lines")
    tmpl = BillTemplate(**body.model_dump(), created_by=user["id"])
    await db.templates.insert_one(tmpl.model_dump())
    return tmpl


@api.delete("/templates/{tid}")
async def delete_template(tid: str, user=Depends(get_current_user)):
    await db.templates.delete_one({"id": tid})
    return {"ok": True}


# ---------------- CUSTOMERS ---------------- #

@api.get("/customers")
async def list_customers(user=Depends(get_current_user)):
    return await db.customers.find({}, {"_id": 0}).sort("name", 1).to_list(1000)


@api.post("/customers", response_model=Customer)
async def create_customer(body: CustomerInput, user=Depends(get_current_user)):
    c = Customer(**body.model_dump())
    await db.customers.insert_one(c.model_dump())
    return c


@api.put("/customers/{cid}", response_model=Customer)
async def update_customer(cid: str, body: CustomerInput, user=Depends(get_current_user)):
    existing = await db.customers.find_one({"id": cid}, {"_id": 0})
    if not existing:
        raise HTTPException(404, "Customer not found")
    updated = {**existing, **body.model_dump()}
    await db.customers.update_one({"id": cid}, {"$set": updated})
    return Customer(**updated)


@api.delete("/customers/{cid}")
async def delete_customer(cid: str, user=Depends(require_owner)):
    await db.customers.delete_one({"id": cid})
    return {"ok": True}


# ---------------- SUPPLIERS ---------------- #

@api.get("/suppliers")
async def list_suppliers(user=Depends(get_current_user)):
    return await db.suppliers.find({}, {"_id": 0}).sort("name", 1).to_list(1000)


@api.post("/suppliers", response_model=Supplier)
async def create_supplier(body: SupplierInput, user=Depends(get_current_user)):
    s = Supplier(**body.model_dump())
    await db.suppliers.insert_one(s.model_dump())
    return s


@api.delete("/suppliers/{sid}")
async def delete_supplier(sid: str, user=Depends(require_owner)):
    await db.suppliers.delete_one({"id": sid})
    return {"ok": True}


# ---------------- BILLS ---------------- #

async def _next_bill_no():
    c = await db.bills.count_documents({}) + 1
    yr = datetime.now(timezone.utc).year
    return f"B-{yr}-{c:05d}"


@api.get("/bills")
async def list_bills(user=Depends(get_current_user), limit: int = 200):
    bills = await db.bills.find({}, {"_id": 0}).sort("created_at", -1).to_list(limit)
    return bills


@api.get("/bills/{bid}")
async def get_bill(bid: str, user=Depends(get_current_user)):
    b = await db.bills.find_one({"id": bid}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Bill not found")
    return b


@api.post("/bills", response_model=Bill)
async def create_bill(body: BillInput, user=Depends(get_current_user)):
    if not body.lines:
        raise HTTPException(400, "Bill has no lines")
    for line in body.lines:
        if not line.name_en or line.quantity is None or line.quantity <= 0:
            raise HTTPException(400, "Every line must have name and quantity > 0")
    subtotal = sum(l.total for l in body.lines)
    total = max(0.0, subtotal - body.discount)
    status = body.status
    if body.amount_paid >= total:
        status = "paid"
    elif body.amount_paid <= 0:
        status = "credit"
    else:
        status = "partial"
    bill = Bill(
        bill_no=await _next_bill_no(),
        customer_id=body.customer_id, customer_name=body.customer_name,
        lines=body.lines, subtotal=subtotal, discount=body.discount, total=total,
        amount_paid=body.amount_paid, status=status, notes=body.notes,
        language=body.language, created_by=user["id"],
    )
    await db.bills.insert_one(bill.model_dump())
    # Decrement stock
    for line in body.lines:
        if line.item_id:
            await db.items.update_one({"id": line.item_id}, {"$inc": {"stock": -float(line.quantity)}})
    # Update customer balance (if credit/partial)
    if body.customer_id and (total - body.amount_paid) > 0:
        await db.customers.update_one({"id": body.customer_id}, {"$inc": {"balance": total - body.amount_paid}})
    return bill


@api.delete("/bills/{bid}")
async def delete_bill(bid: str, user=Depends(require_owner)):
    b = await db.bills.find_one({"id": bid}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Bill not found")
    # restore stock
    for line in b.get("lines", []):
        if line.get("item_id"):
            await db.items.update_one({"id": line["item_id"]}, {"$inc": {"stock": float(line.get("quantity", 0))}})
    # revert customer balance
    if b.get("customer_id"):
        outstanding = b.get("total", 0) - b.get("amount_paid", 0)
        if outstanding > 0:
            await db.customers.update_one({"id": b["customer_id"]}, {"$inc": {"balance": -outstanding}})
    await db.bills.delete_one({"id": bid})
    return {"ok": True}


@api.get("/bills/{bid}/pdf")
async def bill_pdf(bid: str, user=Depends(get_current_user)):
    b = await db.bills.find_one({"id": bid}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Bill not found")
    pdf_bytes = generate_bill_pdf(b, shop_name="Kirana Store")
    return Response(content=pdf_bytes, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="bill-{b["bill_no"]}.pdf"'})


# ---------------- PURCHASES ---------------- #

async def _next_purchase_no():
    c = await db.purchases.count_documents({}) + 1
    yr = datetime.now(timezone.utc).year
    return f"P-{yr}-{c:05d}"


@api.get("/purchases")
async def list_purchases(user=Depends(get_current_user)):
    return await db.purchases.find({}, {"_id": 0}).sort("created_at", -1).to_list(200)


@api.post("/purchases", response_model=Purchase)
async def create_purchase(body: PurchaseInput, user=Depends(require_owner)):
    if not body.lines:
        raise HTTPException(400, "Purchase has no lines")
    total = sum(l.total for l in body.lines)
    status = "paid" if body.amount_paid >= total else ("partial" if body.amount_paid > 0 else "credit")
    p = Purchase(
        purchase_no=await _next_purchase_no(),
        supplier_id=body.supplier_id, supplier_name=body.supplier_name,
        lines=body.lines, total=total, amount_paid=body.amount_paid, status=status,
        notes=body.notes, created_by=user["id"],
    )
    await db.purchases.insert_one(p.model_dump())
    # Update stock & latest cost price
    for line in body.lines:
        if line.item_id:
            await db.items.update_one({"id": line.item_id}, {
                "$inc": {"stock": float(line.quantity)},
                "$set": {"cost_price": float(line.cost)},
            })
    if body.supplier_id and (total - body.amount_paid) > 0:
        await db.suppliers.update_one({"id": body.supplier_id}, {"$inc": {"balance": total - body.amount_paid}})
    return p


# ---------------- REPORTS ---------------- #

@api.get("/reports/summary")
async def report_summary(user=Depends(get_current_user)):
    from datetime import date
    today = date.today().isoformat()
    month = today[:7]
    all_bills = await db.bills.find({}, {"_id": 0}).to_list(5000)
    today_sales = sum(b["total"] for b in all_bills if b["created_at"][:10] == today)
    month_sales = sum(b["total"] for b in all_bills if b["created_at"][:7] == month)
    pending_credit = sum(max(0, b["total"] - b["amount_paid"]) for b in all_bills)
    items = await db.items.find({}, {"_id": 0}).to_list(2000)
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
async def report_sales(user=Depends(get_current_user), days: int = 30):
    from datetime import date, timedelta
    since = (date.today() - timedelta(days=days)).isoformat()
    bills = await db.bills.find({"created_at": {"$gte": since}}, {"_id": 0}).to_list(5000)
    by_day = {}
    for b in bills:
        d = b["created_at"][:10]
        by_day[d] = by_day.get(d, 0) + b["total"]
    days_list = sorted(by_day.keys())
    return {"series": [{"date": d, "amount": by_day[d]} for d in days_list]}


# ---------------- PHOTO / DOC READER ---------------- #

@api.post("/photo-to-bill/read", response_model=PhotoReadResult)
async def photo_to_bill_read(file: UploadFile = File(...), user=Depends(get_current_user)):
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
                engine = "gemini-3.1-pro"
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
    catalog = await db.items.find({}, {"_id": 0}).to_list(2000)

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


# ---------------- MISC ---------------- #

@api.get("/")
async def root():
    return {"message": "Kirana API", "status": "ok"}


app.include_router(api)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def _startup():
    await seed_if_empty(db)
    logger.info("Kirana API started, seed complete.")


@app.on_event("shutdown")
async def _shutdown():
    client.close()
