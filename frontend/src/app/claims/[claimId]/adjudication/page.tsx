"use client";

import { use, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Scale } from "lucide-react";
import { AdjudicationResult, api, ClaimSummary, formatINR } from "@/lib/api/client";
import { useRole } from "@/lib/auth/role-context";

export default function ClaimAdjudicationPage({ params }: { params: Promise<{ claimId: string }> }) {
  const { claimId } = use(params);
  const { hasPermission } = useRole();
  const [claim, setClaim] = useState<ClaimSummary | null>(null);
  const [adj, setAdj] = useState<AdjudicationResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!hasPermission("claims:read")) {
      setLoading(false);
      return;
    }
    Promise.all([api.getClaim(claimId), api.getAdjudication(claimId)])
      .then(([c, a]) => {
        setClaim(c);
        setAdj(a);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setLoading(false));
  }, [claimId, hasPermission]);

  if (!hasPermission("claims:read")) {
    return (
      <div className="p-6 rounded-2xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 text-sm text-amber-800 dark:text-amber-300">
        Your role cannot view claim adjudication details.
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
          Adjudication Calculation {claim ? `— ${claim.claim_number}` : ""}
        </h1>
        <p className="text-xs text-slate-500 dark:text-slate-400">
          Policy version and rule version are preserved with every calculation.
        </p>
      </div>
      {error && <div role="alert" className="p-3 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-xs text-red-700 dark:text-red-300">{error}</div>}
      {loading && <div className="text-sm text-slate-500">Loading adjudication…</div>}
      {!loading && !adj && !error && (
        <div className="p-4 rounded-2xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 text-sm text-slate-500">
          No adjudication result recorded yet.
        </div>
      )}
      {adj && (
        <>
          <div className="p-5 rounded-2xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 space-y-3">
            <div className="flex items-center justify-between">
              <div className="inline-flex items-center gap-2 text-sm font-semibold">
                <Scale className="w-4 h-4 text-[#0F766E]" /> {adj.decision.toUpperCase()}
              </div>
              <div className="font-mono text-lg font-semibold text-[#0F766E] dark:text-[#14B8A6]">{formatINR(adj.payable_amount)}</div>
            </div>
            <p className="text-xs text-slate-600 dark:text-slate-400">{adj.reason}</p>
            <div className="grid grid-cols-3 gap-3 text-xs">
              <div><div className="text-slate-400">Billed</div><div className="font-mono">{formatINR(adj.total_billed)}</div></div>
              <div><div className="text-slate-400">Eligible</div><div className="font-mono">{formatINR(adj.eligible_amount)}</div></div>
              <div><div className="text-slate-400">Deductions</div><div className="font-mono">−{formatINR(adj.total_deductions)}</div></div>
            </div>
            <div className="text-[11px] text-slate-500">
              policy_version {adj.policy_version} · rule_version {adj.rule_version} · clauses {adj.policy_clauses.join(", ") || "—"}
            </div>
          </div>
          <div className="space-y-2">
            {adj.line_results.map((lr) => (
              <div key={lr.id} className="p-4 rounded-2xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 space-y-1.5 text-xs">
                <div className="flex justify-between gap-3 font-semibold">
                  <span>{lr.description}</span>
                  <span className="font-mono text-[#0F766E] dark:text-[#14B8A6]">{formatINR(lr.payable_amount)}</span>
                </div>
                <div className="text-slate-500">
                  Billed {formatINR(lr.billed_amount)} · eligible {formatINR(lr.eligible_amount_before_limits)} · non-payable {formatINR(lr.non_payable_amount)} · room {formatINR(lr.room_rent_proportional_deduction)} · sub-limit {formatINR(lr.sub_limit_deduction)} · co-pay {formatINR(lr.copay_amount)}
                </div>
                <div className="text-[11px] text-slate-500">Reason codes: {lr.reason_codes.join(", ") || "—"} · Rules: {lr.rule_ids.join(", ") || "—"}</div>
                {lr.policy_citations.length > 0 && (
                  <div className="text-[11px] text-slate-500">
                    Citations: {lr.policy_citations.map((c, i) => `Clause ${String(c.clause_id ?? i + 1)}${c.summary ? ` (${String(c.summary)})` : ""}`).join("; ")}
                  </div>
                )}
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
