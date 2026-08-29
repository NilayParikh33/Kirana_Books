import React, { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useApp } from "@/context/AppContext";
import api, { API } from "@/api";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Plus, FileText, MessageCircle, RotateCcw } from "lucide-react";
import { toast } from "sonner";

export function BillList() {
  const { t } = useApp();
  const [bills, setBills] = useState([]);
  useEffect(() => { api.get("/bills").then((r) => setBills(r.data)); }, []);
  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="font-heading text-3xl font-bold text-stone-900">{t("bills")}</h1>
        <Link to="/bills/new" data-testid="bills-new-btn" className="h-12 px-5 rounded-xl bg-[#B45309] hover:bg-[#92400E] text-white font-semibold flex items-center gap-2 text-sm">
          <Plus className="w-4 h-4" /> {t("new_bill")}
        </Link>
      </div>
      {bills.length === 0 && <Card className="p-10 text-center text-stone-500" data-testid="empty-bills">{t("empty_bills")}</Card>}
      <div className="space-y-2">
        {bills.map((b) => (
          <Link to={`/bills/${b.id}`} key={b.id} data-testid={`bill-row-${b.id}`}
                className="block p-4 rounded-2xl border border-stone-200 bg-white hover:bg-stone-50 transition-colors">
            <div className="flex items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="font-mono font-semibold text-stone-900">{b.bill_no}</div>
                <div className="text-sm text-stone-600 truncate">{b.customer_name || "—"}</div>
                <div className="text-xs text-stone-500">{b.created_at?.slice(0, 16).replace("T", " ")}</div>
              </div>
              <div className="text-right">
                <div className="font-mono font-semibold text-lg text-stone-900">₹{b.total.toFixed(2)}</div>
                <div className={`text-xs font-medium ${b.status === "paid" ? "text-[#166534]" : b.status === "credit" ? "text-red-600" : "text-amber-600"}`}>{b.status}</div>
              </div>
            </div>
          </Link>
        ))}
      </div>
    </div>
  );
}

