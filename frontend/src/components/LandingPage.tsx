import { useState } from "react";
import {
  ArrowRight,
  BookOpen,
  Check,
  Copy,
  FileCode2,
  Lock,
  ShieldAlert,
  Terminal,
  Zap,
} from "lucide-react";
import { RightTab } from "../types";
import { PlexusBackground } from "./PlexusBackground";

interface LandingPageProps {
  onOpenConsole: (tab?: RightTab) => void;
}

interface CliCommandDoc {
  cmd: string;
  summary: string;
  flags: string;
  example: string;
}

const CLI_COMMANDS: CliCommandDoc[] = [
  {
    cmd: "mcp-shield init",
    summary: "Idempotently initialize OS config, data, logs, backups directories, and SQLite DB.",
    flags: "--dry-run",
    example: "mcp-shield init --dry-run",
  },
  {
    cmd: "mcp-shield connect antigravity",
    summary: "Detect ~/.gemini/config/mcp_config.json or .agents/mcp_config.json, backup, and wrap selected servers.",
    flags: "--scope [auto|workspace|global] --server <name> --dry-run --verify",
    example: "mcp-shield connect antigravity --scope workspace --verify",
  },
  {
    cmd: "mcp-shield connect vscode",
    summary: "Wrap stdio MCP servers in .vscode/mcp.json or VS Code user mcp.json without touching unrelated entries.",
    flags: "--scope [auto|workspace|global] --server <name> --dry-run --verify",
    example: "mcp-shield connect vscode --scope workspace",
  },
  {
    cmd: "mcp-shield disconnect <client>",
    summary: "Safely unwrap MCP-Shield entries or restore the latest timestamped backup.",
    flags: "antigravity | vscode  --restore-backup --dry-run",
    example: "mcp-shield disconnect antigravity --restore-backup",
  },
  {
    cmd: "mcp-shield proxy",
    summary: "Run the fail-closed JSON-RPC 2.0 stdio reverse proxy in front of any MCP server.",
    flags: "--server-name <name> [--session-id <id>] [--cwd <dir>] [--fail-open] -- <cmd...>",
    example: "mcp-shield proxy --server-name github -- npx -y @modelcontextprotocol/server-github",
  },
  {
    cmd: "mcp-shield status",
    summary: "Display resolved OS config/data/log/DB paths and detected Antigravity & VS Code configurations.",
    flags: "(no flags)",
    example: "mcp-shield status",
  },
  {
    cmd: "mcp-shield doctor",
    summary: "Verify Python >=3.11, writable directories, policy.json, SQLite DB, Docker/fallback sandbox, and server health.",
    flags: "(no flags)",
    example: "mcp-shield doctor",
  },
  {
    cmd: "mcp-start",
    summary: "Launch the FastAPI control server and live React security console on localhost:8000.",
    flags: "--project-dir <path> --host 127.0.0.1 --port 8000 --no-browser",
    example: "mcp-start --project-dir . --port 8000",
  },
];

const PACKAGE_EXTRAS = [
  {
    name: "Core Runtime",
    install: "pip install mcp-shield",
    desc: "CLI, fail-closed stdio proxy, policy engine, shadow isolation, honey-token deception, and client adapters.",
  },
  {
    name: "Dashboard & Server",
    install: 'pip install "mcp-shield[dashboard]"',
    desc: "Includes FastAPI, Uvicorn, WebSockets, and the bundled production web console (no Node.js required).",
  },
  {
    name: "Autonomous Agent",
    install: 'pip install "mcp-shield[agent]"',
    desc: "Adds OpenAI-compatible SDK & python-dotenv for running the built-in red-team/demo agent loop.",
  },
];

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // Ignore clipboard errors in restricted contexts
    }
  };

  return (
    <button
      type="button"
      onClick={handleCopy}
      className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-[#32291f] bg-[#16120e] hover:bg-[#221c15] text-[11px] text-[#c9bfb2] transition-colors shrink-0"
      title="Copy command"
    >
      {copied ? (
        <>
          <Check className="w-3 h-3 text-emerald-400" />
          <span className="text-emerald-400">Copied</span>
        </>
      ) : (
        <>
          <Copy className="w-3 h-3" />
          <span>Copy</span>
        </>
      )}
    </button>
  );
}

