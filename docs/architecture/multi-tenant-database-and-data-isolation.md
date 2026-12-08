# Prompt 03 — Multi-Tenant Database and Data Isolation Architecture

**Programme:** Digital Education Ecosystem  
**Repository:** `emmanuellloyd59/glihs-portal`  
**Baseline:** Prompt 02 merge `6ac73df9a95adbe3e586fc9535388986e69f3a88`  
**Current persistence:** SQLite  
**Decision status:** Proposed architecture for project-owner review; no production database or schema change is authorized

## 1. Purpose and scope

Define a database and data-isolation strategy for the existing Flask application as it evolves into a multi-school Digital Education Ecosystem. This design builds on Prompt 01, Prompt 02, ADR-0002 and the existing database/migration standards.

This is an architecture and code-inventory deliverable. It does not:
- add, drop, rename, rebuild or backfill database tables or columns;
- run migrations against development, staging or production data;
- enable PostgreSQL or change PR #51;
- claim that every route or table is currently tenant-safe;
- authorize onboarding additional real schools or storing additional real student data;
- change hosting, backups, secrets, services or deployments.

The repository's multi-school isolation plan explicitly says isolation is planning-only and not complete. That remains the operational safety position until end-to-end verification and owner approval.

## 2. Current-state findings from repository inspection

The following are source-code findings from the `main` branch at the stated baseline. They are not a direct inspection of a live production database, and they do not prove the production schema is identical to a test database.

### 2.1 Existing foundation

- `app.py` configures one SQLite database path through `DATABASE_PATH`, defaulting to `instance/glihs.db`.
- `get_db_connection()` opens SQLite connections and enables `PRAGMA foreign_keys = ON` on that connection.
- `initialize_database()` creates/upgrades core tables and contains compatibility migrations.
- A `schools` registry exists; the legacy school is seeded with stable ID 1.
- The core owner backfill assigns legacy school-owned rows to school 1 and leaves platform super-admin users without a school assignment.
- The application already has school membership, campus, school configuration, scoped authorization, academic structure, assessment, staff, student information, subscription and school-network modules.
- ADR-0006 separates global user identity from school-scoped memberships while retaining legacy user fields for compatibility.
- ADR-0002 defines school as the tenant boundary and campus as a child organizational unit by default.
- Several newer module schemas already use composite keys or composite foreign keys for school/campus consistency. The pattern is not uniformly applied across the older core schema.

### 2.2 Material schema and migration risks observed in source

1. The legacy `users` table carries `school_id` and `role` compatibility fields even though global identity and school membership are now separate concepts. These fields must not be treated as the canonical authorization source.
2. `students`, `grades` and `report_cards` have dedicated rebuild-style compatibility migration functions. `migrate_users_table()` also creates a replacement table, copies records, drops the old table and renames the replacement. These operations require especially careful migration rehearsal and recovery planning.
3. Core tables such as `student_finances`, `attendance` and `audit_log` are initially declared without `school_id`; the initialization path later adds and backfills the column. An additive SQLite column operation does not automatically provide the same composite ownership guarantees as a newly designed table constraint.
4. Core child relationships commonly reference a parent by its single ID (for example student references) rather than enforcing that the child's `school_id` equals the parent's `school_id` through a composite foreign key.
5. Some newer module schemas already implement stronger composite ownership relationships, including identity/membership, configuration and staff-related structures. Other tables have a school key but no equivalent composite foreign-key declaration in their creation SQL.
6. `finance_payments` includes `school_id` and `student_id`; the source declaration references the student by ID, so the schema declaration alone does not prove that both belong to the same school.
7. Some onboarding/configuration records are global catalogs or platform workflows, while other records are school-owned. They require explicit scope classification; adding `school_id` indiscriminately would be incorrect.
8. The onboarding notification outbox table declaration does not include a school key. Its ownership must be resolved explicitly: platform-wide messages may remain platform-owned, while school-targeted messages must carry validated tenant metadata and be delivered only within that tenant.\n9. The current migration standards require additive, idempotent migrations, backup/restore rehearsal, row and relationship validation, serialized migration execution and explicit approval before production execution. Existing startup initialization and rebuild-style operations deserve a separate review before any new tenant migration is proposed.

