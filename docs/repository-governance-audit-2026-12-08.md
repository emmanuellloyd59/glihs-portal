# Repository Governance Audit — 2026-12-08

**Repository:** `emmanuellloyd59/glihs-portal`  
**Audited ref:** `main`  
**Audited commit:** `2383cf212d47bc9f4a009fee4f22f16a48c493cf`  
**Audit type:** Read-only repository and GitHub metadata review  
**Programme:** Digital Education Ecosystem — Stage 1, Prompt 06  
**Status:** Findings recorded; remediation and owner acceptance pending

## 1. Executive result

The repository already contains a substantial governance foundation introduced by merged PR #52. This prompt therefore extends and reconciles existing governance rather than replacing it.

The repository is a public GitHub project using Flask, Flask-Login, Flask-WTF, SQLite, Python `unittest`, and GitHub Actions. The default branch is `main`. The repository metadata reports administrator, maintain, pull, and push permissions for the connected account.

The current architecture is a transitional modular monolith: several domain capabilities are separate Python modules and Flask Blueprints, while the central `app.py` remains large and some legacy route modules still use namespace-based registration. This is not yet the explicit application/core/module structure described by ADR-0001 and the coding standards.

No code, database, pull request, branch protection, deployment, or production configuration was changed by this audit.

## 2. Repository inventory

- Main branch: `main`; last inspected commit: `2383cf2` (2026-11-28).
- Repository tree: 126 tracked entries at the inspected commit.
- Central entry point: `app.py` (approximately 161 KB).
- Domain modules include academic structure, assessment, authorization, identity memberships, institution subscriptions, school configuration, ERP, network, onboarding, student information, staff records, attendance and homework.
- UI: `templates/` and `static/`.
- Tests: 21 `test_*.py` modules under `tests/`.
- Documentation: governance, backlog, architecture/ADRs, standards, backup/recovery, and domain implementation guides.
- Dependencies in `requirements.txt`: Flask 3.0.3, Flask-Login 0.6.3, gunicorn 22.0.0, Flask-WTF 1.3.0, WTForms 3.2.2.
- No dedicated versioned `migrations/` directory or separate migration runner was visible in the inspected repository tree. Schema initialization and migration functions are present in application/module code.
- One GitHub Actions workflow was found: `.github/workflows/tests.yml`.
- The workflow runs `python -m unittest discover -s tests -v` on Python 3.11 and 3.14 for configured push, pull-request, and manual events.
- README documents `SECRET_KEY`, optional `INITIAL_ADMIN_USERNAME` / `INITIAL_ADMIN_PASSWORD`, and `DATABASE_PATH`.
- No committed Render blueprint or deployment manifest was found in the inspected root tree. Hosting configuration therefore requires a separate read-only review in the hosting account.

## 3. Governance already present

Merged PR #52 established:
- `CONTRIBUTING.md`
- `docs/engineering-governance.md`
- `docs/architecture/README.md` and ADRs 0001–0007
- `docs/standards/coding-and-repository.md`
- `docs/standards/api.md`
- `docs/standards/database-migrations.md`
- `docs/standards/security-and-testing.md`
- `docs/standards/acceptance-and-release.md`
- `docs/engineering-backlog.md`

The documents already define compatibility-first development, modular-monolith direction, school tenancy, scoped authorization, additive migrations, test expectations, PR traceability, and explicit release/merge approval. Do not create duplicate versions of these documents.

## 4. Verified repository and CI observations

### Main branch CI

GitHub Actions run #1432 for main commit `2383cf2` completed successfully. Both Python 3.11 and Python 3.14 jobs succeeded, including the regression-test step. This is evidence for that exact commit and run only; it is not a claim that tests were executed during this audit.

Run: https://github.com/emmanuellloyd59/glihs-portal/actions/runs/46087290436

### Open pull requests

- PR #51 — draft PostgreSQL compatibility foundation; open and not merged; based on `version-4/reconciled-main-2026-11-26`, not `main`. Keep isolated. PostgreSQL integration remains disabled unless separately approved.
- PR #67 — draft attendance and scheduling engine; open and not merged.
- PR #72 — school website engine/CMS; open and not merged.

PR #72 latest inspected run #1508 (Python 3.11) and run #1507 (Python 3.14) failed at the regression-test step. The 3.11 log reports 334 tests and 27 errors. Errors include missing `school_website_domains` table and missing `seo_json` column in test database setup. This is a concrete blocker for that PR, not evidence that main is failing.

PR #52, “Establish Digital Education Ecosystem engineering governance,” is already merged. Do not recreate its work.

### Branch protection

A direct branch-protection read was rejected by GitHub with HTTP 403 (“Resource not accessible by integration”). Branch protection is therefore **not verified** by this audit. Do not infer that it is enabled or disabled.

### Test status limitation

The main CI run above is historical. The current main combined-status endpoint returned no status entries. No local test suite was executed as part of this remote repository audit. A new CI run or local test execution must be explicitly initiated and observed before making a current test claim.

## 5. Architecture observations

