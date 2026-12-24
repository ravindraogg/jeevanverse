"use client";

import { useState } from "react";
import {
  FileInput,
  ScanText,
  ShieldAlert,
  Scale,
  UserCheck,
  Server,
} from "lucide-react";

interface NodeSpec {
  id: string;
  label: string;
  detail: string;
  metric: string;
  x: number;
  y: number;
  icon: typeof FileInput;
  tone: string;
}

const EDGES: [string, string][] = [
  ["intake", "ocr"],
  ["ocr", "fraud"],
  ["ocr", "rules"],
  ["fraud", "review"],
  ["rules", "review"],
  ["review", "soap"],
];

interface ClaimGraph3DProps {
  totalClaims: number;
  needsReview: number;
  decided: number;
  fraudCount: number;
  soapStatus: string;
}

export function ClaimGraph3D({
  totalClaims,
  needsReview,
  decided,
  fraudCount,
  soapStatus,
}: ClaimGraph3DProps) {
  const [selectedId, setSelectedId] = useState<string>("rules");
  const [positions, setPositions] = useState<Record<string, { x: number; y: number }>>({
    intake: { x: 80, y: 120 },
    ocr: { x: 250, y: 120 },
    fraud: { x: 430, y: 55 },
    rules: { x: 430, y: 185 },
    review: { x: 615, y: 120 },
    soap: { x: 780, y: 120 },
  });
  const [dragging, setDragging] = useState<string | null>(null);

  const nodes: NodeSpec[] = [
    {
      id: "intake",
      label: "Claim Intake",
      detail: "Multi-file upload & SHA-256 storage",
      metric: `${totalClaims} claims`,
      x: positions.intake.x,
      y: positions.intake.y,
      icon: FileInput,
      tone: "bg-[#0F172A] dark:bg-slate-200 text-white dark:text-slate-950",
    },
    {
      id: "ocr",
      label: "OCR & Pages",
      detail: "Bill, discharge, prescription, ID parsing",
      metric: "5 classes",
      x: positions.ocr.x,
      y: positions.ocr.y,
      icon: ScanText,
      tone: "bg-[#0F766E] dark:bg-[#14B8A6] text-white dark:text-slate-950",
    },
    {
      id: "fraud",
      label: "Fraud Signals",
      detail: "Duplicates, dates, totals, identity",
      metric: `${fraudCount} flags`,
      x: positions.fraud.x,
      y: positions.fraud.y,
      icon: ShieldAlert,
      tone: "bg-amber-600 text-white",
    },
    {
      id: "rules",
      label: "Policy Rules",
      detail: "Deterministic Decimal adjudication",
      metric: "3 plans",
      x: positions.rules.x,
      y: positions.rules.y,
      icon: Scale,
      tone: "bg-[#0F766E] dark:bg-[#14B8A6] text-white dark:text-slate-950",
    },
    {
      id: "review",
      label: "Officer Review",
      detail: "Human oversight & audited overrides",
      metric: `${needsReview} pending`,
      x: positions.review.x,
      y: positions.review.y,
      icon: UserCheck,
      tone: "bg-slate-700 text-white",
    },
    {
      id: "soap",
      label: "SOAP Core",
      detail: `Idempotent delivery (${decided} decided)`,
      metric: soapStatus,
      x: positions.soap.x,
      y: positions.soap.y,
      icon: Server,
      tone: soapStatus === "Connected" ? "bg-[#0F766E] text-white" : "bg-red-600 text-white",
    },
  ];

  const activeNode = nodes.find((n) => n.id === selectedId) ?? nodes[0];

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!dragging) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const nx = Math.max(60, Math.min(820, ((e.clientX - rect.left) / rect.width) * 860));
    const ny = Math.max(40, Math.min(205, ((e.clientY - rect.top) / rect.height) * 240));
    setPositions((prev) => ({ ...prev, [dragging]: { x: nx, y: ny } }));
  };

  return (
    <div className="bg-white dark:bg-[#111827] rounded-2xl border border-slate-200 dark:border-slate-800 p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
            Live Claims Intelligence Graph
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Drag any node to rearrange or click to inspect pipeline stage details.
          </p>
        </div>
        <div className="px-3 py-1 rounded-xl bg-slate-100 dark:bg-slate-800 text-xs font-medium text-slate-700 dark:text-slate-300">
          Selected: <span className="font-semibold text-[#0F766E] dark:text-[#14B8A6]">{activeNode.label}</span> — {activeNode.detail}
        </div>
      </div>

      <div
        className="relative w-full h-[250px] rounded-xl bg-[#F8FAFC] dark:bg-[#0B1120] border border-slate-200 dark:border-slate-800 overflow-hidden touch-none"
        onPointerMove={handlePointerMove}
        onPointerUp={() => setDragging(null)}
        onPointerLeave={() => setDragging(null)}
      >
        {/* Connection Edges */}
        <svg className="absolute inset-0 w-full h-full pointer-events-none" viewBox="0 0 860 240" preserveAspectRatio="none">
          {EDGES.map(([fromId, toId]) => {
            const a = positions[fromId];
            const b = positions[toId];
            const highlighted = selectedId === fromId || selectedId === toId;
            return (
              <line
                key={`${fromId}-${toId}`}
                x1={a.x}
                y1={a.y}
                x2={b.x}
                y2={b.y}
                stroke={highlighted ? "#0F766E" : "#94A3B8"}
                strokeWidth={highlighted ? 2.5 : 1.5}
                className={highlighted ? "graph-edge-animated" : "opacity-50"}
              />
            );
          })}
        </svg>

        {/* Movable Graph Nodes */}
        {nodes.map((node) => {
          const Icon = node.icon;
          const isSelected = selectedId === node.id;
          return (
            <button
              key={node.id}
              type="button"
              onPointerDown={() => {
                setSelectedId(node.id);
                setDragging(node.id);
              }}
              style={{
                left: `${(node.x / 860) * 100}%`,
                top: `${(node.y / 240) * 100}%`,
                transform: "translate(-50%, -50%)",
              }}
              className={`absolute w-32 p-2.5 rounded-xl bg-white dark:bg-[#1E293B] border text-left transition-shadow cursor-grab active:cursor-grabbing ${
                isSelected
                  ? "border-[#0F766E] dark:border-[#14B8A6] shadow-md ring-2 ring-[#0F766E]/20"
                  : "border-slate-200 dark:border-slate-700 hover:shadow-sm"
              }`}
            >
              <div className="flex items-center gap-2">
                <div className={`w-6 h-6 rounded-lg flex items-center justify-center shrink-0 ${node.tone}`}>
                  <Icon className="w-3.5 h-3.5" />
                </div>
                <span className="text-[11px] font-semibold text-slate-900 dark:text-white truncate">
                  {node.label}
                </span>
              </div>
              <div className="mt-1.5 text-[10px] font-medium text-slate-500 dark:text-slate-400">
                {node.metric}
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
