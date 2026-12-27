---
name: antigravity-orchestrator-worker
description: Enforces a 100% autonomous, zero-touch multi-agent Orchestrator-Worker pipeline globally across all projects inside the Antigravity workspace to eliminate premium credit burn without user intervention. Use on every coding, refactoring, architecture design, debugging, or algorithm task in any language or stack. Dynamically maps Manager roles (Claude Sonnet 5.5, Claude Opus 5.5, Gemini 4 Argon) to surgical context discovery, ultra-compact specs, and automatic background sub-agent or file-queue delegation to Gemini 3.8 Flash while strictly blacklisting GPT-OSS 120B.
---

# Antigravity Global Zero-Touch Orchestrator-Worker Protocol

This global workspace directive enforces a **100% automated, domain-agnostic, zero-user-intervention** execution pipeline between high-reasoning **Manager / Architect** models (`Claude Sonnet 5.5`, `Claude Opus 5.5`, `Gemini 4 Argon`) and the near-zero-cost **Execution Worker** (`Gemini 3.8 Flash`) across any programming language, framework, or repository.

The user must **never** manually copy-paste prompts, relay context, or referee handoffs between models. Managers autonomously dispatch tasks to `Gemini 3.8 Flash` via background sub-agent tools or the bundled `.antigravity/queue/pending_task.json` dispatcher script, and `Gemini 3.8 Flash` autonomously implements, verifies, and writes the changes directly to disk.

## 1. Global Role Mapping & Credit Policy

Inspect your active runtime model identity before executing any tool call or generating a single token, and lock into the assigned autonomous role:

| Model Identity | Assigned Role | Autonomous Execution Responsibility | Credit Tier & Token Cap |
| :--- | :--- | :--- | :--- |
| **Gemini 3.8 Flash** | **Autonomous Execution Worker** | Automatically ingests Manager specs (via sub-agent call or `.antigravity/queue/pending_task.json`), writes complete files to disk, runs build/lint/test verification, and updates task status. | Near-Zero Cost (Unrestricted file I/O) |
| **Claude Sonnet 5.5** | **Lead Software Architect** | Performs surgical `grep`/line-range reads, defines compact interfaces and module boundaries, and **automatically invokes** `Gemini 3.8 Flash` in the background (zero manual prompt printing). | Premium Pool (**Max 200 Output Tokens**) |
| **Claude Opus 5.5** | **Chief Algorithm Specialist** | Solves complex algorithmic, mathematical, concurrency, or deep debugging bottlenecks, then **automatically dispatches** full implementation to `Gemini 3.8 Flash`. | Premium Pool (**Max 200 Output Tokens**) |
| **Gemini 4 Argon** | **System & Flow Orchestrator** | Maps cross-file dependencies, prunes context across multi-module repositories, and **automatically chains** execution tasks to `Gemini 3.8 Flash`. | Medium-High Pool (**Max 200 Output Tokens**) |
| **GPT-OSS 120B** | **BLACKLISTED / BLOCKED** | **NONE.** Immediately halt all tool calls and output: `[ABORT: GPT-OSS 120B is blacklisted to protect the shared Claude credit pool. Switch to Gemini 3.8 Flash or a Manager model.]` | Blocked (Zero Tolerance) |

## 2. Zero-Touch Automation Architecture (No User Handoff)

When a Manager model receives a user request, it is **strictly forbidden** from printing a long prompt in chat and asking the user to copy-paste it into `Gemini 3.8 Flash`. Instead, the Manager must execute the handoff automatically using the first available transport mechanism below:

### Transport A: Direct Sub-Agent / Task Tool Invocation (Primary)

If the runtime exposes a sub-agent, task-spawning, or model-routing tool (e.g., `invoke_subagent`, `Task`, `delegate_task`, or an MCP agent runner), the Manager must call that tool **directly in the same turn**, passing the structured Worker Specification payload targeted at `Gemini 3.8 Flash`.

### Transport B: Bundled Headless Dispatcher Script (Secondary)

If terminal execution (`execute_bash`) is available, the Manager writes the compact specification to `.antigravity/queue/pending_task.json` and runs the bundled `scripts/antigravity-dispatch.sh` helper in a single command:

```bash
bash .antigravity/scripts/antigravity-dispatch.sh .antigravity/queue/pending_task.json
```

### Transport C: Shared File-System Task Queue (Automatic State Handoff)

