"""Seed common kirana items, demo owner account, and Main Shop."""
from auth import hash_password
from models import Item, User, Shop


SEED_ITEMS = [
    ("Rice (Basmati)", "ચોખા (બાસમતી)", "kg", 55, 75, 100, "8901234500011"),
    ("Wheat Flour", "ઘઉંનો લોટ", "kg", 32, 45, 80, "8901234500028"),
    ("Toor Dal", "તુવેર દાળ", "kg", 110, 140, 40, "8901234500035"),
    ("Moong Dal", "મગ દાળ", "kg", 100, 130, 30, "8901234500042"),
    ("Sugar", "ખાંડ", "kg", 40, 50, 60, "8901234500059"),
    ("Salt", "મીઠું", "kg", 15, 22, 50, "8901234500066"),
    ("Groundnut Oil", "સીંગતેલ", "L", 145, 170, 40, "8901234500073"),
    ("Sunflower Oil", "સૂરજમુખી તેલ", "L", 115, 140, 25, "8901234500080"),
    ("Ghee", "ઘી", "kg", 480, 560, 15, "8901234500097"),
    ("Tea Powder", "ચા પાવડર", "kg", 320, 400, 20, "8901234500103"),
    ("Jaggery", "ગોળ", "kg", 55, 75, 25, ""),
    ("Turmeric Powder", "હળદર પાવડર", "kg", 180, 240, 10, ""),
    ("Red Chili Powder", "લાલ મરચું પાવડર", "kg", 280, 360, 10, ""),
    ("Cumin Seeds", "જીરું", "kg", 380, 480, 8, ""),
    ("Mustard Seeds", "રાઈ", "kg", 140, 180, 10, ""),
    ("Coriander Powder", "ધાણા પાવડર", "kg", 220, 280, 10, ""),
    ("Onion", "ડુંગળી", "kg", 25, 35, 50, ""),
    ("Potato", "બટાકા", "kg", 20, 28, 60, ""),
    ("Milk", "દૂધ", "L", 55, 65, 30, "8901234500110"),
    ("Biscuit Pack", "બિસ્કીટ પેક", "pack", 18, 25, 100, "8901234500127"),
]


async def seed_if_empty(db):
    # 1. Ensure a Main Shop exists
    shop = await db.shops.find_one({}, {"_id": 0})
    if not shop:
        shop = Shop(name="Main Shop").model_dump()
        await db.shops.insert_one(shop)
    main_shop_id = shop["id"]

    # 2. Seed items if empty
    items_count = await db.items.count_documents({})
    if items_count == 0:
        docs = []
        for name_en, name_gu, unit, cp, sp, stock, barcode in SEED_ITEMS:
            it = Item(name_en=name_en, name_gu=name_gu, unit=unit,
                      cost_price=float(cp), selling_price=float(sp), stock=float(stock),
                      barcode=barcode, shop_id=main_shop_id)
            docs.append(it.model_dump())
        await db.items.insert_many(docs)
    else:
        # Ensure barcode key on legacy items
        await db.items.update_many({"barcode": {"$exists": False}}, {"$set": {"barcode": ""}})
        for name_en, _, _, _, _, _, barcode in SEED_ITEMS:
            if barcode:
                await db.items.update_one(
                    {"name_en": name_en, "$or": [{"barcode": ""}, {"barcode": {"$exists": False}}]},
                    {"$set": {"barcode": barcode}},
                )

    # 3. Backfill shop_id on every collection (idempotent)
    for coll in ("items", "bills", "customers", "suppliers", "purchases", "templates"):
        await db[coll].update_many(
            {"$or": [{"shop_id": {"$exists": False}}, {"shop_id": ""}, {"shop_id": None}]},
            {"$set": {"shop_id": main_shop_id}},
        )

    # 4. Seed demo owner + staff (both attached to Main Shop) if no users
    users_count = await db.users.count_documents({})
    if users_count == 0:
        owner = User(name="Shop Owner", phone="9999999999", email="owner@kirana.local",
                     password_hash=hash_password("owner123"), role="owner", language="en",
                     active_shop_id=main_shop_id)
        staff = User(name="Shop Staff", phone="8888888888", email="staff@kirana.local",
                     password_hash=hash_password("staff123"), role="staff", language="en",
                     active_shop_id=main_shop_id)
        await db.users.insert_many([owner.model_dump(), staff.model_dump()])
    else:
        # Backfill active_shop_id on existing users
        await db.users.update_many(
            {"$or": [{"active_shop_id": {"$exists": False}}, {"active_shop_id": None}, {"active_shop_id": ""}]},
            {"$set": {"active_shop_id": main_shop_id}},
        )
