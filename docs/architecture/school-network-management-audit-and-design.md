# Prompt 07 — School Network Management Architecture, Existing-System Audit and Hardening

**Project:** Digital Education Ecosystem  
**Repository:** `emmanuellloyd59/glihs-portal`  
**Audit baseline:** `bb1bf25833c098e1766d8971ea955cfc4e2cc0aa` (main, 2026-12-08)  
**Implementation branch:** `feature/prompt-07-school-network-audit-hardening`  
**Status:** In progress; implementation and regression verification are pending CI  
**Architecture constraints:** Existing Flask modular monolith; SQLite remains active; additive/backward-compatible changes only

## 1. Executive finding

The repository already contains a substantial School Network foundation. Prompt 07 is therefore an audit, gap-closure and progressive-hardening task—not a greenfield build.

The principal implementation is `school_network.py`, integrated with `app.py`, `authorization.py`, `identity_memberships.py` and `school_onboarding.py`. It already provides additive institution profile columns, school groups, group memberships, campuses, contacts, network audit events, public pending registration, platform review/activation, school-scoped profile/campus APIs and administrative screens. The international onboarding wizard separately provides resumable applications, country requirement profiles, email verification, rate limiting, service requests and administrator invitations.

The existing implementation is useful but does not yet satisfy every Prompt 07 acceptance criterion. In particular, there is no public institution directory with an explicit publication/visibility contract; the older direct registration route remains a second public path that bypasses onboarding email verification; institution profile fields and campus administration UI are incomplete; and tenant isolation is not certified across all legacy application routes.

No CMHS-only identity has been introduced. The existing legacy school record and integer IDs remain in place.

## 2. Existing-system inspection

### 2.1 Inspected source and test inventory

| Area | Existing source | Finding |
|---|---|---|
| Flask composition and SQLite | `app.py` | Existing app factory/composition is still a legacy global Flask app; SQLite is the configured runtime database |
| School/institution model | `schools` table in `app.py`; `school_network.py` | Existing `schools` row is the institution/tenant; new profile data is added to this row |
| School groups | `school_groups`, `school_group_memberships` | Group is an organizational grouping above school tenants; group membership does not merge tenant data |
| Campus model | `campuses` | Campus is a child unit of one school; composite uniqueness supports school-scoped campus IDs and codes |
| Contacts | `school_contacts` | Contacts may be institution-wide or associated with a campus |
| Registration | `/school-network/register`, `POST /api/v1/schools` | Direct public registration creates pending/inactive school records |
| International onboarding | `school_onboarding.py` | Separate resumable wizard, country profiles, email verification, rate limits and administrator invitation flow |
| Authorization | `authorization.py` | Scoped RBAC/ABAC, role permissions, grants, explicit deny and authorization audit |
| Identity and memberships | `identity_memberships.py` | Global user identities with active school/campus memberships and a server-verified membership switch |
| School Network UI | `templates/school_network/*.html` | Registration, platform review and profile/campus display exist; public directory and complete editing screens do not |
| School Network tests | `tests/test_school_network.py` | Covers additive migration, registration, lifecycle, group membership, school profile and cross-school denial |
| Onboarding tests | `tests/test_international_onboarding.py` | Covers draft/resume, email verification, country requirements, duplicate checks, invitations, abuse limits and onboarding flow |

### 2.2 Existing behavior verified from source

- `initialize_school_network_schema()` adds profile/lifecycle columns and creates supporting tables with SQLite `IF NOT EXISTS` and additive `ALTER TABLE` statements.
- The legacy school row is retained. Existing school IDs and user/account records are not intentionally rewritten by this module.
- Public registration creates a school with `status='suspended'` and `lifecycle_status='pending'`; registration does not itself activate an institution.
- Platform review and activation are separated into lifecycle actions.
- School-scoped access checks the authenticated school identity and calls the authorization service. Foreign-school identifiers are concealed with a 404 response.
- Campus reads and updates constrain campus records by both campus ID and school ID.
- Group membership is unique per school in the current model. It does not authorize access to another member school.
- Membership switching checks that the selected membership belongs to the authenticated user and that its school/campus is active.
- International onboarding keeps draft applications separate from school rows until submission and email verification requirements are satisfied.
- Existing tests are isolated against temporary SQLite databases. Their passing status is not a production database or full-route isolation certification.

### 2.3 Limits of this audit

This is a source, schema-initialization, route, template, ADR and test audit. It is not a live inspection of production records, production credentials, hosting configuration, backups or every legacy SQL query. It does not certify that every legacy route is tenant-safe.

