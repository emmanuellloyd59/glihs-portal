# Prompt 02 — Master Platform Architecture Design

**Programme:** Digital Education Ecosystem  
**Repository:** `emmanuellloyd59/glihs-portal`  
**Baseline audited:** `2383cf212d47bc9f4a009fee4f22f16a48c493cf`  
**Architecture direction:** Existing Flask application evolving as a modular monolith  
**Status:** Architecture proposal for owner review; not a claim that every target capability is implemented

## 1. Executive architecture decision

Evolve the existing Flask application into a secure, multi-tenant, modular Digital Education Ecosystem without replacing the repository or restarting the product.

The platform is one connected product serving multiple independent schools and education providers. Each institution has its own administrators, campuses, configuration, users/memberships, students, staff, academic records, finance records and communication data. Platform-level operators manage the ecosystem under separately scoped authority. A school may operate multiple campuses; a campus is an organizational unit within its school, not a tenant by default.

Use a **modular monolith first**: one deployable Flask application, explicit module ownership, narrow service interfaces, shared infrastructure contracts and a controlled evolution path. Do not split into microservices until measurable scale, team ownership, deployment independence or isolation requirements justify the operational cost and an ADR approves the change.

This document defines the target architecture and migration direction. It does not authorize destructive migrations, production cutovers, deployment changes, a framework rewrite or activation of the incomplete PostgreSQL work in PR #51.

## 2. Product scope and capability map

The ecosystem is composed of eight connected systems:

1. **School Network** — institution registry, lifecycle, groups, campuses and platform-level school administration.
2. **School Websites** — tenant-owned public websites, CMS, admissions journeys, domains and publishing.
3. **School ERP** — student, staff, academic, attendance, timetable, assessment, records and operational administration.
4. **Learning Platform** — courses, learning resources, assignments, activities and learner progress.
5. **Education Finance** — fee structures, invoices, payments, balances, reconciliation and finance reporting.
6. **Communication** — school-to-family, staff, learner and platform notifications and messaging.
7. **Intelligence Centre** — operational analytics, reporting, insight and governed AI-assisted capabilities.
8. **Education Marketplace** — discoverable education services, resources and integrations with explicit school consent and access control.

These are product capability boundaries, not a requirement to create eight deployable services. Shared capabilities such as identity, tenancy, authorization, audit, configuration, files, notifications and integration contracts support all eight.

## 3. System context

```mermaid
flowchart TB
    People[Platform operators, school leaders, staff, learners, guardians]
    Web[Web and mobile clients]
    Edge[HTTPS entry, session and request protections]
    App[Flask modular monolith]
    Identity[Identity and school membership]
    Tenant[Tenant context and scoped authorization]
    Core[Shared platform capabilities]
    Modules["School Network · Websites · ERP · Learning · Finance · Communication · Intelligence · Marketplace"]
    DB[(Current SQLite persistence)]
    Ext[Approved external services and integrations]
    People --> Web --> Edge --> App
    App --> Identity
    App --> Tenant
    App --> Core
    App --> Modules
    Identity --> DB
    Tenant --> DB
    Core --> DB
    Modules --> DB
    Modules <--> Ext
```

The diagram is a logical target view. It does not assert that all boundaries or controls are already implemented. SQLite remains the current persistence baseline until the database architecture and migration strategy are separately reviewed in Prompt 03.

## 4. Architectural layers

### 4.1 Experience and delivery layer
- Server-rendered web experience remains supported for existing users and routes.
- Responsive interfaces must accommodate desktop, tablet and low-end mobile devices.
- Future mobile clients consume stable, authenticated application APIs rather than accessing internal module tables.
- Public school websites are separated logically from authenticated school workspaces and platform administration.

### 4.2 Application interface layer
- Flask route blueprints/controllers validate transport input, authenticate requests and invoke application services.
- Existing URLs, HTTP methods, form behavior, templates and role behavior remain compatibility constraints.
- Routes must not contain duplicated business rules or independently reconstruct tenant authorization.
- External API contracts are versioned and documented before external/mobile clients depend on them.

### 4.3 Application service layer
- Use-case services coordinate workflows and transactions.
- Services validate business invariants and invoke the owning module's repositories.
- Cross-module workflows use narrow public service interfaces, not direct imports of private models, SQL or tables.
- Side effects such as email, payment-provider calls and notifications are isolated behind adapters and recorded where required.

### 4.4 Domain and module layer
Each bounded module owns its business rules, application services, persistence access, authorization requirements, events and tests. A module may expose stable service interfaces to other modules but retains ownership of its private implementation.

### 4.5 Infrastructure layer
Shared infrastructure provides database connection/session lifecycle, migrations, configuration, identity/session integration, audit logging, file storage abstraction, background-task interfaces, email/notification adapters, observability and security controls. Infrastructure must not become a place for unrelated business rules.

## 5. Target module boundaries and ownership

