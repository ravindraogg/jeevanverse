"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  Ban,
  BookOpen,
  Check,
  ChevronDown,
  ChevronUp,
  Clock,
  Copy,
  FileCheck2,
  Percent,
  Search,
  ShieldAlert,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { api } from "@/lib/api/client";
import { useRole } from "@/lib/auth/role-context";

const PAGE_SIZE = 5;

interface PolicyClause {
  id: string;
  plan_code: string;
  policy_name: string;
  uin: string;
  clause_id: string;
  section_heading: string;
  text: string;
}

const PLAN_NODES = [
  { code: "ALL", label: "All Plans" },
  { code: "SMART", label: "Smart Health" },
  { code: "FAMILY", label: "Family Floater" },
  { code: "SENIOR", label: "Senior Care" },
];

const CATEGORY_NODES: Record<
  string,
  { label: string; icon: typeof BookOpen; tone: string }
> = {
  "1": {
    label: "Definitions",
    icon: BookOpen,
    tone: "bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200 border-slate-200 dark:border-slate-700",
  },
  "2": {
    label: "Coverage",
    icon: FileCheck2,
    tone: "bg-[#F0FDFA] dark:bg-[#0F766E]/20 text-[#0F766E] dark:text-[#14B8A6] border-[#99F6E4] dark:border-[#14B8A6]/40",
  },
  "3": {
    label: "Waiting",
    icon: Clock,
    tone: "bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300 border-amber-200 dark:border-amber-800",
  },
  "4": {
    label: "Limits",
    icon: SlidersHorizontal,
    tone: "bg-[#F0FDFA] dark:bg-[#0F766E]/20 text-[#0F766E] dark:text-[#14B8A6] border-[#99F6E4] dark:border-[#14B8A6]/40",
  },
  "5": {
    label: "Exclusions",
    icon: Ban,
    tone: "bg-red-50 dark:bg-red-950/40 text-red-700 dark:text-red-300 border-red-200 dark:border-red-800",
  },
  "6": {
    label: "Co-pay",
    icon: Percent,
    tone: "bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-200 border-slate-300 dark:border-slate-700",
  },
  "7": {
    label: "Claims & Fraud",
    icon: ShieldAlert,
    tone: "bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300 border-amber-200 dark:border-amber-800",
  },
};

function getMajor(clauseId: string): string {
  return clauseId.split(".")[0] || "1";
}

