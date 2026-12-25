"use client";

import { use, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { api, AuditEventItem, ClaimSummary } from "@/lib/api/client";
import { useRole } from "@/lib/auth/role-context";

export default function ClaimAuditPage({ params }: { params: Promise<{ claimId: string }> }) {
  const { claimId } = use(params);
  const { hasPermission } = useRole();
  const [claim, setClaim] = useState<ClaimSummary | null>(null);
  const [events, setEvents] = useState<AuditEventItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!hasPermission("claims:read")) {
      setLoading(false);
      return;
    }
    Promise.all([api.getClaim(claimId), api.getAudit(claimId)])
      .then(([c, e]) => {
        setClaim(c);
        setEvents(e);
      })
      .catch((err) => setError(err instanceof Error ? err.message : String(err)))
      .finally(() => setLoading(false));
  }, [claimId, hasPermission]);

  if (!hasPermission("claims:read")) {
    return (
      <div className="p-6 rounded-2xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 text-sm text-amber-800 dark:text-amber-300">
        Your role cannot view claim audit events.
      </div>
    );
  }

  return (
    <div className="max-w-4xl space-y-5">
      <Link href={`/claims/${claimId}`} className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:underline">
        <ArrowLeft className="w-3.5 h-3.5" /> Back to claim workbench
      </Link>
      <div>
        <h1 className="text-xl font-semibold text-slate-900 dark:text-white">
          Claim Audit Trail {claim ? `— ${claim.claim_number}` : ""}
        </h1>
        <p className="text-xs text-slate-500 dark:text-slate-400">Append-only hash-chained events for this claim.</p>
      </div>
      {error && <div role="alert" className="p-3 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-xs text-red-700 dark:text-red-300">{error}</div>}
      {loading && <div className="text-sm text-slate-500">Loading audit events…</div>}
      {!loading && events.length === 0 && !error && <div className="text-sm text-slate-500">No audit events recorded for this claim.</div>}
      <div className="space-y-3">
        {events.map((ev) => (
          <div key={ev.id} className="p-4 rounded-2xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-sm font-semibold">{ev.event_type}</span>
              <span className="text-xs text-slate-400">{new Date(ev.created_at).toLocaleString()}</span>
            </div>
            <div className="text-xs text-slate-500 dark:text-slate-400">
              {ev.actor_id} ({ev.actor_role}) · correlation {ev.correlation_id}
            </div>
            {ev.event_hash && <div className="font-mono text-[10px] text-slate-400 break-all">hash: {ev.event_hash}</div>}
            {ev.prev_hash && <div className="font-mono text-[10px] text-slate-400 break-all">prev: {ev.prev_hash}</div>}
            <details className="text-xs text-slate-500">
              <summary className="cursor-pointer font-semibold">Payload</summary>
              <pre className="mt-1 p-2 rounded-lg bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-800 overflow-x-auto whitespace-pre-wrap">
                {JSON.stringify(ev.payload, null, 2)}
              </pre>
            </details>
          </div>
        ))}
      </div>
    </div>
  );
}
