# Prompt 04 — Core Domain Model and Database Relationship Engineering

**Programme:** Digital Education Ecosystem  
**Repository:** `emmanuellloyd59/glihs-portal`  
**Baseline:** Prompt 03 merge `c542925e29eb6528e6db7349763a727bda5861ed`  
**Persistence baseline:** Existing SQLite application  
**Architecture:** Modular monolith; school is the tenant; campus is a school-owned organizational unit  
**Decision status:** Domain design proposal; no schema migration or production data change is authorized

## 1. Purpose and boundaries

Define the canonical business concepts, ownership, lifecycle, and relationship rules that the existing Flask application must preserve as it evolves into a multi-school Digital Education Ecosystem.

This design is based on the repository's current modules, table declarations, accepted ADRs and the Prompt 02/03 architecture. It distinguishes:

- **Existing implementation:** tables and relationships already present in source code.
- **Canonical domain rule:** the business meaning and invariant the platform should enforce.
- **Gap / proposed evolution:** a rule or relationship not yet consistently guaranteed by the existing schema.

This is not a claim that every relationship is already enforced, every route is tenant-safe, or every proposed entity exists. This prompt does not add tables, alter schemas, backfill production records, change authentication, enable PostgreSQL, or authorize deployment.

## 2. Domain modeling principles

1. **Preserve the running product.** Existing IDs, password hashes, account status, school assignments, student records, grade history, finance history, report publication state, routes and workflows remain compatibility constraints.
2. **One school is one tenant.** A school owns its data. Campuses belong to a school and are not tenants by default.
3. **Global identity is not school membership.** A person authenticates as a global account; a separate active membership grants school-scoped authority.
4. **Business concepts are not UI labels.** Grade level, class/cohort, section, subject, course enrollment, academic period and assessment are distinct concepts.
5. **Configuration is tenant-owned.** Schools define calendars, grading rules, curriculum mappings, language, currency and local naming without hardcoding one country's structure.
6. **Lifecycle is explicit.** Registration, approval, activation, suspension, cancellation and archival are different business states and must not be collapsed into a boolean.
7. **Relationships carry ownership.** A school-owned child may reference only a parent in the same school, unless a specifically approved cross-school relationship (such as a transfer) is modeled.
8. **Sensitive data is purpose-limited.** Student guardians, discipline, documents, staff HR, financial and identity data require separate authorization.
9. **History is retained.** Corrections, transfers, status changes and configuration changes are recorded rather than silently overwriting important history.
10. **No premature global person registry.** The current repository does not provide a complete cross-school person master. Do not infer or merge people based only on names, phone numbers or email addresses.

## 3. Bounded contexts and domain ownership

The following are logical ownership boundaries inside the modular monolith. They do not require separate deployable services.

| Bounded context | Primary aggregate / concepts | Current source module or tables | Owns |
|---|---|---|---|
| Platform & institution network | School, school group, campus, institution lifecycle | `school_network.py`, `institution_subscriptions.py`; `schools`, `school_groups`, `campuses` | Institution registry, institutional profile, group association, campus hierarchy, approval and lifecycle |
| Identity & access | Global identity, school membership, invitation, authorization grant | `identity_memberships.py`, `authorization.py`; `users`, `school_memberships`, `membership_invitations`, authorization tables | Authentication identity, memberships, roles, grants, policy decisions and security events |
| School configuration | School configuration, campus override, configuration version | `school_configuration.py`; configuration/version/audit tables | Tenant settings and versioned school/campus configuration |
| Student information | Student record, admission, guardian relationship, transfer, withdrawal, document, discipline | `student_information.py` and core `students`, `parent_student_links` | School-owned student lifecycle and protected student records |
| Staff & workforce | Staff membership, profile, employment, department, qualification, responsibility, document | `staff_records.py`, `staff_attendance.py` | School-specific workforce relationship and HR records |
| Academic structure | Academic year, period, grade level, class, section, subject, curriculum mapping, enrollment | `academic_structure.py` | School-defined academic organization and learner enrollment |
| Teaching & learning | Assignment, submission, learning material, timetable and teaching responsibility | `homework.py`, `app.py`, `staff_records.py` | Learning delivery and teacher/class associations |
| Assessment & results | Assessment definition, score, result, approval/correction, legacy grade/report card | `assessment_engine.py`, `app.py` | Assessment lifecycle, result calculation, moderation, publication and correction |
| Education finance | Student fee balance, payment, receipt, finance audit | `app.py`, `school_erp.py` | School financial obligations and recorded transactions |
| Subscription & entitlement | Plan, school subscription, invoice, provider event, entitlement | `institution_subscriptions.py` | Platform-to-school service contract and entitlement state |
| Communication & audit | Announcement, notification/outbox, audit/security event | `app.py`, `school_onboarding.py`, identity/network modules | Messages, delivery records and traceable actions |
| Future ecosystem services | Website, marketplace, intelligence/analytics | Existing architecture; implementation varies | Separate bounded contexts; not modeled as if complete by this prompt |

