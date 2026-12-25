"use client";

import { use, useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowLeft, ShieldAlert } from "lucide-react";
import { api, ClaimSummary, FraudSignal } from "@/lib/api/client";
import { useRole } from "@/lib/auth/role-context";

export default function ClaimFraudPage({ params }: { params: Promise<{ claimId: string }> }) {
  const { claimId } = use(params);
  const { hasPermission } = useRole();
  const [claim, setClaim] = useState<ClaimSummary | null>(null);
  const [signals, setSignals] = useState<FraudSignal[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!hasPermission("claims:read")) {
      setLoading(false);
      return;
    }
    const load = () => {
      setLoading(true);
      setError(null);
      Promise.all([api.getClaim(claimId), api.getFraud(claimId)])
        .then(([c, s]) => {
          setClaim(c);
          setSignals(s);
        })
        .catch((e) => setError(e instanceof Error ? e.message : String(e)))
        .finally(() => setLoading(false));
    };
    load();
  }, [claimId, hasPermission]);

  if (!hasPermission("claims:read")) {
    return (
      <div className="p-6 rounded-2xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 text-sm text-amber-800 dark:text-amber-300">
        Your role cannot view fraud signals.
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
          Fraud &amp; Quality Signals {claim ? `— ${claim.claim_number}` : ""}
        </h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Signals are review aids, not proof of fraud. Open the claim workbench to record review decisions with mandatory reasons.
        </p>
      </div>
      {error && <div role="alert" className="p-3 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-xs text-red-700 dark:text-red-300">{error}</div>}
      {loading && signals.length === 0 && <div className="text-sm text-slate-500">Loading signals…</div>}
      {!loading && signals.length === 0 && (
        <div className="p-4 rounded-2xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 text-sm text-slate-500">
          No fraud or quality signals recorded for this claim.
        </div>
      )}
      <div className="space-y-3">
        {signals.map((s) => (
          <div key={s.id} className="p-4 rounded-2xl bg-white dark:bg-[#111827] border border-amber-200 dark:border-amber-800/70 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-sm font-semibold uppercase">
                {s.severity === "high" ? <AlertTriangle className="w-4 h-4 text-red-600" /> : <ShieldAlert className="w-4 h-4 text-amber-600" />}
                {s.signal_type.replace(/_/g, " ")}
              </div>
              <div className="flex gap-2 text-[10px] font-semibold uppercase">
                <span className="px-2 py-0.5 rounded bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300">{s.severity}</span>
                <span className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800">{s.status}</span>
              </div>
            </div>
            <p className="text-xs text-slate-600 dark:text-slate-400">{s.explanation}</p>
            <div className="text-[11px] text-slate-500 dark:text-slate-400">
              Method: {s.detection_method} · confidence {Math.round(s.confidence * 100)}%
              {s.reviewed_by ? ` · reviewed by ${s.reviewed_by}${s.review_reason ? ` — ${s.review_reason}` : ""}` : ""}
            </div>
            <details className="text-[11px] text-slate-500">
              <summary className="cursor-pointer font-semibold">Evidence</summary>
              <pre className="mt-1 p-2 rounded-lg bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-800 overflow-x-auto whitespace-pre-wrap">
                {JSON.stringify(s.evidence_json, null, 2)}
              </pre>
            </details>
          </div>
        ))}
      </div>
      <Link href={`/claims/${claimId}`} className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-[#0F766E] text-white text-xs font-semibold">
        Open fraud review controls in workbench
      </Link>
    </div>
  );
}
