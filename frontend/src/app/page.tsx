"use client";

import Link from "next/link";
import { ArrowRight, Moon, ShieldCheck, Sun, CheckCircle2 } from "lucide-react";
import { HeroPipeline3D } from "@/components/visuals/HeroPipeline3D";
import { useTheme } from "@/lib/theme/theme-context";

export default function LandingPage() {
  const { theme, toggleTheme } = useTheme();

  return (
    <div className="min-h-screen bg-[#F1F5F9] dark:bg-[#0B1120] text-slate-900 dark:text-slate-100 flex flex-col">
      {/* Top Bar */}
      <header className="max-w-6xl w-full mx-auto px-6 py-5 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-[#0F766E] dark:bg-[#14B8A6] flex items-center justify-center">
            <ShieldCheck className="w-5 h-5 text-white dark:text-slate-950" />
          </div>
          <div>
            <div className="text-sm font-semibold tracking-tight">JeevanVerse</div>
            <div className="text-[11px] text-slate-500 dark:text-slate-400">
              Starr Health Claims Copilot
            </div>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Toggle color theme"
            className="p-2 rounded-xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
          >
            {theme === "dark" ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
          </button>
          <Link
            href="/login"
            className="px-4 py-2 rounded-xl bg-[#0F172A] dark:bg-white text-white dark:text-slate-950 text-sm font-medium hover:opacity-90 transition-opacity"
          >
            Sign In
          </Link>
        </div>
      </header>

      {/* Hero Section */}
      <main className="flex-1 max-w-6xl w-full mx-auto px-6 py-10 grid grid-cols-1 lg:grid-cols-12 gap-10 items-center">
        <div className="lg:col-span-6 space-y-6">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 text-xs font-medium text-[#0F766E] dark:text-[#14B8A6]">
            Enterprise Health Claims Intelligence
          </div>
          <h1 className="text-4xl sm:text-5xl font-semibold tracking-tight leading-tight">
            Deterministic adjudication, backed by evidence.
          </h1>
          <p className="text-base text-slate-600 dark:text-slate-400 leading-relaxed max-w-xl">
            Ingest scanned hospital bills, discharge summaries, and IDs. Surface fraud signals,
            verify policy citations, and push audited decisions straight to your legacy SOAP core.
          </p>

          <div className="flex flex-wrap items-center gap-3">
            <Link
              href="/login"
              className="inline-flex items-center gap-2 px-5 py-3 rounded-xl bg-[#0F766E] dark:bg-[#14B8A6] text-white dark:text-slate-950 text-sm font-semibold hover:opacity-95 transition-opacity"
            >
              Launch Workbench
              <ArrowRight className="w-4 h-4" />
            </Link>
            <Link
              href="/login"
              className="px-5 py-3 rounded-xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 text-sm font-medium hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors"
            >
              Sign in with assigned account
            </Link>
          </div>

          <div className="pt-2 flex flex-wrap gap-x-6 gap-y-2 text-xs text-slate-600 dark:text-slate-400">
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5 text-[#0F766E] dark:text-[#14B8A6]" />
              Decimal arithmetic rules
            </span>
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5 text-[#0F766E] dark:text-[#14B8A6]" />
              Role-based access control
            </span>
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5 text-[#0F766E] dark:text-[#14B8A6]" />
              Hash-chained audit trail
            </span>
          </div>
        </div>

        <div className="lg:col-span-6">
          <HeroPipeline3D />
        </div>
      </main>

      {/* Footer */}
      <footer className="max-w-6xl w-full mx-auto px-6 py-6 border-t border-slate-200 dark:border-slate-800 flex flex-wrap justify-between gap-2 text-xs text-slate-500 dark:text-slate-400">
        <span>JeevanVerse — Starr Health Claims Copilot</span>
        <span>Built for human-in-the-loop claims operations</span>
      </footer>
    </div>
  );
}
