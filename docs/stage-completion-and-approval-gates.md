# Stage Completion and Approval Gates

**Programme:** Digital Education Ecosystem — 10 stages / 60 prompts  
**Authority:** Project owner  
**Status:** Mandatory governance policy  
**Related documents:** `docs/engineering-governance.md`, `docs/standards/acceptance-and-release.md`, `docs/security-governance-checklist.md`, `docs/master-60-prompt-roadmap.md`

## 1. Prompt-level completion

A prompt is not complete merely because code or documentation exists. Record:
1. Exact prompt number and title.
2. Requirement and scope.
3. Existing behavior inspected before change.
4. Relevant ADRs and dependencies.
5. Changed repository paths and commit SHA.
6. Schema/migration impact and recovery approach.
7. Focused tests and exact results.
8. Full CI run for the exact commit and supported Python matrix.
9. Tenant/security review where applicable.
10. Manual browser, accessibility, operational or restore evidence where relevant.
11. Known limitations and residual risks.
12. Project-owner acceptance.

## 2. Prompt state transitions

- **Not started → Prepared:** scope, dependencies, audit and acceptance criteria are documented.
- **Prepared → In progress:** required approvals for the work are obtained and a focused branch exists.
- **In progress → Implemented:** code/documentation exists, but verification may remain.
- **Implemented → Verified:** required automated and manual evidence passes on the exact commit.
- **Verified → Accepted:** all criteria pass, residual risks are addressed or explicitly accepted, and the owner approves.
- **Any state → Blocked:** a dependency, failing test, security issue, missing approval or unsafe migration prevents progress.
- **Accepted → Superseded:** only through an approved replacement decision; preserve historical evidence.

Do not skip a state to make the programme appear complete.

## 3. Universal stage exit criteria

Every stage must satisfy all applicable items:

### Architecture and scope
- [ ] All six prompts are completed in the established order.
- [ ] Stage objectives, dependencies, deliverables and boundaries are documented.
- [ ] Required ADRs are accepted and implementation status is stated accurately.
- [ ] No unapproved framework, database, microservice or repository change is introduced.

### Compatibility and data
- [ ] Existing accounts, identifiers, records and workflows are preserved.
- [ ] Migrations are additive/idempotent where feasible and tested against legacy fixtures.
- [ ] Row counts, identifiers, foreign keys, ownership and business invariants are reconciled.
- [ ] Backup and recovery are verified for data-impacting work.
- [ ] No destructive production operation is performed without explicit approval.

### Security and quality
- [ ] Security checklist is completed for each affected capability.
- [ ] Authentication, authorization and school/campus scope are tested server-side.
- [ ] Positive, negative, duplicate, invalid and cross-tenant tests are present as relevant.
- [ ] Focused tests and full regression suite pass on the exact commit.
- [ ] Required CI matrix passes; failing or cancelled runs are not treated as passing.
- [ ] Accessibility, browser, mobile, performance or operational checks are recorded where relevant.
- [ ] No unresolved critical security or data-integrity defect remains.

### Delivery and approval
- [ ] Documentation and backlog evidence match the implementation.
- [ ] Technical debt and risk registers are updated.
- [ ] PR is focused and reviewable, with rollback/recovery notes.
- [ ] Required reviewers have completed review.
- [ ] Project owner records explicit stage acceptance.
- [ ] Merge and deployment remain separate actions requiring explicit authorization.

## 4. Stage-specific exit gates

| Stage | Additional mandatory exit evidence |
|---|---|
| 1. Platform Architecture and Foundation | Approved target architecture, tenant boundary, database/domain model, module boundaries, governance, ADR register, exact 60-prompt roadmap and owner sign-off |
| 2. School Network and Institutional Foundation | Independent institution identity, school/campus ownership, platform-vs-school authority, lifecycle and cross-school isolation tests |
| 3. International Onboarding and School Configuration | Resumable secure onboarding, country-configurable requirements, configuration versioning, regional settings, entitlements and independent tenant settings |
| 4. Student Information and Admissions Management | Student/guardian ownership, admissions lifecycle, transfers/history, document privacy and safe import/export evidence |
| 5. Academic Management and Curriculum Engine | Multiple curriculum structures, configurable academic periods, historical snapshots, enrollment/progression and schedule integrity |
| 6. Staff, Attendance and School Operations | Staff lifecycle and least privilege, assignment scope, attendance/leave integrity, offboarding and audit history |
| 7. Learning Platform and Assessment | Learning-material access controls, assignment lifecycle, reproducible grading, report publication and student/parent privacy |
| 8. School ERP and Education Finance | Reconciled financial transactions, correction/refund controls, audit trail, duplicate protection, inventory ownership and tested recovery |
| 9. Communication, Websites and Digital Services | Private/public separation, safe messaging, recipient consent/scope, content sanitization, verified domains and integration credential controls |
| 10. Intelligence, Marketplace and Enterprise Readiness | Permission-aware analytics, AI governance, marketplace controls, security/compliance review, performance tests, monitoring, disaster-recovery drill and controlled-launch approval |

## 5. Mandatory Stage 1 gate

Stage 2 implementation must not be expanded until Stage 1 prompts 01–06 are reviewed and approved as a coherent architecture baseline.

The Stage 1 review must specifically confirm:
- the existing-system audit is accurate for the reviewed commit;
- the platform architecture remains a modular monolith unless an approved ADR says otherwise;
- the tenant boundary and school/campus ownership are explicit;
- the database/domain model preserves legacy IDs and records;
- module boundaries and extraction order are feasible;
- the governance, security checklist, risk/debt registers and exact roadmap are accepted;
- incomplete PostgreSQL integration remains disabled;
- unresolved migration and tenant-isolation risks have owners and release blocks.

Existing Stage 2-related code already present on `main` is preserved. This gate is prospective: it prevents additional Stage 2 implementation and does not authorize rollback of previously merged work.

## 6. Approval record template

- Stage number and name:
- Prompts included:
- Reviewed main/feature commit(s):
- PR(s):
- Architecture/ADR references:
- Test and CI evidence:
- Migration/backup/recovery evidence:
- Security checklist:
- Risk/debt items still open:
- Accepted residual risks and rationale:
- Reviewer(s):
- Project-owner decision: **Approved / Rejected / Deferred**
- Approval date:
- Conditions and next permitted prompt:

## 7. Prohibited shortcuts

- A green CI run alone does not approve a stage.
- A merged PR does not prove production readiness.
- A deployment does not prove tenant isolation or durable storage.
- A migration script does not prove safe migration or rollback.
- An empty risk register does not prove absence of risk.
- Stage order cannot be changed to bypass an unresolved dependency.
- No merge, production migration, deployment, database reset or destructive action is authorized by this policy alone.