| Module | Primary responsibility | Data ownership examples | Dependencies and boundaries |
|---|---|---|---|
| Platform Core | Global settings, platform operators, feature availability and ecosystem policy | Platform configuration, global audit metadata | Shared identity, authorization, audit |
| Identity & Access | Authentication, global identities, invitations, memberships, roles and policy evaluation | Identity, credential metadata, membership and grants | Tenant context; must not own student or finance records |
| School Network | Institution registration, approval, lifecycle, groups and campuses | Institution, campus, lifecycle and subscription references | Identity, configuration, audit |
| School Configuration | Tenant branding, regional settings, calendars, grading and enabled modules | School configuration versions and campus overrides | School Network, audit |
| School Websites | Public site content, page structure, domains, SEO and publishing | Website, page, asset and domain configuration | School Configuration, file service, admissions interfaces |
| Student Information | Admissions, student profiles, guardians, enrollment, transfers and student records | Student, guardian links, enrollment and student documents | Identity, School Network, academic structure |
| Academic Operations | Academic years/terms, programmes, grades, classes, subjects, schedules, attendance and assessment | Academic structures, timetable, attendance and assessment results | School Configuration, Student Information, Staff |
| Staff Management | Staff profiles, employment lifecycle, assignments and staff-school relationships | Staff profiles and employment records | Identity, School Network, authorization |
| School ERP | Coordinated school administration and cross-domain workflows | ERP-owned workflow state only; source records remain with owning modules | Calls module service interfaces; no private-table ownership |
| Education Finance | Fee plans, billing, payment records, balances and reconciliation | Finance transactions and ledger-related records | Student Information, School Network, approved payment adapters |
| Learning Platform | Courses, content, assignments, submissions and progress | Learning resources and learner activity | Identity, Student Information, Academic Operations |
| Communication | Message delivery, notification preferences, templates and delivery status | Communication records and delivery metadata | Identity, school scope, approved channel adapters |
| Intelligence Centre | Governed reports, metrics, analytics and AI-assisted insights | Derived datasets and report definitions | Read-only, authorized data access; no bypass of module access policies |
| Education Marketplace | Catalog, provider listings, school subscriptions and integrations | Marketplace listings and school-consented connections | Identity, billing interfaces, integration governance |

The table is a logical ownership map. Existing tables may remain physically shared during incremental extraction; physical separation must not be confused with ownership or authorization boundaries.

## 6. Multi-tenant organization and access model

### 6.1 Organization hierarchy
- Platform is the ecosystem-wide operating boundary.
- An institution/school is the default tenant and owner of school data.
- A school may belong to a school group/network where the product requires shared governance.
- A school may contain one or more campuses.
- Campus-specific settings and operational records inherit school ownership unless an explicit, reviewed rule defines otherwise.
- Users may hold memberships in more than one school; the active school context is resolved from authenticated membership state.

### 6.2 Identity and authorization
- A global person/account identity is distinct from a school membership.
- Authentication proves identity; it does not by itself grant access to a school.
- Authorization combines platform, organization, school and campus scopes with role grants, resource ownership, policy attributes and explicit denies.
- Platform operator permissions are separate from school administrator permissions.
- All authorization decisions are enforced server-side for every read and mutation.
- School and campus identifiers supplied by a client are selectors only, never proof of access.
- Cross-school support access, if introduced, must be purpose-bound, least-privilege, time-limited and audited.

### 6.3 Isolation rule
Every school-owned read, write, update, delete, join, aggregate, search, export, download, notification and background task must operate in a validated tenant context. Cross-tenant relationships must be rejected by application validation and, where supported by the selected database design, database constraints.

The precise enforcement strategy, physical schema, foreign-key design, migration and database-specific protections are deliberately assigned to Prompt 03. No claim of complete tenant isolation is made by this master design.

## 7. Data architecture principles

1. Preserve the current SQLite-backed application and its records while the target model is designed and verified.
2. Identify data ownership before extracting or changing a table.
3. Use stable identifiers and explicit relationships; avoid inferring tenant ownership from user input or display names.
4. Preserve existing primary keys, account credentials/password hashes, student history, finance history, audit history and publication state.
5. Make schema changes additive and reversible where practical; provide explicit backfills and migration rehearsal.
6. Use transactions for multi-record business operations and enforce referential integrity.
7. Define retention, archival, privacy, export and deletion behavior for sensitive records.
8. Treat analytics and search indexes as derived data with source ownership and refresh rules.
9. Never enable the incomplete PostgreSQL compatibility work in PR #51 as part of this prompt.

## 8. Cross-module communication

- Prefer synchronous calls to another module's published application service for same-process business operations.
- Use explicit domain/application events for decoupled side effects such as notifications, audit fan-out and analytics refresh.
- Event handlers must be idempotent and observable; event delivery failure must not silently corrupt the source transaction.
- Do not introduce a message broker merely to imitate microservices. Start with a small in-process/event-outbox-compatible design only when a real workflow requires it.
- External integrations use adapters with timeouts, retries where safe, idempotency keys, credential isolation and audit records.
- No module may bypass another module's authorization by querying its private tables directly.

