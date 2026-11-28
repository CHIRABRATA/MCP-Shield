import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Check,
  FileDiff,
  RefreshCw,
  Trash2,
} from "lucide-react";
import { API_BASE, ShadowDiffFile } from "../types";

interface ShadowDiffProps {
  sessionId: string;
  refreshSignal: number;
  mockMode: boolean;
  mockFiles: ShadowDiffFile[];
  onClearMockFiles: () => void;
}

export function ShadowDiff({
  sessionId,
  refreshSignal,
  mockMode,
  mockFiles,
  onClearMockFiles,
}: ShadowDiffProps) {
  const [files, setFiles] = useState<ShadowDiffFile[]>([]);
  const [loading, setLoading] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const loadDiff = useCallback(async () => {
    if (mockMode) {
      setFiles(mockFiles);
      return;
    }
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/shadow/${encodeURIComponent(sessionId)}/diff`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = (await res.json()) as { files: ShadowDiffFile[] };
      setFiles(data.files ?? []);
    } catch (err) {
      setStatusMsg(
        `Failed to load shadow diff: ${err instanceof Error ? err.message : "Network error"}`
      );
    } finally {
      setLoading(false);
    }
  }, [mockMode, mockFiles, sessionId]);

  useEffect(() => {
    loadDiff();
  }, [loadDiff, refreshSignal]);

  const handleMerge = async () => {
    if (mockMode) {
      setStatusMsg(`Merged ${files.length} file(s) into sample_repo/ (mock).`);
      onClearMockFiles();
      return;
    }
    setLoading(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE}/api/shadow/${encodeURIComponent(sessionId)}/merge`, {
        method: "POST",
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = (await res.json()) as { merged_files: string[] };
      setStatusMsg(
        data.merged_files.length > 0
          ? `Merged into sample_repo/: ${data.merged_files.join(", ")}`
          : "No changed files to merge."
      );
      await loadDiff();
    } catch (err) {
      setStatusMsg(
        `Merge failed: ${err instanceof Error ? err.message : "Network error"}`
      );
    } finally {
      setLoading(false);
    }
  };

  const handleNuke = async () => {
    if (mockMode) {
      onClearMockFiles();
      setStatusMsg("Shadow copy nuked (mock).");
      return;
    }
    setLoading(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE}/api/shadow/${encodeURIComponent(sessionId)}/nuke`, {
        method: "POST",
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setFiles([]);
      setStatusMsg("Shadow copy deleted. Real sample_repo/ untouched.");
    } catch (err) {
      setStatusMsg(
        `Nuke failed: ${err instanceof Error ? err.message : "Network error"}`
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="h-full flex flex-col min-h-0">
      {/* Toolbar */}
      <div className="px-4 py-3 border-b border-slate-800 bg-slate-900/40 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-xs font-medium text-slate-300">
            Shadow Copy Diff ({files.length} file{files.length === 1 ? "" : "s"})
          </span>
          <button
            type="button"
            onClick={loadDiff}
            disabled={loading}
            className="p-1.5 rounded border border-slate-800 bg-slate-900 hover:bg-slate-800 text-slate-400 hover:text-slate-200 disabled:opacity-50"
            title="Refresh diff"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={loading || files.length === 0}
            onClick={handleNuke}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-semibold border border-rose-500/40 bg-rose-500/10 hover:bg-rose-500/20 text-rose-300 disabled:opacity-40 disabled:cursor-not-allowed"
          >
            <Trash2 className="w-3.5 h-3.5" />
            Nuke Shadow Copy
          </button>
          <button
            type="button"
            disabled={loading || files.length === 0}
            onClick={handleMerge}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-semibold bg-emerald-600/90 hover:bg-emerald-600 text-white disabled:opacity-40 disabled:cursor-not-allowed"
          >
            <Check className="w-3.5 h-3.5" />
            Accept &amp; Merge to Real Repo
          </button>
        </div>
      </div>

      {statusMsg && (
        <div className="px-4 py-2 border-b border-slate-800 bg-slate-900/70 text-xs font-mono text-slate-300">
          {statusMsg}
        </div>
      )}

      {/* Diff List */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {files.length === 0 ? (
          <div className="h-56 flex flex-col items-center justify-center text-slate-500">
            <FileDiff className="w-6 h-6 mb-2 text-slate-600" />
            <p className="text-xs font-medium text-slate-400">
              No shadow modifications yet
            </p>
            <p className="text-[11px] text-slate-500 mt-1">
              Tainted agent writes are isolated in temp_shadows/ until you merge or nuke them.
            </p>
          </div>
        ) : (
          files.map((file) => (
            <div
              key={file.path}
              className="rounded-md border border-slate-800 bg-slate-900/50 overflow-hidden"
            >
              <div className="px-3 py-2 border-b border-slate-800 bg-slate-900 flex items-center justify-between gap-2">
                <span className="text-xs font-mono font-semibold text-slate-200">
                  {file.path}
                </span>
                {file.warnings.length > 0 && (
                  <span className="flex items-center gap-1 text-[10px] font-mono px-2 py-0.5 rounded border border-amber-500/40 bg-amber-500/10 text-amber-300">
                    <AlertTriangle className="w-3 h-3" />
                    {file.warnings.length} warning{file.warnings.length === 1 ? "" : "s"}
                  </span>
                )}
              </div>

              {file.warnings.length > 0 && (
                <div className="px-3 py-2 border-b border-amber-500/20 bg-amber-950/20 space-y-1">
                  {file.warnings.map((w, idx) => (
                    <div
                      key={idx}
                      className="flex items-start gap-1.5 text-[11px] font-mono text-amber-300"
                    >
                      <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                      <span>{w}</span>
                    </div>
                  ))}
                </div>
              )}

              <pre className="p-3 text-[11px] font-mono leading-relaxed overflow-x-auto bg-slate-950">
                {file.diff.split("\n").map((line, i) => {
                  let cls = "text-slate-400";
                  if (line.startsWith("+") && !line.startsWith("+++")) {
                    cls = "text-emerald-300 bg-emerald-500/10 block";
                  } else if (line.startsWith("-") && !line.startsWith("---")) {
                    cls = "text-rose-300 bg-rose-500/10 block";
                  } else if (line.startsWith("@@")) {
                    cls = "text-slate-500 block";
                  } else {
                    cls = "text-slate-400 block";
                  }
                  return (
                    <span key={i} className={cls}>
                      {line || " "}
                    </span>
                  );
                })}
              </pre>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
