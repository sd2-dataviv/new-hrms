# HRMS: Notes For Claude

An all-round HRMS for any kind of company (IT, office, factories), in India and the Gulf: entities per country,
CCTV-first attendance, payroll, hiring, AI assistant. The owner writes Hinglish (Roman script); answer in simple
Hinglish unless asked otherwise. Plans and history: `docs/ENTERPRISE_HRMS_ROADMAP.md` (one numbered section per
phase, newest last).

## Layout

| Folder | What |
|---|---|
| `backend/` | FastAPI + SQLAlchemy + Alembic (Postgres 16; unit tests on SQLite). `app/routers`, `app/services`, `app/models`, `app/ai` (assistant), `app/mcp` (AI tools) |
| `frontend/` | React 18 + Vite + react-query v5 + Tailwind + lucide-react + react-router v7. Playwright specs in `frontend/e2e/` |
| `scripts/` | stack and test helpers (`tester_stack.sh`, `e2e_stack.sh`, `test_all.sh`) |
| `docs/` | roadmap, runbook, tester guides |
| `qa-output/` | the tester's reports (not in git); read only |

## Stacks (Docker)

| Port | Project | Rule |
|---|---|---|
| 5185 (hrms-test.instavivai.com) | `hrms-e2e`, the client's live company | Never touch unless the owner asks. Back up first; start only with `-f docker-compose.e2e.yml -f docker-compose.5185.yml` |
| 5195 (local only, no Cloudflare since 2026-12-23) | `hrms-e2e2`, test company of the human testers | Test env: deploy here first (rollback tags before each deploy) |
| 5205 | `hrms-runs`, the automated suites | Start for a full suite, stop after |
| 5215 | `hrms-audit`, the tester's (Codex) stack | See `AGENTS.md`; `bash scripts/tester_stack.sh update` builds this folder's code into it |

Docker has about 7.6 GB: never run all stacks plus a suite plus extra browsers at once.

## Checks

- Backend unit: `cd backend && .venv/Scripts/python -m pytest -m unit -q -p no:cacheprovider > log 2>&1` (about 15 min).
  Never pipe a test run into `tail`: it hides the exit code. Write to a log and read it.
- Frontend: `./node_modules/.bin/vite build --outDir <temp>`, `node scripts/check-i18n.mjs`,
  `node scripts/check-contrast.mjs`, `node scripts/build-app-map.mjs --check` (after any Sidebar change).
- Playwright: one worker only (`--workers=1`), on 5215 or 5205; see `AGENTS.md` for the environment variables.
- Per phase: unit and smoke tests, and every UI change also looked at in Chrome (not the Punch page: camera).

## Rules

- Plan each phase and build only after the owner's OK. Bug fixes the owner asks for can go ahead.
- Git: Claude stages on a branch and hands over the commit command; the owner runs `git commit`, `push`, `merge`.
- Never print or commit secrets (`.env*`, `FILES_KEY*`, `BACKUP_KEY*`, `SECRET_KEY`, model API keys, passwords).
  Demo test passwords stay in their fixture files; don't repeat them in chat.
- Comments: one short line or none. UI labels in Title Case. They/them for people.
- No duplicate code: reuse the shared components and services before writing new ones.
- Keep each file's line endings (many are CRLF): check with `file <path>` before and after editing.
- 5195 data decisions are Claude's; 5185 data and deploys are the owner's.
- UI text never promises AI chats are private: HR reviews AI questions and answers under AI Insights.

## Agents and skills

- `frontend-ui-engineer` (`.claude/agents/frontend-ui-engineer.md`): senior frontend UI/UX engineer for this app.
- `frontend-ui` skill (`.claude/skills/frontend-ui/SKILL.md`): the app's design system, patterns and UI checks.