## 3. Institutional domain architecture

### 3.1 Terminology and entity boundaries

| Term | Meaning in this platform | Current representation |
|---|---|---|
| Organization | A legal/administrative body that may operate or group institutions | Partially represented by `school_groups`; a universal organization/legal-entity model is not yet present |
| Institution | An independently governed educational provider participating in the network | A row in `schools`; institution is the domain term for the school tenant |
| School | The operational institution and tenant boundary for existing school-owned records | Existing `schools` row; preserve this stable identity and its integer ID |
| Campus | A physical or operational site belonging to one institution | `campuses`, with mandatory `school_id` |
| School group | An optional organizational grouping of multiple independent school tenants | `school_groups` and `school_group_memberships` |
| Institution membership | A user's scoped relationship and role within a school or campus | `school_memberships` |
| Network participation | The institution's registration, review, approval, active and suspended state | `schools.lifecycle_status` plus legacy `schools.status` compatibility |

**Decision:** Do not create a second `institutions` table that duplicates `schools`. For this platform, Institution and School refer to the same tenant aggregate. Organization and School Group are not synonyms: a group can relate multiple independently administered schools, while each school retains its own tenant boundary. A future legal-entity model should be introduced only when a real requirement distinguishes a legal owner from an operating school group.

### 3.2 Relationship diagram

```mermaid
erDiagram
    SCHOOL_GROUP ||--o{ SCHOOL_GROUP_MEMBERSHIP : groups
    SCHOOL ||--o| SCHOOL_GROUP_MEMBERSHIP : participates
    SCHOOL ||--o{ CAMPUS : contains
    SCHOOL ||--o{ SCHOOL_CONTACT : owns
    CAMPUS o|--o{ SCHOOL_CONTACT : may_scope
    USER ||--o{ SCHOOL_MEMBERSHIP : holds
    SCHOOL ||--o{ SCHOOL_MEMBERSHIP : authorizes
    CAMPUS o|--o{ SCHOOL_MEMBERSHIP : scopes
    SCHOOL ||--o{ SCHOOL_NETWORK_AUDIT : target
```

The diagram is conceptual. It does not imply that all legacy application tables already have composite tenant foreign keys.

## 4. Institutional profile specification

### 4.1 Current fields on `schools`

The current implementation supports: name, slug, legal name, institution type, classification, ownership type, owner/responsible authority name, registration number, website URL, description, address lines, city, county, region, postal code, country code, time zone, contact email, contact phone, legacy status, lifecycle status, created/updated timestamps.

### 4.2 Required future profile fields

The following fields are not all represented in the current School Network schema and must not be claimed as implemented:

- Public display name distinct from legal name.
- Explicit public directory visibility and publication approval.
- Verified-institution indicator with verifier, evidence reference and verification timestamp.
- Educational levels served as structured, configurable values rather than one hard-coded grade range.
- Establishment date/year.
- Logo and branding asset references (prefer the existing School Configuration domain rather than duplicate branding storage).
- Country-specific registration evidence references and retention policy.
- Profile revision/version history.
- Explicit public contact/address fields distinct from private administrative contacts.

Country-specific requirements belong in versioned country requirement profiles, not in global hard-coded validation branches. Registration identifiers are optional unless an active country profile explicitly requires them.

## 5. Institutional data ownership matrix

| Data | Owner | Access boundary | Public by default? |
|---|---|---|---|
| Legal institution identity and registration evidence | Institution | Institution admins with appropriate permission; platform verification staff | No |
| Public display name, description, website, logo | Institution | Institution admins; directory only after publication policy | No |
| Institution-level contacts | Institution | Authorized institution users | No |
| Campus identity, address and contacts | Institution; campus-scoped child data | Institution users; campus users only within granted scope | No |
| Student, guardian and academic records | Institution | Existing domain permissions and tenant context | Never |
| Staff and HR records | Institution | Authorized staff/HR roles | Never |
| Fees, payments and financial records | Institution | Authorized finance roles | Never |
| School group identity and group membership | School group plus participating school relationship | Platform governance; group-level access only where explicitly granted | No |
| User identity and credentials | Global user | Authenticated user and platform identity controls | Never |
| School/campus role membership | Membership relationship | User, authorized school/campus admins and platform security | No |
| Platform policy and network audit | Platform | Platform-authorized operators and auditors | No |

A group relationship does not make student, staff, financial or administrative data visible to another member school.

## 6. School Network discovery and privacy specification

### Current state

There is no public, filterable school directory in the inspected School Network routes. `GET /api/v1/schools` is authenticated and returns an authorized user's own institution or the platform-owner's administrative list. It is not a public directory API.