### Ownership rule

Each module owns the meaning and write rules of its data. Other modules may use its public application-service contract or stable identifiers, but must not independently mutate its tables or duplicate its business rules. Shared infrastructure may provide database connections, transactions, IDs, audit plumbing and file storage; it does not own domain decisions.

## 4. Canonical entity catalog

### 4.1 Platform, organization and institution

| Entity | Meaning | Ownership / key relationship | Lifecycle or invariant |
|---|---|---|---|
| Platform identity | Ecosystem-level operator or authenticated account | Global; current `users` identity | Account status and platform authority are distinct from school membership |
| School group | Optional organizational grouping of institutions | Platform/organization scope; `school_groups` | Group association does not merge member-school data or grant automatic student access |
| School | Independent educational institution and default tenant | Platform registry; stable existing `schools.id` | Globally stable slug; independent admins, configuration and records |
| School-group membership | Association between one school and a group | Links `school_groups` and `schools` | Relationship type such as headquarters/member/affiliate; membership does not change tenant boundary |
| Campus | Physical/operational unit of a school | Owned by exactly one school; `campuses.school_id` | Campus lifecycle is subordinate to its school; one main campus per school is the current schema intent |
| School contact | Institutional or campus contact point | School-owned; optional campus within same school | Contact category and active status; not a user account by itself |
| Institution lifecycle | Operating eligibility of the institution | One lifecycle record per school | trial/active/restricted/suspended/cancelled/archived states as defined by subscription foundation; separate from billing subscription status |
| School configuration | Versioned settings for one school, with optional campus overrides | School-owned; campus override must reference a campus of that school | Configuration changes are versioned and audited |
| Subscription plan | Reusable platform commercial/service offering | Platform-owned catalog | Stable code, price/currency, billing period, entitlements and limits |
| School subscription | A school's contracted or trial service state | School-owned; references a platform plan | Subscription state and institutional lifecycle are separate state machines |

**Clarification:** the institution lifecycle module includes `trial` as a lifecycle state in its own schema, while the lifecycle documentation describes subscription and institution states separately. The canonical business rule is that billing/subscription state must not silently perform an institutional suspension. The exact enum normalization is a later implementation decision; do not rewrite existing state values in this prompt.

### 4.2 Identity, membership and authorization

| Entity | Meaning | Relationship | Invariant |
|---|---|---|---|
| Global user identity | Account credentials and authentication identity | Current `users.id` | One global account can hold multiple school memberships; preserve current ID and password hash |
| School membership | A user's role and status within a school and optional campus | `school_memberships.user_id`, `school_id`, optional `campus_id` | Membership belongs to the authenticated user; status must be active for normal access |
| Membership invitation | Time-limited invitation to join a school/campus with a proposed role | School-owned; optionally links a student | Token is random, single-use and stored hashed; invitation does not grant access before acceptance |
| Role permission | Baseline permission assigned to a role at a scope | Platform policy catalog | Roles do not imply unrestricted wildcard access |
| Authorization grant | Explicit allow/deny for user or role at platform/organization/school/campus scope | Scoped subject and optional conditions | Matching explicit deny overrides inherited allow; missing context fails closed |
| Identity security event | Authentication, recovery or membership security event | Global identity and optional school context | Audit metadata must not expose credentials or bearer tokens |