These findings establish a concrete gap between having tenant columns and proving relational tenant isolation.

## 3. Database strategy comparison

| Strategy | Advantages | Costs and risks for this repository | Decision |
|---|---|---|---|
| Shared database, shared tables, explicit `school_id` tenant key | Fits the existing schools registry, shared global identities, multi-school memberships and current SQLite schema; supports cross-school platform administration without cross-database identity joins; one migration/backup path | Requires every tenant-owned query and relationship to enforce scope; noisy-neighbor and shared-failure risks; stronger constraints and exhaustive tests are essential | **Recommended target for the current product phase** |
| Separate database per school | Stronger physical separation and per-school restore/hosting options | Requires trusted database routing, central identity/registry plus school databases, cross-database workflows, per-school migration/backup orchestration and operational complexity; conflicts with the current single-file SQLite architecture and shared identity model | Defer; reconsider only for contractual isolation, residency or scale requirements |
| Separate schema per school | Can provide namespace separation on selected relational engines | Not a practical SQLite tenant strategy; schema provisioning, migration fan-out and shared identity still need design; does not replace authorization | Not selected |
| Hybrid shared plus dedicated databases | Allows selected large or regulated tenants to be isolated physically | Highest complexity: routing, tenant placement, migration/version skew, cross-tenant reporting and restore orchestration | Future option only after measurable requirements and a separate ADR |

### Recommendation

Adopt a **shared relational database with shared tables and a mandatory school ownership key for school-owned data** as the target model for the current phase. Retain SQLite as the existing runtime and compatibility baseline while the implementation is audited and incrementally hardened.

This is a proposed architecture decision, not permission to activate a new database engine. A future PostgreSQL move requires a separate approved and rehearsed workstream. PR #51 remains separate and disabled.

## 4. Canonical ownership and tenant context

### 4.1 Ownership classes

Every persisted entity and file must be assigned exactly one primary ownership class:

- **Platform-owned:** ecosystem-wide policy, global service catalog, platform operator records and platform-level audit/configuration.
- **Organization-owned:** a school group/network and explicitly authorized shared governance metadata. Group ownership does not automatically grant access to member-school student or finance data.
- **School-owned:** the default tenant-owned business record, including students, staff assignments, finance, academic records, school configuration and school communications.
- **Campus-scoped:** a school-owned record optionally restricted to one campus. It remains owned by the school; the campus must belong to the same school.
- **Global identity:** account credentials and authentication identity. School authority is granted by a separate active membership, not by the global identity row.
- **Derived/aggregate:** reports, caches, search indexes and analytics. Each derived record must retain source ownership/provenance and be permission-filtered at read time.

A record may have a campus scope in addition to its school owner. It must not have ambiguous or inferred ownership.

### 4.2 Tenant context lifecycle

1. Authenticate the global identity.
2. Resolve the selected active membership from trusted database state.
3. Verify membership status, school lifecycle and optional campus ownership/status.
4. Construct a server-side request tenant context containing the school ID, optional campus ID, identity ID, membership ID and authorization scope.
5. Pass that context explicitly to application services and repositories.
6. Revalidate authorization for each protected operation; a cached context is not a substitute for checking revoked/suspended memberships.
7. Clear or reject context when membership is absent, inactive, inconsistent or unauthorized.

Client-supplied school, campus, membership or resource IDs are selectors only. They must never create or elevate authority. Missing tenant context must fail closed for school-owned operations.

Background jobs, scheduled work, exports and notifications must carry an explicit validated tenant and actor/service context. They must not infer a tenant from a global worker session or a record supplied without ownership verification.

## 5. Relational tenant-integrity model

### 5.1 Required key pattern

For a school-owned parent table, expose a unique candidate key on `(school_id, id)`, even when `id` remains the stable primary key. For a child that references that parent, store the same `school_id` and enforce a composite foreign key:

```sql
UNIQUE (school_id, id)
FOREIGN KEY (school_id, parent_id)
    REFERENCES parent_table (school_id, id)
```