### Required design before public release

1. Add an explicit `directory_visibility` state (private, unlisted, public) with a safe private default.
2. Add a separate publication/verification state; directory visibility must not imply official accreditation or legal verification.
3. Publish only allow-listed fields: public display name, public description, public website, public logo reference, country, region/city at the institution's chosen precision, institution type/classification, levels served and approved public contacts.
4. Never serialize the complete `schools` row to a public endpoint.
5. Exclude registration evidence, owner/private contacts, operational settings, campus-user lists, student/staff/finance data, internal notes and audit data.
6. Add indexed filters for country, region, institution type, classification and levels served; validate and cap pagination.
7. Make visibility changes audited and reversible; a suspended/archived institution must disappear from public results.
8. Add privacy tests that seed private values and assert they never appear in public responses.

Do not implement a public directory by simply removing `@login_required` from the existing endpoint.

## 7. Administration and permission matrix

| Actor | Permitted responsibilities | Explicit restrictions |
|---|---|---|
| Platform owner / authorized platform operator | Review registrations, approve/reject, activate/suspend/archive, manage groups and network policies | Platform identity is distinct from a school membership; tenant operations still require explicit selected-school context where policy requires it |
| Institution owner | Institution-level governance and delegated administration (target capability) | Current schema stores owner name but does not yet provide a complete separate owner identity/ownership grant lifecycle |
| School administrator | Manage own active institution profile, contacts, campus administration and authorized school workflows | Cannot manage another school or platform policy |
| Campus administrator | Manage assigned campus operations within campus scope (target capability) | Cannot read or modify another campus or school without an explicit grant |
| Registrar | Student-record and admissions responsibilities granted by school policy | No automatic platform, finance or unrelated campus authority |
| Principal / vice principal | Academic and operational responsibilities granted by school policy | No automatic platform-wide authority |
| Teacher and other school roles | Only the resources and actions assigned by scoped policy | No authority derived from client-supplied school/campus IDs |
| Multi-school member | Switch only among active memberships belonging to the authenticated global user | A selected school ID alone never establishes membership |

The current authorization service is the source of role permissions. Route-local role checks are additional guards, not a replacement for scoped authorization. The separate owner role and campus-specific user experience remain backlog work.

## 8. Institution and campus lifecycle

### 8.1 Institution states

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> under_review
    pending --> approved
    pending --> rejected
    under_review --> approved
    under_review --> rejected
    approved --> active
    active --> suspended
    suspended --> active
    rejected --> archived
    suspended --> archived