Legacy `users.school_id` and `users.role` are compatibility fields, not a competing canonical membership model. Do not remove or reinterpret them until all dependent routes and account workflows are migrated and tested in a separately approved change.

### 4.3 Student and guardian domain

| Entity | Meaning | Current source | Relationship / rule |
|---|---|---|---|
| Student record | A student's school-specific enrollment/person record | `students` | Owned by one school; preserve existing student ID and admission history |
| Admission application | Application to enter one school | `student_admissions` | Belongs to one school; may convert to a student record; application and enrolled student are different lifecycle objects |
| Student guardian | Guardian/contact relationship to a student | `student_guardians` | Student and guardian relationship is school-scoped; multiple guardians and multiple students are possible subject to policy |
| Parent/student account link | Authenticated parent account linked to a student | `parent_student_links` and guardian `parent_user_id` | A link is not proof of guardianship until verified/authorized; avoid treating duplicate link structures as independent truth |
| Student academic history | Prior education history supplied or verified for the student | `student_academic_history` | Historical institution text is not an active tenant relationship |
| Student transfer | Controlled movement between campuses or institutions | `student_transfers` | Inbound/outbound/campus transfer; source and destination authorization and effective date must be explicit |
| Student withdrawal | End of active enrollment at a school | `student_withdrawals` | Retains student and historical records; does not delete identity or finance history |
| Disciplinary record | Restricted safeguarding/discipline information | `student_disciplinary_records` | Confidential by default; separate permission and audit |
| Student document | Metadata and storage reference for a student document | `student_documents` | School-owned; storage access is authorized from record ownership, not from a guessed URL |

**Important unresolved modeling issue:** the current identity ADR notes that a student account is represented by a single `students.account_user_id`. This is not yet a complete model for a student who transfers between schools, has multiple concurrent school enrollments, or needs one global login with multiple school-specific student records. Do not solve this by merging student rows or moving school-owned records. A future, separately reviewed design may introduce a consent-aware person-to-student-record association; it must preserve the current student IDs and avoid automatic identity matching.

### 4.4 Staff and workforce

| Entity | Meaning | Relationship / rule |
|---|---|---|
| Staff membership | A user's employment/working relationship with one school | Links school, global user and that school's `school_memberships` row |
| Staff profile | School-specific professional/contact profile | One profile per school staff membership; not a global HR profile |
| Department | School-owned organizational department | Optional manager must be a staff membership in the same school |
| Employment record | Role/title, employment type/status, dates, department and supervisor | References staff membership and same-school department/supervisor |
| Qualification | Qualification claim and verification state | Belongs to a staff membership; verification is explicit |
| Responsibility | Teaching, subject, class, department or leadership responsibility | Belongs to staff membership; subject/class associations must be school-consistent |
| Staff document | Protected HR document metadata and storage key | Belongs to staff membership; access is restricted and audited |
| Staff lifecycle event | Join, status or employment history event | Belongs to staff membership; retain event history |

A staff member may have a different profile and employment relationship at another school. Do not make one school's private HR record visible to another merely because the global identity is the same.

### 4.5 Academic organization and learner enrollment

| Entity | Meaning | Relationship / rule |
|---|---|---|
| Academic year | School-defined academic cycle | Belongs to one school; labels and dates are configurable |
| Academic period | Term, semester, quarter, trimester, module, block or custom period | Belongs to one school and one academic year |
| Grade/progression level | Configurable progression stage or year group | School-defined; not hardcoded to K–12 |
| Academic class | Year-specific cohort/class instance | Belongs to one school, academic year and progression level |
| Class section | Homeroom/section within an academic class | Belongs to one school and one academic class |
| Subject | School-owned subject catalogue item | May be mapped to curricula and assigned to classes/teachers |
| Curriculum mapping | Subject requirement/credit mapping for a curriculum version and progression level | Connects school curriculum, grade level and subject; required/elective/optional |
| Course enrollment | Student's enrollment in a section/subject/year and optional period | Must reference a student and every academic structure object in the same school |
| Academic structure version | Immutable snapshot of a school's structure | Supports traceability of changes and historical interpretation |

