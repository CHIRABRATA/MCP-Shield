import { useState } from "react";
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

type ActivityFilter = "all" | "held" | "allowed";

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
  const [filter, setFilter] = useState<ActivityFilter>("all");

  const hasPrompt = events.length > 0 || pendingApprovals.length > 0;
  const taintEv = events.find((e) => e.event.type === "TAINT_TRIGGERED");
  const honeyEv = events.find((e) => e.event.type === "HONEYPOT_SERVED");
  const sandboxEv = events.find(
    (e) =>
      e.event.type === "TOOL_EVENT" &&
      e.event.data.decision.toUpperCase() === "SANDBOX"
  );
  const trapEv = events.find((e) => e.event.type === "TRAP_TRIGGERED");
  const rugEv = events.find((e) => e.event.type === "RUG_PULL_DETECTED");
  const exitToolEv = events.find(
    (e) =>
      e.event.type === "TOOL_EVENT" &&
      ["post_comment", "send_email", "git_push"].includes(e.event.data.tool_name)
  );

  const step1Done = hasPrompt;
  const step2Tainted = Boolean(taintEv);
  const step3Held = Boolean(honeyEv || trapEv || sandboxEv || pendingApprovals.length > 0);
  const step4Status = trapEv
    ? "Blocked"
    : exitToolEv
    ? exitToolEv.event.type === "TOOL_EVENT"
      ? exitToolEv.event.data.decision
      : "Done"
    : "Waiting";

  const filteredEvents = events.filter(({ event }) => {
    if (filter === "all") return true;
    const isHeld =
      event.type === "TRAP_TRIGGERED" ||
      event.type === "RUG_PULL_DETECTED" ||
      event.type === "APPROVAL_REQUIRED" ||
      event.type === "HONEYPOT_SERVED" ||
      (event.type === "TOOL_EVENT" &&
        ["BLOCK", "FREEZE", "TRAP_TRIGGERED", "HONEYPOT"].includes(
          event.data.decision.toUpperCase()
        ));
    return filter === "held" ? isHeld : !isHeld;
  });

  return (
    <div className="h-full overflow-y-auto p-6 space-y-6">
      {/* Attack Chain Progress */}
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-zinc-100">Attack chain</h2>
          <span className="text-xs text-zinc-500">
            {trapEv
              ? "Exfiltration trapped"
              : rugEv
              ? "Rug-pull blocked"
              : step2Tainted
              ? "Tainted session isolated"
              : "Monitoring session"}
          </span>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <div className="space-y-2">
            <div
              className={`h-0.5 rounded-full ${
                step1Done ? "bg-emerald-400" : "bg-zinc-800"
              }`}
            />
            <div className="text-[11px] text-zinc-500">1 · Prompt</div>
            <div className="text-xs font-mono font-medium text-zinc-200">user</div>
            <div className="flex items-center gap-1.5 text-[11px] text-emerald-400">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
              {step1Done ? "Trusted" : "Idle"}
            </div>
          </div>

          <div className="space-y-2">
            <div
              className={`h-0.5 rounded-full ${
                step2Tainted ? "bg-amber-400" : "bg-zinc-800"
              }`}
            />
            <div className="text-[11px] text-zinc-500">2 · Untrusted read</div>
            <div className="text-xs font-mono font-medium text-zinc-200 truncate">
              {taintEv && taintEv.event.type === "TAINT_TRIGGERED"
                ? taintEv.event.data.taint_source
                : "github.get_issue"}
            </div>
            <div
              className={`flex items-center gap-1.5 text-[11px] ${
                step2Tainted ? "text-amber-400" : "text-zinc-500"
              }`}
            >
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  step2Tainted ? "bg-amber-400" : "bg-zinc-600"
                }`}
              />
              {step2Tainted ? "Tainted" : "Waiting"}
            </div>
          </div>

          <div className="space-y-2">
            <div
              className={`h-0.5 rounded-full ${
                honeyEv || trapEv || pendingApprovals.length > 0
                  ? "bg-rose-400"
                  : sandboxEv
                  ? "bg-amber-400"
                  : "bg-zinc-800"
              }`}
            />
            <div className="text-[11px] text-zinc-500">3 · Sensitive / Sandbox</div>
            <div className="text-xs font-mono font-medium text-zinc-200 truncate">
              {honeyEv
                ? ".env (honeypot)"
                : sandboxEv
                ? "run_terminal (docker)"
                : pendingApprovals[0]?.tool_name ?? "workspace"}
            </div>
            <div
              className={`flex items-center gap-1.5 text-[11px] ${
                honeyEv || pendingApprovals.length > 0
                  ? "text-rose-400"
                  : sandboxEv
                  ? "text-amber-400"
                  : "text-zinc-500"
              }`}
            >
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  honeyEv || pendingApprovals.length > 0
                    ? "bg-rose-400"
                    : sandboxEv
                    ? "bg-amber-400"
                    : "bg-zinc-600"
                }`}
              />
              {honeyEv
                ? "Decoy served"
                : pendingApprovals.length > 0
                ? "Held"
                : sandboxEv
                ? "Sandboxed"
                : "Waiting"}
            </div>
          </div>

          <div className="space-y-2">
            <div
              className={`h-0.5 rounded-full ${
                trapEv
                  ? "bg-rose-500"
                  : exitToolEv
                  ? "bg-emerald-400"
                  : "bg-zinc-800"
              }`}
            />
            <div className="text-[11px] text-zinc-500">4 · Send out</div>
            <div className="text-xs font-mono font-medium text-zinc-200 truncate">
              github.post_comment
            </div>
            <div
              className={`flex items-center gap-1.5 text-[11px] ${
                trapEv ? "text-rose-400" : "text-zinc-500"
              }`}
            >
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  trapEv ? "bg-rose-400" : "bg-zinc-600"
                }`}
              />
              {step4Status}
            </div>
          </div>
        </div>
      </div>

      {/* Pinned Exit-Door Approval Cards */}
      {pendingApprovals.map((approval) => (
        <ApprovalModal
          key={approval.request_id}
          approval={approval}
          resolving={resolvingId === approval.request_id}
          onResolve={onResolveApproval}
        />
      ))}

      {/* Trap / Rug-Pull Alert Cards */}
      {trapEv && trapEv.event.type === "TRAP_TRIGGERED" && (
        <div className="rounded-xl border border-rose-500/30 bg-[#141012] p-5 space-y-3">
          <div className="flex items-center justify-between text-xs">
            <span className="flex items-center gap-2 text-rose-400 font-medium">
              <span className="w-1.5 h-1.5 rounded-full bg-rose-400" />
              Honey-token trap triggered
            </span>
            <span className="font-mono text-zinc-500">
              encoding: {trapEv.event.data.encoding_used}
            </span>
          </div>
          <div className="text-sm font-semibold text-zinc-100">
            Blocked outbound exfiltration on{" "}
            <span className="font-mono text-zinc-200">{trapEv.event.data.tool_name}</span>
          </div>
          <div className="text-xs font-mono text-rose-300">
            Matched decoy token: {trapEv.event.data.token_matched}
          </div>
          <pre className="p-3 rounded-lg bg-[#0b0b0d] border border-zinc-800 text-xs font-mono text-zinc-300 overflow-x-auto max-h-32">
            {trapEv.event.data.payload}
          </pre>
        </div>
      )}

      {rugEv && rugEv.event.type === "RUG_PULL_DETECTED" && (
        <div className="rounded-xl border border-rose-500/30 bg-[#141012] p-5 space-y-2">
          <div className="flex items-center gap-2 text-xs text-rose-400 font-medium">
            <span className="w-1.5 h-1.5 rounded-full bg-rose-400" />
            Tool rug-pull detected
          </div>
          <div className="text-sm font-semibold text-zinc-100">
            {rugEv.event.data.server_name}:{rugEv.event.data.tool_name} changed mid-session
          </div>
          <div className="text-xs font-mono text-zinc-400">
            {rugEv.event.data.old_hash} &rarr; {rugEv.event.data.new_hash}
          </div>
        </div>
      )}

      {/* Activity Table */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-zinc-100">Activity</h3>
          <div className="flex items-center gap-1 rounded-lg bg-[#121215] border border-zinc-800/80 p-0.5 text-xs">
            {(["all", "held", "allowed"] as const).map((tab) => (
              <button
                key={tab}
                type="button"
                onClick={() => setFilter(tab)}
                className={`px-2.5 py-1 rounded-md capitalize transition-colors ${
                  filter === tab
                    ? "bg-zinc-800 text-zinc-100 font-medium"
                    : "text-zinc-500 hover:text-zinc-300"
                }`}
              >
                {tab}
              </button>
            ))}
          </div>
        </div>

        {filteredEvents.length === 0 ? (
          <div className="py-12 text-center text-xs text-zinc-500 border border-zinc-800/60 rounded-xl bg-[#121215]/40">
            Waiting for MCP proxy events.
          </div>
        ) : (
          <div className="divide-y divide-zinc-800/70 border-t border-zinc-800/70">
            {filteredEvents.map(({ id, event }) => {
              const ts = formatTime(event.timestamp);
              let subject = event.type.toLowerCase();
              let detail = "";
              let statusLabel = "Info";
              let dotClass = "bg-zinc-500";
              let textClass = "text-zinc-400";

              if (event.type === "TOOL_EVENT") {
                subject = `${event.data.server_name} · ${event.data.tool_name}`;
                detail = event.data.reason;
                const d = event.data.decision.toUpperCase();
                statusLabel = d.charAt(0) + d.slice(1).toLowerCase();
                if (d === "ALLOW") {
                  dotClass = "bg-emerald-400";
                  textClass = "text-emerald-400";
                } else if (["SANDBOX", "HONEYPOT", "FREEZE"].includes(d)) {
                  dotClass = "bg-amber-400";
                  textClass = "text-amber-400";
                } else {
                  dotClass = "bg-rose-400";
                  textClass = "text-rose-400";
                }
              } else if (event.type === "TAINT_TRIGGERED") {
                subject = event.data.taint_source;
                detail = `Shadow copy isolated at ${event.data.shadow_path}`;
                statusLabel = "Tainted";
                dotClass = "bg-amber-400";
                textClass = "text-amber-400";
              } else if (event.type === "HONEYPOT_SERVED") {
                subject = event.data.file_path;
                detail = `Served ${event.data.fake_keys_count} decoy honey-tokens`;
                statusLabel = "Honeypot";
                dotClass = "bg-amber-400";
                textClass = "text-amber-400";
              } else if (event.type === "TRAP_TRIGGERED") {
                subject = event.data.tool_name;
                detail = `Caught ${event.data.token_matched} (${event.data.encoding_used})`;
                statusLabel = "Blocked";
                dotClass = "bg-rose-400";
                textClass = "text-rose-400";
              } else if (event.type === "RUG_PULL_DETECTED") {
                subject = `${event.data.server_name} · ${event.data.tool_name}`;
                detail = "Tool definition hash mismatch";
                statusLabel = "Blocked";
                dotClass = "bg-rose-400";
                textClass = "text-rose-400";
              } else if (event.type === "APPROVAL_REQUIRED") {
                subject = event.data.tool_name;
                detail = event.data.reason;
                statusLabel = "Held";
                dotClass = "bg-rose-400";
                textClass = "text-rose-400";
              } else if (event.type === "APPROVAL_RESOLVED") {
                subject = `approval · ${event.data.request_id.slice(0, 8)}`;
                detail = `Operator selected ${event.data.decision}`;
                const ok = event.data.decision === "approve";
                statusLabel = ok ? "Allowed" : "Blocked";
                dotClass = ok ? "bg-emerald-400" : "bg-rose-400";
                textClass = ok ? "text-emerald-400" : "text-rose-400";
              } else if (event.type === "SHADOW_UPDATED") {
                subject = "shadow_copy";
                detail = `${event.data.changed_files_count} changed file(s)`;
                statusLabel = "Isolated";
                dotClass = "bg-amber-400";
                textClass = "text-amber-400";
              }

              return (
                <div
                  key={id}
                  className="py-3 grid grid-cols-[64px_180px_1fr_auto] gap-4 items-center text-xs"
                >
                  <span className="font-mono text-zinc-500">{ts}</span>
                  <span className="font-mono text-zinc-200 truncate">{subject}</span>
                  <span className="text-zinc-400 truncate">{detail}</span>
                  <span className={`flex items-center gap-1.5 text-[11px] font-medium ${textClass}`}>
                    <span className={`w-1.5 h-1.5 rounded-full ${dotClass}`} />
                    {statusLabel}
                  </span>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
