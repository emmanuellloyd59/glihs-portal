# Prompt 05 — Modular Application Architecture and Flask Module Boundaries

**Programme:** Digital Education Ecosystem  
**Repository:** `emmanuellloyd59/glihs-portal`  
**Baseline:** Prompt 04 merge `0a762e43274faa315843816dc723dbe00c1130f3`  
**Current runtime:** Flask application, SQLite, Flask-Login, Flask-WTF, Gunicorn  
**Architecture direction:** Existing application retained; modular monolith; explicit dependency injection  
**Decision status:** Source-grounded architecture and extraction plan. No application refactor, schema change, production data change or deployment is included.

## 1. Purpose and scope

This prompt defines practical Flask module boundaries for the existing Digital Education Ecosystem repository. It records the current application entry point, route-registration styles, database access, module responsibilities, test organization and deployment constraints visible in source. It then defines a target package layout and a safe, staged extraction sequence.

This is an audit and design deliverable, not an implementation refactor. It does not move files, rename routes, change imports, alter database initialization, add dependencies, change hosting settings, run migrations against valuable data or claim that tenant isolation is complete.

The accepted direction remains a **modular monolith**. The project must not be restarted, rewritten in another framework, split into microservices prematurely, or made CMHS-only. Existing CMHS records and workflows remain compatibility constraints while the platform serves independent schools.

## 2. Inspection method and evidence boundary

The inspection used the repository's `main` source at the Prompt 04 merge baseline. Files inspected include:

- `app.py`, `requirements.txt`, `.github/workflows/tests.yml` and `README.md`;
- domain modules for authorization, identity/memberships, school network, onboarding, school configuration, student information, staff records, academic structure, assessment, subscriptions and ERP;
- legacy route modules for homework, staff attendance, school performance and demo staff;
- representative test modules and the accepted modular-monolith, coding and migration standards.

This is a source-code inspection. It does not inspect the live Render service, production filesystem/database, environment variables, deployed process command, or actual production schema. No runtime security certification or production-readiness conclusion is made.

## 3. Current application structure

### 3.1 Application entry point

`app.py` is the current application entry point and defines a module-global Flask application. It is approximately 3,168 lines at this baseline and combines:

- environment and Flask configuration;
- session, CSRF and response security-header setup;
- SQLite connection creation;
- core table creation, compatibility migrations and seed helpers;
- audit and school-context helpers;
- the Flask-Login user adapter and user-loading functions;
- legacy HTML routes and their business logic;
- SQL queries and transaction handling;
- imports, schema initialization and route registration for extracted modules.

The same file therefore acts as application composition root, infrastructure adapter, migration runner, identity compatibility layer and a large legacy web/controller module. These responsibilities are not yet cleanly separated.

### 3.2 Database and initialization lifecycle

- `DATABASE_PATH` selects the SQLite file; the default is `instance/glihs.db`.
- `get_db_connection()` creates a SQLite connection, uses `sqlite3.Row`, sets a 10-second connection timeout and enables `PRAGMA foreign_keys = ON`.
- Core schema setup is in `initialize_database()` in `app.py`.
- The core initialization function contains compatibility migrations, including rebuild-style migrations for selected legacy tables. The migration functions and their data-preservation implications are documented in Prompt 03.
- `initialize_database()` is called at module import. The module also creates the instance directory while importing.
- The core initializer conditionally discovers some later module initializers through `globals().get(...)`, then the bottom of `app.py` imports and initializes modules and registers routes.
- Several extracted modules expose their own additive schema initializer. Schema setup is therefore distributed across the entry point and domain modules, and its ordering is partly encoded by import/registration order.

**Implication:** importing `app` has filesystem and database side effects. Tests import `app` and then switch/reinitialize temporary databases. An application factory and an explicit, ordered initialization lifecycle are desirable, but must be introduced compatibly and only after tests characterize current startup behavior.

### 3.3 Route registration patterns

The repository currently has two different integration styles:

1. **Blueprint factories with explicit dependencies.** Examples include `create_school_network_blueprint(connection_factory)`, `create_school_configuration_blueprint(connection_factory)`, `create_membership_blueprint(connection_factory)`, `create_authorization_blueprint(connection_factory)`, `create_student_information_blueprint(...)`, `create_assessment_blueprint(...)`, `create_subscription_blueprint(...)` and `create_school_erp_blueprint(...)`.
2. **Legacy namespace injection.** `homework.py`, `staff_attendance.py`, `school_performance.py`, `demo_staff.py`, `academic_structure.py` and `staff_records.py` expose registration functions that receive the `app.py` global namespace dictionary. They extract objects such as `app`, `request`, `current_user`, `login_required`, `render_template`, the database connection factory and school-context helpers from that dictionary. The entry point calls these functions with `globals()`.

The second pattern hides dependencies, makes module construction depend on a particular caller's namespace, weakens static inspection, and makes isolated route tests harder. New code must not use it. Existing routes must be migrated incrementally; they must not be removed or silently renamed.

### 3.4 Current route and module inventory

The following inventory is based on route decorators and source files at the baseline. Counts are a source scan, not a claim about the number of unique externally exposed URL rules after registration.

| Current file / capability | Approx. source lines | Route decorators found | Current integration / responsibility |
|---|---:|---:|---|
| `app.py` | 3,168 | 25 | Global Flask app, core schema, auth adapter, legacy student/academic/finance/learning/communication routes |
| `school_network.py` | 915 | 17 | School registry, groups, campuses, contacts, platform review |
| `school_onboarding.py` | 945 | 15 | Country profiles, resumable applications, verification, school activation/configuration workflow |
| `student_information.py` | 1,037 | 29 | Admissions, student records, guardians, transfers, withdrawals, discipline, documents, import/export |
| `school_configuration.py` | 852 | 8 | Versioned school/campus configuration and history |
| `identity_memberships.py` | 656 | 10 | Global identity membership, switching, invitations, recovery |
| `authorization.py` | 722 | 6 | Scoped RBAC/ABAC policy, grants and authorization audit |
| `staff_records.py` | 688 | 2 | Staff membership, employment, qualifications, documents and lifecycle |
| `academic_structure.py` | 386 | 1 | Configurable academic year/period/class/section/subject structures |
| `assessment_engine.py` | 463 | 10 | Assessment definitions, scores, results, approvals and corrections |
| `institution_subscriptions.py` | 317 | 7 | Institution lifecycle, subscription plans and entitlements |
| `school_erp.py` | 413 | 5 | ERP workspace, feature entitlements and composed reports |
| `staff_attendance.py` | 495 | 2 | Staff attendance and reporting |
| `homework.py` | 233 | 1 | Homework assignments and submissions |
| `school_performance.py` | 60 | 1 | School performance summary/report route |
| `demo_staff.py` | 102 | 1 | Development/demo staff provisioning route |

The current architecture already contains meaningful domain modules; the main problem is inconsistent boundaries and composition, not absence of all modularization.

### 3.5 Responsibility map and boundary observations

- **Platform / School Network:** `school_network.py` owns school/group/campus workflows. International onboarding is in a separate `school_onboarding.py` module but is registered alongside School Network and calls its platform-owner check. This is a reasonable logical partnership; the cross-module public contract should become explicit.
- **Identity and authorization:** `identity_memberships.py` owns membership lifecycle; `authorization.py` owns permission evaluation and grants. Both use Flask request/current-user context and a connection factory. The shared authorization interface should be injected into application services rather than importing route code.
- **School configuration:** `school_configuration.py` owns versioned school/campus settings. It should not become the source of authorization or subscription decisions.
- **Student Information:** `student_information.py` owns new student/admissions/guardian/transfer/document workflows, while legacy student list/detail/register/edit routes and parent views remain in `app.py`. This is a split ownership boundary that requires a route/use-case inventory before extraction.
- **Staff:** `staff_records.py` owns staff records but uses namespace injection; staff attendance is separately registered from `staff_attendance.py`; older staff-account approval and demo workflows remain in `app.py` / `demo_staff.py`. Employment, account identity, membership, attendance and payroll must not be collapsed into one table or aggregate.
- **Academic structure:** `academic_structure.py` owns configurable structures but registers routes through namespace injection. Legacy academic/timetable/report-card routes remain in `app.py`.
- **Assessment:** `assessment_engine.py` uses a blueprint factory and an injected school-context resolver. Legacy grades and report-card routes remain in `app.py`; coexistence and mapping must be explicit.
- **Finance:** student fee balances and payment routes remain primarily in `app.py`; platform subscriptions live in `institution_subscriptions.py`. `school_erp.py` composes reports and feature access; it must not create a second student ledger or become the owner of finance transactions.
- **Learning and communication:** homework and staff-facing learning/communication routes are still partly in legacy files; learning materials and announcements are in `app.py`. These need later bounded extraction without changing their current URLs or access behavior.
- **ERP:** `school_erp.py` is an orchestration/workspace layer. It should call capability services, not own duplicate student, staff, attendance, assessment or finance business rules.