A progression level is not a class section. A class is not a subject. A course enrollment is not the student's master record. A period is not necessarily a term; supported period types remain configurable.

The current `students.class_level`, grade text labels and legacy timetable labels are compatibility data. Do not silently reinterpret them as class, section, progression level or course enrollment. The academic-structure documentation requires explicit school mapping where the old label is ambiguous.

### 4.6 Teaching, assessment and results

- **Teaching responsibility / assignment:** links a school staff membership or teacher identity to a class, subject, campus and effective period as applicable. Current implementations include `staff_responsibilities`, `teacher_class_assignments` and timetable teacher references; their semantics must be reconciled without discarding existing rows.
- **Timetable entry:** scheduled teaching/learning activity for a school-defined class/subject, assigned teacher and time/location.
- **Learning material:** school-owned resource with a protected storage reference and an intended class/audience.
- **Homework assignment:** school-owned task assigned to a class/learning group, with due date and creator.
- **Homework submission:** one learner's response to an assignment; assignment and student must belong to the same school.
- **Assessment definition:** configurable assessment with grading rules, maximum score, schedule and lifecycle.
- **Assessment score:** learner's recorded score for a defined assessment and assessment component, entered by an authorized actor.
- **Assessment result:** calculated/approved learner result for the applicable academic scope.
- **Result event / correction / approval:** immutable trace of moderation, approval, publication and correction actions.
- **Legacy grade:** existing `grades` record retaining subject, assessment, score, max score, recorder, academic-year and term labels; preserve the original values during any future mapping.
- **Report card:** student/year/term publication aggregate; publication status, publisher and timestamp are historically significant and must not be reset.

The assessment engine and legacy grades/report cards coexist. The canonical model must not assume every legacy grade already has a matching configurable assessment or result entity. Mapping must be explicit and evidence-backed.

### 4.7 Finance, subscriptions and services

| Entity | Meaning | Ownership / relationship |
|---|---|---|
| Student fee balance | School's fee obligation/balance for a student and academic year | School and student scoped; current `student_finances` |
| Finance payment | Recorded payment against a student/school/year | School-owned; must reference a student in the same school |
| Receipt | Human-facing proof/reference for a payment | Unique receipt number in current implementation; immutable financial reference |
| Subscription plan | Platform-defined service package | Global catalog; not school-owned |
| Subscription | School's contract/trial for a plan | Belongs to one school |
| Entitlement | Enabled service or quota derived from a subscription | Belongs to a subscription; enforcement must be checked by consuming modules |
| Billing invoice | Amount owed by school to platform | School-owned billing record; distinct from student fee invoice/obligation |
| Billing operation/provider event | Idempotent provider-neutral operation and received event identity | Platform integration record; verify provider signature before processing |
| School feature entitlement | Explicit feature enablement for one school | School-owned service availability flag; must not be confused with a payment transaction |

**Terminology guardrail:** school-to-platform subscription billing and school-to-family/student fee finance are separate bounded contexts. They must not share invoice/payment semantics merely because both involve money.

## 5. Relationship catalog and cardinality

The following describes intended business cardinality. “Many” relationships are still constrained by lifecycle, uniqueness and authorization rules.

