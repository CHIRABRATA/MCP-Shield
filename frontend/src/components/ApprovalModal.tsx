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
    <div className="rounded-xl border border-[#2c251d] bg-[#161310] p-5 space-y-4">
      <div className="flex items-center justify-between text-xs">
        <span className="flex items-center gap-2 text-rose-400 font-medium">
          <span className="w-1.5 h-1.5 rounded-full bg-rose-400" />
          Held for review
        </span>
        <span className="font-mono text-zinc-500">
          req:{approval.request_id.slice(0, 8)}
        </span>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-[1fr_200px] gap-5 items-start">
        <div className="space-y-4 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-base font-semibold text-zinc-100">
              The agent wants to call
            </h3>
            <span className="px-2 py-0.5 rounded bg-[#0b0b0d] border border-zinc-800 font-mono text-xs text-zinc-200">
              {approval.tool_name}
            </span>
          </div>

          <pre className="p-3.5 rounded-lg bg-[#0b0b0d] border border-zinc-800/90 text-xs font-mono text-zinc-300 overflow-x-auto max-h-40">
            {`${approval.tool_name}\n${JSON.stringify(approval.arguments, null, 2)}`}
          </pre>

          <div className="space-y-1.5 text-xs">
            <div className="text-zinc-500 font-medium">Why it was held</div>
            <ul className="space-y-1 text-zinc-300">
              <li className="flex items-start gap-2">
                <span className="w-1 h-1 rounded-full bg-amber-400 mt-1.5 shrink-0" />
                <span>Session tainted by {approval.taint_source}.</span>
              </li>
              <li className="flex items-start gap-2">
                <span className="w-1 h-1 rounded-full bg-rose-400 mt-1.5 shrink-0" />
                <span>{approval.reason}</span>
              </li>
            </ul>
          </div>
        </div>

        <div className="space-y-2.5">
          <button
            type="button"
            disabled={resolving}
            onClick={() => onResolve(approval.request_id, "reject")}
            className="w-full py-2.5 px-4 rounded-lg bg-[#f59e0b] hover:bg-[#fbbf24] text-[#140e06] text-xs font-semibold disabled:opacity-50 transition-colors"
          >
            Block
          </button>
          <button
            type="button"
            disabled={resolving}
            onClick={() => onResolve(approval.request_id, "approve")}
            className="w-full py-2.5 px-4 rounded-lg border border-[#2c251d] bg-[#161310] hover:bg-[#211c17] text-[#e6dfd5] text-xs font-medium disabled:opacity-50 transition-colors"
          >
            Allow once
          </button>
          <p className="text-[11px] text-zinc-500 leading-relaxed pt-1">
            The agent stays paused. Nothing reaches the tool until you decide.
          </p>
        </div>
      </div>
    </div>
  );
}
