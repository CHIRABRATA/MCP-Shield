import { diffLines } from "../lib/diff";

interface LineDiffProps {
  before: string;
  after: string;
  /** Optional caption shown above the diff. */
  label?: string;
  maxHeightClass?: string;
}

/**
 * Shared before/after line diff used by the Live Feed rug-pull alert and the
 * Setup Audit tamper card. Added lines are green, removed lines are red.
 */
export function LineDiff({
  before,
  after,
  label,
  maxHeightClass = "max-h-56",
}: LineDiffProps) {
  const lines = diffLines(before, after);

  return (
    <div className="space-y-1.5">
      {label && (
        <div className="text-[11px] font-medium text-zinc-400">{label}</div>
      )}
      <pre
        className={`p-3 rounded-lg bg-[#0b0b0d] border border-zinc-800 text-[11px] font-mono overflow-auto ${maxHeightClass}`}
      >
        {lines.map((line, index) => {
          const prefix =
            line.type === "add" ? "+ " : line.type === "del" ? "- " : "  ";
          const tone =
            line.type === "add"
              ? "text-emerald-300 bg-emerald-500/10"
              : line.type === "del"
                ? "text-rose-300 bg-rose-500/10"
                : "text-zinc-400";
          return (
            <div key={`${index}-${line.type}`} className={`${tone} whitespace-pre`}>
              {prefix}
              {line.text}
            </div>
          );
        })}
      </pre>
    </div>
  );
}