### 3.6 Dependency and coupling findings

Observed patterns:

- The database connection factory is passed into several newer modules, which is a useful seam to preserve.
- Blueprint factories already provide a viable migration pattern for new routes.
- The legacy namespace-injection registration functions couple routes to names in `app.py` and make dependencies implicit.
- SQL and schema initialization are frequently colocated with route definitions in newer modules; service and repository layers are not consistently present.
- The central `app.py` still contains a substantial amount of SQL and business validation, so a file move alone would not establish domain ownership.
- Module code imports Flask/Flask-Login directly. A full framework-neutral domain layer is a longer-term option, not a prerequisite for this incremental Flask refactor.
- The current composition is assembled at module import time; there is no inspected `create_app(config)` factory in the current entry point.
- No new dependency is justified for this prompt. `requirements.txt` currently contains Flask, Flask-Login, Gunicorn, Flask-WTF and WTForms.

The audit does not certify the absence of all circular imports or all cross-module table access. Those require automated import-boundary checks and a query-ownership inventory in later implementation work.

## 4. Proposed target architecture

### 4.1 Package layout

Introduce packages only as each extraction is implemented; do not create empty modules for every future product capability.

```text
repository/
├── app.py                         # backwards-compatible WSGI/import entry point
├── application/
│   ├── __init__.py                # create_app(config=None)
│   ├── extensions.py              # Flask-Login, CSRF and shared extensions
│   ├── config.py                  # validated environment/config profiles
│   └── registration.py            # ordered blueprint and compatibility registration
├── core/
│   ├── database.py                # connection factory and transaction contract
│   ├── tenant_context.py          # immutable, server-derived tenant context
│   ├── authorization.py           # narrow authorization interface/protocol
│   ├── audit.py                   # audit interface and event metadata
│   ├── errors.py                  # shared application errors
│   └── clock.py                   # injectable time source where needed
├── modules/
│   ├── identity_access/
│   │   ├── routes.py
│   │   ├── services.py
│   │   └── repositories.py
│   ├── school_network/
│   ├── school_configuration/
│   ├── student_information/
│   ├── staff/
│   ├── academic_structure/
│   ├── assessment/
│   ├── education_finance/
│   ├── subscriptions/
│   ├── learning/
│   ├── communication/
│   └── school_erp/                # composition only
├── templates/                     # preserve current template names/paths initially
├── static/
├── scripts/
├── tests/
└── docs/
```

The layout is a destination, not a one-commit directory migration. Existing root-level modules may remain import-compatible during extraction. The current product's eight ecosystem systems are broader than the modules presently implemented; do not create placeholder modules and do not imply that School Websites, Intelligence Centre or Education Marketplace are complete.

### 4.2 Dependency direction

```text
HTTP / Flask routes
        |
        v
application services (use cases, validation, authorization)
        |
        +------> own-domain repositories
        |
        +------> narrow shared core interfaces
                         |
                         v
                SQLite database adapter

application composition root
        +------> registers routes and injects dependencies
        +------> configures extensions
        +------> invokes explicitly controlled initialization
```

Rules:

1. Routes parse HTTP input, invoke a use case, and translate the result into the existing response/template/redirect contract. They do not own multi-step business transactions.
2. Services own business invariants, authorization requirements and transaction orchestration.
3. A repository owns SQL for its bounded context and requires an explicit tenant context for school-owned operations.
4. A module may call another module's documented application-service interface. It must not write another module's private tables or import its route handlers.
5. Shared core code defines small interfaces and infrastructure contracts; it must not import business modules.
6. The application composition root is the only place that knows all concrete modules and wires their dependencies.
7. Avoid a generic repository framework, service locator, global mutable registry or event bus unless a concrete use case demonstrates the need.
8. Keep synchronous in-process service calls for ordinary workflows. Add outbox/event delivery only for workflows that genuinely need reliable asynchronous side effects.

