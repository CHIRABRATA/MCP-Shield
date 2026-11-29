import { useState } from "react";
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
      setError("Invalid JSON syntax.");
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
        `Audit failed: ${err instanceof Error ? err.message : "Network error"}`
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
  const factorsCount = [hasUntrusted, hasPrivate, hasEgress].filter(Boolean).length;
  const isCritical = result?.risk_level === "CRITICAL";

  return (
    <div className="h-full overflow-y-auto p-6 space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <h2 className="text-base font-semibold text-zinc-100">Setup audit</h2>
          <p className="text-xs text-zinc-400 max-w-md leading-relaxed">
            Paste your MCP config. The audit looks for the three things that let a hijacked
            agent do real damage, and tells you which server provides each one.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() =>
              setRawJson(JSON.stringify(SAMPLE_VULNERABLE_CONFIG, null, 2))
            }
            className="text-xs text-zinc-300 hover:text-zinc-100 px-2 py-1.5"
          >
            Load sample config
          </button>
          <button
            type="button"
            disabled={loading}
            onClick={runAudit}
            className="px-4 py-2 rounded-lg bg-[#f59e0b] hover:bg-[#fbbf24] text-[#140e06] text-xs font-semibold disabled:opacity-50 transition-colors"
          >
            {loading ? "Auditing..." : "Run audit"}
          </button>
        </div>
      </div>

      {/* Main 2-column grid */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-5 items-start">
        {/* Left: Config JSON editor */}
        <div className="rounded-xl border border-zinc-800/90 bg-[#121215] overflow-hidden">
          <div className="px-4 py-2.5 border-b border-zinc-800/80 flex items-center justify-between text-xs">
            <span className="font-mono text-zinc-200">mcp-config.json</span>
            <span className="text-zinc-500">JSON</span>
          </div>
          <textarea
            rows={14}
            value={rawJson}
            onChange={(e) => setRawJson(e.target.value)}
            className="w-full p-4 text-xs font-mono bg-[#0b0b0d] text-zinc-200 focus:outline-none leading-relaxed"
          />
          {error && (
            <div className="px-4 py-2 border-t border-zinc-800 text-xs font-mono text-rose-400">
              {error}
            </div>
          )}
        </div>

        {/* Right: Venn diagram + factor breakdown */}
        <div className="space-y-4">
          {!result ? (
            <div className="rounded-xl border border-zinc-800/80 bg-[#121215]/50 p-8 text-center text-xs text-zinc-500">
              Click <span className="text-zinc-200 font-medium">Run audit</span> to analyze
              your MCP servers for the Lethal Trifecta.
            </div>
          ) : (
            <>
              <div className="rounded-xl border border-zinc-800/90 bg-[#121215] p-5 space-y-4">
                <div className="flex items-center justify-between text-xs">
                  <span
                    className={`flex items-center gap-2 font-medium ${
                      isCritical
                        ? "text-rose-400"
                        : result.risk_level === "MEDIUM"
                        ? "text-amber-400"
                        : "text-emerald-400"
                    }`}
                  >
                    <span
                      className={`w-1.5 h-1.5 rounded-full ${
                        isCritical
                          ? "bg-rose-400"
                          : result.risk_level === "MEDIUM"
                          ? "bg-amber-400"
                          : "bg-emerald-400"
                      }`}
                    />
                    {isCritical
                      ? "Risky setup"
                      : result.risk_level === "MEDIUM"
                      ? "Partial exposure"
                      : "Low risk"}
                  </span>
                  <span className="text-zinc-500">{factorsCount} of 3 risk factors found</span>
                </div>

                <div>
                  <h3 className="text-sm font-semibold text-zinc-100">
                    {isCritical
                      ? "All three risk factors are present"
                      : `${factorsCount} of 3 risk factors detected`}
                  </h3>
                  <p className="text-xs text-zinc-400 mt-1 leading-relaxed">
                    {result.risky_combos[0] ??
                      "No Lethal Trifecta combination detected across your configured servers."}
                  </p>
                </div>

                {/* 3-Circle Venn Diagram */}
                <svg viewBox="0 0 260 200" className="w-full max-w-[230px] mx-auto">
                  <circle
                    cx="102"
                    cy="76"
                    r="52"
                    fill={hasPrivate ? "rgba(245,158,11,0.06)" : "transparent"}
                    stroke={hasPrivate ? "rgba(245,158,11,0.45)" : "#2c251d"}
                    strokeWidth="1.2"
                  />
                  <circle
                    cx="158"
                    cy="76"
                    r="52"
                    fill={hasUntrusted ? "rgba(245,158,11,0.06)" : "transparent"}
                    stroke={hasUntrusted ? "rgba(245,158,11,0.45)" : "#2c251d"}
                    strokeWidth="1.2"
                  />
                  <circle
                    cx="130"
                    cy="126"
                    r="52"
                    fill={hasEgress ? "rgba(245,158,11,0.06)" : "transparent"}
                    stroke={hasEgress ? "rgba(245,158,11,0.45)" : "#2c251d"}
                    strokeWidth="1.2"
                  />
                  {isCritical && (
                    <circle cx="130" cy="94" r="5.5" fill="#fb7185" />
                  )}
                  <text x="86" y="68" textAnchor="middle" className="fill-zinc-300 text-[9px]">
                    Private
                  </text>
                  <text x="86" y="79" textAnchor="middle" className="fill-zinc-300 text-[9px]">
                    data
                  </text>
                  <text x="174" y="68" textAnchor="middle" className="fill-zinc-300 text-[9px]">
                    Untrusted
                  </text>
                  <text x="174" y="79" textAnchor="middle" className="fill-zinc-300 text-[9px]">
                    input
                  </text>
                  <text x="130" y="152" textAnchor="middle" className="fill-zinc-300 text-[9px]">
                    Can act
                  </text>
                </svg>

                <div className="space-y-3 pt-2 border-t border-zinc-800/80 text-xs">
                  <div className="flex items-start justify-between gap-4">
                    <div>
                      <div className="font-medium text-zinc-200">Private data</div>
                      <div className="text-[11px] text-zinc-500">
                        Can read local project files and secrets.
                      </div>
                    </div>
                    <span className="font-mono text-zinc-300 text-right">
                      {result.legs.private.join(", ") || "none"}
                    </span>
                  </div>

                  <div className="flex items-start justify-between gap-4">
                    <div>
                      <div className="font-medium text-zinc-200">Untrusted input</div>
                      <div className="text-[11px] text-zinc-500">
                        Reads public issues or external content.
                      </div>
                    </div>
                    <span className="font-mono text-zinc-300 text-right">
                      {result.legs.untrusted.join(", ") || "none"}
                    </span>
                  </div>

                  <div className="flex items-start justify-between gap-4">
                    <div>
                      <div className="font-medium text-zinc-200">Can act outside</div>
                      <div className="text-[11px] text-zinc-500">
                        Can run terminal commands or post externally.
                      </div>
                    </div>
                    <span className="font-mono text-zinc-300 text-right">
                      {result.legs.egress.join(", ") || "none"}
                    </span>
                  </div>
                </div>
              </div>

              {/* What to do + Wrapped snippet */}
              <div className="space-y-3">
                <div className="text-xs font-semibold text-zinc-200">What to do</div>
                <div className="divide-y divide-zinc-800/80 border-t border-zinc-800/80 text-xs text-zinc-300">
                  <div className="py-2.5 flex gap-3">
                    <span className="font-mono text-zinc-500">1</span>
                    <span>Start all MCP servers through shield_proxy.py so every call is inspected.</span>
                  </div>
                  <div className="py-2.5 flex gap-3">
                    <span className="font-mono text-zinc-500">2</span>
                    <span>Isolate tainted writes in temp_shadows/ and serve decoy .env secrets.</span>
                  </div>
                </div>

                <div className="rounded-xl border border-zinc-800 bg-[#0b0b0d] overflow-hidden">
                  <div className="px-3.5 py-2 border-b border-zinc-800 flex items-center justify-between text-xs">
                    <span className="font-mono text-zinc-400">shield-wrapped.json</span>
                    <button
                      type="button"
                      onClick={handleCopy}
                      className="text-xs font-mono text-zinc-300 hover:text-white"
                    >
                      {copied ? "Copied" : "Copy"}
                    </button>
                  </div>
                  <pre className="p-3.5 text-[11px] font-mono text-zinc-300 overflow-x-auto max-h-48">
                    {result.wrapped_snippet}
                  </pre>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