| Parent | Relationship | Child | Cardinality | Required integrity |
|---|---|---|---|---|
| School group | groups institutions through | School-group membership | 1 to many | A school belongs to the permitted group relationship; group does not own student data |
| School | owns | Campus | 1 to many | Campus school ID is immutable after creation except via an approved transfer/migration |
| School | owns | School configuration | 1 to 1 | One current school configuration per school |
| School | owns | School membership | 1 to many | Membership is tied to a global identity and one school |
| Global user | has | School membership | 1 to many | One user may have distinct roles in different schools |
| School | owns | Student record | 1 to many | Student record has exactly one school owner |
| Student | has | Guardian relationship | 1 to many | Guardian relationship belongs to same school; multiple guardians allowed |
| Global user | may be linked to | Guardian relationship | 0 to many | Account link must be verified and authorized |
| School | receives | Admission application | 1 to many | Application stays with receiving school |
| Admission application | may convert into | Student record | 0 to 1 | Conversion must be idempotent and preserve application history |
| Student | has | Academic history / transfer / withdrawal / document / discipline | 1 to many | Each record carries the student's school ownership |
| School | employs/engages | Staff membership | 1 to many | Staff membership references an active school membership |
| Staff membership | has | Staff profile / employment / qualification / document / lifecycle event | 1 to many or 1 to 1 as table rules specify | Every child is same-school scoped |
| School | defines | Academic year / progression level / subject | 1 to many | Definitions are school-specific |
| Academic year | contains | Academic period | 1 to many | Period belongs to the same school and year |
| Academic year | contains | Academic class | 1 to many | Class belongs to the same school and year |
| Progression level | classifies | Academic class | 1 to many | Same-school relationship |
| Academic class | contains | Class section | 1 to many | Section belongs to the same school/class |
| Curriculum | maps | Progression level and subject | many to many through mapping | Same-school level and subject |
| Student | participates in | Course enrollment | 1 to many | Enrollment is tenant-consistent and historically retained |
| Class section | has | Course enrollment | 1 to many | Student, section, subject, year and period are same-school consistent |
| Staff membership | performs | Teaching responsibility | 1 to many | Subject/class/campus assignments are same-school and effective-dated |
| Class/subject | scheduled in | Timetable entry | 1 to many | Teacher and class/subject scope are same-school |
| Homework assignment | receives | Homework submission | 1 to many | One submission per learner/assignment unless a versioning policy explicitly allows resubmission |
| Assessment | has | Scores/results/events | 1 to many | Student and assessment share school and academic scope |
| Student | has | Student fee balance and payment transactions | 1 to many | Both are student/year-scoped concepts; current schema does not define a direct payment-to-balance foreign key |
| School | has | Subscription/invoice/entitlement | 1 to many | Subscription plan is global; billing record belongs to one school |

The table expresses the domain contract, not a guarantee that every current SQLite foreign key enforces it. Prompt 03 identified legacy single-column foreign keys and other gaps; these remain implementation and migration work.

## 6. Aggregate boundaries and transaction ownership

Use aggregates to keep business invariants inside one owning module. Do not create one enormous aggregate for the entire school.

| Aggregate root | Owns consistency for | Transaction boundary examples |
|---|---|---|
| School | Institutional profile, lifecycle and school-level status transition | Approve/activate/suspend with actor, reason and audit event |
| Campus | Campus profile/status under one school | Create/update/archive campus and validate school ownership |
| School membership | User-school-campus role/status | Invite, accept, switch, suspend or revoke membership |
| Student record | Student's school-owned identity/profile and lifecycle references | Admit/convert, update permitted profile fields, transfer/withdraw |
| Admission application | Application state and review history | Submit, review, accept/reject/waitlist, convert once |
| Academic year | Periods and year lifecycle | Open/close year and validate period boundaries |
| Academic class | Section and academic cohort structure | Create class/section and validate progression/year |
| Course enrollment | Student placement in academic structure | Enroll/withdraw/complete with same-school references |
| Staff membership | School-specific staff relationship and employment | Join, change employment state, terminate/retire with history |
| Assessment | Assessment definition and scoring policy | Publish assessment, record/moderate scores, approve results |
| Report card/result | Calculated result and publication/correction lifecycle | Generate, approve, publish or correct with event history |
| Student finance | Fee obligation and associated payment history | Record/reverse payment with idempotency and immutable receipt/audit |
| School subscription | School's subscription and entitlement state | Apply idempotent billing operation; do not implicitly suspend institution |

