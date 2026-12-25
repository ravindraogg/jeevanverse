"use client";

import { useEffect } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  ClipboardList,
  FilePlus2,
  FileText,
  LayoutDashboard,
  LogOut,
  Moon,
  Scale,
  ShieldCheck,
  Sun,
} from "lucide-react";
import { ROLE_LABELS, useRole } from "@/lib/auth/role-context";
import { useTheme } from "@/lib/theme/theme-context";

const NAV_ITEMS = [
  { href: "/dashboard", label: "Overview", icon: LayoutDashboard, perm: null },
  { href: "/claims", label: "Claims Queue", icon: FileText, perm: "claims:read" },
  { href: "/claims/new", label: "New Claim", icon: FilePlus2, perm: "claims:create" },
  { href: "/audit", label: "Audit Log", icon: ClipboardList, perm: "audit:read" },
  { href: "/policies", label: "Policies", icon: Scale, perm: "policies:read" },
  { href: "/settings/integrations", label: "SOAP Core", icon: Activity, perm: "soap:read" },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { role, actor, isAuthenticated, ready, signOut, hasPermission } = useRole();
  const { theme, toggleTheme } = useTheme();

  const isPublicPage = pathname === "/" || pathname === "/login";

  useEffect(() => {
    if (ready && !isAuthenticated && !isPublicPage) {
      router.replace("/login");
    }
  }, [ready, isAuthenticated, isPublicPage, router]);

  if (isPublicPage) {
    return <>{children}</>;
  }

  if (!ready || !isAuthenticated) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#F1F5F9] dark:bg-[#0B1120] text-sm text-slate-500">
        Checking session…
      </div>
    );
  }

  const visibleNav = NAV_ITEMS.filter((item) => {
    if (!item.perm) return true;
    return hasPermission(item.perm);
  });

  const handleSignOut = async () => {
    await signOut();
    router.push("/login");
  };

  return (
    <div className="fixed inset-0 h-dvh w-screen overflow-hidden flex bg-[#F1F5F9] dark:bg-[#0B1120] text-slate-900 dark:text-slate-100">
      {/* Fixed viewport-height sidebar split into 3 synced floating cards */}
      <aside className="w-64 h-full shrink-0 p-3 flex flex-col gap-3 overflow-hidden">
        {/* Card 1: Brand / Hero Name */}
        <div className="bg-white dark:bg-[#111827] text-slate-900 dark:text-slate-100 rounded-2xl border border-slate-200 dark:border-slate-800 px-5 py-4 shrink-0">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-[#0F766E] dark:bg-[#14B8A6] flex items-center justify-center shrink-0">
              <ShieldCheck className="w-5 h-5 text-white dark:text-slate-950" />
            </div>
            <div>
              <div className="text-sm font-semibold tracking-tight">JeevanVerse</div>
              <div className="text-xs text-slate-500 dark:text-slate-400">Starr Claims Copilot</div>
            </div>
          </div>
        </div>

        {/* Card 2: Navigation Items */}
        <div className="flex-1 bg-white dark:bg-[#111827] rounded-2xl border border-slate-200 dark:border-slate-800 px-3 py-4 overflow-y-auto">
          <nav className="space-y-1.5">
            {visibleNav.map((item) => {
              const active =
                pathname === item.href ||
                (item.href !== "/dashboard" && pathname.startsWith(item.href + "/"));
              const Icon = item.icon;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-medium border transition-colors ${
                    active
                      ? "bg-[#F0FDFA] dark:bg-[#0F766E]/20 text-[#0F766E] dark:text-[#14B8A6] border-[#99F6E4] dark:border-[#14B8A6]/40"
                      : "border-transparent text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 hover:text-slate-900 dark:hover:text-white"
                  }`}
                >
                  <Icon className="w-4 h-4 shrink-0" />
                  {item.label}
                </Link>
              );
            })}
          </nav>
        </div>

        {/* Card 3: Read-only Signed-In Role & Sign Out */}
        <div className="bg-white dark:bg-[#111827] rounded-2xl border border-slate-200 dark:border-slate-800 p-4 space-y-3 shrink-0">
          <div>
            <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              Signed In Role
            </div>
            <div className="mt-1 text-sm font-semibold text-slate-900 dark:text-white">
              {ROLE_LABELS[role]}
            </div>
            <div className="text-[11px] text-slate-500 dark:text-slate-400">
              {actor?.username ?? "Authenticated user"}
            </div>
            <div className="text-[11px] text-slate-500 dark:text-slate-400">
              Tenant: {actor?.tenant_id ?? "—"}
            </div>
          </div>
          <button
            type="button"
            onClick={handleSignOut}
            className="w-full inline-flex items-center justify-center gap-2 px-3 py-2 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 transition-colors"
          >
            <LogOut className="w-3.5 h-3.5" />
            Sign Out
          </button>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0 min-h-0 h-full overflow-hidden pr-3 py-3 gap-3">
        <header className="h-14 bg-white dark:bg-[#111827] rounded-2xl border border-slate-200 dark:border-slate-800 px-6 flex items-center justify-between shrink-0">
          <div className="flex items-center gap-3">
            <span className="text-sm font-semibold text-slate-800 dark:text-white">
              Starr Health Claims Operations
            </span>
            <span className="px-2.5 py-0.5 rounded-lg bg-[#F0FDFA] dark:bg-[#0F766E]/20 border border-[#99F6E4] dark:border-[#14B8A6]/40 text-xs font-medium text-[#0F766E] dark:text-[#14B8A6]">
              {ROLE_LABELS[role]}
            </span>
          </div>

          <div className="flex items-center gap-2.5">
            <span className="hidden sm:inline px-2.5 py-1 rounded-lg bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-600 dark:text-slate-300">
              Tenant {actor?.tenant_id ?? "—"}
            </span>
            <button
              type="button"
              onClick={toggleTheme}
              aria-label="Toggle dark/light theme"
              className="p-2 rounded-xl bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-200 dark:hover:bg-slate-700 transition-colors"
            >
              {theme === "dark" ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>
          </div>
        </header>
        <main className="flex-1 min-h-0 px-2 pt-1 pb-6 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
}
