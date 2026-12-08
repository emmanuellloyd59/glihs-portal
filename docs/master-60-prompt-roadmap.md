# Digital Education Ecosystem — Master 60-Prompt Roadmap

**Programme structure:** 10 stages × 6 prompts = 60 prompts  
**Repository:** `emmanuellloyd59/glihs-portal`  
**Architecture direction:** Existing Flask application, modular monolith, secure multi-tenancy  
**Roadmap authority:** The exact prompt order below is preserved. Do not skip, renumber or reorder without explicit project-owner approval.

## Programme governance

- Prompt 01 is recorded as completed through a read-only existing-system audit.
- Prompts 02–05 were merged to `main` in order and passed the configured Python 3.11/3.14 CI matrix on their respective PR heads.
- Prompt 06 was merged as PR #78; its exact PR-head CI run #1524 passed on Python 3.11 and 3.14.
- The project owner explicitly approved Stage 1 on 2026-12-08. Stage 1 is owner-approved; Prompt 07 was subsequently accepted with its residual audit items documented.
- Prompt-level completion remains distinct from the presence of related code in GitHub. Every prompt still requires exact implementation, test evidence, known limitations and owner approval.
- Use the engineering backlog for implementation IDs, PRs, test evidence and detailed task tracking.

## Stage 1 — Platform Architecture and Foundation (Prompts 01–06)

**Objective:** Establish a safe, compatible, modular, multi-tenant foundation before expanding the ecosystem.

