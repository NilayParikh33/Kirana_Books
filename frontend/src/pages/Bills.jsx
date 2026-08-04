import React, { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useApp } from "@/context/AppContext";
import api, { API } from "@/api";
import { Card } from "@/components/ui/card";
import { Plus, FileText, MessageCircle } from "lucide-react";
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
  useEffect(() => {
    api.get(`/bills/${id}`).then((r) => {
      setB(r.data);
      if (r.data.customer_id) api.get(`/customers`).then((cr) => setCustomer(cr.data.find((c) => c.id === r.data.customer_id)));
    });
  }, [id]);
  if (!b) return null;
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

    // Try Web Share API with the PDF file (best on mobile)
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

    // Fallback: wa.me deep link with text-only summary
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
        <div className="flex gap-2">
          <button onClick={shareWhatsApp} data-testid="bill-whatsapp"
                  className="h-12 px-5 rounded-xl bg-[#25D366] hover:bg-[#128C7E] text-white font-semibold flex items-center gap-2 text-sm transition-colors">
            <MessageCircle className="w-4 h-4" /> {t("share_whatsapp")}
          </button>
          <a href={pdfUrl} target="_blank" rel="noreferrer" data-testid="bill-view-pdf"
             onClick={viewPdf}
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
    </div>
  );
}