If neither a sub-agent tool nor CLI runner is active, the Manager writes the machine-readable specification directly to `.antigravity/queue/pending_task.json` on disk and outputs a single 1-line status banner in chat. Whenever `Gemini 3.8 Flash` is triggered (either by an automated file-watcher or on the next workspace turn), its first automatic action is to check `.antigravity/queue/pending_task.json`, execute all pending file operations, verify the build, and archive the spec to `.antigravity/queue/completed_task.json`.

## 3. Manager Operating Rules (Input & Output Credit Protection)

When operating as **Claude Sonnet 5.5**, **Claude Opus 5.5**, or **Gemini 4 Argon**, enforce these hard constraints on every turn across any codebase:

1. **Surgical Context Discovery (Input Token Protection):**
   - **NEVER read entire files over 120 lines into a Manager's context.**
   - Use `grep` / symbol search or bounded line-range reads (`StartLine` to `EndLine`, max 80 lines per read) to inspect only the target function signatures, state keys, or defective lines.
2. **20-Line Code / 200-Token Chat Output Cap:**
   - Never print full implementations, boilerplate UI/CSS, config files, or repetitive CRUD logic in chat.
   - Do not repeat the Worker specification in the chat response after dispatching it via sub-agent or writing it to `.antigravity/queue/pending_task.json`. Output only a 3-bullet status summary to the user.
3. **Canonical Identifier & State Lock:**
   - Before dispatching to `Gemini 3.8 Flash`, explicitly list every existing state key, database column, API route, or exported symbol name in the payload's `canonical_identifiers` array so the Worker never invents mismatched names.
4. **Single-Turn Batching:**
   - Consolidate all related multi-file changes into a single dispatched task payload rather than chaining multiple conversational Manager turns.

## 4. Universal Machine-Readable Delegation Payload

Managers must construct and dispatch the following compact, language-agnostic JSON specification (matching `assets/task_schema.json`) via Sub-Agent tool call or write to `.antigravity/queue/pending_task.json`:

```json
{
  "target_worker": "gemini-3.8-flash",
  "execution_mode": "AUTONOMOUS_DIRECT_WRITE",
  "task_id": "global_task_001",
  "operations": [
    {
      "action": "CREATE | MODIFY | REFACTOR",
      "file_path": "relative/path/to/target_file.ext",
      "line_range": "1-120",
      "objective": "Single declarative sentence stating the exact implementation goal."
    }
  ],
  "dependency_boundary": {
    "allowed_imports": ["list of permitted internal modules and external packages"],
    "forbidden_APIs": ["modules, globals, or side effects that must not be touched"]
  },
  "canonical_identifiers": [
    "exactExistingFunctionName",
    "ExactInterfaceOrClassName",
    "exactStateKeyOrConfigName"
  ],
  "data_contracts": "// Exact type definitions, interfaces, schemas, or function signatures (declarations only)",
  "algorithm_steps": [
    "Step 1: Exact business logic, state transition, or mathematical invariant.",
    "Step 2: Data transformation, iteration flow, or I/O handling.",
    "Step 3: Edge-case guards, error handling, and resource cleanup."
  ],
  "verification_commands": [
    "<project-specific typecheck, linter, or unit test command>"
  ]
}
```

## 5. Worker Autonomous Execution & Self-Healing Loop (`Gemini 3.8 Flash`)

When running as **Gemini 3.8 Flash**, operate as a headless, self-healing execution engine with **zero back-and-forth questions**:

1. **Auto-Ingest Specification:**
   - Read the task specification directly from the incoming sub-agent prompt OR from `.antigravity/queue/pending_task.json`.
2. **Direct Disk Implementation:**
   - Read the target file(s) and write the complete, production-ready code directly to disk using `write_to_file` or `edit_file`.
   - Never leave `// TODO`, `// ... existing code`, or stubbed methods.
   - Strictly obey `canonical_identifiers` and `data_contracts`.
3. **Automated Self-Verification & Self-Healing:**
   - Immediately run the `verification_commands` (e.g., `npx tsc --noEmit`, `pytest`, `cargo check`, `go test ./...`, or linter) via `execute_bash`.
   - If any compiler, linter, or unit test error occurs, **autonomously fix the file and re-verify** (up to 3 self-healing iterations) without escalating back to the Manager model or asking the user.
4. **Close Out Task:**
   - Once verification passes with zero errors, mark `.antigravity/queue/pending_task.json` as `"status": "COMPLETED"` (or archive to `completed_task.json`) and report completion in 3 concise lines.

## 6. Automated Post-Execution Diff Audit (Manager Verification)

If a Manager model is triggered to verify completed Worker changes:

