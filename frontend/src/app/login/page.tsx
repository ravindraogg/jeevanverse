"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  ClipboardList,
  Lock,
  Moon,
  ShieldCheck,
  Sun,
  UserCheck,
  Users,
} from "lucide-react";
import { ROLE_DEFAULT_ROUTE, ROLE_LABELS, useRole } from "@/lib/auth/role-context";
import { useTheme } from "@/lib/theme/theme-context";
import { UserRole } from "@/lib/api/client";

const QUICK_ROLES: {
  role: UserRole;
  dest: string;
  desc: string;
  icon: typeof UserCheck;
}[] = [
  { role: "officer", dest: "Workbench", desc: "Claims & decisions", icon: UserCheck },
  { role: "senior_reviewer", dest: "Risk Desk", desc: "Fraud & overrides", icon: AlertTriangle },
  { role: "ops_manager", dest: "Ops Tower", desc: "Throughput & KPIs", icon: Users },
  { role: "integration_admin", dest: "SOAP Core", desc: "Health & retries", icon: Activity },
  { role: "auditor", dest: "Audit Log", desc: "Read-only history", icon: ClipboardList },
];

export default function LoginPage() {
  const router = useRouter();
  const { signInAs } = useRole();
  const { theme, toggleTheme } = useTheme();
  const [selectedRole, setSelectedRole] = useState<UserRole>("officer");
  const [email, setEmail] = useState("claims.officer@starrhealth.local");
  const [password, setPassword] = useState("••••••••••••");

  const enterAs = (role: UserRole) => {
    signInAs(role);
    router.push(ROLE_DEFAULT_ROUTE[role]);
  };

  return (
    <div className="min-h-screen w-full grid grid-cols-1 lg:grid-cols-12 bg-white dark:bg-[#0B1120] text-slate-900 dark:text-slate-100">
      {/* Left Full-Height Brand Panel (Solid Navy — no gradients) */}
      <section className="lg:col-span-6 bg-[#0F172A] dark:bg-[#020617] text-white px-8 py-8 sm:px-12 lg:px-16 lg:py-12 flex flex-col justify-between gap-12">
        <div className="flex items-center justify-between">
          <Link href="/" className="flex items-center gap-3 group">
            <div className="w-10 h-10 rounded-xl bg-[#0F766E] dark:bg-[#14B8A6] flex items-center justify-center">
              <ShieldCheck className="w-5 h-5 text-white dark:text-slate-950" />
            </div>
            <div>
              <div className="text-base font-semibold tracking-tight">JeevanVerse</div>
              <div className="text-xs text-slate-400">Starr Health Claims Copilot</div>
            </div>
          </Link>

          <Link
            href="/"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#1E293B] border border-slate-700 text-xs font-medium text-slate-300 hover:text-white transition-colors"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            Home
          </Link>
        </div>

        <div className="max-w-lg space-y-8">
          <div className="space-y-4">
            <span className="inline-block px-3 py-1 rounded-lg bg-[#0F766E]/20 border border-[#14B8A6]/30 text-xs font-medium text-[#14B8A6]">
              Role-Locked Claims Platform
            </span>
            <h1 className="text-4xl lg:text-5xl font-semibold tracking-tight leading-tight">
              Fast, explainable claims adjudication.
            </h1>
            <p className="text-base text-slate-400 leading-relaxed">
              Every decision is backed by source page evidence, deterministic Decimal calculations,
              and an immutable audit log. Sign in to enter your locked role workspace.
            </p>
          </div>

          {/* Spacious Connected Graph Strip */}
          <div className="rounded-2xl bg-[#1E293B] border border-slate-700/70 p-6 space-y-3">
            <svg className="w-full h-20" viewBox="0 0 420 80" fill="none" aria-hidden="true">
              <line x1="30" y1="40" x2="120" y2="20" stroke="#14B8A6" strokeWidth="2" className="graph-edge-animated" />
              <line x1="120" y1="20" x2="210" y2="58" stroke="#14B8A6" strokeWidth="2" className="graph-edge-animated" />
              <line x1="210" y1="58" x2="300" y2="24" stroke="#14B8A6" strokeWidth="2" className="graph-edge-animated" />
              <line x1="300" y1="24" x2="390" y2="40" stroke="#14B8A6" strokeWidth="2" className="graph-edge-animated" />
              <circle cx="30" cy="40" r="7" fill="#14B8A6" />
              <circle cx="120" cy="20" r="6" fill="#E2E8F0" />
              <circle cx="210" cy="58" r="6" fill="#F59E0B" />
              <circle cx="300" cy="24" r="6" fill="#E2E8F0" />
              <circle cx="390" cy="40" r="7" fill="#14B8A6" />
            </svg>
            <div className="flex justify-between text-xs font-medium text-slate-400 px-1">
              <span>Intake</span>
              <span>OCR</span>
              <span>Fraud</span>
              <span>Rules</span>
              <span>SOAP</span>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap gap-x-6 gap-y-2 text-xs text-slate-400">
          <span className="inline-flex items-center gap-1.5">
            <CheckCircle2 className="w-4 h-4 text-[#14B8A6]" />
            Decimal arithmetic engine
          </span>
          <span className="inline-flex items-center gap-1.5">
            <CheckCircle2 className="w-4 h-4 text-[#14B8A6]" />
            Immutable audit events
          </span>
          <span className="inline-flex items-center gap-1.5">
            <CheckCircle2 className="w-4 h-4 text-[#14B8A6]" />
            India region (ap-south-1)
          </span>
        </div>
      </section>

      {/* Right Full-Height Auth Panel */}
      <section className="lg:col-span-6 flex flex-col px-8 py-8 sm:px-12 lg:px-16 lg:py-12">
        <div className="flex justify-end">
          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Toggle color theme"
            className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-200 dark:hover:bg-slate-700 transition-colors"
          >
            {theme === "dark" ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
            {theme === "dark" ? "Light" : "Dark"}
          </button>
        </div>

        <div className="flex-1 flex items-center justify-center py-8">
          <div className="w-full max-w-md space-y-7">
            <div className="space-y-1.5">
              <h2 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-white">
                Sign in
              </h2>
              <p className="text-sm text-slate-500 dark:text-slate-400">
                Enter your credentials or pick a quick demo role below.
              </p>
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                enterAs(selectedRole);
              }}
              className="space-y-4"
            >
              <div>
                <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
                  Work Email
                </label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full px-4 py-2.5 rounded-xl bg-slate-50 dark:bg-[#111827] border border-slate-200 dark:border-slate-700 text-sm focus:outline-none focus:border-[#0F766E] dark:focus:border-[#14B8A6]"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
                  Password
                </label>
                <div className="relative">
                  <input
                    type="password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="w-full px-4 py-2.5 pr-10 rounded-xl bg-slate-50 dark:bg-[#111827] border border-slate-200 dark:border-slate-700 text-sm focus:outline-none focus:border-[#0F766E] dark:focus:border-[#14B8A6]"
                  />
                  <Lock className="w-4 h-4 text-slate-400 absolute right-3.5 top-1/2 -translate-y-1/2" />
                </div>
              </div>

              <button
                type="submit"
                className="w-full py-3 rounded-xl bg-[#0F766E] dark:bg-[#14B8A6] text-white dark:text-slate-950 text-sm font-semibold hover:opacity-95 transition-opacity inline-flex items-center justify-center gap-2"
              >
                Continue as {ROLE_LABELS[selectedRole]}
                <ArrowRight className="w-4 h-4" />
              </button>
            </form>

            <div className="relative flex items-center">
              <div className="flex-1 border-t border-slate-200 dark:border-slate-800" />
              <span className="px-3 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Quick Access by Role
              </span>
              <div className="flex-1 border-t border-slate-200 dark:border-slate-800" />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {QUICK_ROLES.map((item, idx) => {
                const Icon = item.icon;
                const active = selectedRole === item.role;
                return (
                  <button
                    key={item.role}
                    type="button"
                    onMouseEnter={() => {
                      setSelectedRole(item.role);
                      setEmail(`${item.role.replace("_", ".")}@starrhealth.local`);
                    }}
                    onClick={() => enterAs(item.role)}
                    className={`flex items-center gap-3 p-3 rounded-xl border text-left transition-colors ${
                      idx === 4 ? "sm:col-span-2" : ""
                    } ${
                      active
                        ? "bg-[#F0FDFA] dark:bg-[#0F766E]/15 border-[#0F766E] dark:border-[#14B8A6]"
                        : "bg-slate-50 dark:bg-[#111827] border-slate-200 dark:border-slate-800 hover:border-slate-300 dark:hover:border-slate-700"
                    }`}
                  >
                    <div
                      className={`w-8 h-8 rounded-lg flex items-center justify-center shrink-0 ${
                        active
                          ? "bg-[#0F766E] dark:bg-[#14B8A6] text-white dark:text-slate-950"
                          : "bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700"
                      }`}
                    >
                      <Icon className="w-4 h-4" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="text-xs font-semibold text-slate-900 dark:text-white truncate">
                        {ROLE_LABELS[item.role]}
                      </div>
                      <div className="text-[11px] text-slate-500 dark:text-slate-400 truncate">
                        {item.dest} · {item.desc}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
