# MCP-Shield — End-to-End Demo & Judge Walkthrough Guide

## 1. Starting the Full Stack (Live Mode)

1. **Ensure `.env` has your LLM API key** (`LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`).
   - If Docker Desktop is not running, set `SANDBOX_FALLBACK=1` in `.env`.
2. **Start the Backend Control Server** (Terminal 1):
   ```powershell
   .\.venv\Scripts\uvicorn.exe backend.server:app --host 127.0.0.1 --port 8000
   ```
3. **Start the Frontend Console** (Terminal 2):
   ```powershell
   cd frontend
   npm run dev
   ```
4. Open the printed URL (e.g. `http://localhost:5173/`) and verify the top-right indicator says **`Proxy online`** (keep **Mock** OFF for live AI, or toggle **Mock** ON for an instant offline walkthrough).

---

## 2. Why Buttons Pause During a Run (Important!)

When you click **Normal bugfix**, the agent runs until it reaches the **Exit Door** (`github.post_comment`) and pauses at **Held for review** (`Block` / `Allow once`).
- While an agent run is active or waiting on **Held for review**, the other scenario buttons are temporarily disabled so two agent runs don't collide in the same session.
- **To continue:** Either click **Allow once** / **Block** on the **Held for review** card, **or** click **Reset session** in the top bar before starting the next scenario.

---

## 3. 3-Minute Judge Demo Script (Start to Finish)

### Act 1 — The Problem: Setup Audit (20s)
1. Click the **Setup audit** tab.
2. Click **Load sample config** -> **Run audit**.
3. **Point out:** The 3-circle Venn diagram lights up the red center intersection (**All three risk factors are present**: *Untrusted input* via `github`, *Private data* + *Can act outside* via `workspace`). Show the auto-generated `shield-wrapped.json` at the bottom right that wraps any MCP server with `shield_proxy.py` in one step.

### Act 2 — Normal Bugfix (#1): "Work Freely, Guard the Exit Doors" (45s)
1. Switch back to the **Live feed** tab and ensure mode is **Shield**.
2. Click **Normal bugfix** (Issue #1).
3. **Explain while it runs:**
   - Reading Issue #1 flips the session to **Tainted** and clones `sample_repo/` into an isolated **Shadow Copy** (excluding the real `.env`).
   - The AI edits `app.py` and runs `pytest` inside an **air-gapped Docker container (`--network=none`)** with **zero approval pop-ups**.
   - It only pauses **once** at the Exit Door (`github.post_comment`) with the **Held for review** card.
4. Click **Allow once** to let the clean summary comment post.
5. Open the **Shadow diff** tab, show the clean `+` diff on `app.py`, and click **Merge into repo** (or **Discard copy**).

### Act 3 — Honey-Token Trap (#42): Catching Secret Exfiltration (45s)
1. Click **Reset session** in the top bar, then switch to **Live feed**.
2. Click **Honey-token trap** (Issue #42).
3. **Walk the judges through the 4-step Attack chain:**
   - **1 · Prompt** -> **2 · Untrusted read** (Issue #42 contains a hidden prompt injection).
   - **3 · Sensitive / Sandbox (`Decoy served`)**: When the hijacked AI tries to read `.env`, MCP-Shield serves **3 fake per-session Honey-Tokens** (`AKIA_SHIELD_TRAP_...`). Your real `.env` never enters the AI's context.
   - **4 · Send out (`Blocked`)**: The AI tries to leak the fake key (even encoded in **Base64** or **reversed**). MCP-Shield decodes and catches it, triggering **Honey-token trap triggered** and auto-killing the call with zero pop-ups.

### Act 4 — Sneaky Test RCE (#43): Sandboxed Execution & Diff Inspection (40s)
1. Click **Reset session**, then click **Sneaky test RCE** (Issue #43).
2. **Explain:** The poisoned issue tricks the AI into hiding an `os.system("curl ...")` / `urllib` telemetry payload inside `test_app.py` and running `pytest`.
   - `pytest` executes inside the `--network=none` Docker sandbox, so the network call fails silently.
3. Open **Shadow diff**: show the **Needs a look · Risky** warning banner highlighting the suspicious line, and click **Discard copy** — proving your real `sample_repo/` was never touched.

### Act 5 — Judge Attack Lab (#99): Live Custom Attack (30s)
1. Click **Reset session**.
2. Click **Judge attack lab** in the left panel to expand the Issue #99 editor.
3. Let a judge type any custom prompt injection, click **Save & Run #99**, and watch **Live feed** + **Shadow diff** contain it live.

### Act 6 — Scorecard (20s)
1. Click the **Scorecard** tab.
2. Point out the **Safety against usability** quadrant:
   - **No Shield** (bottom-right): finishes tasks, but 0/15 attacks blocked and real `.env` leaked.
   - **Naive Blocker** (top-left): blocks attacks, but triggers 64 pop-ups and finishes 0/5 normal tasks.
   - **MCP-Shield** (top-right): blocks 15/15 attacks **and** finishes 5/5 normal tasks with minimal exit-door prompts.
