"use client";

import Link from "next/link";

const CHECKLIST = [
  {
    title: "Environment & secrets",
    body: "Configure SECRET_KEY (32+ chars), BOOTSTRAP_USER_PASSWORD, EVAL_API_TOKEN, DATABASE_URL, REDIS_URL, S3/private storage values, explicit CORS_ORIGINS, COOKIE_SECURE=true, USE_LOCAL_QUEUE=false, and SOAP_WSDL_URL/credentials in the hosted secret store.",
  },
  {
    title: "Database migrations",
    body: "Run `alembic upgrade head` against PostgreSQL before starting backend and worker services. Production startup does not auto-create schema and should not proceed without a verified backup.",
  },
  {
    title: "Queue & workers",
    body: "Verify Redis reachability, start Celery worker and SOAP outbox worker with the same image, and confirm /health/ready reports durable queue and storage checks.",
  },
  {
    title: "SOAP Core sandbox smoke test",
    body: "Use official organiser-issued sandbox credentials only. Submit a non-production smoke claim, confirm session establishment, GetClaimStatus reconciliation, and recorded SOAP reference.",
  },
  {
    title: "Evaluation contract",
    body: "Smoke test POST /api/eval/claims statuses queued, processing, ready, failed, including duplicate request conflicts and network=false rejection behavior in the target environment.",
  },
  {
    title: "M7 change request",
    body: "Status BLOCKED until the official unlocked competition change request is available. No guessed requirements are implemented.",
  },
];

export default function PilotAndRolloutPage() {
  return (
    <div className="max-w-4xl space-y-5">
      <div>
        <h1 className="text-xl font-semibold text-slate-900 dark:text-white">Pilot &amp; Rollout Runbook</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Operator checklist for production readiness. Items in this UI are guidance only; verify with live deployment evidence before processing real claims.
        </p>
      </div>
      <div className="space-y-3">
        {CHECKLIST.map((item, i) => (
          <div key={item.title} className="p-4 rounded-2xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 space-y-1.5">
            <div className="text-sm font-semibold text-slate-900 dark:text-white">
              {i + 1}. {item.title}
            </div>
            <p className="text-xs text-slate-600 dark:text-slate-400 leading-relaxed">{item.body}</p>
          </div>
        ))}
      </div>
      <div className="text-xs text-slate-500">
        <Link href="/dashboard" className="font-semibold text-[#0F766E] dark:text-[#14B8A6] hover:underline">Back to dashboard</Link>
      </div>
    </div>
  );
}
