"use client";

import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  ChevronDown,
  ChevronRight,
  Download,
  RefreshCw,
  Search,
  X,
} from "lucide-react";
import { api, AuditEventItem } from "@/lib/api/client";
import { useRole } from "@/lib/auth/role-context";
import { KpiSkeletonRow, TableSkeletonRows } from "@/components/ui/Skeleton";

function badgeTone(eventType: string): string {
  if (eventType.includes("override")) {
    return "bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300 border-amber-200 dark:border-amber-800";
  }
  if (eventType.includes("decision") || eventType.includes("adjudication")) {
    return "bg-[#F0FDFA] dark:bg-[#0F766E]/20 text-[#0F766E] dark:text-[#14B8A6] border-[#99F6E4] dark:border-[#14B8A6]/40";
  }
  if (eventType.includes("fraud") || eventType.includes("failed") || eventType.includes("retry")) {
    return "bg-red-50 dark:bg-red-950/40 text-red-700 dark:text-red-300 border-red-200 dark:border-red-800";
  }
  return "bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700";
}

function escapeCsv(val: unknown): string {
  const s = typeof val === "string" ? val : JSON.stringify(val ?? "");
  return `"${s.replace(/"/g, '""')}"`;
}

export default function AuditLogPage() {
  const { hasPermission } = useRole();
  const [events, setEvents] = useState<AuditEventItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [eventTypeFilter, setEventTypeFilter] = useState("ALL");
  const [roleFilter, setRoleFilter] = useState("ALL");
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const load = useCallback(() => {
    setError(null);
    setLoading(true);
    api
      .listGlobalAudit()
      .then(setEvents)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (hasPermission("audit:read")) {
      load();
    }
  }, [hasPermission, load]);

  const eventTypes = useMemo(
    () => Array.from(new Set(events.map((e) => e.event_type))).sort(),
    [events]
  );

  const actorRoles = useMemo(
    () => Array.from(new Set(events.map((e) => e.actor_role))).sort(),
    [events]
  );

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return events.filter((ev) => {
      if (eventTypeFilter !== "ALL" && ev.event_type !== eventTypeFilter) return false;
      if (roleFilter !== "ALL" && ev.actor_role !== roleFilter) return false;
      if (!q) return true;
      return (
        ev.event_type.toLowerCase().includes(q) ||
        ev.actor_id.toLowerCase().includes(q) ||
        ev.actor_role.toLowerCase().includes(q) ||
        ev.correlation_id.toLowerCase().includes(q) ||
        (ev.claim_id ?? "").toLowerCase().includes(q) ||
        JSON.stringify(ev.payload).toLowerCase().includes(q)
      );
    });
  }, [events, eventTypeFilter, roleFilter, search]);

  const kpis = useMemo(() => {
    const decisions = events.filter(
      (e) => e.event_type.includes("decision") || e.event_type.includes("override")
    ).length;
    const overrides = events.filter((e) => e.event_type.includes("override")).length;
    const uniqueActors = new Set(events.map((e) => e.actor_id)).size;
    return {
      total: events.length,
      decisions,
      overrides,
      uniqueActors,
    };
  }, [events]);

  const exportCsv = () => {
    const headers = [
      "Row",
      "Timestamp",
      "Event Type",
      "Actor ID",
      "Actor Role",
      "Claim ID",
      "Correlation ID",
      "Payload JSON",
    ];
    const rows = filtered.map((ev, i) => [
      i + 1,
      ev.created_at,
      ev.event_type,
      ev.actor_id,
      ev.actor_role,
      ev.claim_id ?? "",
      ev.correlation_id,
      JSON.stringify(ev.payload),
    ]);
    const csv = [headers, ...rows].map((r) => r.map(escapeCsv).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `starr_audit_log_${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (!hasPermission("audit:read")) {
    return (
      <div className="p-6 rounded-2xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 text-sm text-amber-800 dark:text-amber-300">
        Your current role does not have permission to view the global audit log.
      </div>
    );
  }

  return (
    <div className="max-w-[1440px] space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900 dark:text-white">
            Immutable Audit Ledger
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Append-only spreadsheet view of ingestion, adjudication, officer decisions, and SOAP events.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={load}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Refresh
          </button>
          <button
            type="button"
            onClick={exportCsv}
            disabled={filtered.length === 0}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#0F766E] dark:bg-[#14B8A6] text-white dark:text-slate-950 text-xs font-semibold hover:opacity-95 disabled:opacity-40 transition-opacity"
          >
            <Download className="w-3.5 h-3.5" />
            Export CSV ({filtered.length})
          </button>
        </div>
      </div>

      {/* KPI Strip */}
      {loading && events.length === 0 ? (
        <KpiSkeletonRow count={4} />
      ) : (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
            <div className="text-[11px] font-medium uppercase text-slate-500 dark:text-slate-400">
              Total Events
            </div>
            <div className="mt-1 text-2xl font-semibold text-slate-900 dark:text-white">
              {kpis.total}
            </div>
          </div>
          <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
            <div className="text-[11px] font-medium uppercase text-slate-500 dark:text-slate-400">
              Decisions Recorded
            </div>
            <div className="mt-1 text-2xl font-semibold text-[#0F766E] dark:text-[#14B8A6]">
              {kpis.decisions}
            </div>
          </div>
          <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
            <div className="text-[11px] font-medium uppercase text-slate-500 dark:text-slate-400">
              Overrides
            </div>
            <div className="mt-1 text-2xl font-semibold text-amber-600">
              {kpis.overrides}
            </div>
          </div>
          <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
            <div className="text-[11px] font-medium uppercase text-slate-500 dark:text-slate-400">
              Unique Actors
            </div>
            <div className="mt-1 text-2xl font-semibold text-slate-900 dark:text-white">
              {kpis.uniqueActors}
            </div>
          </div>
        </div>
      )}

      {/* Multi-Filter Toolbar */}
      <div className="bg-white dark:bg-[#111827] p-3 rounded-2xl border border-slate-200 dark:border-slate-800 flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-60">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search event, actor, claim ID, correlation ID, or payload..."
            className="w-full pl-9 pr-8 py-2 text-xs bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-700 rounded-xl focus:outline-none focus:border-[#0F766E] dark:focus:border-[#14B8A6]"
          />
          {search && (
            <button
              type="button"
              onClick={() => setSearch("")}
              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        <select
          value={eventTypeFilter}
          onChange={(e) => setEventTypeFilter(e.target.value)}
          className="px-3 py-2 text-xs border border-slate-200 dark:border-slate-700 rounded-xl bg-slate-50 dark:bg-[#0B1120]"
        >
          <option value="ALL">All Event Types</option>
          {eventTypes.map((et) => (
            <option key={et} value={et}>
              {et}
            </option>
          ))}
        </select>

        <select
          value={roleFilter}
          onChange={(e) => setRoleFilter(e.target.value)}
          className="px-3 py-2 text-xs border border-slate-200 dark:border-slate-700 rounded-xl bg-slate-50 dark:bg-[#0B1120]"
        >
          <option value="ALL">All Actor Roles</option>
          {actorRoles.map((r) => (
            <option key={r} value={r}>
              {r}
            </option>
          ))}
        </select>

        {(eventTypeFilter !== "ALL" || roleFilter !== "ALL" || search) && (
          <button
            type="button"
            onClick={() => {
              setEventTypeFilter("ALL");
              setRoleFilter("ALL");
              setSearch("");
            }}
            className="text-xs font-semibold text-[#0F766E] dark:text-[#14B8A6] hover:underline px-2"
          >
            Clear
          </button>
        )}
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-sm text-red-700 dark:text-red-300">
          {error}
        </div>
      )}

      {/* Excel-Style Dense Spreadsheet Grid */}
      <div className="bg-white dark:bg-[#111827] rounded-2xl border border-slate-200 dark:border-slate-800 overflow-hidden">
        <div className="px-4 py-2 bg-slate-50 dark:bg-[#0B1120] border-b border-slate-200 dark:border-slate-800 flex justify-between text-[11px] text-slate-500 dark:text-slate-400">
          <span>Click any row to expand structured payload</span>
          <span>
            Showing <strong>{filtered.length}</strong> of <strong>{events.length}</strong> rows
          </span>
        </div>

        <div className="overflow-x-auto max-h-[560px] overflow-y-auto">
          <table className="w-full text-xs text-left border-collapse">
            <thead className="sticky top-0 z-10 bg-slate-100 dark:bg-[#0F172A] border-b border-slate-200 dark:border-slate-800 text-[10px] font-semibold text-slate-600 dark:text-slate-300 uppercase tracking-wider">
              <tr>
                <th className="px-3 py-2.5 border-r border-slate-200 dark:border-slate-800 w-10 text-center">#</th>
                <th className="px-3 py-2.5 border-r border-slate-200 dark:border-slate-800 whitespace-nowrap">Timestamp</th>
                <th className="px-3 py-2.5 border-r border-slate-200 dark:border-slate-800 whitespace-nowrap">Event Type</th>
                <th className="px-3 py-2.5 border-r border-slate-200 dark:border-slate-800 whitespace-nowrap">Actor</th>
                <th className="px-3 py-2.5 border-r border-slate-200 dark:border-slate-800 whitespace-nowrap">Role</th>
                <th className="px-3 py-2.5 border-r border-slate-200 dark:border-slate-800 whitespace-nowrap">Claim</th>
                <th className="px-3 py-2.5 border-r border-slate-200 dark:border-slate-800 whitespace-nowrap">Correlation ID</th>
                <th className="px-3 py-2.5">Payload Summary</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {loading ? (
                <TableSkeletonRows rows={8} cols={8} />
              ) : filtered.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-12 text-center text-slate-500 dark:text-slate-400">
                    No audit events match the active filters.
                  </td>
                </tr>
              ) : (
                filtered.map((ev, idx) => {
                  const isOpen = expandedId === ev.id;
                  return (
                    <Fragment key={ev.id}>
                      <tr
                        onClick={() => setExpandedId(isOpen ? null : ev.id)}
                        className={`cursor-pointer transition-colors ${
                          isOpen
                            ? "bg-[#F0FDFA] dark:bg-[#0F766E]/10"
                            : "odd:bg-white even:bg-slate-50/60 dark:odd:bg-[#111827] dark:even:bg-[#0B1120]/50 hover:bg-slate-100 dark:hover:bg-slate-800/50"
                        }`}
                      >
                        <td className="px-3 py-2 border-r border-slate-200 dark:border-slate-800 text-center font-mono text-slate-400">
                          <span className="inline-flex items-center gap-0.5">
                            {isOpen ? (
                              <ChevronDown className="w-3 h-3 text-[#0F766E]" />
                            ) : (
                              <ChevronRight className="w-3 h-3" />
                            )}
                            {idx + 1}
                          </span>
                        </td>
                        <td className="px-3 py-2 border-r border-slate-200 dark:border-slate-800 font-mono whitespace-nowrap text-slate-600 dark:text-slate-300">
                          {new Date(ev.created_at).toLocaleString()}
                        </td>
                        <td className="px-3 py-2 border-r border-slate-200 dark:border-slate-800 whitespace-nowrap">
                          <span className={`px-2 py-0.5 rounded-md border text-[11px] font-semibold ${badgeTone(ev.event_type)}`}>
                            {ev.event_type}
                          </span>
                        </td>
                        <td className="px-3 py-2 border-r border-slate-200 dark:border-slate-800 font-mono whitespace-nowrap text-slate-800 dark:text-slate-200">
                          {ev.actor_id}
                        </td>
                        <td className="px-3 py-2 border-r border-slate-200 dark:border-slate-800 whitespace-nowrap text-slate-600 dark:text-slate-400">
                          {ev.actor_role}
                        </td>
                        <td
                          className="px-3 py-2 border-r border-slate-200 dark:border-slate-800 whitespace-nowrap"
                          onClick={(e) => e.stopPropagation()}
                        >
                          {ev.claim_id ? (
                            <Link
                              href={`/claims/${ev.claim_id}`}
                              className="font-mono text-[#0F766E] dark:text-[#14B8A6] hover:underline"
                            >
                              {ev.claim_id.slice(0, 8)}…
                            </Link>
                          ) : (
                            <span className="text-slate-400">—</span>
                          )}
                        </td>
                        <td className="px-3 py-2 border-r border-slate-200 dark:border-slate-800 font-mono whitespace-nowrap text-slate-500">
                          {ev.correlation_id}
                        </td>
                        <td className="px-3 py-2 font-mono text-[11px] text-slate-600 dark:text-slate-400 truncate max-w-xs">
                          {JSON.stringify(ev.payload)}
                        </td>
                      </tr>
                      {isOpen && (
                        <tr className="bg-slate-50 dark:bg-[#0B1120]">
                          <td colSpan={8} className="p-4 border-t border-slate-200 dark:border-slate-800">
                            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-2">
                              Full Event Payload ({ev.id})
                            </div>
                            <pre className="p-3 rounded-xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 text-xs font-mono text-slate-800 dark:text-slate-200 overflow-x-auto">
                              {JSON.stringify(ev.payload, null, 2)}
                            </pre>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
