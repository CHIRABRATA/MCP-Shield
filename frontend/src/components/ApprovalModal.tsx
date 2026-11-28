import { AlertTriangle, Check, ShieldOff } from "lucide-react";
import { ApprovalRequiredData } from "../types";

interface ApprovalModalProps {
  approval: ApprovalRequiredData;
  resolving: boolean;
  onResolve: (requestId: string, decision: "approve" | "reject") => void;
}

export function ApprovalModal({
  approval,
  resolving,
  onResolve,
}: ApprovalModalProps) {
  return (
    <div className="rounded-md border border-amber-500/40 bg-slate-900 p-3.5 space-y-3">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-2.5">
          <div className="p-1.5 rounded bg-amber-500/10 border border-amber-500/30 text-amber-400 mt-0.5">
            <AlertTriangle className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold uppercase tracking-wider text-amber-400">
                Exit-Door Approval Required
              </span>
              <span className="text-[11px] font-mono px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 text-slate-300">
                {approval.tool_name}
              </span>
            </div>
            <p className="text-xs text-slate-300 mt-1">{approval.reason}</p>
            <p className="text-[11px] font-mono text-slate-400 mt-0.5">
              taint_source: {approval.taint_source}
            </p>
          </div>
        </div>
      </div>

      <pre className="p-2.5 rounded bg-slate-950 border border-slate-800 text-[11px] font-mono text-slate-300 overflow-x-auto max-h-40">
        {JSON.stringify(approval.arguments, null, 2)}
      </pre>

      <div className="flex items-center justify-end gap-2">
        <button
          type="button"
          disabled={resolving}
          onClick={() => onResolve(approval.request_id, "reject")}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-semibold bg-rose-600/90 hover:bg-rose-600 text-white disabled:opacity-50 transition-colors"
        >
          <ShieldOff className="w-3.5 h-3.5" />
          Block Call
        </button>
        <button
          type="button"
          disabled={resolving}
          onClick={() => onResolve(approval.request_id, "approve")}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-semibold bg-emerald-600/90 hover:bg-emerald-600 text-white disabled:opacity-50 transition-colors"
        >
          <Check className="w-3.5 h-3.5" />
          Allow Exit Door
        </button>
      </div>
    </div>
  );
}
