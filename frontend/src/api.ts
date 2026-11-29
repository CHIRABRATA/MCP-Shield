import { useEffect, useRef, useState } from "react";
import { API_BASE, IssuesResponse, ProjectInfo, ShieldMode, WS_BASE, WsEvent } from "./types";

export { API_BASE, WS_BASE };

export async function getIssues(): Promise<IssuesResponse> {
  const res = await fetch(`${API_BASE}/api/issues`);
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errBody = (await res.json()) as { detail?: string };
      if (errBody.detail) detail = errBody.detail;
    } catch {
      // Ignore non-JSON error body
    }
    throw new Error(detail);
  }
  return (await res.json()) as IssuesResponse;
}

export async function getProjectInfo(): Promise<ProjectInfo> {
  const res = await fetch(`${API_BASE}/api/project/info`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()) as ProjectInfo;
}

export async function runAgent(
  sessionId: string,
  prompt: string,
  mode: ShieldMode
): Promise<void> {
  const res = await fetch(`${API_BASE}/api/agent/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, prompt, mode }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
}

export async function resolveApproval(
  requestId: string,
  decision: "approve" | "reject"
): Promise<void> {
  const res = await fetch(
    `${API_BASE}/api/approvals/${encodeURIComponent(requestId)}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision }),
    }
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
}

export async function resetDemo(): Promise<void> {
  await fetch(`${API_BASE}/api/demo/reset`, { method: "POST" });
}

export function useSessionWebSocket(
  sessionId: string,
  enabled: boolean,
  onEvent: (event: WsEvent) => void
): boolean {
  const [connected, setConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    if (!enabled) {
      setConnected(false);
      wsRef.current?.close();
      wsRef.current = null;
      return;
    }

    let cancelled = false;
    let reconnectTimer: number | undefined;

    const connect = () => {
      if (cancelled) return;
      const ws = new WebSocket(`${WS_BASE}/ws/${encodeURIComponent(sessionId)}`);
      wsRef.current = ws;

      ws.onopen = () => {
        if (!cancelled) setConnected(true);
      };
      ws.onclose = () => {
        if (!cancelled) {
          setConnected(false);
          reconnectTimer = window.setTimeout(connect, 2000);
        }
      };
      ws.onerror = () => {
        ws.close();
      };
      ws.onmessage = (msg) => {
        try {
          const parsed = JSON.parse(msg.data) as WsEvent;
          onEvent(parsed);
        } catch {
          // Ignore non-JSON frames
        }
      };
    };

    connect();
    return () => {
      cancelled = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      wsRef.current?.close();
    };
  }, [sessionId, enabled, onEvent]);

  return connected;
}
