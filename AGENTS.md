# Engineering execution rules

- Follow the original approved 31-section MASTER scope and canonical requirements.
  The founder approved continuous accelerated execution on 2026-11-28; Administration
  V2 is deferred until after completion and launch of the original platform.
- Resume from the actual branch, commit, and working tree. Use PROGRESS.md for
  the next executable action, IMPLEMENTATION_PLAN.md for dependencies, and
  PROJECT_SPEC.md for scope and evidence links. Preserve unrelated work.
- Use focused checks during development. Before accepting an implementation
  package, separately review security and correctness, run scripts/verify.py,
  and observe exact-source hosted PostgreSQL/container checks when applicable.
- Record the source revision, working tree, evidence, remaining dependencies,
  and next action at each checkpoint. Record measured time and available
  consumption only; mark unavailable metrics explicitly. Continue independent
  approved work while founder decisions are pending. Never bypass usage limits.

- Work only on `feature/crypto-analysis-validation`. Never merge or push to main.
- Preserve the FastAPI / Pydantic / SQLAlchemy backend, sequential AnalysisService
  pipeline, and React / TypeScript / Vite frontend. Reuse existing components.
- Spot-only analytical scope; no automatic trading, order execution, leverage, or
  unsupported profitability claims. SELL is analytical direction, not short execution.
- Synthetic fixtures must remain explicitly labeled. Never fabricate live data,
  metrics, or validation evidence. No unlicensed commercial data integration.
- Confidence is uncalibrated analytical quality until independent validation supports
  calibration. AI narratives cannot override deterministic validation or safety.
- Use only closed candles available at the decision time. Test historical prefixes,
  pivot confirmation, evidence-family independence, and risk rejection.
- Never hide failing checks. Distinguish project defects from environment limitations.
- Update PROJECT_SPEC.md, IMPLEMENTATION_PLAN.md, and PROGRESS.md as evidence changes.
- Keep changes scoped; preserve unrelated working-tree changes.
- Unknown product permissions, providers, and administrative roles remain Decision
  Required, not invented requirements.
- Backend (from backend): `.venv/Scripts/python -m pytest`,
  `.venv/Scripts/python -m ruff check .`,
  `.venv/Scripts/python -m black --check .`,
  `.venv/Scripts/python -m compileall -q app`.
- Frontend (from frontend): `pnpm install --frozen-lockfile`,
  `pnpm exec tsc --noEmit`, `pnpm build`, `pnpm lint`,
  `pnpm format:check`; run test scripts once available.
- A passing build is not product acceptance. Report tested behavior and remaining
  requirements before requesting CTO review.
