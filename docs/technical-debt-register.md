# Technical Debt Register

**Repository:** `emmanuellloyd59/glihs-portal`  
**Baseline:** main commit `2383cf212d47bc9f4a009fee4f22f16a48c493cf`  
**Last reviewed:** 2026-12-08  
**Status:** Initial evidence-based register; owners and target dates require project-owner assignment.

Priority meanings: **P0** immediate safety/security/data-integrity blocker; **P1** high-risk before the affected capability is accepted or released; **P2** planned structural improvement; **P3** low-risk maintenance. Priority is not a claim that exploitation or data loss has occurred.

| ID | Area / evidence | Impact | Priority | Proposed resolution | Dependencies / acceptance evidence | Status |
|---|---|---|---|---|---|---|
| TD-001 | Central `app.py` is approximately 161 KB and constructs the Flask app directly | Concentrated routing, schema and startup responsibilities increase change risk | P1 | Extract explicit application construction and shared core contracts incrementally; retain `app.py` compatibility entry point | ADR-0001; route map and startup regression tests | Open |
| TD-002 | `staff_attendance.py` uses `register_staff_attendance_routes(ns)`; app registration passes `globals()` | Hidden dependency coupling and difficult isolation | P1 | Replace namespace registration with explicit dependency contracts or a Blueprint factory in a focused PR | Existing route behavior, role tests, attendance tests, no circular imports | Open |
| TD-003 | Legacy table-rebuild migrations use temporary tables, `DROP TABLE`, rename and temporary FK disablement | Data/relationship loss risk if a migration fails or a dependency is omitted | P0 | Inventory each rebuild; add legacy fixtures, row/ID/relationship reconciliation, foreign-key checks and tested recovery; replace future rebuilds with additive alternatives where feasible | Disposable DB rehearsal and explicit approval before production migration | Review required |
| TD-004 | PR #72 CI failed with 27 errors; missing `school_website_domains` and `seo_json` in test DBs | Website capability is not verified; test fixtures do not initialize the required schema consistently | P1 | Align application and test initialization; make module migrations explicit/idempotent; rerun both Python matrix jobs | PR #72, tests/test_school_websites.py, cross-tenant public-site tests | Open |
| TD-005 | Tenant isolation route-by-route acceptance remains incomplete per ADR-0002 and README | Cross-school disclosure or mutation risk if any legacy path lacks server-side scope | P0 | Build resource/path inventory and test reads, writes, joins, search, aggregates, exports, downloads and background work | ADR-0002; two-school negative tests; security review | Open |
| TD-006 | Some domain modules use Blueprints while others retain direct route registration; explicit `application/`, `core/`, `modules/` extraction remains a target | Inconsistent boundaries make cross-module changes harder to review | P2 | Extract only when a bounded feature is touched; keep routes → services → repositories direction | ADR-0001; import-boundary and compatibility tests | Open |
| TD-007 | Schema initialization is embedded in application/module startup code; no dedicated migration directory/runner was found in inspected tree | Migration ordering, serialization and deployment control are harder to audit | P1 | Design an explicit migration inventory/runner only after reviewing current initialization; do not introduce a second competing mechanism | Database standards; migration inventory; startup and repeat-run tests | Open |
| TD-008 | README states SQLite persistence depends on hosting storage and requires verification | Redeploy/restart may risk data durability if the mounted storage arrangement is not persistent | P1 | Verify current Render disk/database configuration and rehearse backup/restore; document exact deployment arrangement | Hosting-account review and restore evidence | Open |
| TD-009 | CI runs unittest only; no measured coverage, lint or static-analysis gate is configured | Some defects may not be detected automatically | P2 | Establish a measured baseline before proposing tools or thresholds; retain current workflow until approved | Project-owner approval; justified tooling and runtime compatibility | Open |
| TD-010 | API standards describe future versioning; not every existing API/page route has a unified contract inventory | Client integrations may depend on undocumented behavior | P2 | Inventory existing routes; document external contracts when a real consumer exists; do not version HTML routes gratuitously | API standards; contract tests | Open |
| TD-011 | Branch protection could not be verified because GitHub returned 403 for the protection endpoint | Required-review and protected-main controls are unknown | P1 | Have repository owner inspect main protection/rulesets in GitHub settings and record evidence | Owner-accessible settings review | Unknown |
| TD-012 | README still calls the product a development preview and prohibits real student data | Risk of overclaiming production readiness | P1 | Preserve this release classification until all security, tenant, backup, browser and staging gates pass | Release acceptance standards | Open |

## Management rules

- Do not fix debt through broad rewrites or mass formatting.
- Every item must be linked to a backlog ID/PR when implementation begins.
- Reassess priority when evidence changes.
- Close an item only with a commit, tests/CI evidence and acceptance record.
- Do not mark an issue resolved merely because a module or test file exists.
- Do not execute production migrations, merge PRs or deploy as a debt-remediation shortcut.
