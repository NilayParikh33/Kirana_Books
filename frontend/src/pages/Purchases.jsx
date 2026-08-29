import React, { useEffect, useState, useMemo } from "react";
import { useApp } from "@/context/AppContext";
import api, { fetchAuthBlob, saveBlob } from "@/api";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Plus, Trash2, Save, FileText, FileSpreadsheet, MessageCircle } from "lucide-react";
import { toast } from "sonner";
import { SearchableSelect, catalogItemOptions, namedOptions, unitOptions } from "@/components/SearchableSelect";

const UNITS = ["kg", "gm", "L", "ml", "pcs", "pack", "dozen", "bag", "box", "bundle"];

export function Purchases() {
  const { t, user, lang } = useApp();
  const [items, setItems] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const [purchases, setPurchases] = useState([]);
  const [supplierName, setSupplierName] = useState("");
  const [supplierId, setSupplierId] = useState(null);
  const [lines, setLines] = useState([{ name_en: "", unit: "kg", quantity: 1, cost: 0, total: 0, item_id: null }]);
  const [paid, setPaid] = useState(0);
  const [busyId, setBusyId] = useState(null);

  const loadLists = () => {
    api.get("/items").then((r) => setItems(r.data));
    api.get("/suppliers").then((r) => setSuppliers(r.data));
    api.get("/purchases").then((r) => setPurchases(r.data));
  };
  useEffect(() => { loadLists(); }, []);

  const total = useMemo(() => lines.reduce((s, l) => s + (l.total || 0), 0), [lines]);

  if (user?.role !== "owner") {
    return <Card className="p-8 text-center text-stone-500" data-testid="purchase-owner-only">Owner only</Card>;
  }

  const setLine = (i, patch) => setLines((prev) => prev.map((l, idx) => idx === i ? { ...l, ...patch, total: (patch.quantity ?? l.quantity) * (patch.cost ?? l.cost) } : l));
  const pickCat = (i, id) => { const it = items.find((x) => x.id === id); if (it) setLine(i, { item_id: it.id, name_en: it.name_en, name_gu: it.name_gu, unit: it.unit, cost: it.cost_price || 0 }); };

  const save = async () => {
    for (const l of lines) if (!l.name_en || !l.quantity || !l.cost) return toast.error(t("incomplete_row"));
    try {
      await api.post("/purchases", {
        supplier_id: supplierId, supplier_name: supplierName,
        lines: lines.map((l) => ({ ...l, total: l.quantity * l.cost })),
        amount_paid: paid, status: paid >= total ? "paid" : paid > 0 ? "partial" : "credit", notes: "",
      });
      toast.success("Saved");
      setLines([{ name_en: "", unit: "kg", quantity: 1, cost: 0, total: 0, item_id: null }]); setPaid(0);
      loadLists();
    } catch (err) { toast.error(err?.response?.data?.detail || "Failed"); }
  };

  const downloadPdf = async (p) => {
    setBusyId(p.id);
    try {
      const blob = await fetchAuthBlob(`/purchases/${p.id}/pdf?lang=${lang}`);
      saveBlob(blob, `purchase-${p.purchase_no}.pdf`);
    } catch { toast.error("PDF failed"); }
    finally { setBusyId(null); }
  };

  const downloadExcel = async (p) => {
    setBusyId(p.id);
    try {
      const blob = await fetchAuthBlob(`/purchases/${p.id}/excel`);
      saveBlob(blob, `purchase-${p.purchase_no}.xlsx`);
    } catch { toast.error("Excel failed"); }
    finally { setBusyId(null); }
  };

  const shareWhatsApp = async (p) => {
    setBusyId(p.id);
    const templ = t("whatsapp_purchase");
    const msg = templ
      .replace("{name}", p.supplier_name || "")
      .replace("{no}", p.purchase_no)
      .replace("{total}", Number(p.total || 0).toFixed(2));
    try {
      const blob = await fetchAuthBlob(`/purchases/${p.id}/pdf?lang=${lang}`);
      const file = new File([blob], `purchase-${p.purchase_no}.pdf`, { type: "application/pdf" });
      if (navigator.canShare && navigator.canShare({ files: [file] })) {
        await navigator.share({ files: [file], text: msg, title: `Purchase ${p.purchase_no}` });
        return;
      }
    } catch { /* fall through */ }
    finally { setBusyId(null); }
    window.open(`https://wa.me/?text=${encodeURIComponent(msg)}`, "_blank");
    toast.info(t("whatsapp_attach_hint"));
  };

  return (
    <div className="space-y-6 pb-24">
      <h1 className="font-heading text-3xl font-bold">{t("new_purchase")}</h1>

      <Card className="p-4 rounded-2xl">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <Input placeholder={t("supplier")} value={supplierName} onChange={(e) => { setSupplierName(e.target.value); setSupplierId(null); }} data-testid="pur-supplier-name" className="h-12 rounded-lg" />
          <SearchableSelect
            value={supplierId || ""}
            onChange={(id) => {
              const s = suppliers.find((x) => x.id === id);
              if (s) { setSupplierId(s.id); setSupplierName(s.name); }
              else setSupplierId(null);
            }}
            options={namedOptions(suppliers)}
            allowEmpty
            placeholder={`— ${t("supplier")} —`}
            data-testid="pur-supplier-pick"
          />
        </div>
      </Card>

      <div className="space-y-3">
        {lines.map((l, i) => (
          <Card key={i} className="p-4 rounded-2xl" data-testid={`pur-line-${i}`}>
            <div className="flex items-center justify-between mb-2">
              <div className="text-xs font-bold uppercase tracking-widest text-stone-500">#{i + 1}</div>
              <button onClick={() => setLines(lines.filter((_, x) => x !== i))} className="h-8 w-8 rounded-lg bg-red-50 grid place-items-center text-red-600"><Trash2 className="w-4 h-4" /></button>
            </div>
            <SearchableSelect
              value={l.item_id || ""}
              onChange={(id) => pickCat(i, id)}
              options={catalogItemOptions(items)}
              allowEmpty
              placeholder={`— ${t("pick_from_catalog")} —`}
              data-testid={`pur-pick-${i}`}
              className="mb-2"
            />
            <div className="grid grid-cols-4 gap-2">
              <Input placeholder={t("name_en")} value={l.name_en} onChange={(e) => setLine(i, { name_en: e.target.value })} className="h-12 rounded-lg col-span-4 sm:col-span-1" />
              <Input type="number" placeholder={t("quantity")} value={l.quantity} onChange={(e) => setLine(i, { quantity: parseFloat(e.target.value) || 0 })} className="h-12 rounded-lg font-mono" data-testid={`pur-qty-${i}`} />
              <SearchableSelect
                value={l.unit}
                onChange={(unit) => setLine(i, { unit })}
                options={unitOptions(UNITS)}
              />
              <Input type="number" placeholder={t("cost_price")} value={l.cost} onChange={(e) => setLine(i, { cost: parseFloat(e.target.value) || 0 })} className="h-12 rounded-lg font-mono" data-testid={`pur-cost-${i}`} />
            </div>
          </Card>
        ))}
        <Button variant="outline" onClick={() => setLines([...lines, { name_en: "", unit: "kg", quantity: 1, cost: 0, total: 0, item_id: null }])} data-testid="pur-add-line" className="w-full h-12 rounded-xl">
          <Plus className="w-4 h-4 mr-2" /> {t("add_row")}
        </Button>
      </div>

      <Card className="p-4 rounded-2xl">
        <div className="text-xs font-bold uppercase text-stone-500 mb-1">{t("paid")}</div>
        <Input type="number" value={paid} onChange={(e) => setPaid(parseFloat(e.target.value) || 0)} data-testid="pur-paid" className="h-12 rounded-lg" />
      </Card>

      <div className="fixed bottom-16 md:bottom-0 left-0 right-0 md:left-auto md:right-6 md:bottom-6 md:w-96 bg-white border-t md:border md:rounded-2xl border-stone-200 p-4 z-30 shadow-[0_-4px_6px_-1px_rgba(0,0,0,0.05)]">
        <div className="flex items-center justify-between">
          <div><div className="text-xs uppercase tracking-widest text-stone-500">{t("total")}</div><div className="font-mono text-2xl font-bold" data-testid="pur-total">₹{total.toFixed(2)}</div></div>
          <Button onClick={save} data-testid="pur-save" className="h-14 px-5 rounded-xl bg-[#166534] hover:bg-[#14532D] text-white font-semibold"><Save className="w-4 h-4 mr-2" /> {t("save")}</Button>
        </div>
      </div>

      <div className="mt-4 space-y-2">
        <div className="font-heading text-lg font-semibold">{t("purchases")}</div>
        {purchases.map((p) => (
          <Card key={p.id} className="p-3 rounded-xl space-y-2" data-testid={`pur-hist-${p.id}`}>
            <div className="flex justify-between gap-2">
              <div><div className="font-mono">{p.purchase_no}</div><div className="text-xs text-stone-500">{p.supplier_name} • {p.created_at?.slice(0, 10)}</div></div>
              <div className="font-mono font-semibold">₹{p.total.toFixed(2)}</div>
            </div>
            <div className="flex flex-wrap gap-2">
              <button type="button" disabled={busyId === p.id} onClick={() => shareWhatsApp(p)} data-testid={`pur-wa-${p.id}`}
                      className="h-9 px-3 rounded-lg bg-[#25D366] hover:bg-[#128C7E] text-white text-xs font-semibold flex items-center gap-1">
                <MessageCircle className="w-3.5 h-3.5" /> {t("share_whatsapp")}
              </button>
              <button type="button" disabled={busyId === p.id} onClick={() => downloadPdf(p)} data-testid={`pur-pdf-${p.id}`}
                      className="h-9 px-3 rounded-lg bg-[#B45309] hover:bg-[#92400E] text-white text-xs font-semibold flex items-center gap-1">
                <FileText className="w-3.5 h-3.5" /> {t("download_pdf")}
              </button>
              <button type="button" disabled={busyId === p.id} onClick={() => downloadExcel(p)} data-testid={`pur-xlsx-${p.id}`}
                      className="h-9 px-3 rounded-lg bg-[#166534] hover:bg-[#14532D] text-white text-xs font-semibold flex items-center gap-1">
                <FileSpreadsheet className="w-3.5 h-3.5" /> {t("download_excel")}
              </button>
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
