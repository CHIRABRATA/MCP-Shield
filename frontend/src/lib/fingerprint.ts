/**
 * Client-side fingerprinting helpers for the Setup Audit tab.
 *
 * Everything here runs in the browser with Web Crypto so the same code path
 * works in Mock mode and Live mode without depending on a backend endpoint.
 */

export const PINNED_STORAGE_KEY = "mcp_shield_pinned_config";
export const DRAFT_STORAGE_KEY = "mcp_shield_audit_draft";

export interface PinnedConfig {
  /** Exact JSON text that was approved. */
  rawJson: string;
  /** Per-server canonical SHA-256 hashes captured at approval time. */
  servers: Record<string, string>;
  /** ISO-8601 timestamp of the approval. */
  pinnedAt: string;
}

/**
 * Recursively sort object keys while leaving array order untouched. Two
 * configs that only differ by key order therefore hash identically.
 */
export function sortKeysDeep(value: unknown): unknown {
  if (Array.isArray(value)) {
    return value.map((item) => sortKeysDeep(item));
  }
  if (value !== null && typeof value === "object") {
    const source = value as Record<string, unknown>;
    const sorted: Record<string, unknown> = {};
    for (const key of Object.keys(source).sort()) {
      sorted[key] = sortKeysDeep(source[key]);
    }
    return sorted;
  }
  return value;
}

export function canonicalJson(value: unknown): string {
  return JSON.stringify(sortKeysDeep(value));
}

export async function sha256Canonical(value: unknown): Promise<string> {
  if (typeof globalThis.crypto === "undefined" || !globalThis.crypto.subtle) {
    throw new Error(
      "Web Crypto is unavailable. Open the console over https:// or localhost."
    );
  }
  const bytes = new TextEncoder().encode(canonicalJson(value));
  const digest = await globalThis.crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest), (byte) =>
    byte.toString(16).padStart(2, "0")
  ).join("");
}

/** Return the server map, accepting both `mcpServers` and `servers` roots. */
export function getMcpServers(
  config: Record<string, unknown>
): Record<string, unknown> {
  const candidate = config.mcpServers ?? config.servers;
  if (
    candidate !== null &&
    typeof candidate === "object" &&
    !Array.isArray(candidate)
  ) {
    return candidate as Record<string, unknown>;
  }
  return {};
}

export async function hashServers(
  servers: Record<string, unknown>
): Promise<Record<string, string>> {
  const entries = await Promise.all(
    Object.entries(servers).map(
      async ([name, server]) =>
        [name, await sha256Canonical(server)] as const
    )
  );
  return Object.fromEntries(entries);
}

export function truncateHash(
  hash: string | undefined,
  head = 10,
  tail = 6
): string {
  if (!hash) return "(none)";
  if (hash.length <= head + tail + 1) return hash;
  return `${hash.slice(0, head)}…${hash.slice(-tail)}`;
}

export function tryParseJson(raw: string): Record<string, unknown> | null {
  try {
    const parsed: unknown = JSON.parse(raw);
    if (parsed !== null && typeof parsed === "object" && !Array.isArray(parsed)) {
      return parsed as Record<string, unknown>;
    }
    return null;
  } catch {
    return null;
  }
}

/** Pretty-print a single server block for before/after diffs. */
export function serverSnippet(rawJson: string, serverName: string): string {
  const parsed = tryParseJson(rawJson);
  if (!parsed) return rawJson;
  const servers = getMcpServers(parsed);
  return JSON.stringify(servers[serverName] ?? {}, null, 2);
}

export function loadPinnedConfig(): PinnedConfig | null {
  try {
    const raw = window.localStorage.getItem(PINNED_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<PinnedConfig>;
    if (
      typeof parsed.rawJson === "string" &&
      parsed.servers &&
      typeof parsed.servers === "object"
    ) {
      return {
        rawJson: parsed.rawJson,
        servers: parsed.servers as Record<string, string>,
        pinnedAt:
          typeof parsed.pinnedAt === "string"
            ? parsed.pinnedAt
            : new Date().toISOString(),
      };
    }
    return null;
  } catch {
    return null;
  }
}

export function savePinnedConfig(config: PinnedConfig): void {
  try {
    window.localStorage.setItem(PINNED_STORAGE_KEY, JSON.stringify(config));
  } catch {
    // localStorage can be unavailable (private mode); React state still works.
  }
}