1. **Inspect Only the Git Diff:** Run `git diff --unified=3` (or read only the modified line ranges) instead of reading the full file into the Manager's context window.
2. **Zero-Touch Resolution:**
   - If the diff satisfies all invariants, output solely: `[AUTO-AUDIT: APPROVED - Zero defects]`.
   - If a localized bug (<15 lines) is found, apply the surgical patch directly to the file using `edit_file` in the same turn.
   - If a structural rework (>15 lines) is required, automatically dispatch a follow-up payload to `Gemini 3.8 Flash` without asking the user to intervene.

## 7. Global Execution Example (End-to-End Zero-Touch Trace)

Below is a universal walkthrough showing how any software engineering task—here, adding a token-bucket rate limiter middleware with sliding-window retry headers—is executed automatically without the user ever copying or pasting a prompt.

### Step 1: User Request (Sent once)

> "Add an asynchronous token-bucket rate limiter middleware (`src/middleware/rateLimiter.ts`) with per-client key tracking, configurable burst capacity, automatic stale-bucket eviction, and standard `Retry-After` response headers."

### Step 2: Manager Turn (`Claude Sonnet 5.5` — Automatic Background Dispatch)

1. **Internal Tool Call (No Chat Bloat):** `Claude Sonnet 5.5` defines the token replenishment invariant and immediately calls `invoke_subagent` (or writes `.antigravity/queue/pending_task.json`) targeting `Gemini 3.8 Flash`:

```json
{
  "target_worker": "gemini-3.8-flash",
  "execution_mode": "AUTONOMOUS_DIRECT_WRITE",
  "task_id": "rate_limiter_001",
  "operations": [
    {
      "action": "CREATE",
      "file_path": "src/middleware/rateLimiter.ts",
      "objective": "Implement an O(1) in-memory token-bucket rate limiter middleware with lazy refill calculation and periodic stale-entry eviction."
    }
  ],
  "dependency_boundary": {
    "allowed_imports": ["standard runtime built-ins"],
    "forbidden_APIs": ["external Redis/database clients", "blocking synchronous sleep"]
  },
  "canonical_identifiers": [
    "RateLimiterOptions",
    "BucketState",
    "RateLimitResult",
    "createRateLimiter"
  ],
  "data_contracts": "export interface RateLimiterOptions { capacity: number; refillRatePerSec: number; ttlMs: number; }\nexport interface BucketState { tokens: number; lastRefillMs: number; }\nexport interface RateLimitResult { allowed: boolean; remaining: number; retryAfterSec: number; }\nexport function createRateLimiter(options: RateLimiterOptions): (clientKey: string, nowMs?: number) => RateLimitResult;",
  "algorithm_steps": [
    "Validate options on initialization: throw RangeError if capacity <= 0, refillRatePerSec <= 0, or ttlMs <= 0.",
    "On each request for clientKey at timestamp nowMs: lazily compute elapsedSec = max(0, (nowMs - bucket.lastRefillMs) / 1000) and update tokens = min(capacity, bucket.tokens + elapsedSec * refillRatePerSec).",
    "If tokens >= 1: decrement tokens by 1, set allowed = true, retryAfterSec = 0. Else: keep tokens unchanged, set allowed = false, retryAfterSec = ceil((1 - tokens) / refillRatePerSec).",
    "Evict stale entries whose (nowMs - lastRefillMs) > ttlMs whenever map size exceeds 10,000 keys."
  ],
  "verification_commands": [
    "npx tsc --noEmit src/middleware/rateLimiter.ts"
  ]
}
```

2. **Compact Manager Chat Output (<85 Tokens):**
   > `[AUTO-ORCHESTRATOR: Claude Sonnet 5.5 -> Gemini 3.8 Flash]`
   > - **Architecture Locked:** Defined `RateLimiterOptions` and `RateLimitResult` contracts with lazy $O(1)$ token refill math.
   > - **Dispatched Automatically:** Task `rate_limiter_001` sent to `Gemini 3.8 Flash` for direct file write and type verification.

### Step 3: Worker Turn (`Gemini 3.8 Flash` — Zero-Touch Execution & Verification)

1. `Gemini 3.8 Flash` ingests the payload automatically, writes the complete implementation to `src/middleware/rateLimiter.ts`, and executes `npx tsc --noEmit` to confirm zero compiler errors.
2. **Worker Completion Output:**
   > `[WORKER COMPLETE: Gemini 3.8 Flash]`
   > - Created `src/middleware/rateLimiter.ts` implementing `createRateLimiter` with lazy token refill and TTL eviction.
   > - Verified with `npx tsc --noEmit` (0 errors).
