# Operating Rules / Quy tac van hanh

Read at the start of every managed session, so it stays short. Universal rules are
NOT repeated here -- a copy drifts from the original:

- `AGENTS.md` (always loaded): behavior and safety rules, advisor persona, coding
  standard, subagent gating, managed-session and Closure Receipt requirements.
- `ai-agent-workspace-pack/_agent_ops/SESSION_PROTOCOL.md`: session start, work modes, subagent contract,
  closure gate, Closure Receipt format, commit-time repo-map gate, log rotation.
- `ai-agent-workspace-pack/_agent_ops/INDEX.md`: what to read when.

Put only this project's own rules below. If a rule here conflicts with
`AGENTS.md`, the stricter one wins; ask the user when unclear.

## Pointers (do not expand)

- Session start and hot context: `SESSION_PROTOCOL.md` > Session Start.
- Locate code with `ai-agent-workspace-pack/_agent_ops/REPO_MAP.md` before grepping.
- Re-anchor to the Session Brief's goal, non-goals, and constraints before an
  edit, scope expansion, or final conclusion.
- A task prompt controls the requested work, not durable recordkeeping. Classify
  actual work under `SESSION_PROTOCOL.md` and print the Closure Receipt; an
  omitted filename is never a valid not-needed reason.
- Authorized commit with staged project code: `SESSION_PROTOCOL.md` > Commit-Time
  Repo Map Gate (`refresh_repo_map.py --stage`; never `--no-verify`).

## Testing

- Run the smallest meaningful test first; add broader tests when touching shared
  behavior.
- Record commands and results in the implementation log.
- Project test command: `python tools/meterproof/validate_overlay.py` (structural only until P0.4 adds real suites)

## Commit Rules

- Commit only when the user allowed it, after validation passes, with a clear
  message. Push only when requested.

## Safety

- Ask before major structure creation unless the user explicitly requested
  autonomous execution.
- For high-risk cleanup, use `clean-code-team/`.

## Project-Specific Rules

- Roles: owner approves; Claude Code advises/reviews (`/meterproof-advisor`); Codex executes one work order (`docs/ops/prompts/<ID>_CODEX.md`) per branch. See `docs/ops/ADVISOR_EXECUTOR_WORKFLOW.md`.
- Project status authority: `docs/ops/PROJECT_STATUS.md`; this memory folder is session/handoff only.
- Never mark a gate/test PASS without an executed receipt in `docs/gates/<GATE>/`.
- Do not edit pack-managed files (`ai-agent-workspace-pack/**` except `_agent_ops/` memory, `.claude/agents`, pack skill pointers, `.codex/`).
- No paid provider/API calls, cloud resources, push or merge by agents without explicit owner approval for that action.
- Public repo: no secrets, raw provider records, prompts or personal data in commits or receipts.
- Repo files in English; reply to the owner in Vietnamese.
- **Persistent Cloud Account Memory:** Future cloud deployment and cloud-hosted services will operate on account `523v0017` (currently NOT logged in and NOT yet reached; configure/login only when the owner explicitly authorizes the cloud phase).
- **AI / OpenRouter Policy (`DEC-0014`):** Use OpenRouter `:free` models only (`USD 0.00` cap) for authorized AI/Atlas integration; key stays outside the repo in `.meterproof/openrouter.env` and is never read, printed, or committed by agents.
- **Agent Orchestration:** Antigravity coordinates and reviews; OpenCode chat workers (`--surface chat`) execute. Always try Free first (`--agent opencode2` without `--model` for DeepSeek V4.1 Flash 1214 Free / Muse Ember 1.1 Free), fall back to OpenCode Go (`opencode-go/deepseek-v4.1-flash` / `opencode-go/muse-ember-1.1`) only when Free hits the Go gate, and NEVER use `-fast` variants.