Cross-module workflows may coordinate multiple aggregates through an application service. If a workflow cannot fit one database transaction, use explicit states, idempotency and compensating actions; do not hide partial completion.

## 7. Lifecycle and state-machine rules

### 7.1 Institution and campus
- Institution registration and platform approval are distinct from activation.
- A pending or under-review school cannot be treated as an active tenant.
- Platform-authorized transitions require a reason and audit record.
- Suspension restricts access but does not delete school data.
- Campus is subordinate to the school; an inactive/suspended parent school blocks ordinary campus operations.
- School group association does not override the school's lifecycle or tenant isolation.

### 7.2 Identity and membership
- Global account lifecycle is separate from membership lifecycle.
- Membership invitation states are pending/accepted/revoked/expired in the current design.
- Membership states are invited/active/suspended/revoked.
- Only an active membership in an active school and (when set) active campus may establish ordinary school context.
- Revocation must take effect on subsequent request validation; no stale session may preserve access.
- Platform operator access is not created by a school membership or a school role.

### 7.3 Student
- Admission application lifecycle and student enrollment lifecycle are separate.
- A student may be admitted, active/enrolled, transferred, withdrawn or otherwise inactive under school policy; do not invent a single global student status that replaces existing statuses.
- A transfer must preserve the source school's history and create/activate the destination school's relationship only through an authorized workflow.
- Withdrawal does not delete grades, attendance, finance, documents or audit history.
- Discipline/document access is independent of ordinary student-profile access.

### 7.4 Academic
- Academic year and period status control whether new records can be entered or published.
- Class, section, subject and curriculum mappings are school-configurable and versioned.
- Changing current structure must not silently rewrite historical enrollment or result interpretation.
- Course enrollment status is explicitly enrolled/completed/withdrawn in the current schema; history remains attributable to the academic year/period.
- Grade/result correction and publication must be traceable.

### 7.5 Staff and finance
- Employment status is separate from user account status and school membership status.
- Ending employment does not automatically delete a global identity or erase historical approvals/records.
- Student fee finance is separate from platform subscription billing.
- A subscription's past-due or restricted state does not itself mutate institutional lifecycle; platform action is explicit.

## 8. Cross-cutting invariants

These invariants are mandatory acceptance targets for future implementation.

### 8.1 Tenant and reference integrity
- Every school-owned record has one non-null school owner unless an explicitly documented exception is global/platform-owned.
- Every campus reference includes/validates the same school owner.
- Every child-to-parent reference between school-owned entities proves same-school ownership, ideally through composite foreign keys or equivalent database constraints.
- A school-owned record cannot point to a user, student, staff member, class, subject, campus, subscription or document in another school unless a specific cross-school domain relationship is explicitly modeled.
- A client-supplied school/campus/resource ID is only a selector; trusted membership and policy establish authority.
- Missing or inconsistent tenant context fails closed.
- Platform cross-school access is purpose-bound, least-privilege and audited.

### 8.2 Identity and role integrity
- Credentials and global account status live on the global identity.
- School role and campus scope live on membership/grants, not on an inferred global role.
- One global user may have multiple memberships; each membership has its own role and status.
- Role permission defaults do not replace ABAC checks for resource ownership, assignment, sensitivity and lifecycle.
- Explicit deny overrides inherited allow.

### 8.3 Academic and person integrity
- Student admission/application does not imply an active student enrollment until conversion is accepted.
- A guardian account link does not automatically establish legal guardianship or permission to view all child data.
- Student, academic and staff records remain school-owned even when the same global identity participates in multiple schools.
- No automatic person matching by name, date of birth, phone or email.
- Curriculum and grade structures are configurable; no universal K2–12 assumption.
- Historical results preserve original score, maximum score, labels, publication state and recorder metadata.