The exact SQLite-compatible DDL must be validated against the actual legacy schema before implementation. The example is a design pattern, not a migration script.

This prevents a child row for School A from pointing at a parent row belonging to School B, even when application code contains a defect.

### 5.2 Campus consistency

Where a record is campus-scoped:
- store both `school_id` and `campus_id`;
- enforce `(school_id, campus_id)` against a unique key on `campuses(school_id, id)`;
- verify campus status and membership authorization in application services;
- keep school-level records' campus value explicitly null where allowed;
- never use campus ID alone as a tenant boundary.

### 5.3 Global identity and membership consistency

- Keep `users.id` stable as the global identity key.
- Keep credentials, password hashes and global account status on the identity.
- Treat `school_memberships` as the authority for school and optional campus membership.
- A school-owned resource references a membership/identity only with an explicit same-school ownership rule where applicable.
- Preserve legacy `users.school_id` and `users.role` as compatibility fields until all dependent routes and account workflows have been migrated and tested.
- Do not create a second competing identity or role system.

### 5.4 Tenant-aware uniqueness

A business identifier that is allowed to repeat in different schools must be unique within its tenant, for example `UNIQUE(school_id, admission_number)`. Apply the same rule to employee numbers, class/subject codes and other school-defined identifiers where product rules permit repetition.

Global identifiers such as the existing login username remain globally unique unless a separate identity/login design is approved. Do not weaken global uniqueness merely to make tenant-local business identifiers work.

## 6. Query and operation isolation contract

Every repository/service operation involving school-owned data must require a validated tenant context and include ownership conditions in the database operation itself.

The contract covers:
- single-record reads and updates, including guessed IDs and direct URLs;
- list pages, dropdowns, autocomplete, search and pagination;
- counts, dashboards, analytics, aggregates and report generation;
- joins across students, guardians, staff, classes, attendance, assessments and finance;
- create/update/delete operations and bulk imports;
- exports, downloads, uploaded-file metadata and generated documents;
- notifications, messaging, scheduled tasks and background workers;
- audit trails, support access and administrative tools.

A route hiding a link or a template filtering a list is not an isolation control. A service must not accept an untrusted `school_id` and use it without membership and policy validation. For ordinary school users, inaccessible foreign-school records should normally behave as not found where disclosing existence would be unsafe.

Platform-level cross-school reporting must be an explicit, permissioned platform operation, not an accidental consequence of querying shared tables without a school filter.

## 7. Indexing and performance principles

- Lead common tenant-owned lookup indexes with `school_id`, followed by the actual filter/order columns, e.g. `(school_id, student_id, academic_year)`.
- Add `campus_id` after `school_id` for campus-filtered access patterns where justified.
- Index foreign-key columns and membership-resolution paths.
- Scope uniqueness to the correct ownership boundary.
- Avoid duplicating indexes already supplied by primary/unique constraints; confirm using the actual SQLite query planner and production-like fixtures.
- Review high-volume tables such as audit events, attendance, finance, notifications and assessment history separately.
- Use `EXPLAIN QUERY PLAN` and representative multi-school datasets before claiming performance improvement.

No index should be added in this documentation-only prompt.

## 8. SQLite integrity and future database evolution

### Current SQLite requirements

- Keep SQLite as the current supported runtime.
- Continue enabling and verifying `PRAGMA foreign_keys = ON` on every connection.
- Add integrity tests for `PRAGMA foreign_key_check` and explicit cross-school insert rejection.
- Validate SQLite DDL rebuild behavior and transaction semantics for each affected table; do not assume all DDL operations roll back identically.
- Use a serialized migration process rather than allowing multiple web workers to race schema changes.
- Verify backup consistency and restore into a separate disposable database before any valuable database migration.
- Do not copy a live database file while writes are in progress without a consistent backup procedure.

### PostgreSQL is a future option, not current status

A future PostgreSQL adoption must have a separate ADR and a tested compatibility plan for driver behavior, placeholders, generated IDs, transaction semantics, migrations, connection pooling, backups, restore, observability and rollback.