export default function PoliciesPage() {
  const { hasPermission } = useRole();
  const [chunks, setChunks] = useState<PolicyClause[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [planFilter, setPlanFilter] = useState("ALL");
  const [catFilter, setCatFilter] = useState("ALL");
  const [search, setSearch] = useState("");
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [visibleCount, setVisibleCount] = useState(PAGE_SIZE);
  const sentinelRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!hasPermission("policies:read")) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    api
      .listPolicies()
      .then(setChunks)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setLoading(false));
  }, [hasPermission]);

  const planCounts = useMemo(() => {
    const map: Record<string, number> = { ALL: chunks.length };
    for (const c of chunks) {
      map[c.plan_code] = (map[c.plan_code] ?? 0) + 1;
    }
    return map;
  }, [chunks]);

  const catCounts = useMemo(() => {
    const base = planFilter === "ALL" ? chunks : chunks.filter((c) => c.plan_code === planFilter);
    const map: Record<string, number> = { ALL: base.length };
    for (const c of base) {
      const m = getMajor(c.clause_id);
      map[m] = (map[m] ?? 0) + 1;
    }
    return map;
  }, [chunks, planFilter]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return chunks.filter((c) => {
      if (planFilter !== "ALL" && c.plan_code !== planFilter) return false;
      if (catFilter !== "ALL" && getMajor(c.clause_id) !== catFilter) return false;
      if (!q) return true;
      return (
        c.clause_id.toLowerCase().includes(q) ||
        c.section_heading.toLowerCase().includes(q) ||
        c.text.toLowerCase().includes(q) ||
        c.policy_name.toLowerCase().includes(q)
      );
    });
  }, [chunks, planFilter, catFilter, search]);

  useEffect(() => {
    setVisibleCount(PAGE_SIZE);
  }, [planFilter, catFilter, search]);

  const visibleChunks = filtered.slice(0, visibleCount);
  const hasMore = visibleCount < filtered.length;

  useEffect(() => {
    if (!hasMore || !sentinelRef.current) return;
    const node = sentinelRef.current;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting) {
          setVisibleCount((prev) => Math.min(prev + PAGE_SIZE, filtered.length));
        }
      },
      { rootMargin: "120px" }
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [hasMore, filtered.length]);

  const copyCitation = async (c: PolicyClause) => {
    try {
      await navigator.clipboard.writeText(`${c.policy_name} — Clause ${c.clause_id}: ${c.text}`);
      setCopiedId(c.id);
      setTimeout(() => setCopiedId(null), 1500);
    } catch {
      // Clipboard may be unavailable in non-HTTPS contexts
    }
  };

  if (!hasPermission("policies:read")) {
    return (
      <div className="p-6 rounded-2xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 text-sm text-amber-800 dark:text-amber-300">
        Your current role does not have permission to view policy clauses.
      </div>
    );
  }

  return (
    <div className="max-w-5xl space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900 dark:text-white">
            Policy Clause Explorer
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Select a plan node and clause category to inspect policy wording with lazy loading.
          </p>
        </div>
        <div className="px-3 py-1.5 rounded-xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 text-xs font-medium text-slate-600 dark:text-slate-300">
          Showing {visibleChunks.length} of {filtered.length}
        </div>
      </div>

      {/* Connected Node Filter Map */}
      <div className="bg-white dark:bg-[#111827] p-5 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-4">
        {/* Search Bar */}
        <div className="relative">
          <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search clauses (e.g. cataract, room rent, co-pay, waiting period)..."
            className="w-full pl-10 pr-9 py-2.5 text-sm bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-700 rounded-xl focus:outline-none focus:border-[#0F766E] dark:focus:border-[#14B8A6]"
          />
          {search && (
            <button
              type="button"
              onClick={() => setSearch("")}
              aria-label="Clear search"
              className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>

        {/* Row 1: Plan Nodes */}
        <div className="space-y-2">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            1. Policy Plan Nodes
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {PLAN_NODES.map((node, idx) => {
              const active = planFilter === node.code;
              return (
                <div key={node.code} className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setPlanFilter(node.code)}
                    className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-xl border text-xs font-semibold transition-colors ${
                      active
                        ? "bg-[#0F766E] dark:bg-[#14B8A6] text-white dark:text-slate-950 border-[#0F766E] dark:border-[#14B8A6]"
                        : "bg-slate-50 dark:bg-[#0B1120] text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:border-[#0F766E]"
                    }`}
                  >
                    <span
                      className={`w-2 h-2 rounded-full ${
                        active ? "bg-white dark:bg-slate-950" : "bg-[#0F766E] dark:bg-[#14B8A6]"
                      }`}
                    />
                    {node.label}
                    <span
                      className={`px-1.5 py-0.5 rounded-md text-[10px] ${
                        active
                          ? "bg-white/20 text-white dark:text-slate-950"
                          : "bg-white dark:bg-slate-800 text-slate-500 dark:text-slate-400"
                      }`}
                    >
                      {planCounts[node.code] ?? 0}
                    </span>
                  </button>
                  {idx < PLAN_NODES.length - 1 && (
                    <span className="hidden sm:block w-4 h-px bg-slate-300 dark:bg-slate-700" />
                  )}
                </div>
              );
            })}
          </div>
        </div>

        {/* Connector Line */}
        <div className="flex items-center gap-2 pl-4">
          <span className="w-px h-4 bg-[#0F766E] dark:bg-[#14B8A6] opacity-50" />
          <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            2. Clause Category Nodes
          </span>
        </div>

        {/* Row 2: Category Nodes */}
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setCatFilter("ALL")}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border text-xs font-medium transition-colors ${
              catFilter === "ALL"
                ? "bg-[#F0FDFA] dark:bg-[#0F766E]/20 text-[#0F766E] dark:text-[#14B8A6] border-[#99F6E4] dark:border-[#14B8A6]/40 font-semibold"
                : "bg-slate-50 dark:bg-[#0B1120] border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:border-slate-300"
            }`}
          >
            All Categories
            <span className="text-[10px] opacity-75">({catCounts.ALL ?? 0})</span>
          </button>

          {Object.entries(CATEGORY_NODES).map(([major, meta]) => {
            const Icon = meta.icon;
            const active = catFilter === major;
            const count = catCounts[major] ?? 0;
            return (
              <button
                key={major}
                type="button"
                onClick={() => setCatFilter(major)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border text-xs font-medium transition-colors ${
                  active
                    ? meta.tone + " font-semibold ring-2 ring-[#0F766E]/20"
                    : "bg-slate-50 dark:bg-[#0B1120] border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:border-slate-300"
                }`}
              >
                <Icon className="w-3.5 h-3.5 shrink-0" />
                {major}. {meta.label}
                <span className="text-[10px] opacity-75">({count})</span>
              </button>
            );
          })}
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-sm text-red-700 dark:text-red-300">
          Failed to load policies: {error}
        </div>
      )}

      {/* Visual Clause Cards (max 5 loaded per batch) */}
      {loading ? (
        <div className="space-y-3">
          {Array.from({ length: PAGE_SIZE }).map((_, i) => (
            <div
              key={i}
              className="h-24 rounded-2xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 p-5 animate-pulse space-y-3"
            >
              <div className="h-3 w-36 bg-slate-200 dark:bg-slate-800 rounded" />
              <div className="h-4 w-56 bg-slate-200 dark:bg-slate-800 rounded" />
            </div>
          ))}
        </div>
      ) : visibleChunks.length === 0 ? (
        <div className="bg-white dark:bg-[#111827] rounded-2xl border border-slate-200 dark:border-slate-800 p-12 text-center space-y-2">
          <div className="w-11 h-11 rounded-2xl bg-slate-100 dark:bg-slate-800 flex items-center justify-center mx-auto text-slate-400">
            <BookOpen className="w-5 h-5" />
          </div>
          <div className="text-sm font-semibold text-slate-900 dark:text-white">
            No matching clauses
          </div>
          <button
            type="button"
            onClick={() => {
              setPlanFilter("ALL");
              setCatFilter("ALL");
              setSearch("");
            }}
            className="text-xs font-semibold text-[#0F766E] dark:text-[#14B8A6] hover:underline"
          >
            Reset all filters
          </button>
        </div>
      ) : (
        <div className="space-y-3">
          {visibleChunks.map((c) => {
            const major = getMajor(c.clause_id);
            const meta = CATEGORY_NODES[major] ?? CATEGORY_NODES["1"];
            const Icon = meta.icon;
            const isOpen = !!expanded[c.id];
            const isCopied = copiedId === c.id;

            return (
              <article
                key={c.id}
                className="bg-white dark:bg-[#111827] p-4 sm:p-5 rounded-2xl border border-slate-200 dark:border-slate-800 hover:border-slate-300 dark:hover:border-slate-700 transition-colors"
              >
                <div className="flex items-start gap-3.5">
                  <div
                    className={`w-10 h-10 rounded-xl border flex items-center justify-center shrink-0 ${meta.tone}`}
                  >
                    <Icon className="w-4 h-4" />
                  </div>

                  <div className="flex-1 min-w-0 space-y-1.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="px-2 py-0.5 rounded-lg bg-slate-100 dark:bg-slate-800 text-[11px] font-semibold font-mono text-slate-800 dark:text-slate-200">
                          {c.clause_id}
                        </span>
                        <span className="text-xs font-semibold text-slate-900 dark:text-white">
                          {c.section_heading}
                        </span>
                      </div>

                      <div className="flex items-center gap-2">
                        <span className="px-2 py-0.5 rounded-lg bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-700 text-[10px] font-medium text-slate-600 dark:text-slate-300">
                          {c.policy_name}
                        </span>
                        <button
                          type="button"
                          onClick={() => copyCitation(c)}
                          title="Copy citation"
                          className="p-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-slate-500 hover:text-[#0F766E] dark:hover:text-[#14B8A6] transition-colors"
                        >
                          {isCopied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                        </button>
                      </div>
                    </div>

                    <p
                      className={`text-sm text-slate-600 dark:text-slate-400 leading-relaxed ${
                        isOpen ? "" : "line-clamp-2"
                      }`}
                    >
                      {c.text}
                    </p>

                    <div className="flex items-center justify-between pt-1">
                      <span className="text-[11px] font-mono text-slate-400">UIN {c.uin}</span>
                      <button
                        type="button"
                        onClick={() => setExpanded((prev) => ({ ...prev, [c.id]: !isOpen }))}
                        className="inline-flex items-center gap-1 text-xs font-semibold text-[#0F766E] dark:text-[#14B8A6] hover:underline"
                      >
                        {isOpen ? (
                          <>
                            Collapse <ChevronUp className="w-3.5 h-3.5" />
                          </>
                        ) : (
                          <>
                            Read full clause <ChevronDown className="w-3.5 h-3.5" />
                          </>
                        )}
                      </button>
                    </div>
                  </div>
                </div>
              </article>
            );
          })}

          {hasMore && (
            <div ref={sentinelRef} className="pt-2 flex justify-center">
              <button
                type="button"
                onClick={() => setVisibleCount((prev) => Math.min(prev + PAGE_SIZE, filtered.length))}
                className="px-5 py-2.5 rounded-xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 text-xs font-semibold text-slate-700 dark:text-slate-200 hover:border-[#0F766E] dark:hover:border-[#14B8A6] transition-colors"
              >
                Load {Math.min(PAGE_SIZE, filtered.length - visibleCount)} More Clauses
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