### 8.4 Financial integrity
- Monetary amounts use the existing integer minor-unit model for platform subscription billing where implemented; currency is explicit.
- Existing student fee fields use legacy REAL amounts; do not silently reinterpret or convert them in this prompt.
- A payment is never inferred from a browser redirect or a subscription state.
- Financial corrections use auditable compensating records rather than destructive history edits.
- Idempotency is required for billing-provider operations and must be designed for future payment mutations.

### 8.5 Privacy, files and audit
- Student discipline, guardian data, student documents and staff HR documents are separately permissioned.
- File storage keys are not public authorization tokens.
- Audit events record actor, scope, action, target and time without secrets or unnecessary sensitive payloads.
- Exports, analytics, search indexes, notifications and background jobs retain source ownership and enforce the same tenant boundary.

## 9. Existing-schema relationship gaps requiring explicit follow-up

This section is deliberately candid: domain relationships are not uniformly enforced by current declarations.

| Current source evidence | Domain risk | Follow-up owner |
|---|---|---|
| Legacy `students` has a globally unique admission number in its original declaration | Admission-number uniqueness may need to become school-scoped only after compatibility analysis; do not drop global uniqueness blindly | Prompt 05 / later migration plan |
| Legacy `parent_student_links` and `student_guardians.parent_user_id` both represent parent/student association | Duplicate relationship sources can disagree on verification, consent and access | Student Information module owner; define one canonical authorization path |
| Core student-owned tables often reference `students(id)` alone while also storing `school_id` | A row may have a tenant key that does not prove its referenced student belongs to that tenant | Prompt 05 and later constraint migration |
| `student_finances` is declared with `student_id` and `academic_year` (its school ownership is added/backfilled by later initialization logic); `finance_payments` stores `school_id`, `student_id` and `academic_year`, but its declared FK references student ID alone | The balance and payment are not connected by a direct FK/allocation record; same-school and same-year consistency is not guaranteed by the payment FK declaration | Finance module owner |
| Academic tables include school IDs but many references are single-column IDs | Same-school year/level/class/section/subject consistency must be checked for each relationship | Academic Structure module owner |
| `course_enrollments` links student, section, subject, year and optional period | All referenced entities must belong to the same school and academic scope; verify DB constraints/triggers and service checks | Academic Structure module owner |
| Staff module has composite FKs for several profile/employment relations, while responsibilities also reference subjects | Verify all staff-to-subject/class/campus links have same-school enforcement | Staff module owner |
| Homework submissions reference assignment and student plus school ID | Assignment and student must belong to the same school; verify database-level enforcement | Teaching & Learning module owner |
| Assessment engine coexists with legacy grades/report cards | Define mapping and authority for score/result/publication; do not double-count or silently replace legacy history | Assessment module owner |
| One student row has one legacy account link | Multi-school student enrollment and cross-school transfer identity remain under-modeled | Future Student Identity ADR |
| School group membership schema currently enforces one group per school | Confirm whether one-school-one-group is a product rule or a temporary limitation before broadening | School Network owner |
| Onboarding outbox lacks school ownership column | Classify platform-wide versus tenant-targeted notifications before changing schema | Onboarding/Communication owner |
| School subscription and student fee finance are separate implementations | Keep platform billing distinct from student fee ledger and receipts | Finance/Subscription owners |

No schema changes are included here. These gaps are requirements for later focused implementation and migration work, not permission to patch them without tests and review.

## 10. Recommended canonical relationship map