export function BillView() {
  const { t, lang } = useApp();
  const { id } = useParams();
  const [b, setB] = useState(null);
  const [customer, setCustomer] = useState(null);
  const [returns, setReturns] = useState([]);
  const [retOpen, setRetOpen] = useState(false);
  const [retLines, setRetLines] = useState([]);
  const [retNotes, setRetNotes] = useState("");
  const [refundAmount, setRefundAmount] = useState(0);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api.get(`/bills/${id}`).then((r) => setB(r.data));
    api.get(`/bills/${id}/returns`).then((r) => setReturns(r.data));
  }, [id]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (b?.customer_id) api.get(`/customers`).then((cr) => setCustomer(cr.data.find((c) => c.id === b.customer_id)));
  }, [b]);

  if (!b) return null;

  // Compute remaining qty per line (original - sum of returned so far)
  const remainingByKey = {};
  for (const l of b.lines) remainingByKey[l.item_id || l.name_en] = Number(l.quantity);
  for (const r of returns) for (const rl of r.lines) {
    const k = rl.item_id || rl.name_en;
    if (k in remainingByKey) remainingByKey[k] -= Number(rl.quantity);
  }
  const anyReturnable = Object.values(remainingByKey).some((v) => v > 0);

  const openReturn = () => {
    const initial = b.lines.map((l) => {
      const key = l.item_id || l.name_en;
      const remaining = remainingByKey[key] || 0;
      return { key, item_id: l.item_id, name_en: l.name_en, name_gu: l.name_gu, unit: l.unit,
               rate: l.rate, remaining, quantity: 0 };
    });
    setRetLines(initial); setRetNotes(""); setRefundAmount(0); setRetOpen(true);
  };

  const setRetLine = (i, q) => setRetLines((prev) => prev.map((x, idx) => idx === i ? { ...x, quantity: q } : x));
  const retTotal = retLines.reduce((s, r) => s + (Number(r.quantity) || 0) * Number(r.rate), 0);

  const submitReturn = async () => {
    const activeLines = retLines.filter((r) => (Number(r.quantity) || 0) > 0);
    if (activeLines.length === 0) return toast.error("Add at least one line");
    for (const r of activeLines) {
      if (r.quantity > r.remaining + 1e-6) return toast.error(t("over_return"));
    }
    setBusy(true);
    try {
      const body = {
        lines: activeLines.map((r) => ({
          item_id: r.item_id || null, name_en: r.name_en, name_gu: r.name_gu || "",
          unit: r.unit, quantity: Number(r.quantity), rate: Number(r.rate),
          total: Number(r.quantity) * Number(r.rate),
        })),
        refund_amount: Math.min(Number(refundAmount) || 0, retTotal),
        notes: retNotes, language: lang,
      };
      const res = await api.post(`/bills/${id}/return`, body);
      toast.success(t("return_created"));
      setRetOpen(false);
      load();
    } catch (err) { toast.error(err?.response?.data?.detail || "Failed"); }
    finally { setBusy(false); }
  };

  const token = localStorage.getItem("token");
  const pdfUrl = `${API}/bills/${id}/pdf`;

  const fetchPdfBlob = async () => {
    const res = await fetch(pdfUrl, { headers: { Authorization: `Bearer ${token}` } });
    return res.blob();
  };

  const viewPdf = async (e) => {
    e.preventDefault();
    const blob = await fetchPdfBlob();
    window.open(URL.createObjectURL(blob), "_blank");
  };

  const shareWhatsApp = async () => {
    const templ = t("whatsapp_summary");
    const msg = templ
      .replace("{name}", b.customer_name || "")
      .replace("{no}", b.bill_no)
      .replace("{total}", b.total.toFixed(2));
    try {
      if (navigator.canShare && navigator.share) {
        const blob = await fetchPdfBlob();
        const file = new File([blob], `bill-${b.bill_no}.pdf`, { type: "application/pdf" });
        if (navigator.canShare({ files: [file] })) {
          await navigator.share({ files: [file], text: msg, title: `Bill ${b.bill_no}` });
          return;
        }
      }
    } catch (err) { /* fall through */ }
    const phone = (customer?.phone || "").replace(/\D/g, "");
    const url = phone
      ? `https://wa.me/${phone}?text=${encodeURIComponent(msg)}`
      : `https://wa.me/?text=${encodeURIComponent(msg)}`;
    window.open(url, "_blank");
    toast.info("Attach the PDF in WhatsApp after the chat opens");
  };

  return (
    <div className="space-y-6 max-w-3xl mx-auto">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <div className="text-xs font-bold uppercase tracking-widest text-stone-500">{t("bills")}</div>
          <h1 className="font-heading text-3xl font-bold text-stone-900 font-mono">{b.bill_no}</h1>
        </div>
        <div className="flex gap-2 flex-wrap">
          {anyReturnable && (
            <button onClick={openReturn} data-testid="bill-return-btn"
                    className="h-12 px-4 rounded-xl border border-red-300 bg-red-50 hover:bg-red-100 text-red-700 font-semibold flex items-center gap-2 text-sm transition-colors">
              <RotateCcw className="w-4 h-4" /> {t("record_return")}
            </button>
          )}
          <button onClick={shareWhatsApp} data-testid="bill-whatsapp"
                  className="h-12 px-5 rounded-xl bg-[#25D366] hover:bg-[#128C7E] text-white font-semibold flex items-center gap-2 text-sm transition-colors">
            <MessageCircle className="w-4 h-4" /> {t("share_whatsapp")}
          </button>
          <a href={pdfUrl} target="_blank" rel="noreferrer" data-testid="bill-view-pdf" onClick={viewPdf}
             className="h-12 px-5 rounded-xl bg-[#B45309] hover:bg-[#92400E] text-white font-semibold flex items-center gap-2 text-sm">
            <FileText className="w-4 h-4" /> {t("view_pdf")}
          </a>
        </div>
      </div>
      <Card className="p-6 rounded-2xl">
        <div className="grid grid-cols-2 gap-4 text-sm">
          <div><div className="text-xs font-bold uppercase tracking-widest text-stone-500">{t("customer")}</div><div className="mt-1 font-medium">{b.customer_name || "—"}</div></div>
          <div className="text-right"><div className="text-xs font-bold uppercase tracking-widest text-stone-500">{t("status")}</div><div className="mt-1 font-medium">{b.status}</div></div>
        </div>
        <table className="w-full mt-6 text-sm">
          <thead className="text-xs uppercase tracking-widest text-stone-500">
            <tr><th className="text-left py-2">{t("items")}</th><th className="text-right py-2">{t("quantity")}</th><th className="text-right py-2">{t("rate")}</th><th className="text-right py-2">{t("amount")}</th></tr>
          </thead>
          <tbody>
            {b.lines.map((l, i) => (
              <tr key={i} className="border-t border-stone-100">
                <td className="py-2"><div className="font-medium">{l.name_en}</div><div className="text-xs text-stone-500 font-gujarati">{l.name_gu}</div></td>
                <td className="py-2 text-right font-mono">{l.quantity} {l.unit}</td>
                <td className="py-2 text-right font-mono">₹{l.rate.toFixed(2)}</td>
                <td className="py-2 text-right font-mono">₹{l.total.toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="mt-6 space-y-1 text-right font-mono">
          <div className="text-sm text-stone-600">{t("subtotal")}: ₹{b.subtotal.toFixed(2)}</div>
          <div className="text-sm text-stone-600">{t("discount")}: ₹{b.discount.toFixed(2)}</div>
          <div className="text-2xl font-bold text-stone-900">{t("total")}: ₹{b.total.toFixed(2)}</div>
          <div className="text-sm text-stone-600">{t("paid")}: ₹{b.amount_paid.toFixed(2)}</div>
        </div>
      </Card>

      {returns.length > 0 && (
        <Card className="p-4 rounded-2xl border-red-200 bg-red-50/40">
          <div className="text-xs font-bold uppercase tracking-widest text-red-700 mb-2 flex items-center gap-2">
            <RotateCcw className="w-4 h-4" /> {t("returns")} ({returns.length})
          </div>
          <div className="space-y-1" data-testid="bill-returns">
            {returns.map((r) => (
              <Link key={r.id} to={`/returns/${r.id}`} data-testid={`bill-return-link-${r.id}`}
                    className="flex justify-between p-2 rounded-lg hover:bg-red-100/50 text-sm">
                <span className="font-mono font-medium">{r.return_no}</span>
                <span className="font-mono text-red-700">−₹{r.total.toFixed(2)}</span>
              </Link>
            ))}
          </div>
        </Card>
      )}

      <Dialog open={retOpen} onOpenChange={setRetOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader><DialogTitle>{t("record_return")}</DialogTitle></DialogHeader>
          <div className="space-y-2 max-h-80 overflow-y-auto">
            {retLines.map((rl, i) => (
              <div key={i} data-testid={`return-line-${i}`} className={`p-3 rounded-lg border ${rl.remaining <= 0 ? "opacity-50 bg-stone-50" : "border-stone-200"}`}>
                <div className="flex items-center justify-between gap-2 mb-2">
                  <div className="min-w-0">
                    <div className="font-medium truncate">{rl.name_en}</div>
                    <div className="text-xs text-stone-500 font-gujarati truncate">{rl.name_gu}</div>
                  </div>
                  <div className="text-xs text-stone-500 shrink-0">{t("max_qty")}: <span className="font-mono font-semibold">{rl.remaining} {rl.unit}</span></div>
                </div>
                <div className="flex gap-2 items-center">
                  <Input type="number" min={0} max={rl.remaining} step="any"
                         value={rl.quantity || ""} onChange={(e) => setRetLine(i, parseFloat(e.target.value) || 0)}
                         disabled={rl.remaining <= 0}
                         data-testid={`return-qty-${i}`} className="h-11 rounded-lg font-mono w-28" />
                  <span className="text-sm text-stone-500">× ₹{rl.rate.toFixed(2)}</span>
                  <span className="ml-auto font-mono font-semibold">₹{((rl.quantity || 0) * rl.rate).toFixed(2)}</span>
                </div>
              </div>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-2 pt-2 border-t border-stone-100">
            <div>
              <label className="block text-xs font-bold uppercase tracking-widest text-stone-500 mb-1">{t("return_total")}</label>
              <div className="h-12 rounded-lg bg-stone-100 grid place-items-center font-mono text-lg font-bold text-red-600" data-testid="return-total">−₹{retTotal.toFixed(2)}</div>
            </div>
            <div>
              <label className="block text-xs font-bold uppercase tracking-widest text-stone-500 mb-1">{t("refund_amount")}</label>
              <Input type="number" min={0} max={retTotal} value={refundAmount} onChange={(e) => setRefundAmount(parseFloat(e.target.value) || 0)} data-testid="return-refund" className="h-12 rounded-lg font-mono" />
            </div>
          </div>
          <Input placeholder={t("return_notes")} value={retNotes} onChange={(e) => setRetNotes(e.target.value)} data-testid="return-notes" className="h-12 rounded-lg" />
          <div className="flex gap-2 justify-end">
            <Button variant="ghost" onClick={() => setRetOpen(false)}>{t("cancel")}</Button>
            <Button onClick={submitReturn} disabled={busy || retTotal <= 0} data-testid="return-submit"
                    className="bg-red-600 hover:bg-red-700 text-white">
              <RotateCcw className="w-4 h-4 mr-2" /> {t("submit_return")}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
