"use client";

import { use, useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowLeft,
  Calendar,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  FileText,
  Loader2,
  RefreshCw,
  RotateCcw,
  Scale,
  ShieldAlert,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import {
  api,
  AdjudicationResult,
  AuditEventItem,
  ClaimDocument,
  ClaimSummary,
  EvidenceField,
  formatINR,
  FraudSignal,
  ProcessingJobItem,
} from "@/lib/api/client";
import { useRole } from "@/lib/auth/role-context";
import { PanelSkeleton, Skeleton } from "@/components/ui/Skeleton";

type RightTab = "overview" | "adjudication" | "decision";

const STAGE_LABELS: Record<string, string> = {
  queued: "Queued",
  ocr_and_classification: "OCR & page classification",
  soap_policy_lookup: "Policy core lookup",
  fraud_checks: "Fraud checks",
  adjudication: "Policy adjudication",
  completed: "Completed",
  retry_scheduled: "Retry scheduled",
  dead_letter: "Dead letter",
  queue_unavailable: "Queue unavailable",
  recovered_queued: "Recovered and requeued",
};

const REASON_CODE_LABELS: Record<string, string> = {
  NOT_ADJUDICATED_MISSING_EVIDENCE: "Missing policy/evidence data — routed to query",
  WAITING_PERIOD_REJECTION: "Waiting period applies to the claim/lines",
  CATARACT_SUB_LIMIT: "Cataract sub-limit applied",
  COPAY_APPLIED: "Co-payment applied",
  SUM_INSURED_CAP: "Sum-insured cap applied",
  ROOM_RENT_PROPORTIONAL: "Room-rent limit proportional deduction applied",
};

function formatStage(stage: string | null | undefined): string {
  if (!stage) return "Unknown";
  return STAGE_LABELS[stage] ?? stage;
}

function DocumentThumbnail({
  docId,
  filename,
  refreshKey,
}: {
  docId: string;
  filename: string;
  refreshKey: number;
}) {
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    let objectUrl: string | null = null;
    setFailed(false);
    api
      .getDocumentPageBlob(docId, 1)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setSrc(objectUrl);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [docId, refreshKey]);

  if (src) {
    return (
      <img
        src={src}
        alt={filename}
        className="w-full h-full object-cover"
      />
    );
  }
  return (
    <div className="w-full h-full flex items-center justify-center text-slate-400" title={failed ? "Thumbnail unavailable" : "Loading thumbnail"}>
      <FileText className="w-4 h-4" />
    </div>
  );
}