Row-level security (RLS) may provide defense in depth only after:
- policies exist for every relevant tenant-owned table;
- the application sets tenant context safely for every transaction;
- connection-pool reuse cannot leak one tenant's context to another;
- the ordinary application role is not a policy-bypassing owner/superuser;
- tests prove isolation for reads, writes, joins, aggregates and background work.

Do not claim PostgreSQL RLS is active in the current SQLite application. Do not enable PR #51 as part of Prompt 03.

## 9. Migration and rollout strategy

No production migration is included in this prompt. Any later implementation must use staged, reversible, evidence-backed work:

1. Inventory every table, column, index, trigger, foreign key, route, service, raw SQL query, export, file operation and job.
2. Classify ownership and document the expected tenant behavior for every entity.
3. Build a disposable database fixture from a representative legacy schema; never use production data for exploratory tests.
4. Record pre-migration row counts, IDs, uniqueness, foreign-key results, financial aggregates and publication states.
5. Design additive columns, unique candidate keys and composite foreign keys. Do not drop or reinterpret old columns in the same step.
6. Map existing single-school records explicitly to the existing legacy school ID. Do not guess ownership from names or client values.
7. Rehearse table rebuilds and backfills on disposable copies; preserve all primary keys, password hashes, relationships and history.
8. Validate post-migration counts, identifiers, constraints, indexes and business totals.
9. Run cross-school negative tests and the full regression suite on supported Python versions.
10. Rehearse recovery/restore into a separate disposable database and document forward-recovery where reverse migration is unsafe.
11. Obtain specific project-owner approval before any production migration, cutover or deployment.
12. Record migration version, operator, timestamp, evidence and recovery reference without logging secrets or sensitive student data.

Prefer additive compatibility windows: introduce new ownership structures, dual-read/dual-write only when rigorously controlled, backfill and compare, switch reads, then remove legacy behavior only in a separately approved later change.

## 10. Required isolation test matrix

Use at least two fictional schools, two campuses per school where relevant, separate school administrators, teachers, students, guardians and platform operators.

| Area | Positive test | Negative test |
|---|---|---|
| Membership/context | Active member selects own school/campus | Guessed, revoked, suspended or foreign membership rejected |
| Student/guardian | Authorized staff sees own school student and verified guardian links | Cross-school student, guardian or enrollment link rejected |
| Academic | School member reads own class, subject, grade and timetable | Cross-school class, teacher or student join rejected |
| Attendance/assessment | Authorized scoped staff records and reads own results | Cross-school record ID or mismatched school/parent key rejected |
| Finance | Finance role sees own invoices/payments and balances | Cross-school payment, receipt, student or export rejected |
| Staff | School admin reads permitted staff and assignments | Foreign-school staff/profile/document rejected |
| Configuration/network | School admin manages own school/campuses/configuration | Foreign campus/configuration or group membership cannot be changed |
| Files/communications | Authorized tenant recipients access tenant-owned files/messages | Guessed file URL, notification ID or recipient cannot cross tenant |
| Analytics/exports | School report includes only authorized tenant rows | Filters, counts, aggregates and exports do not leak another school |
| Platform operations | Explicit platform permission supports approved cross-school operation and audit | School admin cannot exercise platform authority |
| Database constraints | Valid same-school child-parent relation inserts | Cross-school composite FK insert fails at database level |
| Migration/recovery | Legacy fixture upgrades preserving identifiers and totals | Invalid orphan/mismatched ownership blocks migration safely |

Tests must cover direct service/repository calls as well as HTTP routes. Test the ordinary application database role. Include missing-context and suspended-school cases. A passing happy-path test is not sufficient.

## 11. Current table-scope inventory and follow-up

This inventory is an initial source-code classification, not a complete database catalog or proof that every operation is safe.