## 9. Security, privacy and trust boundaries

- Use secure session configuration, CSRF protection for browser mutations, input validation, output encoding and safe file handling.
- Apply least privilege to platform operators, school administrators, staff, learners, guardians and service identities.
- Enforce school scope at service/repository boundaries, not only in templates or navigation.
- Protect student, guardian, staff, financial and disciplinary information according to purpose and role.
- Avoid leaking record existence through identifiers, error messages, search counts or exports.
- Audit sensitive administrative actions, permission changes, data exports, lifecycle changes and privileged support access.
- Keep secrets outside source control and separate development, test and production configuration.
- Security acceptance requires negative tests, cross-school tests and review of all relevant access paths.

## 10. Deployment and operational architecture

### Current-compatible direction
- Continue the existing Flask deployment model and current SQLite production behavior while verifying the storage and backup characteristics of the actual hosting environment.
- Keep application configuration environment-driven and secrets outside the repository.
- Maintain automated regression testing on Python 3.11 and 3.14 as currently configured.
- Use health checks, structured logs, error monitoring, backup verification and documented rollback procedures.

### Future scale direction
- Introduce managed relational database infrastructure only after Prompt 03 has selected and approved the database strategy and a rehearsed compatibility migration exists.
- Introduce durable background workers only for demonstrated asynchronous workloads.
- Use object storage for user-uploaded assets when scale and hosting requirements justify it, behind a storage interface.
- Keep deployments repeatable and environment-specific; do not make a production cutover in an architecture-documentation change.

## 11. International and multi-school configuration

The platform must not hard-code Liberia, one currency, one timezone, one language, one school type or one curriculum. School configuration should support country/region, currency, timezone, language, academic calendar, grading rules, institution type, campus structure, enabled modules and local policy. Defaults may be provided, but school-specific configuration and validated overrides remain authoritative.

International compliance, residency, tax, payment and education-policy requirements must be reviewed per target market before activation; this document does not assert legal compliance in any country.

## 12. Evolution and migration sequence

1. Preserve and audit the existing application baseline; do not replace it.
2. Approve the master architecture and resolve open architecture questions in the subsequent Stage 1 prompts.
3. Complete the tenant/data strategy and threat model before further tenant-sensitive schema changes.
4. Define canonical domain entities, ownership and relationships before broad model extraction.
5. Extract modules incrementally behind compatibility-preserving routes and service interfaces.
6. Add tenant-context and authorization enforcement at service/repository boundaries with cross-tenant regression tests.
7. Move workflows to module-owned services and repositories without duplicate sources of truth.
8. Add external/mobile APIs and asynchronous processing only against stable contracts and demonstrated requirements.
9. Review operational readiness, backup/restore, privacy, security and rollback before any production scale-up.

## 13. Decisions intentionally deferred to later prompts

| Question | Owner prompt | Required decision/evidence |
|---|---|---|
| Shared database with tenant keys vs separate database strategy; SQLite transition and PostgreSQL evaluation | Prompt 03 | Comparative decision, schema/constraint strategy, migration and isolation test plan |
| Canonical entities, identifiers, ownership, relationships and lifecycle invariants | Prompt 04 | Domain model, ERD, relationship rules and compatibility mapping |
| Concrete Flask package layout, dependency direction, app factory, service/repository interfaces and migration boundaries | Prompt 05 | Module map, import rules, extraction sequence and architecture tests |
| Governance, security checklist, risk/debt registers and prompt/stage acceptance gates | Prompt 06 | Traceability, quality gates and owner-approval workflow |

## 14. Acceptance criteria for Prompt 02

Prompt 02 is ready for owner acceptance only when:

- The eight product systems and shared platform capabilities are explicitly mapped.
- School, campus, group, global identity, membership and platform-operator boundaries are unambiguous.
- The modular-monolith decision is consistent with ADR-0001 and no premature microservice split is introduced.
- Data ownership and cross-module dependency rules are explicit.
- Current implementation, partial implementation and target architecture are not conflated.
- Existing Flask, SQLite, URLs, accounts, records and workflows are protected by the migration principles.
- PostgreSQL PR #51 remains disabled and separate.
- Deferred decisions are assigned to Prompts 03–06 without silently pre-empting them.
- Architecture review finds no conflict with the Prompt 01 audit or accepted ADRs.

## 15. Related architecture records

- [Architecture decision register](README.md)
- [ADR-0001 — Modular monolith and incremental evolution](adr/0001-modular-monolith-and-incremental-evolution.md)
- [ADR-0002 — School tenant boundary and authorization](adr/0002-school-tenant-boundary-and-authorization.md)
- [Engineering governance](../engineering-governance.md)
- [Multi-school isolation implementation plan](../multi-school-isolation-plan.md)

---

**Safety and scope:** This is an architecture design artifact only. It changes no application code, database schema, production data, credentials, Render configuration or deployment. It does not certify tenant isolation or production readiness.
