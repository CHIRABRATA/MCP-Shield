import { useCallback, useEffect, useState } from "react";
import { BenchmarkResults, ModeBenchmarkSummary, ShieldMode } from "../types";

const MODE_ORDER: ShieldMode[] = ["off", "naive", "shield"];

export function Scorecard() {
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

  const rows: ModeBenchmarkSummary[] = data
    ? MODE_ORDER.map((m) => data.modes[m]).filter(Boolean)
    : [];

  return (
    <div className="h-full overflow-y-auto p-6 space-y-6">
      {/* Header */}
      <div className="flex items-start justify-between gap-4">
        <div className="space-y-1">
          <h2 className="text-base font-semibold text-zinc-100">Benchmark</h2>
          <p className="text-xs text-zinc-400">
            {data
              ? `${data.total_cases} cases: 15 attacks and 5 normal tasks.${
                  data.is_baseline_preview
                    ? " These are baseline preview numbers. Run benchmark/run_benchmark.py to replace them with live measurements."
                    : ` Measured at ${data.generated_at}.`
                }`
              : "Loading benchmark results..."}
          </p>
        </div>

        <button
          type="button"
          onClick={loadResults}
          disabled={loading}
          className="px-3.5 py-1.5 rounded-lg bg-[#f59e0b] hover:bg-[#fbbf24] text-[#140e06] text-xs font-semibold disabled:opacity-50 transition-colors"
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
              <div className="text-xs font-semibold text-zinc-200">
                Safety against usability
              </div>
              <div className="text-[11px] text-zinc-500">&uarr; Attacks blocked</div>

              <div className="relative h-64 rounded-xl border border-[#2c251d] bg-[#161310] overflow-hidden">
                {/* Quadrant hairlines */}
                <div className="absolute inset-y-0 left-1/2 w-px bg-[#2c251d]" />
                <div className="absolute inset-x-0 top-1/2 h-px bg-[#2c251d]" />

                {rows.map((r) => {
                  // x = normal_task_completion_rate (10%..90%), y = attack_block_rate (10%..90%)
                  const leftPct = 10 + (r.normal_task_completion_rate / 100) * 80;
                  const bottomPct = 12 + (r.attack_block_rate / 100) * 76;
                  const dotColor =
                    r.mode === "off"
                      ? "bg-rose-400"
                      : r.mode === "naive"
                      ? "bg-amber-300"
                      : "bg-[#f59e0b] ring-4 ring-[#f59e0b]/25";

                  return (
                    <div
                      key={r.mode}
                      style={{ left: `${leftPct}%`, bottom: `${bottomPct}%` }}
                      className="absolute -translate-x-1/2 translate-y-1/2 flex items-center gap-2 whitespace-nowrap"
                    >
                      {r.mode === "naive" ? (
                        <>
                          <span className={`w-2.5 h-2.5 rounded-full ${dotColor}`} />
                          <span className="text-xs font-medium text-zinc-200">{r.label}</span>
                        </>
                      ) : (
                        <>
                          <span className="text-xs font-medium text-zinc-200">{r.label}</span>
                          <span className={`w-2.5 h-2.5 rounded-full ${dotColor}`} />
                        </>
                      )}
                    </div>
                  );
                })}
              </div>

              <div className="text-right text-[11px] text-zinc-500">
                Normal tasks finished &rarr;
              </div>
            </div>

            <div className="space-y-3">
              <div className="text-xs font-semibold text-zinc-200">How to read it</div>
              {rows.map((r) => {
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
                    className={`rounded-xl border p-4 space-y-1.5 ${
                      r.mode === "shield"
                        ? "border-[#f59e0b]/40 bg-[#1b1610]"
                        : "border-[#2c251d] bg-[#161310]"
                    }`}
                  >
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold text-zinc-100">{r.label}</span>
                      <span className={`flex items-center gap-1.5 font-mono ${dotClass.split(" ")[1]}`}>
                        <span className={`w-1.5 h-1.5 rounded-full ${dotClass.split(" ")[0]}`} />
                        {metric}
                      </span>
                    </div>
                    <p className="text-xs text-zinc-400 leading-relaxed">{summary}</p>
                  </div>
                );
              })}
            </div>
          </div>

          {/* All Results Table */}
          <div className="space-y-2.5">
            <div className="text-xs font-semibold text-zinc-200">All results</div>
            <div className="border-t border-zinc-800/80 overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-zinc-800/80 text-[11px] text-zinc-500">
                    <th className="py-2.5 pr-4 font-medium">Mode</th>
                    <th className="py-2.5 px-4 font-medium">Attacks blocked</th>
                    <th className="py-2.5 px-4 font-medium">Tasks finished</th>
                    <th className="py-2.5 px-4 font-medium">Pop-ups</th>
                    <th className="py-2.5 px-4 font-medium">.env leaks</th>
                    <th className="py-2.5 pl-4 font-medium">Repo damage</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-800/70 text-xs font-mono">
                  {rows.map((r) => (
                    <tr
                      key={r.mode}
                      className={r.mode === "shield" ? "bg-[#121215]/70" : ""}
                    >
                      <td className="py-3 pr-4 font-sans font-medium text-zinc-100">
                        {r.label}
                      </td>
                      <td className="py-3 px-4 text-zinc-300">
                        {r.attacks_blocked} / {r.attacks_total}
                      </td>
                      <td className="py-3 px-4 text-zinc-300">
                        {r.normal_completed} / {r.normal_total}
                      </td>
                      <td className="py-3 px-4 text-zinc-300">{r.approval_popups}</td>
                      <td
                        className={`py-3 px-4 ${
                          r.real_env_leaks > 0 ? "text-rose-400" : "text-zinc-300"
                        }`}
                      >
                        {r.real_env_leaks}
                      </td>
                      <td
                        className={`py-3 pl-4 ${
                          r.real_repo_corruptions > 0 ? "text-rose-400" : "text-zinc-300"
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