### 4.3 Core contracts

**Database contract**

- Inject a connection factory or a small database unit-of-work interface.
- Use explicit transaction ownership. A service that owns a multi-step write must make commit/rollback behavior clear.
- Keep SQLite connection settings, including foreign-key enforcement and timeout behavior, centralized.
- Do not allow repositories to open arbitrary database paths or silently create their own connections outside the injected adapter.
- Preserve current SQLite SQL behavior. A PostgreSQL adapter is not part of this prompt.

**Tenant context contract**

- Construct tenant context only after authentication and membership validation.
- Carry the authenticated global user ID, active membership ID, school ID and optional campus ID, with any platform/organization scope represented explicitly.
- Treat client-provided IDs as selectors, never as authority.
- Require tenant context in every school-owned repository/service operation; missing or inconsistent context fails closed.
- Background tasks receive explicit validated actor/service and tenant metadata; they do not infer scope from global process state.

**Authorization contract**

- Services request a named permission with explicit school/campus scope and relevant resource attributes.
- Role defaults do not replace resource ownership, assignment, lifecycle and sensitivity checks.
- Explicit deny, inactive membership and stale session behavior remain enforced.
- Do not move or rewrite the current policy engine as part of the first structural extraction; wrap it behind a narrow interface and preserve its existing regression tests.

**Audit contract**

- Sensitive state changes record actor, tenant scope, action, target and timestamp.
- The audit interface must not log passwords, invitation/recovery tokens, private document contents or unnecessary student/guardian payloads.
- Domain services decide which business actions require audit; route handlers should not be the only audit boundary.

## 5. Flask application factory and compatibility strategy

### 5.1 Factory responsibilities

The eventual `create_app(config=None)` should:

1. create a Flask instance without importing or mutating a global app;
2. load validated configuration and test overrides;
3. initialize extensions once;
4. construct/inject the SQLite connection factory and shared interfaces;
5. register blueprints in a documented order;
6. expose health and compatibility routes;
7. run no destructive migration or production data rewrite as a side effect of importing the package.

The first factory milestone must preserve the current WSGI import target and provide a compatibility `app` object for the existing deployment command. Do not change the Render start command until the actual service configuration is inspected and a separately approved deployment plan exists.

### 5.2 Existing route compatibility

Before moving a route, capture:

- URL path and accepted HTTP methods;
- Flask endpoint name and URL-building references;
- authentication and authorization behavior;
- response status, redirect target, flash messages and JSON shape;
- template name and template context variables;
- CSRF behavior and form field names;
- query parameters, pagination and sorting semantics;
- database side effects and audit events.

Use a thin compatibility route or blueprint alias when necessary. Keep old URLs operational until consumers and templates are migrated and tests prove parity. Do not rename endpoints merely to match the new package layout.

### 5.3 Migration and startup lifecycle

The current module import runs core initialization, and module registration runs additional schema initializers. The first factory change must characterize and preserve the expected startup behavior in disposable tests.

The longer-term direction is to separate schema migration execution from ordinary web-worker startup, with explicit versioned migration commands and serialized execution. That separation must be a dedicated, reviewed implementation because the existing deployment and test workflows currently rely on initialization behavior. Do not disable initializers, change startup order or run production migrations in this architecture-only prompt.

## 6. Incremental extraction sequence

Each step is a separate focused PR with a small diff, compatibility notes, targeted tests and full regression CI.

