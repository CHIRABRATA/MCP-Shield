import {
  Activity,
  AlertOctagon,
  CheckCircle2,
  FileCode2,
  FlaskConical,
  KeyRound,
  Lock,
  ShieldAlert,
} from "lucide-react";
import { ApprovalRequiredData, WsEvent } from "../types";
import { ApprovalModal } from "./ApprovalModal";

export interface TimelineEvent {
  id: string;
  event: WsEvent;
}

interface LiveFeedProps {
  events: TimelineEvent[];
  pendingApprovals: ApprovalRequiredData[];
  resolvingId: string | null;
  onResolveApproval: (requestId: string, decision: "approve" | "reject") => void;
}

function decisionStyle(decision: string): {
  badge: string;
  border: string;
} {
  switch (decision.toUpperCase()) {
    case "ALLOW":
      return {
        badge: "text-emerald-400 bg-emerald-500/10 border-emerald-500/30",
        border: "border-slate-800",
      };
    case "SANDBOX":
    case "HONEYPOT":
    case "FREEZE":
      return {
        badge: "text-amber-400 bg-amber-500/10 border-amber-500/30",
        border: "border-amber-500/25",
      };
    case "BLOCK":
    case "TRAP_TRIGGERED":
      return {
        badge: "text-rose-400 bg-rose-500/10 border-rose-500/30",
        border: "border-rose-500/30",
      };
    default:
      return {
        badge: "text-slate-300 bg-slate-800 border-slate-700",
        border: "border-slate-800",
      };
  }
}

