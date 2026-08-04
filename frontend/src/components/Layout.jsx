import React from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { useApp } from "@/context/AppContext";
import { LayoutDashboard, Package, Receipt, Camera, ShoppingBag, Users, Truck, BarChart3, Settings, LogOut, LayoutTemplate, WifiOff, Banknote, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import ShopSwitcher from "@/components/ShopSwitcher";

export default function Layout({ children }) {
  const { t, lang, setLang, user, logout } = useApp();
  const nav = useNavigate();
  const [online, setOnline] = React.useState(typeof navigator !== "undefined" ? navigator.onLine : true);
  React.useEffect(() => {
    const onUp = () => setOnline(true), onDown = () => setOnline(false);
    window.addEventListener("online", onUp);
    window.addEventListener("offline", onDown);
    return () => { window.removeEventListener("online", onUp); window.removeEventListener("offline", onDown); };
  }, []);

  const navItems = [
    { to: "/", icon: LayoutDashboard, label: t("dashboard"), testid: "nav-dashboard" },
    { to: "/items", icon: Package, label: t("items"), testid: "nav-items" },
    { to: "/bills", icon: Receipt, label: t("bills"), testid: "nav-bills" },
    { to: "/returns", icon: RotateCcw, label: t("returns"), testid: "nav-returns" },
    { to: "/photo-to-bill", icon: Camera, label: t("photo_bill"), testid: "nav-photo-bill" },
    { to: "/templates", icon: LayoutTemplate, label: t("templates"), testid: "nav-templates" },
    { to: "/purchases", icon: ShoppingBag, label: t("purchases"), testid: "nav-purchases" },
    { to: "/cash-drawer", icon: Banknote, label: t("cash_drawer"), testid: "nav-cash-drawer" },
    { to: "/customers", icon: Users, label: t("customers"), testid: "nav-customers" },
    { to: "/suppliers", icon: Truck, label: t("suppliers"), testid: "nav-suppliers" },
    { to: "/reports", icon: BarChart3, label: t("reports"), testid: "nav-reports" },
  ];

  const doLogout = () => { logout(); nav("/login"); };

  return (
    <div className="min-h-screen bg-[#FAF9F6] font-body">
      {/* Header */}
      <header className="bg-white/90 backdrop-blur-md border-b border-stone-200 sticky top-0 z-40">
        <div className="max-w-7xl mx-auto px-4 h-16 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-[#B45309] text-white grid place-items-center font-heading font-bold text-lg" data-testid="app-logo">
              {t("logo_letter")}
            </div>
            <div className="hidden sm:block">
              <div className="font-heading font-semibold text-lg text-stone-900 leading-none" data-testid="app-name">{t("app_name")}</div>
              <div className="text-xs text-stone-500 mt-0.5">{t("tagline")}</div>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <ShopSwitcher />
            <div className="hidden md:flex items-center gap-1 bg-stone-100 rounded-xl p-1">
              <button
                data-testid="lang-en"
                onClick={() => setLang("en")}
                className={`px-3 h-9 rounded-lg text-sm font-medium transition-colors ${lang === "en" ? "bg-white shadow text-stone-900" : "text-stone-600"}`}
              >EN</button>
              <button
                data-testid="lang-gu"
                onClick={() => setLang("gu")}
                className={`px-3 h-9 rounded-lg text-sm font-medium transition-colors font-gujarati ${lang === "gu" ? "bg-white shadow text-stone-900" : "text-stone-600"}`}
              >ગુ</button>
            </div>
            {user && (
              <div className="hidden lg:flex items-center gap-2 px-3 h-10 bg-stone-100 rounded-xl">
                <span className="text-xs text-stone-500 uppercase tracking-widest">{user.role}</span>
                <span className="text-sm font-medium text-stone-800">{user.name}</span>
              </div>
            )}
            <Button variant="ghost" size="icon" onClick={doLogout} data-testid="logout-btn" className="h-11 w-11">
              <LogOut className="w-5 h-5" />
            </Button>
          </div>
        </div>
      </header>

      {/* Body: sidebar + main */}
      <div className="max-w-7xl mx-auto flex">
        {/* Desktop sidebar */}
        <aside className="hidden md:block w-56 shrink-0 py-6 pl-4">
          <nav className="space-y-1 sticky top-24">
            {navItems.map((n) => (
              <NavLink
                key={n.to}
                to={n.to}
                end={n.to === "/"}
                data-testid={n.testid}
                className={({ isActive }) =>
                  `flex items-center gap-3 px-3 h-12 rounded-xl text-sm font-medium transition-colors ${
                    isActive ? "bg-[#FFF7ED] text-[#B45309]" : "text-stone-700 hover:bg-stone-100"
                  }`
                }
              >
                <n.icon className="w-5 h-5" />
                {n.label}
              </NavLink>
            ))}
            <NavLink to="/settings" data-testid="nav-settings" className={({ isActive }) => `flex items-center gap-3 px-3 h-12 rounded-xl text-sm font-medium transition-colors mt-4 ${isActive ? "bg-[#FFF7ED] text-[#B45309]" : "text-stone-700 hover:bg-stone-100"}`}>
              <Settings className="w-5 h-5" /> {t("settings")}
            </NavLink>
          </nav>
        </aside>

        <main className="flex-1 min-w-0 p-4 md:p-6 pb-28 md:pb-10">
          {!online && (
            <div className="mb-4 p-3 rounded-xl bg-amber-50 border border-amber-200 text-amber-800 text-sm flex items-center gap-2" data-testid="offline-banner">
              <WifiOff className="w-4 h-4" /> {t("offline_now")}
            </div>
          )}
          {children}
        </main>
      </div>

      {/* Mobile bottom nav */}
      <nav className="md:hidden fixed bottom-0 left-0 right-0 bg-white border-t border-stone-200 z-40 flex overflow-x-auto shadow-[0_-4px_6px_-1px_rgba(0,0,0,0.05)]">
        {navItems.slice(0, 5).map((n) => (
          <NavLink key={n.to} to={n.to} end={n.to === "/"} data-testid={`${n.testid}-mobile`}
            className={({ isActive }) => `flex-1 min-w-[64px] flex flex-col items-center justify-center gap-1 py-2 text-[10px] font-medium ${isActive ? "text-[#B45309]" : "text-stone-500"}`}>
            <n.icon className="w-5 h-5" />
            <span className="truncate max-w-full px-1">{n.label}</span>
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