function FraudSignalCard({
  claimId,
  signal,
  canReview,
  onReviewed,
}: {
  claimId: string;
  signal: FraudSignal;
  canReview: boolean;
  onReviewed: () => Promise<void>;
}) {
  const [status, setStatus] = useState<"reviewed" | "false_positive" | "escalated">(
    signal.status === "false_positive" || signal.status === "escalated" ? signal.status : "reviewed"
  );
  const [reason, setReason] = useState(signal.review_reason ?? "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isHigh = signal.severity === "high";

  const submitReview = async (e: React.FormEvent) => {
    e.preventDefault();
    if (reason.trim().length < 3) {
      setError("A review reason of at least 3 characters is required.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await api.reviewFraudSignal(claimId, signal.id, { status, reason: reason.trim() });
      await onReviewed();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="p-3 rounded-xl bg-white dark:bg-[#111827] border border-amber-200 dark:border-amber-800/70 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ShieldAlert className={`w-4 h-4 shrink-0 ${isHigh ? "text-red-600 dark:text-red-400" : "text-amber-600"}`} />
          <span className="text-xs font-bold text-slate-900 dark:text-white uppercase tracking-tight">
            {signal.signal_type.replace(/_/g, " ")}
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <span
            className={`px-2 py-0.5 rounded-md text-[10px] font-bold uppercase border ${
              isHigh
                ? "bg-red-50 dark:bg-red-950/50 text-red-700 dark:text-red-300 border-red-200 dark:border-red-800"
                : "bg-amber-50 dark:bg-amber-950/50 text-amber-800 dark:text-amber-300 border-amber-200 dark:border-amber-800"
            }`}
          >
            {signal.severity} risk
          </span>
          <span className="px-2 py-0.5 rounded-md text-[10px] font-semibold uppercase bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
            {signal.status}
          </span>
        </div>
      </div>

      <p className="text-xs text-slate-700 dark:text-slate-300 leading-relaxed">{signal.explanation}</p>

      {signal.evidence_json && Object.keys(signal.evidence_json).length > 0 && (
        <details className="text-[10px] text-slate-500 dark:text-slate-400">
          <summary className="cursor-pointer font-semibold">Signal evidence</summary>
          <pre className="mt-1 p-2 rounded-lg bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-800 overflow-x-auto whitespace-pre-wrap break-all">
            {JSON.stringify(signal.evidence_json, null, 2)}
          </pre>
        </details>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 pt-1.5 border-t border-slate-100 dark:border-slate-800 text-[10px] text-slate-500 dark:text-slate-400">
        <span className="font-mono">Method: {signal.detection_method}</span>
        <span className="font-semibold text-amber-800 dark:text-amber-300">
          Confidence: {Math.round(signal.confidence * 100)}%
        </span>
      </div>

      {signal.reviewed_by && (
        <div className="text-[10px] text-slate-500 dark:text-slate-400">
          Reviewed by {signal.reviewed_by}
          {signal.reviewed_at ? ` at ${new Date(signal.reviewed_at).toLocaleString()}` : ""}
          {signal.review_reason ? ` — ${signal.review_reason}` : ""}
        </div>
      )}

      {canReview && (
        <form onSubmit={submitReview} className="pt-2 border-t border-slate-100 dark:border-slate-800 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Fraud review status"
              value={status}
              onChange={(e) => setStatus(e.target.value as "reviewed" | "false_positive" | "escalated")}
              className="px-2 py-1 text-[11px] border border-slate-200 dark:border-slate-700 rounded-lg bg-slate-50 dark:bg-[#0B1120]"
            >
              <option value="reviewed">Reviewed — retain signal</option>
              <option value="false_positive">Mark false positive</option>
              <option value="escalated">Escalate</option>
            </select>
            <input
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Review reason (required)"
              className="flex-1 min-w-40 px-2 py-1 text-[11px] border border-slate-200 dark:border-slate-700 rounded-lg bg-slate-50 dark:bg-[#0B1120]"
            />
            <button
              type="submit"
              disabled={saving}
              className="px-2.5 py-1 rounded-lg bg-[#0F172A] dark:bg-white text-white dark:text-slate-950 text-[11px] font-semibold disabled:opacity-50"
            >
              {saving ? "Saving…" : "Save Review"}
            </button>
          </div>
          {error && <div className="text-[11px] text-red-600 dark:text-red-400">{error}</div>}
        </form>
      )}
    </div>
  );
}

export default function ClaimDetailPage({ params }: { params: Promise<{ claimId: string }> }) {
  const { claimId } = use(params);
  const { hasPermission } = useRole();

  const [claim, setClaim] = useState<ClaimSummary | null>(null);
  const [docs, setDocs] = useState<ClaimDocument[]>([]);
  const [evidence, setEvidence] = useState<EvidenceField[]>([]);
  const [fraud, setFraud] = useState<FraudSignal[]>([]);
  const [adj, setAdj] = useState<AdjudicationResult | null>(null);
  const [audit, setAudit] = useState<AuditEventItem[]>([]);
  const [jobs, setJobs] = useState<ProcessingJobItem[]>([]);
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);
  const [selectedPage, setSelectedPage] = useState<number>(1);
  const [selectedEvidence, setSelectedEvidence] = useState<EvidenceField | null>(null);
  const [showOcr, setShowOcr] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [activeTab, setActiveTab] = useState<RightTab>("overview");
  const [thumbnailRefresh, setThumbnailRefresh] = useState(0);

  const [pageImageUrl, setPageImageUrl] = useState<string | null>(null);
  const [pageImageLoading, setPageImageLoading] = useState(false);
  const [pageImageError, setPageImageError] = useState<string | null>(null);

  const [decision, setDecision] = useState("approve");
  const [payableOverride, setPayableOverride] = useState("");
  const [reason, setReason] = useState("");
  const [pushToSoap, setPushToSoap] = useState(false);
  const [saving, setSaving] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [networkChoice, setNetworkChoice] = useState<"true" | "false">("true");
  const [networkReason, setNetworkReason] = useState("");
  const [updatingNetwork, setUpdatingNetwork] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const formInitialized = useRef(false);

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [c, d, ev, fr, ad, au, jb] = await Promise.all([
        api.getClaim(claimId),
        api.getDocuments(claimId),
        api.getEvidence(claimId),
        api.getFraud(claimId),
        api.getAdjudication(claimId),
        api.getAudit(claimId),
        api.getClaimJobs(claimId),
      ]);
      setClaim(c);
      setDocs(d);
      setEvidence(ev);
      setFraud(fr);
      setAdj(ad);
      setAudit(au);
      setJobs(jb);
      setSelectedDocId((prev) => prev ?? d[0]?.id ?? null);
      if (ad && !formInitialized.current) {
        setDecision(c.final_decision ?? ad.decision);
        setPayableOverride(String(c.payable_amount ?? ad.payable_amount));
        formInitialized.current = true;
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [claimId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const claimStatus = claim?.status;
  useEffect(() => {
    if (claimStatus !== "queued" && claimStatus !== "processing") return;
    const timer = setInterval(() => {
      void loadAll();
    }, 3000);
    return () => clearInterval(timer);
  }, [claimStatus, loadAll]);

  const activeDoc = docs.find((d) => d.id === selectedDocId) ?? docs[0];
  const activeDocId = activeDoc?.id ?? null;
  const totalPages = activeDoc?.pages.length ?? 0;
  const activePageObj = activeDoc?.pages.find((p) => p.page_number === selectedPage);

  useEffect(() => {
    if (!activeDocId) {
      setPageImageUrl(null);
      setPageImageError(null);
      return;
    }
    let cancelled = false;
    let objectUrl: string | null = null;
    setPageImageLoading(true);
    setPageImageError(null);
    setPageImageUrl(null);
    api
      .getDocumentPageBlob(activeDocId, selectedPage)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setPageImageUrl(objectUrl);
      })
      .catch((e) => {
        if (!cancelled) setPageImageError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => {
        if (!cancelled) setPageImageLoading(false);
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [activeDocId, selectedPage]);

  const handleDecision = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reason.trim()) {
      setError("A reason is mandatory for officer decisions and overrides.");
      return;
    }
    const payableNumber = payableOverride.trim() === "" ? undefined : Number(payableOverride);
    if (payableNumber !== undefined && (!Number.isFinite(payableNumber) || payableNumber < 0)) {
      setError("Payable amount must be a finite non-negative number.");
      return;
    }
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      await api.submitDecision(claimId, {
        decision,
        payable_amount: payableNumber,
        reason: reason.trim(),
        push_to_soap: pushToSoap,
      });
      setReason("");
      formInitialized.current = false;
      setNotice(
        pushToSoap
          ? "Decision recorded in audit trail and SOAP delivery queued with a stable RequestId."
          : "Decision recorded and added to the hash-chained audit trail."
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  const handleRetryJob = async (jobId: string) => {
    setRetrying(true);
    setError(null);
    setNotice(null);
    try {
      await api.retryClaimJob(jobId);
      setNotice("Processing job replay requested.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setRetrying(false);
    }
  };

  if (!claim) {
    if (error) {
      return (
        <div className="p-4 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-sm text-red-700 dark:text-red-300 space-y-2">
          <div>{error}</div>
          <button
            type="button"
            onClick={() => void loadAll()}
            className="text-xs font-semibold underline"
          >
            Retry loading claim
          </button>
        </div>
      );
    }
    return (
      <div className="space-y-4">
        <div className="bg-white dark:bg-[#111827] p-5 rounded-2xl border border-slate-200 dark:border-slate-800 flex justify-between gap-4">
          <div className="space-y-2">
            <Skeleton className="h-5 w-44" />
            <Skeleton className="h-3.5 w-72" />
          </div>
          <Skeleton className="h-10 w-32" />
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-3">
            <PanelSkeleton lines={5} />
          </div>
          <div className="lg:col-span-5">
            <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
              <Skeleton className="h-4 w-48" />
              <Skeleton className="h-96 w-full rounded-xl" />
            </div>
          </div>
          <div className="lg:col-span-4 space-y-4">
            <PanelSkeleton lines={5} />
            <PanelSkeleton lines={4} />
          </div>
        </div>
      </div>
    );
  }

  const latestJob = jobs[0] ?? null;
  const isProcessing = claim.status === "queued" || claim.status === "processing";
  const isFailed = claim.status === "failed";
  const canDecide = hasPermission("claims:decide");
  const canOverride = hasPermission("claims:override");
  const canReviewFraud = hasPermission("fraud:review");
  const proposedDecision = adj?.decision ?? claim.proposed_decision;
  const proposedPayable = adj?.payable_amount ?? claim.payable_amount ?? 0;
  const payableNumber = payableOverride.trim() === "" ? proposedPayable : Number(payableOverride);
  const isOverride =
    Boolean(proposedDecision) &&
    (decision !== proposedDecision ||
      (Number.isFinite(payableNumber) && Math.abs(payableNumber - proposedPayable) > 0.01));
  const requiresOverridePermission = isOverride && !canOverride;

  const activeHighlight =
    selectedEvidence &&
    selectedEvidence.bbox &&
    selectedEvidence.document_id === activeDoc?.id &&
    selectedEvidence.page_number === selectedPage
      ? selectedEvidence.bbox
      : null;

  const decisionEvents = audit.filter(
    (ev) => ev.event_type === "officer_decision" || ev.event_type === "officer_decision_override"
  );
  const stageOrder = ["ocr_and_classification", "soap_policy_lookup", "fraud_checks", "adjudication"];
  const completedStages = latestJob
    ? stageOrder.filter((s) => Boolean(latestJob.stage_timings?.[s])).length
    : 0;
  const stageProgress = latestJob?.status === "ready" || latestJob?.status === "completed"
    ? 100
    : Math.round((completedStages / stageOrder.length) * 100);

  return (
    <div className="space-y-4 max-w-[1440px]">
      <div className="bg-white dark:bg-[#111827] rounded-2xl border border-slate-200 dark:border-slate-800 p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1.5">
            <Link
              href="/claims"
              className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              Claims Queue
            </Link>
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-xl font-semibold text-slate-900 dark:text-white font-mono">
                {claim.claim_number}
              </h1>
              <span className="px-2.5 py-0.5 rounded-lg text-xs font-medium bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200 border border-slate-200 dark:border-slate-700 capitalize">
                {claim.status.replace("_", " ")}
              </span>
              {claim.proposed_decision && (
                <span className="px-2.5 py-0.5 rounded-lg text-xs font-semibold uppercase bg-[#F0FDFA] dark:bg-[#0F766E]/20 text-[#0F766E] dark:text-[#14B8A6] border border-[#99F6E4] dark:border-[#14B8A6]/40">
                  {claim.final_decision ?? claim.proposed_decision}
                </span>
              )}
              {claim.risk_level === "high" && (
                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-lg text-xs font-semibold bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
                  <AlertTriangle className="w-3 h-3" />
                  High Risk
                </span>
              )}
              <span className="px-2.5 py-0.5 rounded-lg text-xs font-medium bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                SOAP: {claim.soap_status}
                {claim.soap_reference ? ` · ${claim.soap_reference}` : ""}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500 dark:text-slate-400">
              <span>
                Patient: <strong className="text-slate-800 dark:text-slate-200">{claim.patient_name ?? "—"}</strong>
              </span>
              <span>
                Policy: <strong className="font-mono text-slate-800 dark:text-slate-200">{claim.policy_number}</strong> ({claim.plan_code ?? "pending"})
              </span>
              <span className="inline-flex items-center gap-1">
                <Calendar className="w-3.5 h-3.5" />
                {claim.admission_date ?? "—"} → {claim.discharge_date ?? "—"}
              </span>
              <span>Diagnosis: {claim.diagnosis ?? "—"}</span>
              <span className="capitalize">Type: {claim.claim_type.replace("_", " ")}</span>
              <span>
                Rule:{" "}
                <strong className="font-mono text-slate-800 dark:text-slate-200">
                  {claim.policy_rule_version ?? adj?.rule_version ?? "pending"}
                </strong>
              </span>
              <span>
                Hospital:{" "}
                <strong className="text-slate-800 dark:text-slate-200">
                  {claim.is_network_hospital === true
                    ? "Network"
                    : claim.is_network_hospital === false
                      ? "Non-network"
                      : "Unknown"}
                </strong>
              </span>
            </div>
          </div>

          <div className="flex items-center gap-4">
            <div className="text-right">
              <div className="text-[11px] uppercase tracking-wider text-slate-400">Total Billed</div>
              <div className="text-base font-mono font-medium text-slate-700 dark:text-slate-300">
                {formatINR(claim.total_billed)}
              </div>
            </div>
            <div className="h-9 w-px bg-slate-200 dark:bg-slate-800" />
            <div className="text-right">
              <div className="text-[11px] uppercase tracking-wider text-slate-400">
                {claim.final_decision ? "Final Payable" : "Proposed Payable"}
              </div>
              <div className="text-2xl font-mono font-semibold text-[#0F766E] dark:text-[#14B8A6]">
                {formatINR(claim.payable_amount)}
              </div>
            </div>
          </div>
        </div>
      </div>

      {(isProcessing || latestJob?.status === "retry_scheduled" || latestJob?.status === "dead_letter" || isFailed) && (
        <div className="bg-white dark:bg-[#111827] rounded-2xl border border-[#99F6E4] dark:border-[#14B8A6]/40 p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-xl bg-[#F0FDFA] dark:bg-[#0F766E]/20 flex items-center justify-center text-[#0F766E] dark:text-[#14B8A6]">
                {isProcessing ? <Loader2 className="w-4 h-4 animate-spin" /> : <AlertTriangle className="w-4 h-4" />}
              </div>
              <div>
                <div className="text-sm font-semibold text-slate-900 dark:text-white">
                  {isProcessing
                    ? `Processing — ${formatStage(latestJob?.current_stage)}`
                    : `Processing job state: ${latestJob?.status ?? "failed"}`}
                </div>
                <div className="text-xs text-slate-500 dark:text-slate-400">
                  {latestJob
                    ? `Job ${latestJob.id.slice(0, 8)}… · retries ${latestJob.retry_count}/${latestJob.max_retries} · replays ${latestJob.replay_count}`
                    : "No processing job record found."}
                  {latestJob?.error_message ? ` · ${latestJob.error_message}` : ""}
                </div>
              </div>
            </div>
            <div className="flex items-center gap-2">
              {latestJob && (latestJob.status === "dead_letter" || latestJob.status === "failed") && canDecide && (
                <button
                  type="button"
                  disabled={retrying}
                  onClick={() => void handleRetryJob(latestJob.id)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#0F766E] dark:bg-[#14B8A6] text-white dark:text-slate-950 text-xs font-semibold disabled:opacity-50"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  {retrying ? "Replaying…" : "Replay job"}
                </button>
              )}
              {isProcessing && (
                <span className="px-2.5 py-1 rounded-lg bg-[#F0FDFA] dark:bg-[#0F766E]/20 text-xs font-mono font-semibold text-[#0F766E] dark:text-[#14B8A6]">
                  {stageProgress}%
                </span>
              )}
            </div>
          </div>
          {latestJob && (
            <>
              <div className="h-1.5 w-full rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
                <div
                  className="h-full bg-[#0F766E] dark:bg-[#14B8A6] transition-all duration-500"
                  style={{ width: `${Math.max(0, Math.min(100, stageProgress))}%` }}
                />
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-0.5">
                {stageOrder.map((stage) => {
                  const done = Boolean(latestJob.stage_timings?.[stage]);
                  const timing = latestJob.stage_timings?.[stage];
                  return (
                    <div
                      key={stage}
                      className={`flex items-center gap-2 px-2.5 py-1.5 rounded-xl border text-[11px] font-medium ${
                        done
                          ? "bg-[#F0FDFA] dark:bg-[#0F766E]/15 border-[#99F6E4] dark:border-[#14B8A6]/40 text-[#0F766E] dark:text-[#14B8A6]"
                          : "bg-slate-50 dark:bg-[#0B1120] border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400"
                      }`}
                    >
                      {done ? <CheckCircle2 className="w-3.5 h-3.5 shrink-0" /> : <span className="w-3.5 h-3.5 rounded-full border border-current shrink-0" />}
                      <span className="truncate">
                        {formatStage(stage)}
                        {timing !== undefined ? ` (${String(timing)}s)` : ""}
                      </span>
                    </div>
                  );
                })}
              </div>
            </>
          )}
        </div>
      )}

      {error && (
        <div role="alert" className="p-3 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-xs text-red-700 dark:text-red-300 flex items-center justify-between gap-3">
          <span>{error}</span>
          <button type="button" onClick={() => void loadAll()} className="font-semibold underline shrink-0">
            Retry
          </button>
        </div>
      )}
      {notice && (
        <div className="p-3 rounded-xl bg-[#F0FDFA] dark:bg-[#0F766E]/20 border border-[#99F6E4] dark:border-[#14B8A6]/40 text-xs text-[#0F766E] dark:text-[#14B8A6] flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          {notice}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        <aside className="lg:col-span-3 bg-white dark:bg-[#111827] rounded-2xl border border-slate-200 dark:border-slate-800 p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Uploaded Documents ({docs.length})
            </h2>
            <button
              type="button"
              onClick={() => setThumbnailRefresh((v) => v + 1)}
              title="Reload thumbnails"
              className="p-1 rounded-lg text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              <RefreshCw className="w-3.5 h-3.5" />
            </button>
          </div>

          <div className="space-y-2">
            {docs.length === 0 && (
              <p className="text-xs text-slate-500 dark:text-slate-400">No documents uploaded.</p>
            )}
            {docs.map((doc) => {
              const isSelected = activeDoc?.id === doc.id;
              const primaryClass = doc.pages[0]?.classification ?? "other";
              return (
                <button
                  key={doc.id}
                  type="button"
                  onClick={() => {
                    setSelectedDocId(doc.id);
                    setSelectedPage(1);
                    setZoom(1);
                  }}
                  className={`w-full text-left p-3 rounded-xl border transition-colors space-y-2 ${
                    isSelected
                      ? "bg-[#F0FDFA] dark:bg-[#0F766E]/15 border-[#0F766E] dark:border-[#14B8A6]"
                      : "bg-slate-50 dark:bg-[#0B1120] border-slate-200 dark:border-slate-800 hover:border-slate-300 dark:hover:border-slate-700"
                  }`}
                >
                  <div className="flex items-start gap-2.5">
                    <div className="w-10 h-12 rounded-lg overflow-hidden bg-slate-200 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 shrink-0">
                      <DocumentThumbnail docId={doc.id} filename={doc.filename} refreshKey={thumbnailRefresh} />
                    </div>
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="text-xs font-semibold text-slate-900 dark:text-white truncate">
                        {doc.filename}
                      </div>
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="px-2 py-0.5 rounded-md text-[10px] font-semibold uppercase bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-[#0F766E] dark:text-[#14B8A6]">
                          {primaryClass}
                        </span>
                        <span className="text-[10px] text-slate-400">
                          {doc.pages.length}p · {Math.round(doc.size_bytes / 1024)} KB
                        </span>
                      </div>
                    </div>
                  </div>
                </button>
              );
            })}
          </div>

          <div className="pt-2 border-t border-slate-200 dark:border-slate-800 text-[11px] text-slate-500 dark:text-slate-400 space-y-1">
            <div>SHA-256 verified at intake for each upload.</div>
            <div>Page images are fetched with your authenticated session.</div>
          </div>
        </aside>

        <section className="lg:col-span-5 bg-white dark:bg-[#111827] rounded-2xl border border-slate-200 dark:border-slate-800 overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 min-w-0">
              <FileText className="w-4 h-4 text-[#0F766E] dark:text-[#14B8A6] shrink-0" />
              <span className="text-xs font-semibold text-slate-900 dark:text-white truncate">
                {activeDoc?.filename ?? "No document"}
              </span>
              {activePageObj && (
                <span className="px-2 py-0.5 rounded-md bg-slate-100 dark:bg-slate-800 text-[10px] font-medium uppercase text-slate-600 dark:text-slate-300">
                  {activePageObj.classification} · {Math.round(activePageObj.classification_confidence * 100)}%
                </span>
              )}
            </div>

            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setZoom((z) => Math.max(0.6, +(z - 0.2).toFixed(1)))}
                title="Zoom out"
                className="p-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-600 dark:text-slate-300"
              >
                <ZoomOut className="w-3.5 h-3.5" />
              </button>
              <span className="text-[11px] font-mono w-10 text-center text-slate-500">
                {Math.round(zoom * 100)}%
              </span>
              <button
                type="button"
                onClick={() => setZoom((z) => Math.min(2.2, +(z + 0.2).toFixed(1)))}
                title="Zoom in"
                className="p-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-600 dark:text-slate-300"
              >
                <ZoomIn className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setZoom(1)}
                title="Reset zoom"
                className="p-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-600 dark:text-slate-300"
              >
                <RotateCcw className="w-3.5 h-3.5" />
              </button>
              {pageImageUrl && (
                <a
                  href={pageImageUrl}
                  target="_blank"
                  rel="noreferrer"
                  title="Open full image"
                  className="p-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-600 dark:text-slate-300"
                >
                  <ExternalLink className="w-3.5 h-3.5" />
                </a>
              )}
            </div>
          </div>

          <div className="bg-slate-100 dark:bg-[#0B1120] p-4 max-h-[560px] overflow-auto flex justify-center">
            {!activeDoc || !activePageObj ? (
              <div className="py-20 text-sm text-slate-400">Select a document to preview.</div>
            ) : pageImageLoading ? (
              <div className="py-20 flex items-center gap-2 text-sm text-slate-500">
                <Loader2 className="w-4 h-4 animate-spin" />
                Loading authorized page image…
              </div>
            ) : pageImageError ? (
              <div className="py-20 text-center text-sm text-red-600 dark:text-red-400 space-y-2">
                <div>{pageImageError}</div>
                <button
                  type="button"
                  onClick={() => setSelectedPage((p) => p)}
                  className="text-xs font-semibold underline"
                >
                  Retry
                </button>
              </div>
            ) : pageImageUrl ? (
              <div
                className="relative inline-block shrink-0"
                style={{ width: `${zoom * 100}%`, maxWidth: "none" }}
              >
                <img
                  src={pageImageUrl}
                  alt={`${activeDoc.filename} page ${selectedPage}`}
                  className="block w-full h-auto rounded-lg border border-slate-200 dark:border-slate-800 bg-white shadow-sm"
                />
                {activeHighlight && (
                  <div
                    className="absolute border-2 border-red-500 bg-red-500/20 rounded-sm pointer-events-none"
                    style={{
                      left: `${Math.max(0, Math.min(1, activeHighlight[0])) * 100}%`,
                      top: `${Math.max(0, Math.min(1, activeHighlight[1])) * 100}%`,
                      width: `${Math.max(0, Math.min(1, activeHighlight[2] - activeHighlight[0])) * 100}%`,
                      height: `${Math.max(0, Math.min(1, activeHighlight[3] - activeHighlight[1])) * 100}%`,
                    }}
                    title={selectedEvidence?.field_name}
                  />
                )}
              </div>
            ) : null}
          </div>

          {selectedEvidence && (
            <div className="px-4 py-2.5 border-t border-slate-200 dark:border-slate-800 text-xs bg-slate-50 dark:bg-[#0B1120]">
              <div className="font-semibold text-slate-800 dark:text-slate-200 capitalize">
                Selected evidence: {selectedEvidence.field_name.replace(/_/g, " ")}
              </div>
              {selectedEvidence.highlight_available ? (
                <div className="text-slate-500 dark:text-slate-400">
                  Highlighted on {selectedEvidence.document_filename} page {selectedEvidence.page_number}.
                  {selectedEvidence.ocr_block_text ? ` Source text: “${selectedEvidence.ocr_block_text}”` : ""}
                </div>
              ) : (
                <div className="text-amber-700 dark:text-amber-300">
                  {selectedEvidence.note ??
                    "Bounding-box highlighting is unavailable for this extraction; review the source field details."}
                </div>
              )}
            </div>
          )}

          <div className="px-4 py-2.5 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between text-xs">
            <div className="flex items-center gap-2">
              <button
                type="button"
                aria-label="Previous page"
                disabled={selectedPage <= 1}
                onClick={() => setSelectedPage((p) => Math.max(1, p - 1))}
                className="p-1 rounded-lg border border-slate-200 dark:border-slate-700 disabled:opacity-40"
              >
                <ChevronLeft className="w-3.5 h-3.5" />
              </button>
              <span className="text-slate-600 dark:text-slate-400">
                Page {selectedPage} / {Math.max(1, totalPages)}
              </span>
              <button
                type="button"
                aria-label="Next page"
                disabled={selectedPage >= totalPages}
                onClick={() => setSelectedPage((p) => Math.min(totalPages, p + 1))}
                className="p-1 rounded-lg border border-slate-200 dark:border-slate-700 disabled:opacity-40"
              >
                <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
            <button
              type="button"
              onClick={() => setShowOcr((v) => !v)}
              className="text-xs font-semibold text-[#0F766E] dark:text-[#14B8A6] hover:underline"
            >
              {showOcr ? "Hide OCR Text" : "View OCR Text"}
            </button>
          </div>

          {showOcr && activePageObj && (
            <pre className="p-4 bg-slate-50 dark:bg-[#0B1120] border-t border-slate-200 dark:border-slate-800 text-xs text-slate-700 dark:text-slate-300 whitespace-pre-wrap max-h-48 overflow-auto">
              {activePageObj.raw_ocr_text || "(No OCR text extracted)"}
            </pre>
          )}
        </section>

        <section className="lg:col-span-4 bg-white dark:bg-[#111827] rounded-2xl border border-slate-200 dark:border-slate-800 overflow-hidden">
          <div className="p-2 border-b border-slate-200 dark:border-slate-800 grid grid-cols-3 gap-1 bg-slate-50 dark:bg-[#0B1120]">
            {[
              { id: "overview" as RightTab, label: "Evidence" },
              { id: "adjudication" as RightTab, label: "Line Math" },
              { id: "decision" as RightTab, label: "Decision" },
            ].map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => setActiveTab(t.id)}
                className={`py-2 rounded-xl text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors ${
                  activeTab === t.id
                    ? "bg-white dark:bg-[#1E293B] text-[#0F766E] dark:text-[#14B8A6] border border-slate-200 dark:border-slate-700"
                    : "text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
                }`}
              >
                {isProcessing && <Loader2 className="w-3 h-3 animate-spin text-[#0F766E] dark:text-[#14B8A6]" />}
                {t.label}
              </button>
            ))}
          </div>

          <div className="p-4 space-y-4 max-h-[600px] overflow-y-auto">
            {activeTab === "overview" && (
              <>
                {isProcessing && evidence.length === 0 ? (
                  <div className="space-y-3">
                    <div className="flex items-center gap-2 px-3 py-2 rounded-xl bg-[#F0FDFA] dark:bg-[#0F766E]/15 border border-[#99F6E4] dark:border-[#14B8A6]/40 text-xs font-medium text-[#0F766E] dark:text-[#14B8A6]">
                      <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                      Extracting fields &amp; checking fraud signals…
                    </div>
                    {Array.from({ length: 5 }).map((_, i) => (
                      <div key={i} className="p-3 rounded-xl bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-800 space-y-2">
                        <div className="flex justify-between">
                          <Skeleton className="h-3 w-24" />
                          <Skeleton className="h-3 w-8" />
                        </div>
                        <Skeleton className="h-4 w-40" />
                        <Skeleton className="h-1 w-full rounded-full" />
                      </div>
                    ))}
                  </div>
                ) : (
                  <>
                    {fraud.length > 0 && (
                      <div className="rounded-2xl overflow-hidden border border-amber-300 dark:border-amber-700/80 bg-amber-50 dark:bg-amber-950/30">
                        <div className="px-3.5 py-2.5 bg-amber-500 dark:bg-amber-600 text-slate-950 flex items-center justify-between gap-2">
                          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide">
                            <AlertTriangle className="w-4 h-4 shrink-0" />
                            <span>Caution — Risk Signals Detected</span>
                          </div>
                          <span className="px-2 py-0.5 rounded-md bg-slate-950/15 text-[11px] font-bold">
                            {fraud.length}
                          </span>
                        </div>
                        <div className="p-3 space-y-2.5">
                          {fraud.map((s) => (
                            <FraudSignalCard
                              key={s.id}
                              claimId={claimId}
                              signal={s}
                              canReview={canReviewFraud}
                              onReviewed={loadAll}
                            />
                          ))}
                          <p className="text-[11px] text-amber-900/80 dark:text-amber-200/80 px-1">
                            Review evidence carefully before deciding — signals indicate anomalies, not automatic proof of fraud.
                          </p>
                        </div>
                      </div>
                    )}

                    <div className="space-y-2.5">
                      <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                        Extracted Fields &amp; Evidence ({evidence.length})
                      </h3>
                      {evidence.length === 0 && (
                        <p className="text-xs text-slate-500 dark:text-slate-400">No extracted fields recorded yet.</p>
                      )}
                      <div className="space-y-2">
                        {evidence.map((f) => {
                          const isSelected = selectedEvidence?.field_id === f.field_id;
                          return (
                            <div
                              key={f.field_id}
                              className={`p-3 rounded-xl border space-y-1.5 ${
                                isSelected
                                  ? "bg-[#F0FDFA] dark:bg-[#0F766E]/15 border-[#0F766E] dark:border-[#14B8A6]"
                                  : "bg-slate-50 dark:bg-[#0B1120] border-slate-200 dark:border-slate-800"
                              }`}
                            >
                              <div className="flex items-center justify-between text-xs gap-2">
                                <span className="text-slate-500 dark:text-slate-400 capitalize">
                                  {f.field_name.replace(/_/g, " ")}
                                </span>
                                <span className="text-[10px] font-mono text-slate-400">
                                  {Math.round(f.confidence * 100)}% · {f.extraction_method}
                                </span>
                              </div>
                              <div className="text-sm font-semibold text-slate-900 dark:text-white">
                                {f.field_value ?? "—"}
                              </div>
                              <div className="h-1 w-full rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
                                <div
                                  className="h-full bg-[#0F766E] dark:bg-[#14B8A6]"
                                  style={{ width: `${Math.min(100, Math.round(f.confidence * 100))}%` }}
                                />
                              </div>
                              <div className="text-[10px] text-slate-500 dark:text-slate-400">
                                {f.document_filename && f.page_number
                                  ? `Source: ${f.document_filename}, page ${f.page_number}`
                                  : "No source document page attached."}
                                {f.highlight_available ? " · Bounding box available" : ""}
                              </div>
                              {!f.highlight_available && (
                                <div className="text-[10px] text-amber-700 dark:text-amber-300">
                                  {f.note ?? "Bounding-box highlighting is unavailable for this field."}
                                </div>
                              )}
                              <div className="flex items-center gap-2 pt-0.5">
                                <button
                                  type="button"
                                  onClick={() => {
                                    setSelectedEvidence(f);
                                    if (f.document_id && f.page_number) {
                                      setSelectedDocId(f.document_id);
                                      setSelectedPage(f.page_number);
                                    }
                                  }}
                                  className="text-[10px] font-semibold text-[#0F766E] dark:text-[#14B8A6] hover:underline"
                                >
                                  {f.source_available ? "View source" : "Show provenance"}
                                </button>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  </>
                )}
              </>
            )}

            {activeTab === "adjudication" && (
              <>
                {isProcessing && !adj ? (
                  <div className="space-y-3">
                    <div className="flex items-center gap-2 px-3 py-2 rounded-xl bg-[#F0FDFA] dark:bg-[#0F766E]/15 border border-[#99F6E4] dark:border-[#14B8A6]/40 text-xs font-medium text-[#0F766E] dark:text-[#14B8A6]">
                      <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                      Calculating deterministic Decimal deductions…
                    </div>
                    <Skeleton className="h-24 w-full" />
                  </div>
                ) : adj ? (
                  <div className="space-y-4">
                    <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-800 space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-800 dark:text-white">
                          <Scale className="w-3.5 h-3.5 text-[#0F766E] dark:text-[#14B8A6]" />
                          Calculation Summary
                        </span>
                        <span className="text-[11px] font-semibold uppercase text-[#0F766E] dark:text-[#14B8A6]">
                          {adj.decision}
                        </span>
                      </div>
                      <p className="text-xs text-slate-600 dark:text-slate-400">{adj.reason}</p>
                      <div className="grid grid-cols-3 gap-2 pt-1 text-xs">
                        <div>
                          <div className="text-[10px] text-slate-400">Eligible</div>
                          <div className="font-mono font-semibold">{formatINR(adj.eligible_amount)}</div>
                        </div>
                        <div>
                          <div className="text-[10px] text-slate-400">Deductions</div>
                          <div className="font-mono font-semibold text-red-600">
                            − {formatINR(adj.total_deductions)}
                          </div>
                        </div>
                        <div className="text-right">
                          <div className="text-[10px] text-slate-400">Payable</div>
                          <div className="font-mono font-semibold text-[#0F766E] dark:text-[#14B8A6]">
                            {formatINR(adj.payable_amount)}
                          </div>
                        </div>
                      </div>
                      <div className="text-[10px] text-slate-500 dark:text-slate-400 pt-1">
                        policy_version: {adj.policy_version} · rule_version: {adj.rule_version} · claim_type: {claim.claim_type} · admission: {claim.admission_date ?? "—"}
                      </div>
                      {adj.copay_breakdown_json && (
                        <div className="mt-2 p-2.5 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 space-y-1 text-[11px]">
                          <div className="font-semibold text-slate-700 dark:text-slate-200">
                            Co-pay Breakdown ({adj.copay_breakdown_json.rule_version})
                          </div>
                          <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-[10px] text-slate-600 dark:text-slate-400">
                            <span>
                              Network status:{" "}
                              <strong className="text-slate-800 dark:text-slate-200">
                                {adj.copay_breakdown_json.is_network_hospital === true
                                  ? "Network"
                                  : adj.copay_breakdown_json.is_network_hospital === false
                                    ? "Non-network"
                                    : "Unknown"}
                              </strong>
                            </span>
                            <span>
                              Age/plan co-pay:{" "}
                              <strong className="font-mono">{Math.round(adj.copay_breakdown_json.base_copay_pct * 100)}%</strong>
                            </span>
                            <span>
                              Non-network co-pay:{" "}
                              <strong className="font-mono">{Math.round(adj.copay_breakdown_json.non_network_copay_pct * 100)}%</strong>
                            </span>
                            <span>
                              Combined co-pay:{" "}
                              <strong className="font-mono">{Math.round(adj.copay_breakdown_json.combined_copay_pct * 100)}%</strong>
                            </span>
                            <span className="col-span-2">
                              Final applied co-pay{adj.copay_breakdown_json.capped_at_30_pct ? " (capped at 30%)" : ""}:{" "}
                              <strong className="font-mono text-[#0F766E] dark:text-[#14B8A6]">
                                {Math.round(adj.copay_breakdown_json.final_copay_pct * 100)}%
                              </strong>
                            </span>
                          </div>
                        </div>
                      )}
                      {canDecide && claim.status !== "decided" && (
                        <div className="mt-2 p-2.5 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 space-y-2 text-[11px]">
                          <div className="font-semibold text-slate-700 dark:text-slate-200">
                            Hospital Network Status Resolution
                          </div>
                          {claim.network_updated_by && (
                            <div className="text-[10px] text-slate-500 dark:text-slate-400">
                              Updated by {claim.network_updated_by}
                              {claim.network_updated_at ? ` at ${new Date(claim.network_updated_at).toLocaleString()}` : ""}
                              {claim.network_update_reason ? ` — ${claim.network_update_reason}` : ""}
                            </div>
                          )}
                          <div className="flex flex-wrap items-center gap-2">
                            <select
                              aria-label="Hospital network status"
                              value={networkChoice}
                              onChange={(e) => setNetworkChoice(e.target.value as "true" | "false")}
                              className="px-2 py-1 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-[11px]"
                            >
                              <option value="true">Network Hospital (0%)</option>
                              <option value="false">Non-network Hospital (+15%)</option>
                            </select>
                            <input
                              type="text"
                              value={networkReason}
                              onChange={(e) => setNetworkReason(e.target.value)}
                              placeholder="Reason for network classification"
                              className="flex-1 min-w-[160px] px-2 py-1 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-[11px]"
                            />
                            <button
                              type="button"
                              disabled={updatingNetwork || networkReason.trim().length < 3}
                              onClick={async () => {
                                setUpdatingNetwork(true);
                                setError(null);
                                try {
                                  await api.updateNetworkStatus(claim.id, {
                                    is_network_hospital: networkChoice === "true",
                                    reason: networkReason.trim(),
                                  });
                                  setNetworkReason("");
                                  setNotice("Hospital network status updated and claim re-adjudicated.");
                                  await loadAll();
                                } catch (err) {
                                  setError(err instanceof Error ? err.message : String(err));
                                } finally {
                                  setUpdatingNetwork(false);
                                }
                              }}
                              className="px-2.5 py-1 rounded bg-[#0F766E] dark:bg-[#14B8A6] text-white dark:text-slate-950 text-[11px] font-semibold disabled:opacity-50"
                            >
                              {updatingNetwork ? "Saving…" : "Save network"}
                            </button>
                          </div>
                        </div>
                      )}
                      <div className="flex flex-wrap gap-1.5 pt-1">
                        {adj.policy_clauses.map((cl) => (
                          <span
                            key={cl}
                            className="px-2 py-0.5 rounded-md bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-[10px] font-mono text-slate-600 dark:text-slate-300"
                          >
                            Clause {cl}
                          </span>
                        ))}
                      </div>
                    </div>

                    <div className="space-y-2">
                      <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                        Line-Item Breakdown &amp; Citations
                      </h3>
                      <div className="space-y-2">
                        {adj.line_results.map((lr) => (
                          <div
                            key={lr.id}
                            className="p-3 rounded-xl bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-800 space-y-1.5 text-[11px]"
                          >
                            <div className="flex justify-between gap-2">
                              <div className="font-semibold text-slate-900 dark:text-white">{lr.description}</div>
                              <div className="font-mono font-semibold text-[#0F766E] dark:text-[#14B8A6] whitespace-nowrap">
                                {formatINR(lr.payable_amount)}
                              </div>
                            </div>
                            <div className="grid grid-cols-3 gap-1 text-[10px] text-slate-500 dark:text-slate-400">
                              <span>Billed {formatINR(lr.billed_amount)}</span>
                              <span>Eligible {formatINR(lr.eligible_amount_before_limits)}</span>
                              <span className="text-right">Non-payable {formatINR(lr.non_payable_amount)}</span>
                            </div>
                            {(lr.room_rent_proportional_deduction !== 0 ||
                              lr.sub_limit_deduction !== 0 ||
                              lr.copay_amount !== 0) && (
                              <div className="flex flex-wrap gap-x-3 gap-y-0.5 text-[10px] text-slate-500 dark:text-slate-400">
                                {lr.room_rent_proportional_deduction !== 0 && (
                                  <span>Room-rent proportional: −{formatINR(lr.room_rent_proportional_deduction)}</span>
                                )}
                                {lr.sub_limit_deduction !== 0 && (
                                  <span>Sub-limit: −{formatINR(lr.sub_limit_deduction)}</span>
                                )}
                                {lr.copay_amount !== 0 && <span>Co-pay: −{formatINR(lr.copay_amount)}</span>}
                              </div>
                            )}
                            {lr.reason_codes.length > 0 && (
                              <div className="flex flex-wrap gap-1">
                                {lr.reason_codes.map((code) => (
                                  <span
                                    key={code}
                                    title={REASON_CODE_LABELS[code] ?? code}
                                    className="px-1.5 py-0.5 rounded bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 text-amber-800 dark:text-amber-300 text-[10px] font-mono"
                                  >
                                    {code}
                                  </span>
                                ))}
                              </div>
                            )}
                            {lr.rule_ids.length > 0 && (
                              <div className="text-[10px] text-slate-500 dark:text-slate-400">
                                Rules: {lr.rule_ids.join(", ")}
                              </div>
                            )}
                            {lr.policy_citations.length > 0 && (
                              <div className="space-y-1 pt-1 border-t border-slate-200 dark:border-slate-800">
                                {lr.policy_citations.map((cit, idx) => (
                                  <div key={`${lr.id}-cit-${idx}`} className="text-[10px] text-slate-600 dark:text-slate-400">
                                    <span className="font-mono font-semibold">
                                      Clause {String(cit.clause_id ?? "—")}
                                    </span>
                                    {cit.summary ? ` · ${String(cit.summary)}` : ""}
                                    {cit.text ? ` — ${String(cit.text)}` : ""}
                                  </div>
                                ))}
                              </div>
                            )}
                            {Object.keys(lr.calculation_trace ?? {}).length > 0 && (
                              <details className="text-[10px] text-slate-500 dark:text-slate-400">
                                <summary className="cursor-pointer font-semibold">Calculation trace</summary>
                                <pre className="mt-1 p-2 rounded-lg bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 overflow-x-auto whitespace-pre-wrap break-all">
                                  {JSON.stringify(lr.calculation_trace, null, 2)}
                                </pre>
                              </details>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                ) : (
                  <p className="text-xs text-slate-500">No adjudication run recorded yet.</p>
                )}
              </>
            )}

            {activeTab === "decision" && (
              <div className="space-y-4">
                {isProcessing && (
                  <div className="flex items-center gap-2 px-3 py-2 rounded-xl bg-[#F0FDFA] dark:bg-[#0F766E]/15 border border-[#99F6E4] dark:border-[#14B8A6]/40 text-xs font-medium text-[#0F766E] dark:text-[#14B8A6]">
                    <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                    Awaiting final adjudication proposal before sign-off…
                  </div>
                )}
                {canDecide ? (
                  <form onSubmit={handleDecision} className="space-y-3">
                    <div className="grid grid-cols-2 gap-2.5">
                      <div>
                        <label htmlFor="decision-select" className="block text-[11px] font-medium text-slate-500 mb-1">
                          Decision
                        </label>
                        <select
                          id="decision-select"
                          value={decision}
                          onChange={(e) => setDecision(e.target.value)}
                          disabled={isProcessing || isFailed}
                          className="w-full px-2.5 py-2 text-xs border border-slate-200 dark:border-slate-700 rounded-xl bg-slate-50 dark:bg-[#0B1120] disabled:opacity-50"
                        >
                          <option value="approve">Approve</option>
                          <option value="partial">Partial</option>
                          <option value="query">Query</option>
                          <option value="reject">Reject</option>
                        </select>
                      </div>
                      <div>
                        <label htmlFor="payable-input" className="block text-[11px] font-medium text-slate-500 mb-1">
                          Payable INR
                        </label>
                        <input
                          id="payable-input"
                          type="number"
                          min="0"
                          step="0.01"
                          value={payableOverride}
                          onChange={(e) => setPayableOverride(e.target.value)}
                          disabled={isProcessing || isFailed}
                          className="w-full px-2.5 py-2 text-xs border border-slate-200 dark:border-slate-700 rounded-xl bg-slate-50 dark:bg-[#0B1120] font-mono disabled:opacity-50"
                        />
                      </div>
                    </div>
                    <div className="text-[11px] text-slate-500 dark:text-slate-400">
                      Proposed: <span className="uppercase font-semibold">{proposedDecision ?? "—"}</span> ·{" "}
                      {formatINR(proposedPayable)}
                      {adj && (
                        <>
                          {" "}
                          · rules {adj.rule_version} / policy {adj.policy_version}
                        </>
                      )}
                      {(isOverride || claim.final_decision) && (
                        <button
                          type="button"
                          onClick={() => {
                            setDecision(proposedDecision ?? "approve");
                            setPayableOverride(String(proposedPayable));
                          }}
                          className="ml-2 text-[#0F766E] dark:text-[#14B8A6] font-semibold hover:underline"
                        >
                          Reset to proposal
                        </button>
                      )}
                    </div>
                    {isOverride && (
                      <div
                        className={`p-2.5 rounded-xl border text-[11px] ${
                          requiresOverridePermission
                            ? "bg-amber-50 dark:bg-amber-950/40 border-amber-200 dark:border-amber-800 text-amber-800 dark:text-amber-300"
                            : "bg-[#F0FDFA] dark:bg-[#0F766E]/15 border-[#99F6E4] dark:border-[#14B8A6]/40 text-[#0F766E] dark:text-[#14B8A6]"
                        }`}
                      >
                        {requiresOverridePermission
                          ? "This differs from the proposed decision/amount. A Senior Reviewer account is required to record an override."
                          : "Override detected. Your Senior Reviewer permission and mandatory reason will be recorded in the audit trail with prior/new values and rule versions."}
                      </div>
                    )}
                    <div>
                      <label htmlFor="decision-reason" className="block text-[11px] font-medium text-slate-500 mb-1">
                        Mandatory Reason
                      </label>
                      <textarea
                        id="decision-reason"
                        required
                        rows={3}
                        value={reason}
                        onChange={(e) => setReason(e.target.value)}
                        disabled={isProcessing || isFailed}
                        placeholder="Record justification for approval, query, rejection, or override..."
                        className="w-full px-3 py-2 text-xs border border-slate-200 dark:border-slate-700 rounded-xl bg-slate-50 dark:bg-[#0B1120] disabled:opacity-50"
                      />
                    </div>
                    <label className="flex items-center gap-2 text-xs text-slate-700 dark:text-slate-300">
                      <input
                        type="checkbox"
                        checked={pushToSoap}
                        onChange={(e) => setPushToSoap(e.target.checked)}
                        disabled={isProcessing || isFailed}
                      />
                      Queue decision to Starr SOAP Core (durable outbox, stable RequestId)
                    </label>
                    <button
                      type="submit"
                      disabled={saving || isProcessing || isFailed || requiresOverridePermission}
                      className="w-full py-2.5 rounded-xl bg-[#0F766E] dark:bg-[#14B8A6] text-white dark:text-slate-950 text-xs font-semibold hover:opacity-95 disabled:opacity-50"
                    >
                      {saving ? "Recording…" : "Submit Audited Decision"}
                    </button>
                  </form>
                ) : (
                  <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-800 text-xs text-slate-600 dark:text-slate-400">
                    Read-only view: your active role cannot submit or override claim decisions.
                  </div>
                )}

                <div className="space-y-2 pt-2 border-t border-slate-200 dark:border-slate-800">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Decision &amp; Override History ({decisionEvents.length})
                  </h3>
                  {decisionEvents.length === 0 ? (
                    <p className="text-xs text-slate-500 dark:text-slate-400">No officer decisions recorded yet.</p>
                  ) : (
                    <div className="space-y-2">
                      {decisionEvents.map((ev) => {
                        const p = ev.payload;
                        return (
                          <div key={ev.id} className="p-2.5 rounded-xl bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-800 text-[11px] space-y-1">
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-semibold text-slate-900 dark:text-white">
                                {String(p.new_decision ?? "decision")}
                                {p.is_override ? " (override)" : ""}
                              </span>
                              <span className="text-slate-400">{new Date(ev.created_at).toLocaleString()}</span>
                            </div>
                            <div className="text-slate-600 dark:text-slate-400">
                              {String(p.prior_decision ?? "—")} ({formatINR(Number(p.prior_payable))}) →{" "}
                              {String(p.new_decision ?? "—")} ({formatINR(Number(p.new_payable))})
                            </div>
                            <div className="text-slate-600 dark:text-slate-400">
                              Reason: {String(p.reason ?? "—")}
                            </div>
                            <div className="text-[10px] text-slate-500 dark:text-slate-400">
                              By {ev.actor_id} ({ev.actor_role}) · rule {String(p.rule_version ?? "—")} · policy{" "}
                              {String(p.policy_version ?? "—")}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                <div className="space-y-2 pt-2 border-t border-slate-200 dark:border-slate-800">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Audit Timeline ({audit.length})
                  </h3>
                  <div className="space-y-2">
                    {audit.map((ev) => (
                      <div key={ev.id} className="border-l-2 border-[#0F766E] dark:border-[#14B8A6] pl-3 py-0.5 text-xs">
                        <div className="font-semibold text-slate-900 dark:text-white">{ev.event_type}</div>
                        <div className="text-[11px] text-slate-500 dark:text-slate-400">
                          {ev.actor_id} ({ev.actor_role}) · {new Date(ev.created_at).toLocaleString()}
                        </div>
                        {ev.event_hash && (
                          <div className="font-mono text-[10px] text-slate-400 truncate">
                            hash {ev.event_hash.slice(0, 16)}…
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
