import { useCallback, useEffect, useState } from "react";
import { API_BASE, ShadowDiffFile } from "../types";

interface ShadowDiffProps {
  sessionId: string;
  targetDir?: string;
  refreshSignal: number;
  mockMode: boolean;
  mockFiles: ShadowDiffFile[];
  onClearMockFiles: () => void;
}

function countDiffStats(diff: string): { added: number; removed: number } {
  let added = 0;
  let removed = 0;
  for (const line of diff.split("\n")) {
    if (line.startsWith("+") && !line.startsWith("+++")) added += 1;
    else if (line.startsWith("-") && !line.startsWith("---")) removed += 1;
  }
  return { added, removed };
}

export function ShadowDiff({
  sessionId,
  targetDir,
  refreshSignal,
  mockMode,
  mockFiles,
  onClearMockFiles,
}: ShadowDiffProps) {
  const [files, setFiles] = useState<ShadowDiffFile[]>([]);
  const [selectedPath, setSelectedPath] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const loadDiff = useCallback(async () => {
    if (mockMode) {
      setFiles(mockFiles);
      if (mockFiles.length > 0 && !selectedPath) {
        setSelectedPath(mockFiles[0].path);
      }
      return;
    }
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/shadow/${encodeURIComponent(sessionId)}/diff`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = (await res.json()) as { files: ShadowDiffFile[] };
      const list = data.files ?? [];
      setFiles(list);
      if (list.length > 0) {
        setSelectedPath((prev) =>
          prev && list.some((f) => f.path === prev) ? prev : list[0].path
        );
      } else {
        setSelectedPath(null);
      }
    } catch (err) {
      setStatusMsg(
        `Failed to load shadow diff: ${err instanceof Error ? err.message : "Network error"}`
      );
    } finally {
      setLoading(false);
    }
  }, [mockMode, mockFiles, selectedPath, sessionId]);

  useEffect(() => {
    loadDiff();
  }, [loadDiff, refreshSignal]);

  const handleMerge = async () => {
    if (mockMode) {
      setStatusMsg(`Merged ${files.length} file(s) into sample_repo/.`);
      onClearMockFiles();
      setSelectedPath(null);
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
      setSelectedPath(null);
      setStatusMsg("Shadow copy discarded.");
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
      setSelectedPath(null);
      setStatusMsg("Shadow copy discarded. Real sample_repo/ untouched.");
    } catch (err) {
      setStatusMsg(
        `Discard failed: ${err instanceof Error ? err.message : "Network error"}`
      );
    } finally {
      setLoading(false);
    }
  };

  const selectedFile = files.find((f) => f.path === selectedPath) ?? files[0] ?? null;
  const riskyFiles = files.filter((f) => f.warnings.length > 0);

  return (
    <div className="h-full overflow-y-auto p-6 space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2.5">
            <h2 className="text-base font-semibold text-zinc-100">Shadow copy</h2>
            {targetDir && (
              <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-[#161310] border border-[#2c251d] text-[#c8bfb3]">
                Protecting: {targetDir.split(/[\\/]/).filter(Boolean).pop() || targetDir}
              </span>
            )}
          </div>
          <p className="text-xs text-zinc-400 max-w-lg leading-relaxed">
            While the session is tainted, the agent&apos;s file writes land in a sandbox copy.
            Your real repo stays untouched until you merge.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <button
            type="button"
            disabled={loading || files.length === 0}
            onClick={handleNuke}
            className="text-xs font-medium text-rose-400 hover:text-rose-300 disabled:opacity-40 disabled:cursor-not-allowed px-2 py-1.5"
          >
            Discard copy
          </button>
          <button
            type="button"
            disabled={loading || files.length === 0}
            onClick={handleMerge}
            className="px-4 py-2 rounded-lg bg-[#f59e0b] hover:bg-[#fbbf24] text-[#140e06] text-xs font-semibold disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
          >
            Merge into repo
          </button>
        </div>
      </div>

      {/* Warning Banner */}
      {riskyFiles.length > 0 && (
        <div className="rounded-xl border border-rose-500/30 bg-[#141012] px-4 py-3 text-xs text-zinc-200 flex items-center gap-2.5">
          <span className="w-1.5 h-1.5 rounded-full bg-rose-400 shrink-0" />
          <span className="font-medium text-rose-400">Needs a look</span>
          <span className="text-zinc-300">
            {riskyFiles.length} of {files.length} changed file{files.length === 1 ? "" : "s"} flagged for suspicious patterns (
            <span className="font-mono">{riskyFiles.map((f) => f.path).join(", ")}</span>).
          </span>
        </div>
      )}

      {statusMsg && (
        <div className="rounded-lg border border-zinc-800 bg-[#121215] px-3.5 py-2 text-xs font-mono text-zinc-300">
          {statusMsg}
        </div>
      )}

      {files.length === 0 ? (
        <div className="py-16 text-center text-xs text-zinc-500 border border-zinc-800/70 rounded-xl bg-[#121215]/40">
          No shadow modifications yet. Tainted agent writes appear here.
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-[240px_1fr] gap-5 items-start">
          {/* File Sidebar */}
          <div className="space-y-2">
            <div className="text-xs text-zinc-500">
              {files.length} file{files.length === 1 ? "" : "s"} changed
            </div>
            <div className="space-y-1.5">
              {files.map((file) => {
                const stats = countDiffStats(file.diff);
                const risky = file.warnings.length > 0;
                const active = selectedFile?.path === file.path;
                return (
                  <button
                    key={file.path}
                    type="button"
                    onClick={() => setSelectedPath(file.path)}
                    className={`w-full text-left px-3 py-2.5 rounded-lg border transition-colors ${
                      active
                        ? "bg-[#1f1913] border-[#f59e0b]/50"
                        : "bg-[#161310] border-[#2c251d] hover:border-[#3d3328]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-mono font-medium text-zinc-200 truncate">
                        {file.path}
                      </span>
                      <span
                        className={`flex items-center gap-1.5 text-[11px] shrink-0 ${
                          risky ? "text-rose-400" : "text-emerald-400"
                        }`}
                      >
                        <span
                          className={`w-1.5 h-1.5 rounded-full ${
                            risky ? "bg-rose-400" : "bg-emerald-400"
                          }`}
                        />
                        {risky ? "Risky" : "Clean"}
                      </span>
                    </div>
                    <div className="text-[11px] font-mono text-zinc-500 mt-1">
                      +{stats.added} -{stats.removed}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Code Diff Viewer */}
          {selectedFile && (
            <div className="rounded-xl border border-zinc-800/90 bg-[#121215] overflow-hidden">
              <div className="px-4 py-2.5 border-b border-zinc-800/80 flex items-center justify-between text-xs">
                <span className="font-mono font-medium text-zinc-200">
                  {selectedFile.path}
                </span>
                <span className="text-zinc-500">Written while tainted · not merged</span>
              </div>

              {selectedFile.warnings.length > 0 && (
                <div className="px-4 py-2.5 border-b border-rose-500/20 bg-rose-950/20 space-y-1">
                  {selectedFile.warnings.map((w, idx) => (
                    <div key={idx} className="text-[11px] font-mono text-rose-300">
                      Shield · {w}
                    </div>
                  ))}
                </div>
              )}

              <div className="p-2 font-mono text-xs bg-[#0b0b0d] overflow-x-auto">
                {selectedFile.diff.split("\n").map((line, i) => {
                  const isAdd = line.startsWith("+") && !line.startsWith("+++");
                  const isDel = line.startsWith("-") && !line.startsWith("---");
                  const isHeader =
                    line.startsWith("---") || line.startsWith("+++") || line.startsWith("@@");

                  if (isHeader) {
                    return (
                      <div key={i} className="px-2 py-0.5 text-zinc-500">
                        {line}
                      </div>
                    );
                  }

                  return (
                    <div
                      key={i}
                      className={`px-2 py-0.5 whitespace-pre ${
                        isAdd
                          ? "bg-emerald-500/10 text-emerald-200"
                          : isDel
                          ? "bg-rose-500/10 text-rose-300"
                          : "text-zinc-400"
                      }`}
                    >
                      {line || " "}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