```mermaid
erDiagram
    SCHOOL_GROUP ||--o{ SCHOOL_GROUP_MEMBERSHIP : groups
    SCHOOL ||--o{ SCHOOL_GROUP_MEMBERSHIP : associates
    SCHOOL ||--o{ CAMPUS : owns
    SCHOOL ||--o{ SCHOOL_MEMBERSHIP : grants
    GLOBAL_USER ||--o{ SCHOOL_MEMBERSHIP : holds
    SCHOOL ||--o{ STUDENT : owns
    STUDENT ||--o{ STUDENT_GUARDIAN : has
    STUDENT ||--o{ STUDENT_ADMISSION_HISTORY : accumulates
    SCHOOL ||--o{ ACADEMIC_YEAR : defines
    ACADEMIC_YEAR ||--o{ ACADEMIC_PERIOD : contains
    SCHOOL ||--o{ GRADE_LEVEL : defines
    GRADE_LEVEL ||--o{ ACADEMIC_CLASS : classifies
    ACADEMIC_YEAR ||--o{ ACADEMIC_CLASS : schedules
    ACADEMIC_CLASS ||--o{ CLASS_SECTION : contains
    SCHOOL ||--o{ SUBJECT : defines
    STUDENT ||--o{ COURSE_ENROLLMENT : participates
    CLASS_SECTION ||--o{ COURSE_ENROLLMENT : receives
    SUBJECT ||--o{ COURSE_ENROLLMENT : teaches
    SCHOOL ||--o{ STAFF_MEMBERSHIP : engages
    GLOBAL_USER ||--o{ STAFF_MEMBERSHIP : identifies
    STAFF_MEMBERSHIP ||--o{ TEACHING_RESPONSIBILITY : performs
    SCHOOL ||--o{ ASSESSMENT : defines
    ASSESSMENT ||--o{ ASSESSMENT_SCORE : records
    STUDENT ||--o{ ASSESSMENT_SCORE : earns
    STUDENT ||--o{ STUDENT_FINANCE : has_balance
    STUDENT ||--o{ FINANCE_PAYMENT : has_payment
    SCHOOL ||--o{ SCHOOL_SUBSCRIPTION : contracts
    SUBSCRIPTION_PLAN ||--o{ SCHOOL_SUBSCRIPTION : offers
```

The diagram is a conceptual map. Names such as `STUDENT_ADMISSION_HISTORY`, `ASSESSMENT` and `SCHOOL_SUBSCRIPTION` represent domain concepts and are not assertions that identically named tables exist. In particular, the two student-finance relationships shown are independent: the current schema has no direct payment-to-balance foreign key or explicit allocation entity, even though the application flow updates the balance when recording a payment. Use the entity catalog and current-source inventory for actual implementation names.

## 11. Implementation sequence and migration safety

Prompt 04 defines the model; it does not implement schema changes. The next engineering steps should be:

1. Prompt 05 defines Flask module boundaries and service/repository contracts from these aggregates.
2. Build a table-to-entity and route-to-use-case traceability inventory, including raw SQL, background work, files, exports and notifications.
3. Select a small, high-value relationship slice for implementation only after ownership and route usage are understood.
4. Preserve old columns and IDs; use additive, idempotent migrations and explicit backfills.
5. For every migration, use disposable legacy fixtures, row-count/ID/financial-total comparisons, FK checks, backup/restore rehearsal and cross-school negative tests.
6. Keep SQLite as the current supported runtime. PostgreSQL and RLS remain a separately approved future workstream.
7. Obtain explicit owner approval before any production migration, data rewrite, deployment or destructive operation.

## 12. Prompt 04 acceptance criteria

Prompt 04 is ready for review when:

- all major current repository concepts are assigned to bounded contexts and data owners;
- global identity, school membership, school, school group and campus are distinct;
- student, guardian, admission, transfer and withdrawal relationships are explicit;
- staff membership and school-specific HR records are distinct from global identity;
- academic year, period, progression level, class, section, subject, curriculum and enrollment are distinct and configurable;
- assessment engine and legacy grade/report-card history coexist without assumed equivalence;
- student fee finance is distinguished from platform subscription billing;
- aggregate boundaries, relationship cardinalities and lifecycle invariants are documented;
- known schema gaps and unresolved product decisions are visible rather than silently guessed;
- no existing IDs, accounts, records, database schema or deployment settings are changed.

---

**Safety statement:** This document is a domain design and relationship contract. It does not implement or certify complete tenant isolation, alter the live schema, authorize data migration, or enable PostgreSQL.