| # | Authoritative prompt title | Current prompt status |
|---|---|---|
| 01 | Comprehensive Existing-System Architecture Audit | Completed (read-only audit) |
| 02 | Master Platform Architecture Design | Implemented, CI verified and included in owner-approved Stage 1 |
| 03 | Multi-Tenant Database and Data Isolation Architecture | Implemented, CI verified and included in owner-approved Stage 1 |
| 04 | Core Domain Model and Database Relationship Engineering | Implemented, CI verified and included in owner-approved Stage 1 |
| 05 | Modular Application Architecture and Flask Module Boundaries | Implemented, CI verified and included in owner-approved Stage 1 |
| 06 | Platform Governance, Engineering Standards and Technical Roadmap | Implemented and CI verified (PR #78); included in owner-approved Stage 1 |

**Dependencies:** Existing-system audit and all Stage 1 architecture decisions.  
**Deliverables:** Architecture baseline, tenant/data model, domain model, module boundaries, governance policy, ADRs, standards, security checklist, risk/debt registers, full roadmap and stage gates.  
**Technical risks:** Legacy compatibility, tenant isolation, table-rebuild migrations, hidden module coupling, incomplete PostgreSQL work, and insufficient production recovery evidence.  
**Testing:** Existing regression suite; migration/legacy fixture tests; cross-tenant positive/negative tests; auth/session tests; import-boundary tests as extraction proceeds.  
**Acceptance:** Owner approval recorded 2026-12-08 after review of all six Stage 1 deliverables. This approval authorizes Stage 2 implementation subject to each prompt's own review, testing and merge gates.

## Stage 2 — School Network and Institutional Foundation (Prompts 07–12)

**Objective:** Establish independent institution records, school/campus hierarchy, platform governance and lifecycle management.

| # | Authoritative prompt title | Prompt status |
|---|---|---|
| 07 | School Network Management Architecture | Accepted by owner; PR #79 merged to `main` (merge commit `1cd7191`); Python 3.11/3.14 CI passed; residual work remains in its audit backlog |
| 08 | Institution Registration and Institutional Profiles | In progress on `feature/prompt-08-institution-registration-profiles`; design and implementation underway; exact-head CI and owner acceptance pending |
| 09 | School, Organization and Campus Hierarchy Management | Planned; related code exists, prompt acceptance pending |
| 10 | Institution Verification, Approval and Activation Workflows | Planned; related code exists, prompt acceptance pending |
| 11 | School Administration and Institutional Access Management | Planned; related code exists, prompt acceptance pending |
| 12 | Institution Lifecycle, Status and Governance Management | Planned; related code exists, prompt acceptance pending |

**Dependencies:** Approved Stage 1 architecture, domain ownership, tenant context and authorization contracts.  
**Deliverables:** School Network capability, institution profiles, school groups, campus ownership, verification/approval, school administration and lifecycle state transitions.  
**Risks:** Duplicate institutions, privilege escalation, cross-school access, inconsistent lifecycle enforcement and migration/backfill defects.  
**Testing:** Registration validation, duplicate detection, lifecycle transitions, school/campus ownership, invitation security, school A/B isolation and platform-versus-school permissions.  
**Acceptance:** Each school owns its records and campuses; platform authority is separate and audited; no cross-school access; legacy school IDs and accounts preserved.

## Stage 3 — International Onboarding and School Configuration (Prompts 13–18)

**Objective:** Support safe international institution onboarding and independent country/school configuration.

| # | Authoritative prompt title |
|---|---|
| 13 | International Institution Onboarding System |
| 14 | Multi-Country Education Configuration Architecture |
| 15 | School Configuration and Customization Centre |
| 16 | Academic Calendar, Time Zone, Currency and Language Configuration |
| 17 | School Branding, Identity and Institutional Settings |
| 18 | Subscription Plans, Entitlements and Feature Activation |

**Dependencies:** Stage 1 tenant and domain model; Stage 2 institution lifecycle and administration.  
**Deliverables:** Resumable onboarding, country profiles, configurable education requirements, tenant configuration, calendar/regional settings, branding and subscription entitlements.  
**Risks:** Country-specific assumptions, insecure invitations, incorrect currency/time-zone defaults, configuration leakage and subscription bypass.  
**Testing:** Draft/resume, verification, duplicate/abuse controls, country-rule validation, configuration versioning, campus overrides, entitlement enforcement and cross-tenant tests.  
**Acceptance:** Schools onboard independently; country and school settings are configurable; no default Liberia-only or K–12-only assumptions; changes are versioned and audited.

## Stage 4 — Student Information and Admissions Management (Prompts 19–24)

**Objective:** Manage student identity and lifecycle records securely across admissions, enrollment, guardians, transfers and records.

| # | Authoritative prompt title |
|---|---|
| 19 | Student Information Management System |
| 20 | Admissions, Applications and Enrollment Workflows |
| 21 | Student Profiles, Guardians and Family Relationships |
| 22 | Student Transfers, Progression and Historical Records |
| 23 | Student Documents, Privacy and Records Management |
| 24 | Student Data Import, Export and Bulk Processing |

**Dependencies:** Approved tenant ownership, identity/membership, school configuration and academic structure contracts.  
**Deliverables:** Student records, admissions, guardian links, transfers, historical records, private documents and controlled bulk processing.  
**Risks:** Duplicate identities, cross-school record exposure, unsafe imports/exports, document leakage and loss of historical records.  
**Testing:** Duplicate screening, guardian authorization, transfer/withdrawal lifecycle, privacy redaction, file access, CSV formula safety, import rollback and tenant isolation.  
**Acceptance:** Each student record has authoritative school ownership; guardians see only verified linked children; history and identifiers remain intact.

## Stage 5 — Academic Management and Curriculum Engine (Prompts 25–30)

**Objective:** Provide an adaptable academic model without hard-coding one national curriculum or grade structure.

| # | Authoritative prompt title |
|---|---|
| 25 | International Academic Structure and Curriculum Engine |
| 26 | Grade Levels, Classes, Subjects and Course Management |
| 27 | Academic Year, Term and School Calendar Management |
| 28 | Class Enrollment and Academic Progression |
| 29 | Timetable, Scheduling and Academic Resource Management |
| 30 | Academic Administration and Curriculum Configuration |

**Dependencies:** Stage 3 regional configuration and Stage 4 student records.  
**Deliverables:** Configurable curriculum, grade/class/subject structures, academic periods, enrollment/progression, timetables and administration.  
**Risks:** Curriculum assumptions, conflicting schedules, historical structure mutation and teacher/student scope errors.  
**Testing:** Multiple curricula, arbitrary grade labels/period types, enrollment boundaries, schedule conflicts, immutable snapshots, teacher assignments and tenant isolation.  
**Acceptance:** Multiple countries and school types can define independent academic structures; historical academic results remain interpretable.

## Stage 6 — Staff, Attendance and School Operations (Prompts 31–36)

**Objective:** Manage school personnel and day-to-day operational attendance/workflows.

| # | Authoritative prompt title |
|---|---|
| 31 | Staff Information and Human Resource Management |
| 32 | Staff Recruitment, Employment and Assignment Management |
| 33 | Staff Roles, Departments and Workload Management |
| 34 | Student Attendance and Absence Management |
| 35 | Staff Attendance, Leave and Duty Management |
| 36 | Daily School Operations and Administrative Workflows |

**Dependencies:** School hierarchy, identity/memberships, scoped authorization and academic structures.  
**Deliverables:** Staff records, employment lifecycle, assignments, roles, departments, workload, attendance, leave and operational workflows.  
**Risks:** Privilege escalation, employment-data exposure, incorrect staff/student attendance and inconsistent membership lifecycle.  
**Testing:** Role and assignment scope, offboarding/session revocation, duplicate attendance, leave validation, audit history and cross-school access.  
**Acceptance:** Staff authority follows active scoped membership; sensitive HR records are private; operational history is auditable.

## Stage 7 — Learning Platform and Assessment (Prompts 37–42)

**Objective:** Deliver connected digital learning, assessment, grading and learning portals.

| # | Authoritative prompt title |
|---|---|
| 37 | Learning Management System Architecture |
| 38 | Digital Classrooms, Lessons and Learning Materials |
| 39 | Assignments, Homework and Learning Activities |
| 40 | Examination, Assessment and Grading Engine |
| 41 | Student Performance, Progress and Academic Reports |
| 42 | Teacher, Student and Parent Learning Portals |

**Dependencies:** Academic structure, staff/student identity, class/subject assignments and communication foundations.  
**Deliverables:** Learning spaces, materials, homework, assessment, grading, performance reports and role-specific portals.  
**Risks:** Unauthorized content/file access, grade manipulation, assessment inconsistency and incorrect parent/student visibility.  
**Testing:** Assignment lifecycle, file permissions, grading boundaries, frozen assessment rules, report publication, self-service access and tenant isolation.  
**Acceptance:** Learning and assessment data follows school/class/subject ownership; results are reproducible, auditable and private.

## Stage 8 — School ERP and Education Finance (Prompts 43–48)

**Objective:** Integrate school administration and financial operations without fabricating or losing financial history.

| # | Authoritative prompt title |
|---|---|
| 43 | School Enterprise Resource Planning Architecture |
| 44 | School Fees, Billing and Invoice Management |
| 45 | Payment Processing and Financial Reconciliation |
| 46 | Scholarships, Discounts and Financial Assistance |
| 47 | Budgeting, Accounting and Financial Reporting |
| 48 | School Resources, Inventory and Procurement Management |

**Dependencies:** Institutional lifecycle, student/staff records, academic enrollment, authorization and audit infrastructure.  
**Deliverables:** ERP workspace, fees/invoices, payment records, reconciliation, financial assistance, budgets/reports, inventory and procurement.  
**Risks:** Financial misstatement, duplicate payments, unauthorized adjustments, missing audit trails and cross-tenant finance exposure.  
**Testing:** Transaction integrity, idempotency, reconciliation, refund/correction permissions, balance invariants, audit history, backup/restore and tenant isolation.  
**Acceptance:** Financial records reconcile; every mutation is authorized and auditable; no historical payment is invented from a balance; recovery is rehearsed.

## Stage 9 — Communication, Websites and Digital Services (Prompts 49–54)

**Objective:** Connect schools, families and communities through secure communication and public/digital services.

| # | Authoritative prompt title |
|---|---|
| 49 | School Communication and Notification Infrastructure |
| 50 | Messaging, Announcements and Institutional Collaboration |
| 51 | Parent, Student and Guardian Service Centre |
| 52 | School Website Management and Content Management System |
| 53 | School Website Builder, Admissions Pages and Public Portals |
| 54 | Mobile Application and Third-Party Integration Architecture |

**Dependencies:** Tenant configuration, verified identities/relationships, public/private content boundaries and API standards.  
**Deliverables:** Notifications, messaging, announcements, family service centre, school CMS/builder and mobile/integration contracts.  
**Risks:** Cross-school message delivery, personal data leakage, insecure public pages, spam/abuse and third-party credential exposure.  
**Testing:** Recipient scoping, consent/preferences, delivery retries, public/private route boundaries, content sanitization, domain verification and API authentication.  
**Acceptance:** Public content is intentionally public; private family/student data remains tenant-scoped; integrations are documented and revocable.

## Stage 10 — Intelligence, Marketplace and Enterprise Readiness (Prompts 55–60)

**Objective:** Add trusted intelligence and marketplace capabilities, then prove enterprise-grade security, reliability and launch readiness.

| # | Authoritative prompt title |
|---|---|
| 55 | Education Intelligence Centre and Analytics Architecture |
| 56 | AI-Powered Educational Insights and Decision Support |
| 57 | Education Marketplace and Service Provider Network |
| 58 | Platform Security, Compliance and Advanced Access Governance |
| 59 | Performance, Reliability, Monitoring and Disaster Recovery |
| 60 | Enterprise Readiness, Quality Assurance and Controlled Launch |

**Dependencies:** All preceding accepted stages; stable data contracts, security, finance, communication and operations.  
**Deliverables:** Governed analytics, explainable AI support, marketplace, security/compliance controls, performance/monitoring, disaster recovery and controlled launch.  
**Risks:** Biased or misleading insights, inappropriate data reuse, marketplace fraud, regulatory gaps, outage and untested recovery.  
**Testing:** Data provenance, permission-aware aggregates, AI evaluation/human oversight, provider moderation, penetration/security review, load tests, restore drills and release rehearsal.  
**Acceptance:** No launch until all critical security/data risks are closed or explicitly accepted, operations/recovery are proven, privacy obligations are addressed and the project owner approves launch.

## Roadmap status protocol

Use only these prompt states:
- **Not started**
- **Prepared**
- **In progress**
- **Implemented**
- **Verified**
- **Accepted**
- **Blocked**
- **Superseded (with approval and replacement reference)**

A merged PR or code file does not automatically mark a prompt accepted. Every prompt acceptance must point to implementation paths, migration identifiers, exact test/CI evidence, known limitations, security review where applicable and owner approval.

## Change control

The exact 01–60 order is authoritative. A dependency may be discovered and documented, but do not skip, renumber or reorder prompts. Any proposed change requires an ADR or written programme decision and explicit project-owner approval.


## Verified Stage 1 PR evidence — 2026-12-08

| Prompt | PR | Merge commit | PR-head CI |
|---|---|---|---|
| 02 | [#74](https://github.com/emmanuellloyd59/glihs-portal/pull/74) | `6ac73df9a95adbe3e586fc9535388986e69f3a88` | Python 3.11 and 3.14 passed |
| 03 | [#75](https://github.com/emmanuellloyd59/glihs-portal/pull/75) | `c542925e29eb6528e6db7349763a727bda5861ed` | Python 3.11 and 3.14 passed |
| 04 | [#76](https://github.com/emmanuellloyd59/glihs-portal/pull/76) | `0a762e43274faa315843816dc723dbe00c1130f3` | Python 3.11 and 3.14 passed |
| 05 | [#77](https://github.com/emmanuellloyd59/glihs-portal/pull/77) | `53ebb1a6a920ecefa484db668bfb0e11248224c0` | Python 3.11 and 3.14 passed |

These are documentation/architecture PR merges, not production readiness or owner acceptance. Stage 1 remains pending a coherent owner review; Stage 2 expansion remains gated.