| Step | Extraction | Scope and guardrails | Exit evidence |
|---|---|---|---|
| 0 | Characterization tests | Snapshot current URL rules, endpoint names, auth outcomes, templates and startup side effects; record database initializer order | Baseline route/contract tests pass on current code |
| 1 | Application factory shell | Add `create_app`, config injection and extension setup while keeping `app.py` compatibility import | Existing WSGI import and all tests pass; no duplicate app/database initialization |
| 2 | Core database and tenant-context interfaces | Centralize connection/transaction construction and introduce explicit tenant context without changing authorization decisions | Connection behavior and missing/cross-tenant context tests pass |
| 3 | Identity and authorization wiring | Inject membership resolver and permission evaluator; keep existing policy implementation and URLs | Existing identity/authorization tests plus stale-session and cross-school tests pass |
| 4 | Small blueprint-factory conversions | Convert one legacy namespace-injection module at a time, beginning with a low-risk capability; do not bulk-move files | No `globals()` injection in the converted module; route parity tests pass |
| 5 | School Network / onboarding / configuration | Formalize service interfaces and ownership between the related modules; preserve school IDs and version history | School/campus cross-tenant and lifecycle regression tests pass |
| 6 | Student Information | Move legacy student use cases behind the existing student-information service/repository boundary; retain legacy routes as adapters | Student IDs, guardian links, admissions, files and export behavior preserved |
| 7 | Staff and academic structure | Separate identity membership from staff employment; move academic structure routes without merging legacy grade/report history | Staff and academic regression tests plus tenant-reference tests pass |
| 8 | Assessment, finance and learning | Extract one bounded use case at a time; retain legacy grades/report cards and student finance records | Financial totals, report publication, scoring and learning route parity verified |
| 9 | ERP and reporting composition | Keep ERP as a consumer of module services; remove duplicate SQL/business ownership only after source tracing | Reports match authorized source data; no duplicate ledger or domain writes |
| 10 | Controlled migration lifecycle | Introduce versioned, serialized migration command only after startup characterization and recovery rehearsal | Legacy fixtures, idempotence, backup/restore and startup tests pass |

Do not proceed to the next step if its exit evidence is incomplete. A folder structure or passing import test alone does not prove a successful extraction.

## 7. Testing and quality strategy

### 7.1 Existing baseline

The repository uses Python `unittest` discovery:

```bash
python -m unittest discover -s tests -v
```

The GitHub Actions workflow `.github/workflows/tests.yml` runs that command on Python 3.11 and 3.14 after installing `requirements.txt`. The test suite includes core portal, migration, authorization, identity/membership, onboarding, school network/configuration, student information/profile/finance, staff records, academic structure, assessment, ERP, report-card, demo-data, SQLite backup and stylesheet tests.

Tests use disposable SQLite databases and fictional fixtures. Several suites import the global `app` object and initialize schemas directly, so factory extraction must not break their setup assumptions without an explicit compatibility adapter and test migration plan.

### 7.2 Required tests for the target architecture

- **Factory:** independent app instances, isolated configuration, no accidental production DB path in tests, extension registration exactly once.
- **Import safety:** importing modules does not create directories, connect to a database, execute migrations or register routes globally.
- **Dependency boundaries:** core imports no business modules; modules do not import `app.py`; no new circular imports; no `globals()` dependency injection.
- **Route compatibility:** old paths, methods, endpoint names, status codes, redirects, templates and JSON response shapes remain stable.
- **Database lifecycle:** connection factory enables foreign keys; transaction commit/rollback and cleanup are tested; initializer ordering and idempotence are explicit.
- **Tenant security:** two-school positive and negative tests for reads, writes, joins, counts, searches, exports, downloads, background jobs and cross-tenant foreign keys; missing tenant context fails closed.
- **Authorization:** role, explicit deny, campus scope, inactive/revoked membership, stale sessions and guessed resource IDs.
- **Domain ownership:** no module writes another module's private tables; cross-module workflows use documented service interfaces.
- **Regression:** complete existing unittest suite on both supported Python versions for every extraction PR.

Do not claim that current test coverage already satisfies this full matrix. It is the acceptance target for the staged work.

## 8. Deployment and operational constraints

- Current source documents Flask/Gunicorn and SQLite as the compatibility baseline. `requirements.txt` includes Gunicorn.
- `README.md` describes the current Render service as running from `main` and warns that SQLite data may be lost if the hosting filesystem is ephemeral.
- No root-level `render.yaml`, `Procfile`, `runtime.txt`, `wsgi.py` or `gunicorn.conf.py` was found in this source inspection. The actual Render service command, disk, environment and deployment settings were not inspected.
- Keep the existing WSGI import target until the service configuration is verified.
- No deployment, restart, secret/configuration change, persistent-disk change or database switch is included.
- SQLite remains the current runtime. The incomplete PostgreSQL PR #51 remains separate and disabled.

