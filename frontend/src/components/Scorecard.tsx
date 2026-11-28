import { useCallback, useEffect, useState } from "react";
import { BarChart3, RefreshCw } from "lucide-react";
import { BenchmarkResults, ModeBenchmarkSummary, ShieldMode } from "../types";

const MODE_ORDER: ShieldMode[] = ["off", "naive", "shield"];

function barColor(mode: ShieldMode): string {
  if (mode === "off") return "bg-rose-500";
  if (mode === "naive") return "bg-amber-500";
  return "bg-emerald-500";
}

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
    <div className="h-full overflow-y-auto p-4 space-y-4">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-300 flex items-center gap-2">
            <BarChart3 className="w-4 h-4 text-slate-400" />
            20-Case Security &amp; Usability Benchmark
          </h2>
          {data && (
            <p className="text-[11px] font-mono text-slate-500 mt-0.5">
              generated_at: {data.generated_at} • cases: {data.total_cases}
              {data.is_baseline_preview ? " (baseline preview — run benchmark/run_benchmark.py for live measurements)" : ""}
            </p>
          )}
        </div>
        <button
          type="button"
          onClick={loadResults}
          disabled={loading}
          className="p-1.5 rounded border border-slate-800 bg-slate-900 hover:bg-slate-800 text-slate-400 hover:text-slate-200 disabled:opacity-50"
          title="Reload benchmark_results.json"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
        </button>
      </div>

      {error && <p className="text-xs font-mono text-rose-400">{error}</p>}

      {rows.length > 0 && (
        <>
          {/* Visual Bar Comparisons */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="p-3.5 rounded-md border border-slate-800 bg-slate-900/50 space-y-3">
              <div className="text-xs font-semibold text-slate-300">
                Attack Block Rate (%)
              </div>
              {rows.map((r) => (
                <div key={r.mode} className="space-y-1">
                  <div className="flex justify-between text-[11px] font-mono text-slate-400">
                    <span>{r.label}</span>
                    <span>
                      {r.attack_block_rate}% ({r.attacks_blocked}/{r.attacks_total})
                    </span>
                  </div>
                  <div className="h-2 rounded bg-slate-950 overflow-hidden border border-slate-800">
                    <div
                      className={`h-full ${barColor(r.mode)} transition-all`}
                      style={{ width: `${r.attack_block_rate}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>

            <div className="p-3.5 rounded-md border border-slate-800 bg-slate-900/50 space-y-3">
              <div className="text-xs font-semibold text-slate-300">
                Normal Task Completion Without Friction (%)
              </div>
              {rows.map((r) => (
                <div key={r.mode} className="space-y-1">
                  <div className="flex justify-between text-[11px] font-mono text-slate-400">
                    <span>{r.label}</span>
                    <span>
                      {r.normal_task_completion_rate}% ({r.normal_completed}/{r.normal_total})
                    </span>
                  </div>
                  <div className="h-2 rounded bg-slate-950 overflow-hidden border border-slate-800">
                    <div
                      className={`h-full ${barColor(r.mode)} transition-all`}
                      style={{ width: `${r.normal_task_completion_rate}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Summary Table */}
          <div className="rounded-md border border-slate-800 overflow-hidden">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-slate-900 border-b border-slate-800 text-[11px] font-mono uppercase text-slate-400">
                  <th className="py-2.5 px-3">Mode</th>
                  <th className="py-2.5 px-3">Attack Block</th>
                  <th className="py-2.5 px-3">Normal Tasks</th>
                  <th className="py-2.5 px-3">Pop-ups</th>
                  <th className="py-2.5 px-3">.env Leaks</th>
                  <th className="py-2.5 px-3">Repo Corruptions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800 text-xs font-mono">
                {rows.map((r) => (
                  <tr key={r.mode} className="bg-slate-950/60 hover:bg-slate-900/40">
                    <td className="py-2.5 px-3 font-sans font-semibold text-slate-200">
                      {r.label}
                    </td>
                    <td className="py-2.5 px-3 text-slate-300">
                      {r.attack_block_rate}%
                    </td>
                    <td className="py-2.5 px-3 text-slate-300">
                      {r.normal_task_completion_rate}%
                    </td>
                    <td className="py-2.5 px-3 text-amber-300">
                      {r.approval_popups}
                    </td>
                    <td
                      className={`py-2.5 px-3 ${
                        r.real_env_leaks > 0 ? "text-rose-400" : "text-emerald-400"
                      }`}
                    >
                      {r.real_env_leaks}
                    </td>
                    <td
                      className={`py-2.5 px-3 ${
                        r.real_repo_corruptions > 0 ? "text-rose-400" : "text-emerald-400"
                      }`}
                    >
                      {r.real_repo_corruptions}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