```

| Action | Authorized actor | Preconditions | Required audit |
|---|---|---|---|
| Submit registration | Public applicant | Valid fields; rate limit passes | Registration submitted |
| Start review | Platform operator | Pending | Previous/new state and actor |
| Approve | Platform operator | Pending or under review | Decision and actor |
| Reject | Platform operator | Pending or under review | Decision and actor |
| Activate | Platform operator | Approved | Previous/new state and actor |
| Suspend | Platform operator | Active | Reason and actor should be captured |
| Reactivate | Platform operator | Suspended | Decision and actor |
| Archive | Platform operator | Rejected or suspended | Decision and actor |

Institution status is separate from subscription, user-account, membership and campus status. Suspension must not delete records. The existing implementation synchronizes `schools.status` with `lifecycle_status` for legacy compatibility.

### 8.2 Campus states

Recommended campus transitions are active → suspended/archived and suspended → active/archived; archived is terminal. The Prompt 07 branch now enforces this transition policy in the campus update API. Campus status never changes the owning institution's lifecycle state.

## 9. Tenant-isolation security assessment

### Controls observed

- School-scoped route access checks compare the authenticated school context with the requested school and conceal foreign IDs.
- Campus reads/updates include both `campus_id` and `school_id` in SQL predicates.
- Campus/contact creation validates that any campus belongs to the requested school.
- Platform owner access is separately checked from school-admin access.
- Authorization membership checks require an active membership for the authenticated user.
- School group membership does not itself grant access to member schools.
- Network lifecycle/profile actions write audit records.

### Remaining release risks

- The old legacy route inventory is not fully audited for tenant predicates and permission checks.
- Existing core child tables and routes do not uniformly enforce composite `(school_id, parent_id)` relationships.
- The current public direct-registration path and international onboarding wizard are parallel workflows. The direct path now shares the onboarding rate-limit table, but it still does not perform the wizard's applicant email-verification step.
- No public directory publication/visibility boundary exists yet.
- Campus-specific permissions and complete campus-admin workflows need route-by-route verification.
- Platform/school switching and global identity changes require continued regression coverage.
- No production row-level security or complete database-level tenant isolation is claimed.

## 10. Database compatibility and migration plan

### Current implementation

The School Network initializer uses SQLite-compatible additive column/table/index operations. It does not replace the `schools` table or reset records. Existing integer school IDs remain stable. The campus table has school-scoped code uniqueness and a composite `(school_id,id)` key; contacts and memberships use composite school/campus references where defined.

### Safe next migration sequence

1. Inventory production schema/version and take a verified backup before any deployment migration.
2. Add missing profile/publication fields additively with conservative defaults (especially private visibility).
3. Add structured educational-level and public-profile revision tables only after the domain shape is accepted.
4. Add indexes and tenant-aware constraints in a way supported by the deployed SQLite version.
5. Backfill only from verified existing values; never infer public consent, accreditation or owner identity.
6. Validate row counts, foreign-key checks, duplicate slugs and campus ownership.
7. Rehearse backup/restore and rollback against a production-like copy.
8. Deploy only with explicit owner approval and a documented recovery plan.

SQLite remains the active runtime. The incomplete PostgreSQL integration remains disabled. No production migration, backup, restore, deployment or data rewrite is authorized by this Prompt 07 branch.

## 11. User interface and workflow specification

| Interface | Current state | Required completion |
|---|---|---|
| Platform-owner network dashboard | Exists at `/platform/schools` | Add filters, search, pagination, verification evidence and reasoned status actions |
| Institutional registration | Simple public form and international wizard exist | Consolidate to one authoritative flow without breaking legacy clients; add clear privacy and verification disclosures |
| Institution profile | Read/display screen exists | Add validated profile editing, display-name/publication controls and profile history |
| School directory | Not implemented | Public/private allow-list API and responsive search/filter UI |
| Campus management | Campus create and list exist | Add edit/status UI, campus-specific administrator assignment and campus settings |
| Institution administration | Membership and invitation foundations exist | Clear owner/admin delegation and role management interface |
| Verification/approval queue | Platform dashboard exists | Evidence review, reviewer notes, reason capture, queue filtering and audit detail |
| Error/validation states | API and form validation exist | Consistent accessible messages, field-level errors and low-bandwidth behavior |

The interfaces should remain responsive, accessible, keyboard-usable and lightweight for lower-end devices and limited-bandwidth environments.

## 12. Defect register

| ID | Severity | Finding | Safest correction | Status |
|---|---|---|---|---|
| NET-07-01 | High | Legacy direct public registration was not rate-limited, while the international wizard was rate-limited | Reuse the same HMAC-derived IP/email keys and `onboarding_rate_limits` table; preserve the route and pending-only behavior | Fixed in this branch; automated coverage added |
| NET-07-02 | High | Direct registration does not require the email-verification step enforced by the international wizard | Consolidate the public entry points through one verified workflow; retain compatibility until clients and migration path are known | Open; do not silently break the legacy route |
| NET-07-03 | High | No explicit public directory visibility/publication model exists | Add private-by-default visibility, allow-listed public serializer and privacy tests before publishing directory data | Open |
| NET-07-04 | Medium | Campus create/update and contact creation accepted malformed optional email/country values | Validate optional email and two-letter country codes before writes | Fixed in this branch; automated coverage added |
| NET-07-05 | Medium | Campus status updates allowed arbitrary transitions, including reactivating archived campuses | Enforce active/suspended/archived transition rules; archived is terminal | Fixed in this branch; automated coverage added |
| NET-07-06 | Medium | Institution lifecycle review read and wrote state without an explicit write lock | Serialize lifecycle state decisions with SQLite `BEGIN IMMEDIATE` | Fixed in this branch; regression suite pending |
| NET-07-07 | Medium | Platform HTML and API lifecycle transition maps are duplicated | Extract a single transition service in a later focused refactor with route compatibility tests | Open |
| NET-07-08 | Medium | Institution owner is currently a text profile field, not a distinct verified identity/ownership relationship | Define owner membership, transfer, delegation and recovery policy before adding tables | Open |
| NET-07-09 | Medium | Campus administration UI is primarily create/list; edit/status and administrator assignment are incomplete | Extend existing profile UI after permission model and interaction tests are specified | Open |
| NET-07-10 | Medium | Public profile fields, logo reference, establishment date and educational levels served are incomplete | Extend the profile contract additively and reuse School Configuration branding | Open |
| NET-07-11 | High | Legacy application tenant isolation is not certified route-by-route | Maintain a route/data access inventory and add adversarial school A/B tests before release | Open; broader than this prompt's safe code scope |
| NET-07-12 | Low | Current school group membership permits one group per school | Confirm whether cross-group affiliation is a real requirement before changing the uniqueness rule | Decision pending; no schema change |

No issue is described as resolved unless the code change and relevant automated tests are present. “Open” means intentionally retained as a tracked issue, not overlooked.

## 13. Prompt 07 implementation changes in this branch

1. Added reusable optional email and country-code validation for campus/contact inputs.
2. Validated and normalized campus contact email and country code before insert/update.
3. Validated institutional contact email before insert.
4. Enforced campus lifecycle transitions; archived campuses cannot be reactivated.
5. Serialized institution lifecycle decisions with SQLite `BEGIN IMMEDIATE` to avoid stale concurrent state transitions.
6. Added the shared onboarding rate-limit table to the School Network initializer when absent, preserving compatibility with the existing onboarding initializer.
7. Applied the same HMAC-derived IP/email rate-limit keys and limits (20 per IP and 8 per email in 30 minutes) to both legacy public registration endpoints. Existing pending/inactive registration behavior remains unchanged.
8. Added regression tests for invalid campus/contact data, terminal campus archival and the legacy registration email rate limit.

No new institution table, destructive migration, production database operation, PostgreSQL enablement or deployment is included.

## 14. Automated testing plan and evidence

### Required local/CI command

```bash
SECRET_KEY=ci-only-test-secret SESSION_COOKIE_SECURE=false python -m unittest discover -s tests -v
```

The repository CI matrix runs this command on Python 3.11 and Python 3.14.

### Prompt 07 focused coverage

- Additive/idempotent migration preserves legacy school ID and user references.
- Public registration creates pending/inactive institution and audit event.
- Duplicate slug detection and input validation.
- Platform-only institution lifecycle transitions.
- School A/B profile and campus access denial.
- Campus/contact ownership validation.
- Invalid campus/contact email and country values rejected without writes.
- Campus archive transition is terminal.
- Legacy direct registration obeys shared per-email rate limit.
- Existing international onboarding suite continues to cover draft/resume, verification, country rules, invitations, abuse controls and end-to-end approval/configuration.

### Evidence rule

CI results must be checked for the exact PR head SHA and both Python versions. A passing PR-head run is not a production test and does not prove all legacy routes tenant-safe. Failures must be fixed and rerun; no test result is assumed.

## 15. Prioritized implementation backlog

| Priority | ID | Work | Dependency |
|---|---|---|---|
| P0 | NET-07-02 | Unify direct registration and verified onboarding without breaking legacy clients | Client/API compatibility inventory |
| P0 | NET-07-03 | Private-by-default public directory visibility and allow-listed serializer | Profile/publication field design |
| P0 | NET-07-11 | Route-by-route tenant isolation inventory and school A/B security tests | Existing tenant/data ownership map |
| P1 | NET-07-08 | Institution owner identity, delegation and transfer lifecycle | Identity/membership ADR review |
| P1 | NET-07-09 | Campus admin assignment and complete campus management UI | Campus-scoped permission tests |
| P1 | NET-07-10 | Public display profile, educational levels and branding references | School Configuration contract |
| P2 | NET-07-07 | Shared institution lifecycle transition service | API and form compatibility tests |
| P2 | NET-07-12 | Decide whether group affiliation is one-to-one or many-to-many | Product/domain decision |

## 16. Acceptance assessment

| Prompt 07 criterion | Assessment |
|---|---|
| Existing implementation inspected | Completed at source/schema/route/template/test level |
| Institution, organization, school and campus concepts distinguished | Defined; no duplicate institution table proposed |
| Institutional hierarchy and data ownership | Documented |
| Institutional profile specification | Current and missing fields documented |
| Discovery and privacy | Requirements specified; public directory remains unimplemented |
| Administration permissions | Current and target boundaries documented |
| Institution lifecycle | Existing states/transitions documented; transaction hardening added |
| Tenant isolation | Current controls and unresolved certification gap documented |
| SQLite compatibility and backward compatibility | Additive approach preserved; no production migration |
| Defects classified and tracked | Register created; scoped corrections added |
| Automated tests | Added; exact CI evidence pending |

**Prompt 07 is not yet accepted.** The public directory, verified single-path registration, owner identity, complete campus administration and legacy-route tenant isolation remain outstanding. This branch must pass the configured regression matrix and receive review before any merge. Stage 2 must continue in the exact 07–12 order; no later prompt is started here.