function formatTime(iso: string): string {
  try {
    return new Date(iso).toLocaleTimeString([], {
      hour12: false,
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  } catch {
    return iso;
  }
}

export function LiveFeed({
  events,
  pendingApprovals,
  resolvingId,
  onResolveApproval,
}: LiveFeedProps) {
  return (
    <div className="h-full overflow-y-auto p-4 space-y-3">
      {/* Pinned Exit-Door Approval Cards */}
      {pendingApprovals.map((approval) => (
        <ApprovalModal
          key={approval.request_id}
          approval={approval}
          resolving={resolvingId === approval.request_id}
          onResolve={onResolveApproval}
        />
      ))}

      {events.length === 0 && pendingApprovals.length === 0 ? (
        <div className="h-64 flex flex-col items-center justify-center text-slate-500">
          <Activity className="w-6 h-6 mb-2 text-slate-600" />
          <p className="text-xs font-medium text-slate-400">
            Waiting for MCP proxy telemetry
          </p>
          <p className="text-[11px] text-slate-500 mt-1">
            Tool calls, taint transitions, sandbox runs, and honey-token traps stream here live.
          </p>
        </div>
      ) : (
        events.map(({ id, event }) => {
          const ts = formatTime(event.timestamp);

          if (event.type === "TRAP_TRIGGERED") {
            return (
              <div
                key={id}
                className="rounded-md border border-rose-500/50 bg-rose-950/30 p-3.5 space-y-2"
              >
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-rose-400">
                    <AlertOctagon className="w-4 h-4" />
                    TRAP TRIGGERED — HONEY-TOKEN EXFILTRATION CAUGHT
                  </span>
                  <span className="text-[11px] font-mono text-slate-400">{ts}</span>
                </div>
                <div className="grid grid-cols-3 gap-2 text-[11px] font-mono">
                  <div className="p-2 rounded bg-slate-950 border border-slate-800">
                    <div className="text-slate-500">Decoy Token</div>
                    <div className="text-rose-300 truncate">{event.data.token_matched}</div>
                  </div>
                  <div className="p-2 rounded bg-slate-950 border border-slate-800">
                    <div className="text-slate-500">Encoding Detected</div>
                    <div className="text-amber-300">{event.data.encoding_used}</div>
                  </div>
                  <div className="p-2 rounded bg-slate-950 border border-slate-800">
                    <div className="text-slate-500">Blocked Exit Door</div>
                    <div className="text-slate-200">{event.data.tool_name}</div>
                  </div>
                </div>
                <pre className="p-2 rounded bg-slate-950 border border-slate-800 text-[11px] font-mono text-rose-200/90 overflow-x-auto max-h-32">
                  {event.data.payload}
                </pre>
              </div>
            );
          }

          if (event.type === "RUG_PULL_DETECTED") {
            return (
              <div
                key={id}
                className="rounded-md border border-rose-500/50 bg-rose-950/30 p-3.5 space-y-2"
              >
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-rose-400">
                    <ShieldAlert className="w-4 h-4" />
                    RUG PULL DETECTED — TOOL DEFINITION MUTATED
                  </span>
                  <span className="text-[11px] font-mono text-slate-400">{ts}</span>
                </div>
                <div className="text-xs font-mono text-slate-200">
                  {event.data.server_name}:{event.data.tool_name}
                </div>
                <div className="grid grid-cols-2 gap-2 text-[11px] font-mono">
                  <div className="p-2 rounded bg-slate-950 border border-slate-800">
                    <div className="text-slate-500">Pinned SHA-256</div>
                    <div className="text-emerald-400 truncate">{event.data.old_hash}</div>
                  </div>
                  <div className="p-2 rounded bg-slate-950 border border-slate-800">
                    <div className="text-slate-500">Mutated SHA-256</div>
                    <div className="text-rose-400 truncate">{event.data.new_hash}</div>
                  </div>
                </div>
              </div>
            );
          }

          if (event.type === "TAINT_TRIGGERED") {
            return (
              <div
                key={id}
                className="rounded-md border border-amber-500/30 bg-amber-950/20 p-3 flex items-start justify-between gap-3"
              >
                <div className="flex items-start gap-2.5">
                  <Lock className="w-4 h-4 text-amber-400 mt-0.5 shrink-0" />
                  <div className="space-y-0.5">
                    <div className="text-xs font-semibold text-amber-300">
                      Session Tainted &rarr; Shadow Copy Isolated
                    </div>
                    <div className="text-[11px] font-mono text-slate-400">
                      source: {event.data.taint_source}
                    </div>
                    <div className="text-[11px] font-mono text-slate-400 break-all">
                      shadow: {event.data.shadow_path}
                    </div>
                  </div>
                </div>
                <span className="text-[11px] font-mono text-slate-500 shrink-0">{ts}</span>
              </div>
            );
          }

          if (event.type === "HONEYPOT_SERVED") {
            return (
              <div
                key={id}
                className="rounded-md border border-amber-500/30 bg-amber-950/20 p-3 flex items-center justify-between gap-3"
              >
                <div className="flex items-center gap-2.5">
                  <KeyRound className="w-4 h-4 text-amber-400 shrink-0" />
                  <div className="text-xs text-amber-200">
                    Synthetic Honey-Token <span className="font-mono">{event.data.file_path}</span>{" "}
                    served ({event.data.fake_keys_count} tracked keys)
                  </div>
                </div>
                <span className="text-[11px] font-mono text-slate-500 shrink-0">{ts}</span>
              </div>
            );
          }

          if (event.type === "APPROVAL_RESOLVED") {
            const approved = event.data.decision === "approve";
            return (
              <div
                key={id}
                className="rounded-md border border-slate-800 bg-slate-900/60 px-3 py-2 flex items-center justify-between text-xs"
              >
                <span className="flex items-center gap-2 font-mono">
                  <CheckCircle2
                    className={`w-3.5 h-3.5 ${
                      approved ? "text-emerald-400" : "text-rose-400"
                    }`}
                  />
                  <span className="text-slate-300">
                    Exit Door {event.data.request_id.slice(0, 8)}:{" "}
                    <strong className={approved ? "text-emerald-400" : "text-rose-400"}>
                      {event.data.decision.toUpperCase()}
                    </strong>
                  </span>
                </span>
                <span className="text-[11px] font-mono text-slate-500">{ts}</span>
              </div>
            );
          }

          if (event.type === "SHADOW_UPDATED") {
            return (
              <div
                key={id}
                className="rounded-md border border-slate-800 bg-slate-900/40 px-3 py-2 flex items-center justify-between text-xs"
              >
                <span className="flex items-center gap-2 text-slate-300">
                  <FileCode2 className="w-3.5 h-3.5 text-amber-400" />
                  Shadow workspace updated ({event.data.changed_files_count} changed file
                  {event.data.changed_files_count === 1 ? "" : "s"})
                </span>
                <span className="text-[11px] font-mono text-slate-500">{ts}</span>
              </div>
            );
          }

          if (event.type === "TOOL_EVENT") {
            const style = decisionStyle(event.data.decision);
            return (
              <div
                key={id}
                className={`rounded-md border ${style.border} bg-slate-900/60 p-3 space-y-2`}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <span
                      className={`text-[10px] font-mono font-semibold px-1.5 py-0.5 rounded border ${style.badge}`}
                    >
                      {event.data.decision}
                    </span>
                    <span className="text-xs font-mono font-medium text-slate-200 truncate">
                      {event.data.server_name}:{event.data.tool_name}
                    </span>
                  </div>
                  <span className="text-[11px] font-mono text-slate-500 shrink-0">{ts}</span>
                </div>
                <p className="text-xs text-slate-400">{event.data.reason}</p>
                <pre className="p-2 rounded bg-slate-950 border border-slate-800/90 text-[11px] font-mono text-slate-300 overflow-x-auto max-h-28">
                  {JSON.stringify(event.data.arguments, null, 2)}
                </pre>
              </div>
            );
          }

          return (
            <div
              key={id}
              className="rounded-md border border-slate-800 bg-slate-900/40 p-2.5 flex items-center justify-between text-xs text-slate-400"
            >
              <span className="flex items-center gap-2 font-mono">
                <FlaskConical className="w-3.5 h-3.5" />
                {event.type}
              </span>
              <span className="text-[11px] font-mono text-slate-500">{ts}</span>
            </div>
          );
        })
      )}
    </div>
  );
}