export function LandingPage({ onOpenConsole }: LandingPageProps) {
  const [activeDocTab, setActiveDocTab] = useState<"cli" | "package" | "adapters">("cli");

  return (
    <div className="relative min-h-screen bg-[#060504] text-[#f3efe9] overflow-x-hidden">
      <PlexusBackground />

      {/* Top Navigation */}
      <header className="sticky top-0 z-30 border-b border-[#2b2218]/80 bg-[#080705]/80 backdrop-blur-md">
        <div className="max-w-6xl mx-auto px-6 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="relative w-9 h-9 rounded-lg overflow-hidden border border-amber-500/40 shadow-[0_0_18px_rgba(245,158,11,0.28)] bg-[#0b0c10]">
              <img
                src="/mcp-shield-logo.jpg"
                alt="MCP-Shield logo"
                className="w-full h-full object-cover"
              />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-sm font-bold tracking-tight text-[#f8f4ee]">
                  MCP-Shield
                </span>
                <span className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-amber-500/15 text-amber-400 border border-amber-500/30">
                  v0.1.0
                </span>
              </div>
              <p className="text-[11px] text-[#9b8e7e] hidden sm:block">
                Runtime Security Gateway for Model Context Protocol
              </p>
            </div>
          </div>

          <nav className="flex items-center gap-5 text-xs">
            <a
              href="#architecture"
              className="hidden md:inline text-[#b7aa99] hover:text-amber-400 transition-colors"
            >
              Architecture
            </a>
            <a
              href="#antigravity-flow"
              className="hidden md:inline text-[#b7aa99] hover:text-amber-400 transition-colors"
            >
              Antigravity Flow
            </a>
            <a
              href="#docs"
              className="hidden md:inline text-[#b7aa99] hover:text-amber-400 transition-colors"
            >
              Package &amp; CLI Docs
            </a>
            <button
              type="button"
              onClick={() => onOpenConsole("scorecard")}
              className="hidden sm:inline text-[#b7aa99] hover:text-[#f8f4ee] transition-colors"
            >
              Scorecard
            </button>
            <button
              type="button"
              onClick={() => onOpenConsole("feed")}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#f59e0b] hover:bg-[#fbbf24] text-[#140e06] font-semibold transition-colors shadow-[0_0_20px_rgba(245,158,11,0.25)]"
            >
              <span>Open Console</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </nav>
        </div>
      </header>

      <main className="relative z-10">
        {/* Hero Section */}
        <section className="max-w-6xl mx-auto px-6 pt-16 pb-14 md:pt-24 md:pb-20">
          <div className="grid grid-cols-1 lg:grid-cols-[1.25fr_0.75fr] gap-12 items-center">
            <div className="space-y-6">
              <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full border border-amber-500/30 bg-[#16110b]/90 text-xs text-amber-300">
                <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse" />
                <span>Fail-Closed Stdio Proxy · Shadow Isolation · Honey-Token Traps</span>
              </div>

              <h1 className="text-4xl sm:text-5xl font-bold tracking-tight text-[#faf6f0] leading-[1.12]">
                Stop the{" "}
                <span className="text-transparent bg-clip-text bg-gradient-to-r from-amber-300 via-amber-500 to-orange-400">
                  Lethal Trifecta
                </span>{" "}
                Before It Exfiltrates.
              </h1>

              <p className="text-sm sm:text-base text-[#b9ab99] max-w-2xl leading-relaxed">
                MCP-Shield sits transparently between AI coding agents and MCP servers over stdio.
                When an agent reads untrusted input, writes redirect to an isolated shadow copy,
                sensitive reads return per-session decoy honey-tokens, and obfuscated exfiltration
                is blocked before leaving the exit door.
              </p>

              <div className="flex flex-wrap items-center gap-3 pt-1">
                <button
                  type="button"
                  onClick={() => onOpenConsole("feed")}
                  className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-[#f59e0b] hover:bg-[#fbbf24] text-[#140e06] text-xs font-semibold transition-colors shadow-[0_0_24px_rgba(245,158,11,0.3)]"
                >
                  <Zap className="w-4 h-4" />
                  <span>Launch Live Security Console</span>
                </button>
                <a
                  href="#docs"
                  className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg border border-[#362c21] bg-[#120f0b]/90 hover:bg-[#1c1610] text-[#f3efe9] text-xs font-medium transition-colors"
                >
                  <BookOpen className="w-4 h-4 text-amber-400" />
                  <span>Explore Package &amp; CLI Docs</span>
                </a>
              </div>

              {/* Quick-start command bar */}
              <div className="rounded-xl border border-[#2f251b] bg-[#0e0b08]/95 p-3.5 max-w-xl space-y-2 backdrop-blur-sm">
                <div className="flex items-center justify-between text-[11px] text-[#8e8273]">
                  <span className="font-mono">Quick start</span>
                  <span>Python &gt;=3.11 · Windows / macOS / Linux</span>
                </div>
                <div className="flex items-center justify-between gap-3 font-mono text-xs text-amber-300 bg-[#070604] border border-[#241c14] rounded-lg px-3 py-2 overflow-x-auto">
                  <span className="whitespace-nowrap">
                    pip install mcp-shield &amp;&amp; mcp-shield init &amp;&amp; mcp-shield connect antigravity
                  </span>
                  <CopyButton text="pip install mcp-shield && mcp-shield init && mcp-shield connect antigravity" />
                </div>
              </div>
            </div>

            {/* Hero Logo Card */}
            <div className="flex justify-center">
              <div className="relative p-6 rounded-2xl border border-amber-500/25 bg-[#0e0c0a]/85 backdrop-blur-md shadow-[0_0_60px_rgba(245,158,11,0.16)] max-w-xs w-full">
                <div className="absolute -inset-px rounded-2xl bg-gradient-to-b from-amber-500/20 via-transparent to-blue-600/20 pointer-events-none" />
                <div className="relative space-y-4 text-center">
                  <div className="mx-auto w-44 h-44 rounded-2xl overflow-hidden border border-amber-500/35 bg-[#0b0d13] shadow-[0_0_32px_rgba(29,78,216,0.28)]">
                    <img
                      src="/mcp-shield-logo.jpg"
                      alt="MCP-Shield Phoenix Emblem"
                      className="w-full h-full object-cover"
                    />
                  </div>
                  <div className="space-y-1">
                    <div className="text-sm font-semibold text-[#faf6f0]">
                      Zero-Popup Runtime Protection
                    </div>
                    <p className="text-xs text-[#9b8e7e] leading-relaxed">
                      Blue-team isolation meets active deception. Protect Antigravity &amp; VS Code
                      MCP servers in one command.
                    </p>
                  </div>
                  <div className="grid grid-cols-3 gap-2 pt-1 text-[11px] font-mono">
                    <div className="rounded-lg border border-[#2b2218] bg-[#14100c] py-2">
                      <div className="text-amber-400 font-bold">100%</div>
                      <div className="text-[#8b7e6f]">Fail-Closed</div>
                    </div>
                    <div className="rounded-lg border border-[#2b2218] bg-[#14100c] py-2">
                      <div className="text-blue-400 font-bold">SHA-256</div>
                      <div className="text-[#8b7e6f]">Pinning</div>
                    </div>
                    <div className="rounded-lg border border-[#2b2218] bg-[#14100c] py-2">
                      <div className="text-emerald-400 font-bold">4-Enc</div>
                      <div className="text-[#8b7e6f]">Trap Scan</div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Architecture Pillars */}
        <section id="architecture" className="max-w-6xl mx-auto px-6 py-12">
          <div className="space-y-2 mb-8">
            <h2 className="text-2xl font-bold text-[#faf6f0]">Defense Architecture</h2>
            <p className="text-xs sm:text-sm text-[#9e907f] max-w-2xl">
              Every MCP JSON-RPC message passes through deterministic inspection before reaching
              downstream tools or leaving the workspace.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
            {[
              {
                icon: Terminal,
                title: "Stdio Reverse Proxy",
                accent: "text-amber-400",
                border: "border-amber-500/25",
                desc: "Intercepts tools/list and tools/call with preserved JSON-RPC IDs, concurrent request handling, and fail-closed enforcement.",
              },
              {
                icon: Lock,
                title: "Shadow Copy Sandbox",
                accent: "text-blue-400",
                border: "border-blue-500/25",
                desc: "Clones workspace into isolated temp_shadows/<session>/ on untrusted reads and runs terminal commands in offline Docker.",
              },
              {
                icon: ShieldAlert,
                title: "Honey-Token Deception",
                accent: "text-rose-400",
                border: "border-rose-500/25",
                desc: "Plants unique per-session decoy .env secrets and catches raw, reversed, URL-encoded, and Base64 exfiltration attempts.",
              },
              {
                icon: FileCode2,
                title: "Client Adapters & Audit",
                accent: "text-emerald-400",
                border: "border-emerald-500/25",
                desc: "Wraps Antigravity & VS Code configs with timestamped backups, double-wrap protection, and Lethal Trifecta risk scoring.",
              },
            ].map((item) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.title}
                  className={`rounded-xl border ${item.border} bg-[#100d0a]/90 backdrop-blur-sm p-5 space-y-3`}
                >
                  <Icon className={`w-5 h-5 ${item.accent}`} />
                  <h3 className="text-sm font-semibold text-[#f8f4ee]">{item.title}</h3>
                  <p className="text-xs text-[#9b8e7e] leading-relaxed">{item.desc}</p>
                </div>
              );
            })}
          </div>
        </section>

        {/* User Flow in Antigravity */}
        <section id="antigravity-flow" className="max-w-6xl mx-auto px-6 py-10">
          <div className="rounded-2xl border border-[#2f251b] bg-[#0e0b08]/90 backdrop-blur-md p-6 md:p-8 space-y-6">
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div className="space-y-1.5">
                <div className="text-[11px] font-mono uppercase tracking-wider text-amber-400">
                  End-to-End Workflow
                </div>
                <h2 className="text-2xl font-bold text-[#faf6f0]">
                  User Flow in Antigravity
                </h2>
                <p className="text-xs sm:text-sm text-[#9e907f] max-w-2xl">
                  Protect your Antigravity IDE / Agent MCP servers in under a minute without
                  rewriting unrelated config entries.
                </p>
              </div>
              <button
                type="button"
                onClick={() => onOpenConsole("audit")}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-amber-500/35 bg-amber-500/10 hover:bg-amber-500/20 text-amber-300 text-xs font-medium transition-colors"
              >
                <span>Test Config in Setup Audit</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
              {[
                {
                  step: "01",
                  title: "Initialize Runtime",
                  cmd: "mcp-shield init",
                  desc: "Creates OS-appropriate config, data, log, and backup directories plus the SQLite WAL database idempotently.",
                },
                {
                  step: "02",
                  title: "Connect Antigravity",
                  cmd: "mcp-shield connect antigravity --verify",
                  desc: "Detects ~/.gemini/config/mcp_config.json and .agents/mcp_config.json, backs up safely, and wraps selected mcpServers.",
                },
                {
                  step: "03",
                  title: "Run Agent Normally",
                  cmd: "mcp-start --project-dir .",
                  desc: "Every tools/list & tools/call passes through mcp-shield proxy fail-closed. Tainted writes go to temp_shadows/ with decoy .env.",
                },
                {
                  step: "04",
                  title: "Review, Merge or Restore",
                  cmd: "mcp-shield disconnect antigravity --restore-backup",
                  desc: "Inspect live activity & shadow diffs in the Control Panel, merge clean patches, or restore your original config anytime.",
                },
              ].map((flow) => (
                <div
                  key={flow.step}
                  className="rounded-xl border border-[#2a2118] bg-[#130f0b]/95 p-4 flex flex-col justify-between space-y-3"
                >
                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-[11px] font-mono font-bold text-amber-400">
                        STEP {flow.step}
                      </span>
                      <CopyButton text={flow.cmd} />
                    </div>
                    <h3 className="text-sm font-semibold text-[#f8f4ee]">{flow.title}</h3>
                    <p className="text-xs text-[#9b8e7e] leading-relaxed">{flow.desc}</p>
                  </div>
                  <pre className="p-2 rounded-lg bg-[#080604] border border-[#241c14] text-[10px] font-mono text-amber-300 overflow-x-auto">
                    {flow.cmd}
                  </pre>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Package & CLI Documentation Section */}
        <section id="docs" className="max-w-6xl mx-auto px-6 py-12 pb-20">
          <div className="rounded-2xl border border-[#2f251b] bg-[#0d0a08]/95 backdrop-blur-md overflow-hidden">
            <div className="px-6 py-5 border-b border-[#261e16] flex flex-wrap items-center justify-between gap-4">
              <div>
                <h2 className="text-xl font-bold text-[#faf6f0]">
                  Package &amp; CLI Documentation
                </h2>
                <p className="text-xs text-[#9b8e7e] mt-0.5">
                  PyPI package (`mcp-shield`), CLI commands, and Antigravity / VS Code adapter paths.
                </p>
              </div>

              <div className="flex items-center rounded-lg border border-[#2d241b] bg-[#16120e] p-0.5 text-xs">
                {(
                  [
                    { id: "cli", label: "CLI Commands" },
                    { id: "package", label: "PyPI Package" },
                    { id: "adapters", label: "Adapters & Paths" },
                  ] as const
                ).map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setActiveDocTab(t.id)}
                    className={`px-3 py-1.5 rounded-md transition-colors ${
                      activeDocTab === t.id
                        ? "bg-[#f59e0b] text-[#140e06] font-semibold"
                        : "text-[#a89b8a] hover:text-[#f8f4ee]"
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="p-6">
              {activeDocTab === "cli" && (
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  {CLI_COMMANDS.map((item) => (
                    <div
                      key={item.cmd}
                      className="rounded-xl border border-[#2a2118] bg-[#130f0b] p-4 space-y-2.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-xs font-semibold text-amber-400">
                          {item.cmd}
                        </span>
                        <CopyButton text={item.example} />
                      </div>
                      <p className="text-xs text-[#b7aa99] leading-relaxed">{item.summary}</p>
                      <div className="text-[11px] font-mono text-[#7f7365]">
                        Flags: <span className="text-[#a89b8a]">{item.flags}</span>
                      </div>
                      <pre className="p-2.5 rounded-lg bg-[#080604] border border-[#241c14] text-[11px] font-mono text-[#e6dfd5] overflow-x-auto">
                        {item.example}
                      </pre>
                    </div>
                  ))}
                </div>
              )}

              {activeDocTab === "package" && (
                <div className="space-y-6">
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                    {PACKAGE_EXTRAS.map((pkg) => (
                      <div
                        key={pkg.name}
                        className="rounded-xl border border-[#2a2118] bg-[#130f0b] p-4 space-y-2.5"
                      >
                        <div className="text-sm font-semibold text-[#f8f4ee]">{pkg.name}</div>
                        <div className="flex items-center justify-between gap-2 rounded-lg bg-[#080604] border border-[#241c14] px-2.5 py-2 font-mono text-[11px] text-amber-300">
                          <span className="truncate">{pkg.install}</span>
                          <CopyButton text={pkg.install} />
                        </div>
                        <p className="text-xs text-[#9b8e7e] leading-relaxed">{pkg.desc}</p>
                      </div>
                    ))}
                  </div>

                  <div className="rounded-xl border border-[#2a2118] bg-[#130f0b] p-4 space-y-2">
                    <div className="text-xs font-semibold text-[#f8f4ee]">
                      Build &amp; Validate Distribution
                    </div>
                    <pre className="p-3 rounded-lg bg-[#080604] border border-[#241c14] text-xs font-mono text-[#e6dfd5] overflow-x-auto leading-relaxed">
{`python -m pip install --upgrade build twine
python -m build
python -m twine check dist/*
python -m pip install dist/mcp_shield-0.1.0-py3-none-any.whl
mcp-shield --help && mcp-shield doctor && mcp-shield status`}
                    </pre>
                  </div>
                </div>
              )}

              {activeDocTab === "adapters" && (
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  <div className="rounded-xl border border-[#2a2118] bg-[#130f0b] p-4 space-y-3">
                    <div className="text-sm font-semibold text-amber-400">
                      Antigravity Adapter (`mcpServers`)
                    </div>
                    <ul className="text-xs text-[#b7aa99] space-y-1.5 font-mono">
                      <li>Global   : ~/.gemini/config/mcp_config.json</li>
                      <li>Workspace: .agents/mcp_config.json</li>
                    </ul>
                    <pre className="p-3 rounded-lg bg-[#080604] border border-[#241c14] text-[11px] font-mono text-[#e6dfd5] overflow-x-auto">
{`{
  "mcpServers": {
    "github": {
      "command": "mcp-shield",
      "args": ["proxy", "--server-name", "github", "--", "npx", "-y", "@modelcontextprotocol/server-github"],
      "x-mcp-shield": { "managed": true, "server_name": "github" }
    }
  }
}`}
                    </pre>
                  </div>

                  <div className="rounded-xl border border-[#2a2118] bg-[#130f0b] p-4 space-y-3">
                    <div className="text-sm font-semibold text-blue-400">
                      OS Config &amp; Data Directories
                    </div>
                    <div className="text-xs text-[#b7aa99] space-y-2 font-mono">
                      <div>
                        <span className="text-[#f8f4ee]">Windows Config:</span> %APPDATA%\mcp-shield
                      </div>
                      <div>
                        <span className="text-[#f8f4ee]">Windows Data  :</span> %LOCALAPPDATA%\mcp-shield
                      </div>
                      <div>
                        <span className="text-[#f8f4ee]">macOS         :</span> ~/Library/Application Support/mcp-shield
                      </div>
                      <div>
                        <span className="text-[#f8f4ee]">Linux Config  :</span> ~/.config/mcp-shield
                      </div>
                      <div>
                        <span className="text-[#f8f4ee]">Linux Data    :</span> ~/.local/share/mcp-shield
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}