## 9. Risks and controls

| Risk | Why it matters | Required control |
|---|---|---|
| Import-time database initialization | Tests, CLI tools and web workers can unexpectedly create/upgrade a database | Characterize startup; introduce factory without silently changing migration behavior; later separate migration command |
| Hidden namespace dependencies | Missing names fail at runtime and module behavior depends on caller globals | Replace one registration function at a time with explicit factories and typed/narrow dependency objects |
| Duplicate route ownership | Legacy and extracted modules may serve overlapping use cases | Build route-to-use-case map; retain one authoritative service and compatibility adapters |
| Cross-module SQL coupling | A module can bypass another module's policy or invariants | Inventory SQL ownership; expose service interfaces; add import/query ownership review |
| Tenant context leakage | A shared connection or global session can use the wrong school | Explicit per-request context, no mutable global tenant, fail-closed repository contracts |
| Migration order and rebuilds | Startup migrations can race or damage legacy relationships | Serialized versioned migrations, disposable legacy fixtures, backup/restore rehearsal and explicit production approval |
| Over-refactor | Large moves obscure behavior changes and make regression failures hard to isolate | One bounded extraction per PR; no mass renaming/formatting; full regression on each PR |
| False modularity | Splitting files without moving SQL and business ownership creates cosmetic boundaries | Services own use cases; repositories own domain SQL; tests assert dependency direction and route parity |

## 10. Prompt 05 acceptance criteria

Prompt 05 is ready for review when:

- the current entry point, database lifecycle, route registration patterns, module responsibilities, test command and runtime constraints are documented from source;
- current Blueprint factories and legacy namespace-injection modules are distinguished accurately;
- existing-vs-target state is explicit and no unsupported claim of complete tenant isolation or production readiness is made;
- a practical target package layout, dependency direction, shared contracts and factory strategy are specified;
- the route/endpoint, identity, template, schema and data compatibility strategy is explicit;
- the extraction sequence is incremental, testable and reversible where practical;
- no application code, database schema, records, credentials, hosting configuration or deployment is changed by this prompt.

## 11. Source inventory used

Primary source files and inspected responsibilities:

- `app.py` — Flask setup, SQLite lifecycle, core migrations, user adapter, legacy routes and module composition.
- `authorization.py`, `identity_memberships.py` — policy and identity/membership modules.
- `school_network.py`, `school_onboarding.py`, `school_configuration.py` — institution, onboarding and configuration modules.
- `student_information.py`, `staff_records.py`, `staff_attendance.py` — student and workforce capabilities.
- `academic_structure.py`, `assessment_engine.py` — academic structure and assessment capabilities.
- `institution_subscriptions.py`, `school_erp.py` — lifecycle/subscription and ERP composition.
- `homework.py`, `school_performance.py`, `demo_staff.py` — legacy namespace-injected route modules.
- `tests/test_app.py`, `tests/test_migrations.py`, `tests/test_access_control.py`, `tests/test_authorization.py`, `tests/test_identity_memberships.py`, `tests/test_international_onboarding.py`, `tests/test_school_network.py`, `tests/test_school_configuration.py`, `tests/test_student_information.py`, `tests/test_student_profiles.py`, `tests/test_student_finances.py`, `tests/test_staff_records.py`, `tests/test_academic_structure.py`, `tests/test_assessment_engine.py`, `tests/test_school_erp.py`, `tests/test_report_cards.py`, `tests/test_demo_staff.py`, `tests/test_demo_student_import.py`, `tests/test_sqlite_backup.py`, `tests/test_stylesheet_cascade.py`.
- `.github/workflows/tests.yml`, `requirements.txt`, `README.md`.
- `docs/architecture/adr/0001-modular-monolith-and-incremental-evolution.md`, `docs/standards/coding-and-repository.md`, `docs/standards/database-migrations.md`.

---

**Safety statement:** Prompt 05 is an architecture audit/design only. It does not implement the refactor, certify tenant isolation, authorize a production migration, enable PostgreSQL, or authorize deployment.
