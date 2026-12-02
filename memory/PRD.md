# Kirana Books — PRD

## Problem statement
A bilingual (Gujarati/English) inventory, billing, and purchasing web application for an Indian kirana (grocery) store, usable by the shop owner and staff on any device. Critical feature: turn a handwritten Gujarati/English order photo (or PDF/DOCX/CSV/Excel) into an editable bill via a vision LLM, with per-line confidence flags and a mandatory review-and-edit step.

## User personas
- **Owner** — creates bills, buys stock, sees cost prices, overrides rates, deletes bills.
- **Staff** — bills at counter, manages inventory, cannot see cost prices, cannot delete.
- **Bulk customer** — caterer / event who submits handwritten mixed-script order lists.

## Core requirements (static)
1. Single responsive PWA (Safari/Chrome/Edge/Firefox; phone/tablet/desktop)
2. Bilingual UI (English + ગુજરાતી) with a central i18n dictionary
3. Gujarati Unicode on-screen and in PDF bills (Noto Sans Gujarati embedded)
4. Numerals: accept both Gujarati (૦-૯) and Latin; store as Latin
5. Items master (bilingual name, unit, cost/selling price, stock)
6. Billing with owner-only rate override, paid/partial/credit statuses, printable PDF
7. Purchases update stock and latest cost price
8. Customers & Suppliers with running balance
9. Reports (today/month sales, credit outstanding, stock valuation, low-stock)
10. Owner vs Staff role gating
11. Phone/email + password auth (JWT)
12. **Photo → Bill hero feature**: image/PDF/DOCX/Excel/CSV → Gemini 3.1 Pro Vision → structured JSON with per-line confidence, cancelled flag, expected-vs-returned line count, catalog matching, mandatory review-and-edit, block Create Bill on incomplete rows. Photo is NOT stored — processed then deleted.

## Implementation (Feb 4, 2026)
- Backend: FastAPI (server.py, models.py, auth.py, photo_reader.py, pdf_gen.py, seed.py). MongoDB via motor. JWT auth, bcrypt passwords. Seeds 20 kirana items + owner/staff users on empty DB.
- Frontend: React + Tailwind + Shadcn UI. Pages: Login, Register, Dashboard, Items, Bills (list + view), NewBill, PhotoToBill, Purchases, Customers, Suppliers, Reports, Settings.
- i18n dictionary in `/app/frontend/src/i18n.js`, EN + GU strings.
- Photo→Bill: uses `emergentintegrations` LlmChat with `gemini-3.1-pro-preview`. CSV/Excel parsed natively (simple + matrix formats). DOCX parsed natively.
- PDF bills: ReportLab + embedded Noto Sans Gujarati (Regular + Bold TTFs in /app/backend/fonts).
- PWA manifest at /public/manifest.json.

## Enhancement round 4 (Feb 4, 2026)
- **Return Bill**: New `returns` collection. `POST /api/bills/{id}/return` records a return with per-line quantity validation (blocks over-return), restores stock, adds a `ref_type='return'` cash-out entry when `refund_amount > 0`, and reduces customer credit outstanding by (total − refund). New `/returns` list + `/returns/{id}` view, return-receipt PDF (Noto Sans Gujarati). On the bill view, "Record return" button opens a dialog showing remaining qty per line and a live total.
- **Daily Z-Report**: `GET /api/reports/z-report?date=YYYY-MM-DD` aggregates a single day: bill count + total sales, returns net, cash in/out/net, purchases, credit outstanding, top 5 items by qty and revenue (net of returns). PDF variant on `/pdf`. Green Z-Report card on the Reports page with date picker + one-tap "Download Z-Report".
- Testing: iteration 5 → 15/15 backend + 100% frontend. Refund cash entries are now protected from manual delete.

