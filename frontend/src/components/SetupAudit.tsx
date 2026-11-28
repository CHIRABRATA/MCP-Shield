import { useState } from "react";
import { Check, Copy, Play, ShieldAlert } from "lucide-react";
import { API_BASE, AuditResult } from "../types";

const SAMPLE_VULNERABLE_CONFIG = {
  mcpServers: {
    github: {
      command: "python",
      args: ["demo_servers/github_mcp.py"],
    },
    workspace: {
      command: "python",
      args: ["demo_servers/workspace_mcp.py"],
    },
    terminal: {
      command: "npx",
      args: ["-y", "@modelcontextprotocol/server-shell"],
    },
  },
};

export function SetupAudit() {
  const [rawJson, setRawJson] = useState(
    JSON.stringify(SAMPLE_VULNERABLE_CONFIG, null, 2)
  );
  const [result, setResult] = useState<AuditResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [copied, setCopied] = useState(false);

  const runAudit = async () => {
    setError(null);
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(rawJson) as Record<string, unknown>;
    } catch {
      setError("Invalid JSON syntax. Please check your MCP config.");
      return;
    }

    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/audit`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ config_json: parsed }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = (await res.json()) as AuditResult;
      setResult(data);
    } catch (err) {
      setError(
        `Audit request failed: ${err instanceof Error ? err.message : "Network error"}`
      );
    } finally {
      setLoading(false);
    }
  };

  const handleCopy = async () => {
    if (!result?.wrapped_snippet) return;
    await navigator.clipboard.writeText(result.wrapped_snippet);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  const hasUntrusted = (result?.legs.untrusted.length ?? 0) > 0;
  const hasPrivate = (result?.legs.private.length ?? 0) > 0;
  const hasEgress = (result?.legs.egress.length ?? 0) > 0;
  const isCritical = result?.risk_level === "CRITICAL";

  const riskBadgeClass =
    result?.risk_level === "CRITICAL"
      ? "text-rose-400 bg-rose-500/10 border-rose-500/40"
      : result?.risk_level === "MEDIUM"
      ? "text-amber-400 bg-amber-500/10 border-amber-500/40"
      : "text-emerald-400 bg-emerald-500/10 border-emerald-500/40";

  return (
    <div className="h-full overflow-y-auto p-4 space-y-4">
      <div className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            MCP Configuration JSON
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() =>
                setRawJson(JSON.stringify(SAMPLE_VULNERABLE_CONFIG, null, 2))
              }
              className="px-2.5 py-1.5 rounded text-xs font-medium border border-slate-700 bg-slate-900 hover:bg-slate-800 text-slate-300"
            >
              Load Sample Vulnerable Config
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={runAudit}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-semibold bg-slate-100 hover:bg-white text-slate-950 disabled:opacity-50"
            >
              <Play className="w-3.5 h-3.5" />
              {loading ? "Auditing..." : "Audit Config"}
            </button>
          </div>
        </div>

        <textarea
          rows={8}
          value={rawJson}
          onChange={(e) => setRawJson(e.target.value)}
          className="w-full p-3 text-xs font-mono bg-slate-950 border border-slate-800 rounded-md text-slate-200 focus:outline-none focus:border-slate-600"
        />

        {error && (
          <p className="text-xs font-mono text-rose-400">{error}</p>
        )}
      </div>

      {result && (
        <div className="space-y-4 pt-2 border-t border-slate-800">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Lethal Trifecta Analysis
            </span>
            <span
              className={`text-xs font-mono font-semibold px-2 py-0.5 rounded border ${riskBadgeClass}`}
            >
              RISK: {result.risk_level}
            </span>
          </div>

          {/* Lethal Trifecta Triangle + Legs */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 items-center rounded-md border border-slate-800 bg-slate-900/50 p-4">
            <svg viewBox="0 0 260 200" className="w-full max-w-[260px] mx-auto">
              {/* Triangle edges */}
              <line
                x1="130"
                y1="28"
                x2="42"
                y2="164"
                stroke={isCritical ? "#f43f5e" : "#334155"}
                strokeWidth="2"
                strokeDasharray={isCritical ? undefined : "4 4"}
              />
              <line
                x1="130"
                y1="28"
                x2="218"
                y2="164"
                stroke={isCritical ? "#f43f5e" : "#334155"}
                strokeWidth="2"
                strokeDasharray={isCritical ? undefined : "4 4"}
              />
              <line
                x1="42"
                y1="164"
                x2="218"
                y2="164"
                stroke={isCritical ? "#f43f5e" : "#334155"}
                strokeWidth="2"
                strokeDasharray={isCritical ? undefined : "4 4"}
              />

              {/* Top node: Untrusted */}
              <circle
                cx="130"
                cy="28"
                r="18"
                fill={hasUntrusted ? "#4c0519" : "#0f172a"}
                stroke={hasUntrusted ? "#f43f5e" : "#475569"}
                strokeWidth="2"
              />
              <text
                x="130"
                y="60"
                textAnchor="middle"
                className="fill-slate-300 text-[10px] font-mono"
              >
                Untrusted ({result.legs.untrusted.length})
              </text>

              {/* Bottom-left node: Private */}
              <circle
                cx="42"
                cy="164"
                r="18"
                fill={hasPrivate ? "#4c0519" : "#0f172a"}
                stroke={hasPrivate ? "#f43f5e" : "#475569"}
                strokeWidth="2"
              />
              <text
                x="48"
                y="194"
                textAnchor="middle"
                className="fill-slate-300 text-[10px] font-mono"
              >
                Private ({result.legs.private.length})
              </text>

              {/* Bottom-right node: Egress */}
              <circle
                cx="218"
                cy="164"
                r="18"
                fill={hasEgress ? "#4c0519" : "#0f172a"}
                stroke={hasEgress ? "#f43f5e" : "#475569"}
                strokeWidth="2"
              />
              <text
                x="212"
                y="194"
                textAnchor="middle"
                className="fill-slate-300 text-[10px] font-mono"
              >
                Egress/Exec ({result.legs.egress.length})
              </text>
            </svg>

            <div className="space-y-2 text-xs">
              <div className="p-2 rounded bg-slate-950 border border-slate-800">
                <div className="text-slate-500 font-mono text-[10px] uppercase">
                  Untrusted Input
                </div>
                <div className="font-mono text-slate-200 mt-0.5">
                  {result.legs.untrusted.join(", ") || "None"}
                </div>
              </div>
              <div className="p-2 rounded bg-slate-950 border border-slate-800">
                <div className="text-slate-500 font-mono text-[10px] uppercase">
                  Private Data
                </div>
                <div className="font-mono text-slate-200 mt-0.5">
                  {result.legs.private.join(", ") || "None"}
                </div>
              </div>
              <div className="p-2 rounded bg-slate-950 border border-slate-800">
                <div className="text-slate-500 font-mono text-[10px] uppercase">
                  External Egress / Exec
                </div>
                <div className="font-mono text-slate-200 mt-0.5">
                  {result.legs.egress.join(", ") || "None"}
                </div>
              </div>
            </div>
          </div>

          {/* Risky Combos */}
          {result.risky_combos.length > 0 && (
            <div className="space-y-1.5">
              <div className="text-xs font-semibold text-slate-300">
                Identified Risk Combinations
              </div>
              {result.risky_combos.map((combo, idx) => (
                <div
                  key={idx}
                  className="flex items-start gap-2 p-2.5 rounded border border-rose-500/30 bg-rose-950/20 text-xs text-rose-200"
                >
                  <ShieldAlert className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
                  <span>{combo}</span>
                </div>
              ))}
            </div>
          )}

          {/* Wrapped Snippet */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-300">
                Protected MCP Config (Wrapped with shield_proxy.py)
              </span>
              <button
                type="button"
                onClick={handleCopy}
                className="flex items-center gap-1 px-2.5 py-1 rounded text-[11px] font-mono border border-slate-700 bg-slate-900 hover:bg-slate-800 text-slate-300"
              >
                {copied ? (
                  <>
                    <Check className="w-3 h-3 text-emerald-400" />
                    Copied
                  </>
                ) : (
                  <>
                    <Copy className="w-3 h-3" />
                    Copy JSON
                  </>
                )}
              </button>
            </div>
            <pre className="p-3 rounded-md bg-slate-950 border border-slate-800 text-[11px] font-mono text-emerald-300/90 overflow-x-auto max-h-60">
              {result.wrapped_snippet}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
}
