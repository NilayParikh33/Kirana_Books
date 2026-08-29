import React, { useEffect, useState, useMemo } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useApp } from "@/context/AppContext";
import api from "@/api";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Plus, Trash2, Save, ScanLine, LayoutTemplate, Bookmark } from "lucide-react";
import { toast } from "sonner";
import { guToLatin } from "@/i18n";
import BarcodeScanner from "@/components/BarcodeScanner";
import VoiceRecorder from "@/components/VoiceRecorder";
import { SearchableSelect, catalogItemOptions, namedOptions, unitOptions } from "@/components/SearchableSelect";

const UNITS = ["kg", "gm", "L", "ml", "pcs", "pack", "dozen", "bag", "box", "bundle"];

export default function NewBill({ prefilledLines = null, prefilledCustomer = "" }) {
  const { t, user, lang } = useApp();
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const templateId = sp.get("template");
  const isOwner = user?.role === "owner";
  const [items, setItems] = useState([]);
  const [customers, setCustomers] = useState([]);
  const [templates, setTemplates] = useState([]);
  const [customerName, setCustomerName] = useState(prefilledCustomer);
  const [customerId, setCustomerId] = useState(null);
  const [lines, setLines] = useState(prefilledLines || [{ name_en: "", name_gu: "", unit: "pcs", quantity: 1, rate: 0, total: 0, item_id: null }]);
  const [discount, setDiscount] = useState(0);
  const [paid, setPaid] = useState(0);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [scanOpen, setScanOpen] = useState(false);
  const [tplPickerOpen, setTplPickerOpen] = useState(false);
  const [tplSaveOpen, setTplSaveOpen] = useState(false);
  const [tplName, setTplName] = useState("");

  useEffect(() => {
    api.get("/items").then((r) => setItems(r.data));
    api.get("/customers").then((r) => setCustomers(r.data));
    api.get("/templates").then((r) => setTemplates(r.data));
  }, []);

  // Load template from URL param
  useEffect(() => {
    if (!templateId) return;
    api.get(`/templates/${templateId}`).then((r) => {
      applyTemplate(r.data);
    }).catch(() => {});
    // eslint-disable-next-line
  }, [templateId, items]);

  const applyTemplate = (tp) => {
    if (!tp) return;
    if (tp.customer_name) setCustomerName(tp.customer_name);
    if (tp.customer_id) setCustomerId(tp.customer_id);
    if (tp.notes) setNotes(tp.notes);
    setLines(tp.lines.map((l) => {
      const it = l.item_id ? items.find((x) => x.id === l.item_id) : null;
      const rate = l.rate > 0 ? l.rate : (it ? it.selling_price : 0);
      return { ...l, rate, total: (l.quantity || 0) * rate };
    }));
    toast.success(`Template: ${tp.name}`);
    setTplPickerOpen(false);
  };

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

  const addByBarcode = async (code) => {
    try {
      const r = await api.get(`/items/by-barcode/${encodeURIComponent(code)}`);
      const it = r.data;
      // If a line already has this item, increment; else add new line
      const existingIdx = lines.findIndex((l) => l.item_id === it.id);
      if (existingIdx >= 0) {
        setLine(existingIdx, { quantity: (lines[existingIdx].quantity || 0) + 1 });
      } else {
        // Replace last empty line, else append
        const emptyIdx = lines.findIndex((l) => !l.name_en && !l.item_id);
        const newLine = { item_id: it.id, name_en: it.name_en, name_gu: it.name_gu, unit: it.unit, quantity: 1, rate: it.selling_price, total: it.selling_price };
        if (emptyIdx >= 0) setLines(lines.map((l, idx) => idx === emptyIdx ? newLine : l));
        else setLines([...lines, newLine]);
      }
      toast.success(`${it.name_en} added`);
    } catch (err) {
      toast.error(t("barcode_not_found"));
    }
  };

  const saveAsTemplate = async () => {
    if (!tplName.trim()) return toast.error("Name required");
    const validLines = lines.filter((l) => l.name_en && l.quantity > 0);
    if (validLines.length === 0) return toast.error("Add at least one line");
    try {
      await api.post("/templates", {
        name: tplName.trim(),
        customer_id: customerId,
        customer_name: customerName,
        notes,
        lines: validLines.map((l) => ({
          item_id: l.item_id, name_en: l.name_en, name_gu: l.name_gu,
          unit: l.unit, quantity: l.quantity, rate: l.rate,
        })),
      });
      toast.success(t("template_saved"));
      setTplSaveOpen(false); setTplName("");
      api.get("/templates").then((r) => setTemplates(r.data));
    } catch (err) { toast.error(err?.response?.data?.detail || "Failed"); }
  };

  const appendVoiceLines = (voiceLines) => {
    // For each voice line, append a bill line. If matched to catalog, use its rate.
    const newLines = voiceLines.map((vl) => {
      const it = vl.matched_item_id ? items.find((x) => x.id === vl.matched_item_id) : null;
      const rate = it ? it.selling_price : 0;
      const qty = Number(vl.quantity) || 1;
      return {
        item_id: it?.id || null,
        name_en: vl.name_en || (it?.name_en || ""),
        name_gu: vl.name_gu || (it?.name_gu || ""),
        unit: vl.unit || (it?.unit || "pcs"),
        quantity: qty,
        rate,
        total: qty * rate,
      };
    });
    // If the current lines are all empty, replace them; otherwise append.
    setLines((prev) => {
      const hasContent = prev.some((l) => l.name_en || l.item_id);
      return hasContent ? [...prev, ...newLines] : newLines;
    });
    toast.success(`+${newLines.length} lines`);
  };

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
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <h1 className="font-heading text-3xl font-bold text-stone-900">{t("new_bill")}</h1>
        <div className="flex gap-2 flex-wrap">
          <VoiceRecorder onLines={appendVoiceLines} />
          <Button variant="outline" onClick={() => setScanOpen(true)} data-testid="bill-scan-btn"
                  className="h-11 rounded-xl border-stone-300 font-medium">
            <ScanLine className="w-4 h-4 mr-2" /> {t("scan_barcode")}
          </Button>
          <Button variant="outline" onClick={() => setTplPickerOpen(true)} data-testid="bill-use-template-btn"
                  className="h-11 rounded-xl border-stone-300 font-medium">
            <LayoutTemplate className="w-4 h-4 mr-2" /> {t("use_template")}
          </Button>
          <Button variant="outline" onClick={() => setTplSaveOpen(true)} data-testid="bill-save-template-btn"
                  className="h-11 rounded-xl border-stone-300 font-medium">
            <Bookmark className="w-4 h-4 mr-2" /> {t("save_as_template")}
          </Button>
        </div>
      </div>

      <Card className="p-4 rounded-2xl space-y-3">
        <div className="text-xs font-bold uppercase tracking-widest text-stone-500">{t("customer")}</div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <Input placeholder={t("customer")} value={customerName} onChange={(e) => { setCustomerName(e.target.value); setCustomerId(null); }} data-testid="bill-customer-name" className="h-12 rounded-lg" />
          <SearchableSelect
            value={customerId || ""}
            onChange={(id) => {
              const c = customers.find((x) => x.id === id);
              if (c) { setCustomerId(c.id); setCustomerName(c.name); }
              else { setCustomerId(null); }
            }}
            options={namedOptions(customers)}
            allowEmpty
            placeholder={`— ${t("pick_from_catalog")} —`}
            data-testid="bill-customer-pick"
          />
        </div>
      </Card>

      <div className="space-y-3">
        {lines.map((l, i) => (
          <Card key={i} className="p-4 rounded-2xl border-stone-200" data-testid={`bill-line-${i}`}>
            <div className="flex items-center justify-between mb-2">
              <div className="text-xs font-bold uppercase tracking-widest text-stone-500">#{i + 1}</div>
              <button onClick={() => delLine(i)} data-testid={`bill-line-del-${i}`} className="h-8 w-8 rounded-lg bg-red-50 grid place-items-center text-red-600"><Trash2 className="w-4 h-4" /></button>
            </div>
            <SearchableSelect
              value={l.item_id || ""}
              onChange={(id) => pickCatalog(i, id)}
              options={catalogItemOptions(items)}
              allowEmpty
              placeholder={`— ${t("pick_from_catalog")} —`}
              data-testid={`bill-line-pick-${i}`}
              className="mb-2"
            />
            <div className="grid grid-cols-2 gap-2 mb-2">
              <Input placeholder={t("name_en")} value={l.name_en} onChange={(e) => setLine(i, { name_en: e.target.value })} data-testid={`bill-line-en-${i}`} className="h-12 rounded-lg" />
              <Input placeholder={t("name_gu")} value={l.name_gu} onChange={(e) => setLine(i, { name_gu: e.target.value })} data-testid={`bill-line-gu-${i}`} className="h-12 rounded-lg font-gujarati" />
            </div>
            <div className="grid grid-cols-4 gap-2">
              <Input type="text" placeholder={t("quantity")} value={l.quantity} onChange={(e) => setLine(i, { quantity: parseFloat(guToLatin(e.target.value)) || 0 })} data-testid={`bill-line-qty-${i}`} className="h-12 rounded-lg font-mono" />
              <SearchableSelect
                value={l.unit}
                onChange={(unit) => setLine(i, { unit })}
                options={unitOptions(UNITS)}
                data-testid={`bill-line-unit-${i}`}
              />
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

      <BarcodeScanner open={scanOpen} onOpenChange={setScanOpen} onDetected={addByBarcode} />

      <Dialog open={tplPickerOpen} onOpenChange={setTplPickerOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader><DialogTitle>{t("pick_template")}</DialogTitle></DialogHeader>
          {templates.length === 0 && <div className="text-sm text-stone-500 py-6 text-center" data-testid="picker-empty">{t("no_templates")}</div>}
          <div className="space-y-2 max-h-96 overflow-y-auto">
            {templates.map((tp) => (
              <button key={tp.id} onClick={() => applyTemplate(tp)} data-testid={`picker-tpl-${tp.id}`}
                      className="w-full text-left p-3 rounded-lg border border-stone-200 hover:bg-stone-50 transition-colors">
                <div className="font-heading font-semibold">{tp.name}</div>
                <div className="text-xs text-stone-500">{tp.lines.length} lines · {tp.customer_name || "—"}</div>
              </button>
            ))}
          </div>
        </DialogContent>
      </Dialog>

      <Dialog open={tplSaveOpen} onOpenChange={setTplSaveOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader><DialogTitle>{t("save_as_template")}</DialogTitle></DialogHeader>
          <Input value={tplName} onChange={(e) => setTplName(e.target.value)} placeholder={t("template_name")} data-testid="tpl-save-name" className="h-12 rounded-lg" />
          <div className="flex gap-2 justify-end">
            <Button variant="ghost" onClick={() => setTplSaveOpen(false)}>{t("cancel")}</Button>
            <Button onClick={saveAsTemplate} data-testid="tpl-save-submit" className="bg-[#B45309] hover:bg-[#92400E] text-white">{t("save")}</Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
