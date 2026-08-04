import React, { useEffect, useState } from "react";
import { useApp } from "@/context/AppContext";
import api from "@/api";
import { Card } from "@/components/ui/card";
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from "recharts";

export function Reports() {
  const { t, user } = useApp();
  const [sum, setSum] = useState(null);
  const [series, setSeries] = useState([]);
  useEffect(() => {
    api.get("/reports/summary").then((r) => setSum(r.data));
    api.get("/reports/sales", { params: { days: 30 } }).then((r) => setSeries(r.data.series));
  }, []);
  const money = (n) => "₹" + Number(n || 0).toLocaleString("en-IN");
  return (
    <div className="space-y-6">
      <h1 className="font-heading text-3xl font-bold">{t("reports")}</h1>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <Card className="p-4 rounded-2xl" data-testid="rpt-today"><div className="text-xs uppercase text-stone-500 tracking-widest">{t("today_sales")}</div><div className="font-mono text-2xl font-bold mt-1">{money(sum?.today_sales)}</div></Card>
        <Card className="p-4 rounded-2xl" data-testid="rpt-month"><div className="text-xs uppercase text-stone-500 tracking-widest">{t("month_sales")}</div><div className="font-mono text-2xl font-bold mt-1">{money(sum?.month_sales)}</div></Card>
        <Card className="p-4 rounded-2xl" data-testid="rpt-credit"><div className="text-xs uppercase text-stone-500 tracking-widest">{t("pending_credit")}</div><div className="font-mono text-2xl font-bold mt-1">{money(sum?.pending_credit)}</div></Card>
        {user?.role === "owner" && <Card className="p-4 rounded-2xl" data-testid="rpt-stock"><div className="text-xs uppercase text-stone-500 tracking-widest">{t("stock_value")}</div><div className="font-mono text-2xl font-bold mt-1">{money(sum?.stock_valuation)}</div></Card>}
      </div>
      <Card className="p-4 rounded-2xl" data-testid="rpt-chart">
        <div className="text-xs font-bold uppercase tracking-widest text-stone-500 mb-3">Sales (last 30 days)</div>
        <div className="w-full h-72">
          <ResponsiveContainer>
            <LineChart data={series}>
              <CartesianGrid strokeDasharray="3 3" stroke="#E7E5E4" />
              <XAxis dataKey="date" tick={{ fontSize: 10 }} />
              <YAxis tick={{ fontSize: 10 }} />
              <Tooltip />
              <Line type="monotone" dataKey="amount" stroke="#B45309" strokeWidth={2.5} dot={{ r: 3 }} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </Card>
    </div>
  );
}

export function Settings() {
  const { t, lang, setLang, user, shops, activeShop, addShop, switchShop, deleteShop } = useApp();
  const [shopName, setShopName] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const isOwner = user?.role === "owner";

  const doAdd = async () => {
    if (!shopName.trim()) return;
    setBusy(true);
    try { await addShop(shopName.trim()); setShopName(""); } catch (e) {} finally { setBusy(false); }
  };
  const doSwitch = async (sid) => { try { await switchShop(sid); } catch (e) {} };
  const doDelete = async (sid) => {
    if (!window.confirm(t("confirm_delete"))) return;
    try { await deleteShop(sid); } catch (e) {}
  };

  return (
    <div className="space-y-6 max-w-2xl">
      <h1 className="font-heading text-3xl font-bold">{t("settings")}</h1>
      <Card className="p-5 rounded-2xl">
        <div className="text-xs font-bold uppercase tracking-widest text-stone-500 mb-2">{t("language")}</div>
        <div className="flex gap-2">
          <button onClick={() => setLang("en")} data-testid="settings-lang-en" className={`flex-1 h-14 rounded-xl font-semibold ${lang === "en" ? "bg-[#B45309] text-white" : "bg-stone-100 text-stone-700"}`}>{t("english")}</button>
          <button onClick={() => setLang("gu")} data-testid="settings-lang-gu" className={`flex-1 h-14 rounded-xl font-semibold font-gujarati text-lg ${lang === "gu" ? "bg-[#B45309] text-white" : "bg-stone-100 text-stone-700"}`}>{t("gujarati")}</button>
        </div>
      </Card>

      <Card className="p-5 rounded-2xl">
        <div className="flex items-center justify-between mb-3">
          <div>
            <div className="text-xs font-bold uppercase tracking-widest text-stone-500">{t("shops")}</div>
            <div className="text-sm text-stone-500 mt-0.5">{t("current_shop")}: <span className="font-semibold text-stone-800">{activeShop?.name}</span></div>
          </div>
        </div>
        <div className="space-y-2" data-testid="shops-list">
          {shops.map((s) => (
            <div key={s.id} data-testid={`shop-row-${s.id}`} className={`flex items-center justify-between p-3 rounded-xl border ${s.id === user?.active_shop_id ? "bg-[#FFF7ED] border-amber-200" : "border-stone-200"}`}>
              <div className="font-medium">{s.name}</div>
              <div className="flex gap-2">
                {s.id !== user?.active_shop_id && (
                  <button onClick={() => doSwitch(s.id)} data-testid={`shop-switch-${s.id}`} className="h-9 px-3 rounded-lg bg-[#166534] text-white text-xs font-medium">{t("switch_shop")}</button>
                )}
                {isOwner && shops.length > 1 && (
                  <button onClick={() => doDelete(s.id)} data-testid={`shop-delete-${s.id}`} className="h-9 px-3 rounded-lg bg-red-50 text-red-600 text-xs font-medium">{t("delete")}</button>
                )}
              </div>
            </div>
          ))}
        </div>
        {isOwner && (
          <div className="flex gap-2 mt-3">
            <input value={shopName} onChange={(e) => setShopName(e.target.value)} placeholder={t("shop_name")} data-testid="new-shop-name" className="flex-1 h-12 rounded-lg border border-stone-300 px-3 text-sm" />
            <button onClick={doAdd} disabled={busy || !shopName.trim()} data-testid="new-shop-add" className="h-12 px-4 rounded-xl bg-[#B45309] hover:bg-[#92400E] text-white font-semibold text-sm disabled:opacity-50">
              {t("add_shop")}
            </button>
          </div>
        )}
      </Card>

      <Card className="p-5 rounded-2xl">
        <div className="text-xs font-bold uppercase tracking-widest text-stone-500 mb-2">{t("signed_in_as")}</div>
        <div className="font-heading text-lg font-semibold">{user?.name}</div>
        <div className="text-sm text-stone-500">{user?.email} • {user?.phone}</div>
        <div className="mt-2 inline-block text-[10px] uppercase font-bold text-[#B45309] bg-[#FFF7ED] px-2 py-0.5 rounded">{user?.role}</div>
      </Card>
    </div>
  );
}
