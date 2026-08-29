"""Pydantic models for the Kirana app."""
from pydantic import BaseModel, Field, ConfigDict, EmailStr
from typing import Optional, List, Literal
from datetime import datetime, timezone
import uuid


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def new_id():
    return str(uuid.uuid4())


class User(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=new_id)
    name: str
    phone: Optional[str] = None
    email: Optional[str] = None
    password_hash: str
    role: Literal["owner", "staff"] = "owner"
    language: Literal["en", "gu"] = "en"
    active_shop_id: Optional[str] = None
    created_at: str = Field(default_factory=now_iso)


class UserPublic(BaseModel):
    id: str
    name: str
    phone: Optional[str] = None
    email: Optional[str] = None
    role: str
    language: str
    active_shop_id: Optional[str] = None


class Shop(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=new_id)
    name: str
    created_by: str = ""
    created_at: str = Field(default_factory=now_iso)


class ShopInput(BaseModel):
    name: str


class OtpRequest(BaseModel):
    identifier: str  # phone or email


class OtpVerify(BaseModel):
    identifier: str
    code: str


class RegisterInput(BaseModel):
    name: str
    phone: Optional[str] = None
    email: Optional[str] = None
    password: str
    role: Literal["owner", "staff"] = "owner"


class LoginInput(BaseModel):
    identifier: str  # phone or email
    password: str


class Item(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=new_id)
    shop_id: str = ""
    name_en: str
    name_gu: str = ""
    unit: Literal["kg", "gm", "L", "ml", "pcs", "pack", "dozen", "bag", "box", "bundle"] = "pcs"
    cost_price: float = 0.0
    selling_price: float = 0.0
    stock: float = 0.0
    barcode: str = ""
    created_at: str = Field(default_factory=now_iso)


class ItemInput(BaseModel):
    name_en: str
    name_gu: str = ""
    unit: str = "pcs"
    cost_price: float = 0.0
    selling_price: float = 0.0
    stock: float = 0.0
    barcode: str = ""


class TemplateLine(BaseModel):
    item_id: Optional[str] = None
    name_en: str
    name_gu: str = ""
    unit: str = "pcs"
    quantity: float
    rate: float = 0.0


class BillTemplate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=new_id)
    shop_id: str = ""
    name: str
    customer_id: Optional[str] = None
    customer_name: str = ""
    lines: List[TemplateLine] = []
    notes: str = ""
    created_by: str = ""
    created_at: str = Field(default_factory=now_iso)


class TemplateInput(BaseModel):
    name: str
    customer_id: Optional[str] = None
    customer_name: str = ""
    lines: List[TemplateLine]
    notes: str = ""


class Customer(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=new_id)
    shop_id: str = ""
    name: str
    phone: str = ""
    address: str = ""
    language: Literal["en", "gu"] = "en"
    balance: float = 0.0  # positive = owes shop
    is_bulk: bool = False
    created_at: str = Field(default_factory=now_iso)


class CustomerInput(BaseModel):
    name: str
    phone: str = ""
    address: str = ""
    language: str = "en"
    is_bulk: bool = False


class Supplier(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=new_id)
    shop_id: str = ""
    name: str
    phone: str = ""
    address: str = ""
    balance: float = 0.0
    created_at: str = Field(default_factory=now_iso)


class SupplierInput(BaseModel):
    name: str
    phone: str = ""
    address: str = ""


class BillLine(BaseModel):
    item_id: Optional[str] = None
    name_en: str
    name_gu: str = ""
    unit: str = "pcs"
    quantity: float
    rate: float
    total: float


class Bill(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=new_id)
    shop_id: str = ""
    bill_no: str
    customer_id: Optional[str] = None
    customer_name: str = ""
    lines: List[BillLine] = []
    subtotal: float = 0.0
    discount: float = 0.0
    total: float = 0.0
    amount_paid: float = 0.0
    status: Literal["paid", "partial", "credit"] = "paid"
    notes: str = ""
    language: Literal["en", "gu"] = "en"
    created_by: str = ""
    created_at: str = Field(default_factory=now_iso)


class BillInput(BaseModel):
    customer_id: Optional[str] = None
    customer_name: str = ""
    lines: List[BillLine]
    discount: float = 0.0
    amount_paid: float = 0.0
    status: str = "paid"
    notes: str = ""
    language: str = "en"


class PurchaseLine(BaseModel):
    item_id: Optional[str] = None
    name_en: str
    name_gu: str = ""
    unit: str = "pcs"
    quantity: float
    cost: float
    total: float


class Purchase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=new_id)
    shop_id: str = ""
    purchase_no: str
    supplier_id: Optional[str] = None
    supplier_name: str = ""
    lines: List[PurchaseLine] = []
    total: float = 0.0
    amount_paid: float = 0.0
    status: str = "paid"
    notes: str = ""
    created_by: str = ""
    created_at: str = Field(default_factory=now_iso)


class PurchaseInput(BaseModel):
    supplier_id: Optional[str] = None
    supplier_name: str = ""
    lines: List[PurchaseLine]
    amount_paid: float = 0.0
    status: str = "paid"
    notes: str = ""


class PhotoRow(BaseModel):
    """One extracted row from photo/document reading."""
    raw_text: str = ""
    name_en: str = ""
    name_gu: str = ""
    quantity: Optional[float] = None
    unit: str = ""
    cancelled: bool = False
    confidence: float = 1.0  # 0..1
    needs_check: bool = False
    matched_item_id: Optional[str] = None


class PhotoReadResult(BaseModel):
    engine: str  # "gemini" | "openai" | "gemini-3.1-pro" | "csv" | "excel" | "docx"
    expected_lines: int = 0
    returned_lines: int = 0
    rows: List[PhotoRow] = []
    warnings: List[str] = []


class VoiceLine(BaseModel):
    name_en: str = ""
    name_gu: str = ""
    quantity: Optional[float] = None
    unit: str = ""
    matched_item_id: Optional[str] = None


class VoiceParseResult(BaseModel):
    transcript: str
    language_detected: Optional[str] = None
    lines: List[VoiceLine] = []


class CashEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=new_id)
    shop_id: str = ""
    type: Literal["in", "out"] = "in"
    amount: float
    category: Literal["sale", "purchase", "expense", "opening", "adjustment", "other"] = "other"
    note: str = ""
    ref_type: str = ""  # "bill" | "purchase" | "manual"
    ref_id: str = ""
    created_by: str = ""
    created_at: str = Field(default_factory=now_iso)


class CashEntryInput(BaseModel):
    type: Literal["in", "out"]
    amount: float
    category: Literal["sale", "purchase", "expense", "opening", "adjustment", "other"] = "other"
    note: str = ""


class ReturnLine(BaseModel):
    item_id: Optional[str] = None
    name_en: str
    name_gu: str = ""
    unit: str = "pcs"
    quantity: float
    rate: float
    total: float


class BillReturn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=new_id)
    shop_id: str = ""
    return_no: str
    bill_id: str
    bill_no: str = ""
    customer_id: Optional[str] = None
    customer_name: str = ""
    lines: List[ReturnLine] = []
    total: float = 0.0
    refund_amount: float = 0.0  # cash refunded to customer
    notes: str = ""
    language: Literal["en", "gu"] = "en"
    created_by: str = ""
    created_at: str = Field(default_factory=now_iso)


class ReturnInput(BaseModel):
    lines: List[ReturnLine]
    refund_amount: float = 0.0
    notes: str = ""
    language: str = "en"
