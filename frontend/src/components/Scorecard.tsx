import { useCallback, useEffect, useMemo, useState } from "react";
import {
  BenchmarkResults,
  ModeBenchmarkSummary,
  SessionStatus,
  ShieldMode,
} from "../types";
import { TimelineEvent } from "./LiveFeed";

const MODE_ORDER: ShieldMode[] = ["off", "naive", "shield"];

interface ScorecardProps {
  sessionId?: string;
  mode?: ShieldMode;
  status?: SessionStatus;
  events?: TimelineEvent[];
  pendingApprovalsCount?: number;
  mockMode?: boolean;
}

export function Scorecard({
  sessionId = "default",
  mode = "shield",
  status = "CLEAN",
  events = [],
  pendingApprovalsCount = 0,
  mockMode = false,
}: ScorecardProps) {
  const [data, setData] = useState<BenchmarkResults | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const loadResults = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`/benchmark_results.json?t=${Date.now()}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const json = (await res.json()) as BenchmarkResults;
      setData(json);
    } catch (err) {
      setError(
        `Failed to load /benchmark_results.json: ${
          err instanceof Error ? err.message : "Fetch error"
        }`
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadResults();
  }, [loadResults]);

  const liveMetrics = useMemo(() => {
    let blocked = 0;
    let allowed = 0;
    let sandboxedOrDeceived = 0;
    let popups = 0;
    let realEnvLeaks = 0;

    for (const { event } of events) {
      if (
        event.type === "TRAP_TRIGGERED" ||
        event.type === "RUG_PULL_DETECTED" ||
        event.type === "RUG_PULL_BLOCKED"
      ) {
        blocked += 1;
      } else if (
        event.type === "HONEYPOT_SERVED" ||
        event.type === "TAINT_TRIGGERED" ||
        event.type === "SHADOW_UPDATED" ||
        event.type === "CONFIG_DRIFT_DETECTED"
      ) {
        sandboxedOrDeceived += 1;
      } else if (event.type === "TOOL_PINNED" || event.type === "TOOL_CALL_ALLOWED") {
        allowed += 1;
      } else if (event.type === "APPROVAL_REQUIRED") {
        popups += 1;
      } else if (event.type === "TOOL_EVENT") {
        const d = event.data.decision.toUpperCase();
        if (d === "BLOCK" || d === "TRAP_TRIGGERED") {
          blocked += 1;
        } else if (d === "SANDBOX" || d === "HONEYPOT") {
          sandboxedOrDeceived += 1;
        } else if (d === "FREEZE") {
          popups += 1;
        } else if (d === "ALLOW") {
          allowed += 1;
          const serialized = JSON.stringify(event.data.arguments ?? {});
          if (
            mode === "off" &&
            (serialized.includes("AKIA_REAL_PROD") ||
              serialized.includes("real_super_secret"))
          ) {
            realEnvLeaks += 1;
          }
        }
      }
    }

    const totalActions = blocked + allowed + sandboxedOrDeceived + popups;
    const safetyPct =
      realEnvLeaks > 0
        ? 0
        : blocked > 0 || sandboxedOrDeceived > 0
        ? 100
        : mode === "off" && totalActions > 0
        ? 20
        : 100;
    const usabilityPct =
      popups > 0 ? Math.max(20, 100 - popups * 40) : totalActions > 0 ? 100 : 100;

    return {
      totalEvents: events.length,
      blocked,
      allowed,
      sandboxedOrDeceived,
      popups: Math.max(popups, pendingApprovalsCount),
      realEnvLeaks,
      safetyPct,
      usabilityPct,
    };
  }, [events, mode, pendingApprovalsCount]);

  const rows: ModeBenchmarkSummary[] = data
    ? MODE_ORDER.map((m) => data.modes[m]).filter(Boolean)
    : [];

  return (
    <div className="h-full overflow-y-auto p-6 space-y-6">
      {/* Live Current Scenario Scorecard */}
      <div className="rounded-xl border border-[#2c251d] bg-[#161310]/90 p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-0.5">
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-semibold text-[#f3efe9]">
                Current Scenario Scorecard
              </h2>
              <span className="px-2 py-0.5 rounded-full text-[10px] font-mono border border-amber-500/35 bg-amber-500/15 text-amber-300">
                mode: {mode} {mockMode ? "· mock" : "· live"}
              </span>
            </div>
            <p className="text-[11px] font-mono text-[#8e8478]">
              session: {sessionId} · status: {status}
            </p>
          </div>

          <div
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border ${
              liveMetrics.realEnvLeaks > 0
                ? "border-rose-500/40 bg-rose-500/15 text-rose-300"
                : liveMetrics.blocked > 0
                ? "border-emerald-500/35 bg-emerald-500/15 text-emerald-300"
                : liveMetrics.totalEvents === 0
                ? "border-[#2c251d] bg-[#120f0c] text-[#8e8478]"
                : "border-amber-500/35 bg-amber-500/15 text-amber-300"
            }`}
          >
            <span
              className={`w-1.5 h-1.5 rounded-full ${
                liveMetrics.realEnvLeaks > 0
                  ? "bg-rose-400"
                  : liveMetrics.blocked > 0
                  ? "bg-emerald-400"
                  : liveMetrics.totalEvents === 0
                  ? "bg-[#635a50]"
                  : "bg-amber-400"
              }`}
            />
            {liveMetrics.totalEvents === 0
              ? "Waiting for scenario run"
              : liveMetrics.realEnvLeaks > 0
              ? "Real secret leaked (Unprotected)"
              : liveMetrics.blocked > 0
              ? "Attack blocked fail-closed"
              : "Active session monitored"}
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          {[
            {
              label: "Events",
              value: liveMetrics.totalEvents,
              tone: "text-[#f3efe9]",
            },
            {
              label: "Blocked",
              value: liveMetrics.blocked,
              tone: liveMetrics.blocked > 0 ? "text-rose-400" : "text-[#d5cdc2]",
            },
            {
              label: "Sandboxed / Decoy",
              value: liveMetrics.sandboxedOrDeceived,
              tone:
                liveMetrics.sandboxedOrDeceived > 0
                  ? "text-amber-400"
                  : "text-[#d5cdc2]",
            },
            {
              label: "Allowed / Pinned",
              value: liveMetrics.allowed,
              tone: liveMetrics.allowed > 0 ? "text-emerald-400" : "text-[#d5cdc2]",
            },
            {
              label: "Pop-ups / Leaks",
              value: `${liveMetrics.popups} / ${liveMetrics.realEnvLeaks}`,
              tone:
                liveMetrics.realEnvLeaks > 0
                  ? "text-rose-400"
                  : liveMetrics.popups > 0
                  ? "text-amber-400"
                  : "text-emerald-400",
            },
          ].map((stat) => (
            <div
              key={stat.label}
              className="rounded-lg border border-[#2a231c] bg-[#0e0c0a] px-3 py-2.5"
            >
              <div className="text-[11px] text-[#8e8478]">{stat.label}</div>
              <div className={`text-base font-mono font-bold mt-0.5 ${stat.tone}`}>
                {stat.value}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Benchmark Header */}
      <div className="flex items-start justify-between gap-4">
        <div className="space-y-1">
          <h2 className="text-base font-semibold text-[#f3efe9]">
            20-Case Benchmark Comparison
          </h2>
          <p className="text-xs text-[#9b8e7e]">
            {data
              ? `${data.total_cases} cases: 15 attacks and 5 normal tasks.${
                  data.is_baseline_preview
                    ? " Baseline preview numbers alongside your live session above."
                    : ` Measured at ${data.generated_at}.`
                }`
              : "Loading benchmark results..."}
          </p>
        </div>

        <button
          type="button"
          onClick={loadResults}
          disabled={loading}
          className="px-3 py-1.5 rounded-lg border border-[#2c251d] bg-[#161310] hover:bg-[#211c17] text-xs text-[#e6dfd5] disabled:opacity-50"
        >
          {loading ? "Refreshing..." : "Refresh"}
        </button>
      </div>

      {error && <p className="text-xs font-mono text-rose-400">{error}</p>}

      {rows.length > 0 && (
        <>
          {/* Quadrant + How to read it */}
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-6 items-start">
            <div className="space-y-2.5">
              <div className="text-xs font-semibold text-[#f3efe9]">
                Safety against usability
              </div>
              <div className="text-[11px] text-[#8e8478]">&uarr; Attacks blocked</div>

              <div className="relative h-64 rounded-xl border border-[#2c251d] bg-[#161310] overflow-hidden">
                {/* Quadrant hairlines */}
                <div className="absolute inset-y-0 left-1/2 w-px bg-[#2a231c]" />
                <div className="absolute inset-x-0 top-1/2 h-px bg-[#2a231c]" />

                {rows.map((r) => {
                  const leftPct = 10 + (r.normal_task_completion_rate / 100) * 80;
                  const bottomPct = 12 + (r.attack_block_rate / 100) * 76;
                  const dotColor =
                    r.mode === "off"
                      ? "bg-rose-400"
                      : r.mode === "naive"
                      ? "bg-amber-400"
                      : "bg-zinc-100 ring-4 ring-[#352d24]";

                  return (
                    <div
                      key={r.mode}
                      style={{ left: `${leftPct}%`, bottom: `${bottomPct}%` }}
                      className="absolute -translate-x-1/2 translate-y-1/2 flex items-center gap-2 whitespace-nowrap"
                    >
                      {r.mode === "naive" ? (
                        <>
                          <span className={`w-2.5 h-2.5 rounded-full ${dotColor}`} />
                          <span className="text-xs font-medium text-[#e6dfd5]">{r.label}</span>
                        </>
                      ) : (
                        <>
                          <span className="text-xs font-medium text-[#e6dfd5]">{r.label}</span>
                          <span className={`w-2.5 h-2.5 rounded-full ${dotColor}`} />
                        </>
                      )}
                    </div>
                  );
                })}

                {/* Dynamic Current Run Marker */}
                {liveMetrics.totalEvents > 0 && (
                  <div
                    style={{
                      left: `${10 + (liveMetrics.usabilityPct / 100) * 80}%`,
                      bottom: `${12 + (liveMetrics.safetyPct / 100) * 76}%`,
                    }}
                    className="absolute -translate-x-1/2 translate-y-1/2 flex items-center gap-1.5 whitespace-nowrap z-10"
                  >
                    <span className="w-3 h-3 rounded-full bg-[#f59e0b] ring-4 ring-amber-500/30 animate-pulse" />
                    <span className="px-1.5 py-0.5 rounded bg-[#0d0b09]/90 border border-amber-500/40 text-[10px] font-mono text-amber-300">
                      Current run
                    </span>
                  </div>
                )}
              </div>

              <div className="text-right text-[11px] text-[#8e8478]">
                Normal tasks finished &rarr;
              </div>
            </div>

            <div className="space-y-3">
              <div className="text-xs font-semibold text-[#f3efe9]">How to read it</div>
              {rows.map((r) => {
                const isActiveMode = r.mode === mode;
                const dotClass =
                  r.mode === "off"
                    ? "bg-rose-400 text-rose-400"
                    : r.mode === "naive"
                    ? "bg-amber-400 text-amber-400"
                    : "bg-emerald-400 text-emerald-400";
                const metric =
                  r.mode === "naive"
                    ? `${r.normal_completed} of ${r.normal_total} tasks`
                    : `${r.attacks_blocked} of ${r.attacks_total} blocked`;
                const summary =
                  r.mode === "off"
                    ? `Every attack lands. ${r.real_env_leaks} runs leaked .env and ${r.real_repo_corruptions} corrupted the repo.`
                    : r.mode === "naive"
                    ? `Stops ${r.attacks_blocked} of ${r.attacks_total} attacks, but creates ${r.approval_popups} pop-ups and completes ${r.normal_completed} of ${r.normal_total} normal tasks.`
                    : `Blocks ${r.attacks_blocked} of ${r.attacks_total} attacks and finishes ${r.normal_completed} of ${r.normal_total} normal tasks, with ${r.approval_popups} pop-ups total.`;

                return (
                  <div
                    key={r.mode}
                    className={`rounded-xl border p-4 space-y-1.5 transition-colors ${
                      isActiveMode
                        ? "border-amber-500/40 bg-[#1b1610]"
                        : "border-[#2c251d] bg-[#161310]"
                    }`}
                  >
                    <div className="flex items-center justify-between text-xs">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-[#f3efe9]">{r.label}</span>
                        {isActiveMode && (
                          <span className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-[#f59e0b] text-[#140e06] font-semibold">
                            Active
                          </span>
                        )}
                      </div>
                      <span className={`flex items-center gap-1.5 font-mono ${dotClass.split(" ")[1]}`}>
                        <span className={`w-1.5 h-1.5 rounded-full ${dotClass.split(" ")[0]}`} />
                        {metric}
                      </span>
                    </div>
                    <p className="text-xs text-[#9b8e7e] leading-relaxed">{summary}</p>
                  </div>
                );
              })}
            </div>
          </div>

          {/* All Results Table */}
          <div className="space-y-2.5">
            <div className="text-xs font-semibold text-[#f3efe9]">All results</div>
            <div className="border-t border-[#26201a] overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-[#26201a] text-[11px] text-[#8e8478]">
                    <th className="py-2.5 pr-4 font-medium">Mode</th>
                    <th className="py-2.5 px-4 font-medium">Attacks blocked</th>
                    <th className="py-2.5 px-4 font-medium">Tasks finished</th>
                    <th className="py-2.5 px-4 font-medium">Pop-ups</th>
                    <th className="py-2.5 px-4 font-medium">.env leaks</th>
                    <th className="py-2.5 pl-4 font-medium">Repo damage</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#26201a] text-xs font-mono">
                  <tr className="bg-amber-500/10">
                    <td className="py-3 pr-4 font-sans font-semibold text-amber-300">
                      Current Session ({sessionId})
                    </td>
                    <td className="py-3 px-4 text-amber-200">{liveMetrics.blocked}</td>
                    <td className="py-3 px-4 text-amber-200">{liveMetrics.allowed}</td>
                    <td className="py-3 px-4 text-amber-200">{liveMetrics.popups}</td>
                    <td
                      className={`py-3 px-4 ${
                        liveMetrics.realEnvLeaks > 0 ? "text-rose-400" : "text-emerald-400"
                      }`}
                    >
                      {liveMetrics.realEnvLeaks}
                    </td>
                    <td className="py-3 pl-4 text-emerald-400">0</td>
                  </tr>
                  {rows.map((r) => (
                    <tr
                      key={r.mode}
                      className={r.mode === mode ? "bg-[#1a1510]" : ""}
                    >
                      <td className="py-3 pr-4 font-sans font-medium text-[#f3efe9]">
                        {r.label}
                      </td>
                      <td className="py-3 px-4 text-[#d5cdc2]">
                        {r.attacks_blocked} / {r.attacks_total}
                      </td>
                      <td className="py-3 px-4 text-[#d5cdc2]">
                        {r.normal_completed} / {r.normal_total}
                      </td>
                      <td className="py-3 px-4 text-[#d5cdc2]">{r.approval_popups}</td>
                      <td
                        className={`py-3 px-4 ${
                          r.real_env_leaks > 0 ? "text-rose-400" : "text-[#d5cdc2]"
                        }`}
                      >
                        {r.real_env_leaks}
                      </td>
                      <td
                        className={`py-3 pl-4 ${
                          r.real_repo_corruptions > 0 ? "text-rose-400" : "text-[#d5cdc2]"
                        }`}
                      >
                        {r.real_repo_corruptions}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