- `app.py` remains the application entry point and directly constructs the Flask application.
- `school_network.py`, `school_onboarding.py`, `identity_memberships.py`, `authorization.py`, `school_configuration.py`, `institution_subscriptions.py`, and `school_erp.py` expose Blueprint factories.
- `staff_attendance.py` still exposes `register_staff_attendance_routes(ns)` and receives dependencies from a namespace. GitHub code search also found `register_staff_attendance_routes(globals())` in `app.py`.
- Existing governance prohibits new global namespace injection and calls for explicit application construction. This is a known migration gap, not a reason for a broad rewrite.
- School is the documented tenant boundary; campuses are school-owned units by default. Existing ADR-0002 explicitly states that route-by-route tenant isolation and production acceptance remain incomplete.
- ADR-0007 describes scoped RBAC/ABAC but records remaining legacy route integration and security review work.

## 6. Database and migration observations

SQLite is the current baseline. `app.py` includes startup schema initialization and several legacy table-rebuild migrations. Inspected functions include migration paths that:
- create temporary replacement tables;
- copy existing rows and identifiers;
- drop the old table;
- rename the replacement;
- temporarily disable SQLite foreign-key enforcement during part of initialization.

These migrations may have been written to preserve data, and tests exist, but their presence means they must be reviewed individually against the stricter governance requirement for non-destructive changes. A code-level copy statement is not sufficient proof of preservation. Required evidence includes legacy fixture coverage, row/key reconciliation, foreign-key checks, transaction behavior, repeat-run behavior, and recovery rehearsal. No migration was executed during this audit.

## 7. Prompt 06 deliverable reconciliation

| Required deliverable | Existing source | Audit result |
|---|---|---|
| Engineering governance document | `docs/engineering-governance.md` | Exists; retain and extend |
| Architecture governance policy | Governance + ADR register | Exists |
| Engineering standards guide | `docs/standards/*` | Exists |
| Security governance checklist | Security standards | Checklist-format deliverable added separately |
| Development workflow | `CONTRIBUTING.md` | Exists |
| Git and PR policy | Coding + acceptance standards | Exists |
| Testing and QA standards | Security/testing standards + CI | Exists |
| Documentation standards | Governance/CONTRIBUTING | Present; maintain as implementation changes |
| Deployment/release governance | Acceptance/release + backup/recovery docs | Exists; hosting-specific validation pending |
| Technical debt register | Backlog has technical work items | Dedicated register added separately |
| ADR template | Architecture README | Exists |
| Risk management register | No dedicated register found | Added separately |
| Master 60-prompt roadmap | Backlog is implementation-item based | Exact prompt sequence added separately |
| Stage completion/approval criteria | Acceptance/release standards | Stage-specific gate added separately |

## 8. Audit limitations

This audit used GitHub repository metadata, the main-branch tree, selected file contents, PR metadata, workflow runs and selected logs. It did not:
- clone or execute the repository locally;
- inspect private Render settings, environment values, live database contents or backups;
- verify actual production storage persistence;
- complete a route-by-route authorization/tenant audit;
- execute migration or restore rehearsals;
- inspect branch protection because the API denied access;
- perform a browser, accessibility, penetration or performance assessment.

## 9. Required next actions

1. Keep the governance documents from PR #52 as the source of truth.
2. Use the accompanying risk, technical-debt, security-checklist, 60-prompt roadmap and stage-gate documents.
3. Resolve the PR #72 test database initialization errors on its own feature branch before acceptance.
4. Keep PR #51 isolated and PostgreSQL disabled.
5. Review table-rebuild migrations and prove preservation/recovery before any production use.
6. Continue modular extraction incrementally; do not rewrite `app.py` wholesale.
7. Do not begin additional Stage 2 implementation until Stage 1 architecture deliverables are formally reviewed and approved. Existing Stage 2-related code already present on main is preserved; this audit does not revert it.

**Audit conclusion:** Prompt 06 has a strong existing baseline from PR #52, but full acceptance requires the supplementary registers and roadmap in this change, resolution or formal ownership of critical risks, and explicit project-owner review. No production-readiness claim is made.


## 9. Subsequent Stage 1 verification addendum — 2026-12-08

After the historical baseline audit above, Prompts 02–05 were completed as separate documentation-only PRs and merged sequentially: [PR #74](https://github.com/emmanuellloyd59/glihs-portal/pull/74), [PR #75](https://github.com/emmanuellloyd59/glihs-portal/pull/75), [PR #76](https://github.com/emmanuellloyd59/glihs-portal/pull/76), and [PR #77](https://github.com/emmanuellloyd59/glihs-portal/pull/77). Each PR's Python 3.11 and Python 3.14 regression jobs passed on its exact PR head before merge. Prompt 04's final corrected commit was `8c3bfea6809a51ef461945e206728d800499aed8`; its merge commit is `0a762e43274faa315843816dc723dbe00c1130f3`. Prompt 05's PR head was `3edf21487d2fa4dfd4742a42f85c9e7c3b8540f0`; its merge commit is `53ebb1a6a920ecefa484db668bfb0e11248224c0`.

This addendum does not retroactively change the historical audit baseline in Sections 1–8. It records PR-head CI evidence only; a separate post-merge `main` workflow result must be checked before describing main as green. Prompt/stage owner acceptance remains pending. PR #51 remains excluded and PostgreSQL disabled; PR #72 remains excluded pending its own failure diagnosis and passing tests.
