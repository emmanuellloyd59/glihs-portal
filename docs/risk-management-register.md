# Risk Management Register

**Repository:** `emmanuellloyd59/glihs-portal`  
**Baseline:** main commit `2383cf212d47bc9f4a009fee4f22f16a48c493cf`  
**Last reviewed:** 2026-12-08  
**Owner:** Project owner to assign accountable individuals  
**Status:** Initial register; review at each prompt, PR and release gate.

Scales: Likelihood and impact are Low / Medium / High. Priority is the resulting engineering attention, not a quantified actuarial score.

| ID | Risk | Likelihood | Impact | Priority | Mitigation / required evidence | Trigger / status |
|---|---|---|---|---|---|---|
| R-001 | A schema rebuild or interrupted migration could damage existing accounts, records or relationships | Medium | Critical | P0 | Migration-by-migration legacy fixtures; backup; ID/row/relationship reconciliation; FK check; failure/recovery rehearsal; explicit production approval | Reassess before any migration touching populated tables; open |
| R-002 | An unscoped legacy route, export, join or file path could expose another school's data | Medium | Critical | P0 | Route/resource inventory; server-derived tenant context; two-school allow/deny tests; security review | No real student data or production multi-school approval until closed; open |
| R-003 | PR #72 school website branch has test DB schema failures (27 errors in latest inspected 334-test run) | High | High | P1 | Correct test/application schema initialization; rerun full 3.11/3.14 matrix; review public-site tenant boundaries | PR #72 cannot be accepted while CI fails; open |
| R-004 | SQLite data may not persist across host restart/redeploy if storage is ephemeral or misconfigured | Medium | Critical | P1 | Inspect actual Render storage configuration; backup and restore rehearsal; persistence test across controlled staging restart | Before any production data or release; unverified |
| R-005 | Incomplete PostgreSQL work may be mistaken for supported database integration | Medium | High | P1 | Keep PR #51 draft/separate; no production provider switch; require ADR, dual-engine strategy and explicit approval | Any database configuration change; open |
| R-006 | Namespace-injected route modules and large app entry point can create hidden coupling/regressions | High | Medium | P2 | Explicit dependency contracts; small module extraction; route compatibility tests | When touching affected module; open |
| R-007 | Main branch protection and required-review rules are unknown to this audit | Unknown | High | P1 | Owner checks GitHub branch protection/rulesets and records settings; audit API access was denied (403) | Before relying on automated merge controls; unknown |
| R-008 | Existing Stage 2-related code has already been merged while Stage 1 prompt-level approval remains pending | Medium | High | P1 | Preserve existing code; freeze further Stage 2 scope; perform formal Stage 1 review and retrospective dependency/security check | Before new Stage 2 implementation; open |
| R-009 | International deployments may apply incorrect country, currency, time-zone, privacy or academic assumptions | Medium | High | P1 | Country-configurable rules; no Liberia-only assumptions; legal/privacy review by jurisdiction before launch | New country onboarding/release; open |
| R-010 | Sensitive student, guardian, staff or finance data may be exposed through logs, exports, files or analytics | Medium | Critical | P0 | Data minimization; authorization on exports/downloads; redaction; audit events; fictional test data; security review | Any sensitive-data feature; open |
| R-011 | Open feature branches and stacked PRs may be based on stale or divergent commits | Medium | High | P2 | Verify base/head ancestry and CI on exact PR head; rebase only in an approved branch workflow; no automatic merge | Before integration; open |
| R-012 | Test success may be overstated as production readiness | Medium | High | P1 | Report exact commit/run/Python matrix; separate automated tests from browser, backup, storage and security evidence | Every acceptance/release report; controlled by policy |

## Risk treatment rules

1. P0 risks block acceptance of the affected sensitive capability and block production use.
2. P1 risks require a documented mitigation plan and owner before the dependent stage/release is accepted.
3. Accepting residual critical/high risk requires explicit written project-owner approval and a documented reason; legal/privacy risks also require appropriate jurisdictional review.
4. Risk acceptance does not authorize a database reset, destructive migration, merge or deployment.
5. Review this register at every Stage gate and whenever a security, data, hosting or CI incident occurs.