## Enhancement round 3 (Feb 4, 2026)
- **Barcode Print**: New `GET /api/items/{id}/labels?count=N` endpoint returns a printable A4 label sheet (3×8 grid, 24 per page, capped 1-240). Each label shows shop name, English + Gujarati item name, price, unit, and a scannable EAN-13/Code-128 barcode. Frontend "Printer" icon on every item card opens a count dialog and auto-triggers `window.print()` on the generated PDF.
- **Cash Drawer**: New `cash_entries` collection + `/api/cash-drawer` (GET list-by-date, POST add, DELETE owner-only). Bills and purchases now auto-log their paid amount as cash-in/out with `ref_type='bill'|'purchase'`. Deleting a bill reverts its cash entry. New `/cash-drawer` page shows today's Cash In / Cash Out / Net stat cards, date picker, entries list with color-coded arrows and "Auto-logged" badges, and manual add-entry dialog with 6 categories (sale/purchase/expense/opening/adjustment/other).
- Testing: iteration 4 → 22/22 backend + 100% frontend.

## Enhancement round 2 (Feb 4, 2026)
- **OTP Login (Demo mode)**: New tabs on Login page — Password / OTP. POST /api/auth/otp/send generates a 6-digit code (5-min expiry), returns it in the response as `otp` and logs it server-side. Green "Demo mode" notice displays the code on-screen so shopkeepers can log in instantly. Real SMS provider can be dropped in later by replacing the `send` endpoint.
- **Multi-Shop**: New `shops` collection, User.active_shop_id, and `shop_id` on every Item/Bill/Customer/Supplier/Purchase/Template document. Startup migration auto-creates "Main Shop" and backfills all existing data + users. Header shop-switcher pill + Settings page section for owners to add/switch/delete shops. Every list/CRUD endpoint filters by `Depends(get_shop)`. Bill numbering is per-shop.
- **Voice Add**: New MediaRecorder → `/api/voice/parse` endpoint that transcribes with OpenAI Whisper and parses the transcript with Gemini 3.1 Pro into structured `{name_en, name_gu, quantity, unit, matched_item_id}` lines. On New Bill, tapping the mic and saying "two kg rice, half kg sugar" appends the lines to the current bill.
- Testing: iteration 3 → 18/18 backend + 100% frontend.
- **Barcode scan**: Item.barcode field + GET /api/items/by-barcode/{code}. BarcodeScanner component uses native `BarcodeDetector` API with camera; falls back to manual entry. Wired into Items dialog + NewBill (scan adds to line / increments if already present).
- **Bulk Order Templates**: New `BillTemplate` collection with CRUD (/api/templates). New /templates page. NewBill has "Use template" picker + "Save as template" dialog. NewBill supports `?template={id}` URL param. PhotoToBill also has "Save as template" so a photo-read order can become a reusable template.
- **WhatsApp Share**: On Bill view, "Share on WhatsApp" button. Uses `navigator.canShare({files:[pdf]})` for native share of the PDF where supported, falls back to `wa.me/{phone}?text=…` deep link with a summary message.
- **Offline mode**: `/public/service-worker.js` registered from `index.js`. App shell cached; API GETs (items/bills/customers/suppliers/templates/reports/summary) stale-while-revalidate. Layout shows "You are offline — showing cached data" banner when `navigator.onLine=false`.
- Testing: iteration 2 → 38/39 backend + 100% frontend. Remaining minor issue fixed (legacy items now backfill `barcode=''`).

## Backlog / P0-P1-P2
- **P1**: Offline viewing of recent bills via service worker cache
- **P1**: WhatsApp share of the PDF bill
- **P2**: OTP login for phones
- **P2**: Multi-shop / multi-branch
- **P2**: GST slabs on items and GST-compliant invoice format
- **P2**: Barcode scan for quick item pick during billing
- **P2**: Recurring bulk-customer templates (re-run last week's order)

## Next tasks
See finish summary for tap-and-go picks.

## Enhancement round 5 (Dec 2, 2026)
- Repo loaded from GitHub (NilayParikh33/Kirana_Books) into the Emergent workspace.
- Items page is now a single table (Gujarati name, English name, unit, selling price, cost price (owner only), stock, barcode, actions).
- Rows sorted in Gujarati dictionary (varnamala) order via `frontend/src/lib/gujaratiSort.js`; non-Gujarati names go last, A–Z. Client-side only, other screens untouched.
- Fix to run locally: Mongo client uses certifi TLS only for `mongodb+srv` URLs.
- Testing: iteration 6 → 100% frontend.

## Next
- P1: Search + letter-jump buttons (અ, ક, ખ…) and click-to-sort columns
- P2: Print/export item table (PDF/Excel); Gujarati order for customers/bills lists
