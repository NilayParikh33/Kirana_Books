import React, { useEffect, useState, useMemo } from "react";
import { useNavigate } from "react-router-dom";
import { useApp } from "@/context/AppContext";
import api from "@/api";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Plus, Trash2, Save } from "lucide-react";
import { toast } from "sonner";
import { guToLatin } from "@/i18n";

const UNITS = ["kg", "gm", "L", "ml", "pcs", "pack", "dozen", "bag", "box", "bundle"];

export default function NewBill({ prefilledLines = null, prefilledCustomer = "" }) {
  const { t, user, lang } = useApp();
  const nav = useNavigate();
  const isOwner = user?.role === "owner";
  const [items, setItems] = useState([]);
  const [customers, setCustomers] = useState([]);
  const [customerName, setCustomerName] = useState(prefilledCustomer);
  const [customerId, setCustomerId] = useState(null);
  const [lines, setLines] = useState(prefilledLines || [{ name_en: "", name_gu: "", unit: "pcs", quantity: 1, rate: 0, total: 0, item_id: null }]);
  const [discount, setDiscount] = useState(0);
  const [paid, setPaid] = useState(0);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get("/items").then((r) => setItems(r.data));
    api.get("/customers").then((r) => setCustomers(r.data));
  }, []);

  const setLine = (i, patch) => {
    setLines((prev) => prev.map((l, idx) => idx === i ? { ...l, ...patch, total: (patch.quantity ?? l.quantity) * (patch.rate ?? l.rate) } : l));
  };

  const pickCatalog = (i, itemId) => {
    const it = items.find((x) => x.id === itemId);
    if (!it) return;
    setLine(i, { item_id: it.id, name_en: it.name_en, name_gu: it.name_gu, unit: it.unit, rate: it.selling_price });
  };

  const addLine = () => setLines([...lines, { name_en: "", name_gu: "", unit: "pcs", quantity: 1, rate: 0, total: 0, item_id: null }]);
  const delLine = (i) => setLines(lines.filter((_, idx) => idx !== i));

  const subtotal = useMemo(() => lines.reduce((s, l) => s + (l.total || 0), 0), [lines]);
  const total = Math.max(0, subtotal - (discount || 0));

  const save = async () => {
    for (const l of lines) {
      if (!l.name_en.trim() || !l.quantity || l.quantity <= 0) {
        return toast.error(t("incomplete_row"));
      }
    }
    setBusy(true);
    try {
      const status = paid >= total ? "paid" : paid > 0 ? "partial" : "credit";
      const r = await api.post("/bills", {
        customer_id: customerId, customer_name: customerName,
        lines: lines.map((l) => ({ ...l, total: l.quantity * l.rate })),
        discount, amount_paid: paid, status, notes, language: lang,
      });
      toast.success(t("bill_created"));
      nav(`/bills/${r.data.id}`);
    } catch (err) { toast.error(err?.response?.data?.detail || "Failed"); }
    finally { setBusy(false); }
  };

  return (
    <div className="space-y-4 pb-24">
      <h1 className="font-heading text-3xl font-bold text-stone-900">{t("new_bill")}</h1>

      <Card className="p-4 rounded-2xl space-y-3">
        <div className="text-xs font-bold uppercase tracking-widest text-stone-500">{t("customer")}</div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <Input placeholder={t("customer")} value={customerName} onChange={(e) => { setCustomerName(e.target.value); setCustomerId(null); }} data-testid="bill-customer-name" className="h-12 rounded-lg" />
          <select value={customerId || ""} onChange={(e) => { const c = customers.find((x) => x.id === e.target.value); if (c) { setCustomerId(c.id); setCustomerName(c.name); } }} data-testid="bill-customer-pick" className="h-12 rounded-lg border border-stone-300 px-3 text-sm">
            <option value="">— {t("pick_from_catalog")} —</option>
            {customers.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </div>
      </Card>

      <div className="space-y-3">
        {lines.map((l, i) => (
          <Card key={i} className="p-4 rounded-2xl border-stone-200" data-testid={`bill-line-${i}`}>
            <div className="flex items-center justify-between mb-2">
              <div className="text-xs font-bold uppercase tracking-widest text-stone-500">#{i + 1}</div>
              <button onClick={() => delLine(i)} data-testid={`bill-line-del-${i}`} className="h-8 w-8 rounded-lg bg-red-50 grid place-items-center text-red-600"><Trash2 className="w-4 h-4" /></button>
            </div>
            <select value={l.item_id || ""} onChange={(e) => pickCatalog(i, e.target.value)} data-testid={`bill-line-pick-${i}`} className="w-full h-12 rounded-lg border border-stone-300 px-3 mb-2 text-sm">
              <option value="">— {t("pick_from_catalog")} —</option>
              {items.map((it) => <option key={it.id} value={it.id}>{it.name_en} / {it.name_gu}</option>)}
            </select>
            <div className="grid grid-cols-2 gap-2 mb-2">
              <Input placeholder={t("name_en")} value={l.name_en} onChange={(e) => setLine(i, { name_en: e.target.value })} data-testid={`bill-line-en-${i}`} className="h-12 rounded-lg" />
              <Input placeholder={t("name_gu")} value={l.name_gu} onChange={(e) => setLine(i, { name_gu: e.target.value })} data-testid={`bill-line-gu-${i}`} className="h-12 rounded-lg font-gujarati" />
            </div>
            <div className="grid grid-cols-4 gap-2">
              <Input type="text" placeholder={t("quantity")} value={l.quantity} onChange={(e) => setLine(i, { quantity: parseFloat(guToLatin(e.target.value)) || 0 })} data-testid={`bill-line-qty-${i}`} className="h-12 rounded-lg font-mono" />
              <select value={l.unit} onChange={(e) => setLine(i, { unit: e.target.value })} data-testid={`bill-line-unit-${i}`} className="h-12 rounded-lg border border-stone-300 px-2">
                {UNITS.map((u) => <option key={u} value={u}>{u}</option>)}
              </select>
              <Input type="number" placeholder={t("rate")} value={l.rate} onChange={(e) => setLine(i, { rate: parseFloat(e.target.value) || 0 })} disabled={!isOwner && l.item_id} data-testid={`bill-line-rate-${i}`} className="h-12 rounded-lg font-mono" />
              <div className="h-12 rounded-lg bg-stone-100 grid place-items-center font-mono font-semibold">₹{(l.quantity * l.rate).toFixed(2)}</div>
            </div>
          </Card>
        ))}
        <Button onClick={addLine} variant="outline" data-testid="bill-add-line" className="w-full h-12 rounded-xl">
          <Plus className="w-4 h-4 mr-2" /> {t("add_row")}
        </Button>
      </div>

      <Card className="p-4 rounded-2xl space-y-3">
        <div className="grid grid-cols-2 gap-2">
          <div>
            <div className="text-xs font-bold uppercase tracking-widest text-stone-500 mb-1">{t("discount")}</div>
            <Input type="number" value={discount} onChange={(e) => setDiscount(parseFloat(e.target.value) || 0)} data-testid="bill-discount" className="h-12 rounded-lg" />
          </div>
          <div>
            <div className="text-xs font-bold uppercase tracking-widest text-stone-500 mb-1">{t("paid")}</div>
            <Input type="number" value={paid} onChange={(e) => setPaid(parseFloat(e.target.value) || 0)} data-testid="bill-paid" className="h-12 rounded-lg" />
          </div>
        </div>
        <Input placeholder={t("notes")} value={notes} onChange={(e) => setNotes(e.target.value)} data-testid="bill-notes" className="h-12 rounded-lg" />
      </Card>

      <div className="fixed bottom-16 md:bottom-0 left-0 right-0 md:left-auto md:right-6 md:bottom-6 md:w-96 bg-white border-t md:border md:rounded-2xl border-stone-200 p-4 shadow-[0_-4px_6px_-1px_rgba(0,0,0,0.05)] z-30">
        <div className="flex items-center justify-between mb-3">
          <div>
            <div className="text-xs uppercase tracking-widest text-stone-500">{t("total")}</div>
            <div className="font-mono text-3xl font-bold text-stone-900" data-testid="bill-total">₹{total.toFixed(2)}</div>
          </div>
          <Button onClick={save} disabled={busy || lines.length === 0} data-testid="bill-save"
                  className="h-14 px-6 rounded-xl bg-[#166534] hover:bg-[#14532D] text-white font-semibold text-base">
            <Save className="w-4 h-4 mr-2" /> {t("create_bill")}
          </Button>
        </div>
      </div>
    </div>
  );
}