| Source area | Examples observed | Prompt 03 implication |
|---|---|---|
| Core application | `schools`, `users`, `students`, `student_finances`, `grades`, `report_cards`, `attendance`, `audit_log`, `parent_student_links`, `class_timetable`, `teacher_class_assignments`, `finance_payments` | Audit legacy ownership columns, nullability, single-column FKs, uniqueness and every query; preserve legacy IDs |
| Identity/membership | `school_memberships`, `membership_invitations`, recovery and security-event tables | Keep global identity separate from membership; verify composite school/campus relationships and token scope |
| School network/configuration | `school_groups`, `campuses`, contacts, configuration/version/audit tables | Enforce same-school campus/group references; classify platform versus school configuration |
| Academic/assessment | academic years/periods, grade levels, classes, sections, subjects, enrollments, assessment and result tables | Ensure all parent-child links preserve school scope, not only tenant-local unique indexes |
| Student/staff | admissions, guardians, history, transfers, withdrawals, disciplinary records, documents, staff memberships/profiles/employment | Verify every sensitive relation and file/document access against school and optional campus |
| Learning/operations | homework assignments/submissions, learning materials, announcements, timetable | Verify assignment/student/class ownership and file/recipient scoping |
| Subscriptions/onboarding | plans, subscriptions, entitlements, onboarding applications/events, service catalog, notification outbox | Explicitly classify global catalogs, platform billing events and tenant-owned subscription/onboarding records |

### Confirmed follow-up concerns

- Several older core child tables use single-column foreign keys to `students` or `users`; tenant equality is not guaranteed by those declarations.
- `parent_student_links` stores a school ID, but its declared parent/student foreign keys are single-column references.
- `finance_payments` stores school and student IDs, but the declared student foreign key does not encode same-school equality.
- Some global/platform tables must remain global and must not receive a fabricated school owner.
- The source inventory is not yet exhaustive. Prompt 04 must use the ownership decisions here when defining canonical entities and relationships; Prompt 05 must define service/repository enforcement boundaries.

## 12. Decisions intentionally deferred

| Question | Owner prompt | Boundary |
|---|---|---|
| Canonical school, campus, identity, membership, student, enrollment, staff and academic entities and lifecycle relationships | Prompt 04 | Define the canonical domain model using this ownership strategy; do not duplicate the tenant registry |
| Flask module/package boundaries and service/repository implementation | Prompt 05 | Define how tenant context is passed and enforced without hidden global state or cross-module private SQL |
| Governance registers, quality gates and stage acceptance | Prompt 06 | Maintain risk/debt/approval traceability and formal acceptance |
| PostgreSQL adoption, RLS and any production engine cutover | Separate future ADR/workstream | No automatic activation or implicit approval through this design |

## 13. Proposed decision record

**Proposed ADR-0008 — Shared database with explicit school ownership keys**

- **Status:** Proposed; owner review required.
- **Decision proposal:** Retain a shared database and shared tables for the current product phase, with school as the default tenant, explicit `school_id` ownership, optional school-bound `campus_id`, global identity separated from memberships, and composite tenant-aware constraints wherever relationships cross school-owned entities.
- **Alternatives:** Database-per-school, schema-per-school and hybrid placement, as compared in Section 3.
- **Reasoning:** This aligns with the current SQLite deployment model, shared school registry, global identity/membership architecture and existing module schemas while avoiding premature multi-database operations.
- **Limitations:** Shared-database isolation depends on complete query/service enforcement and constraints; this proposal does not certify current tenant safety.
- **Approval boundary:** Owner acceptance is required before treating this as the binding database strategy. Production migration, PostgreSQL activation, RLS enablement and deployment each require separate explicit approval.

## 14. Prompt 03 acceptance criteria

Prompt 03 is ready for review when:
- current code and migration behavior have been inventoried without claiming access to a live production database;
- database alternatives are compared against the actual repository and operating model;
- the recommended tenant strategy is explicit and its approval status is honest;
- platform, organization, school, campus, global identity and derived-data ownership are distinguished;
- relational tenant-integrity and tenant-aware uniqueness patterns are specified;
- every data access path, background operation, file and export is covered by an isolation contract;
- migration, backup, restore, rollback/forward-recovery and production approval gates are documented;
- the isolation test matrix includes negative cross-school and database-constraint tests;
- existing SQLite remains the current baseline and PR #51 remains separate/disabled;
- no production schema, records, credentials or deployment settings are changed.

---

**Safety statement:** This document proposes a target architecture. It does not implement multi-tenant isolation, prove production readiness, or authorize a database migration or deployment.
