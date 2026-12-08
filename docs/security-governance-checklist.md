# Security Governance Checklist

**Applies to:** Every Digital Education Ecosystem module, API, integration, migration and operational change  
**Baseline:** Flask / Flask-Login / Flask-WTF / SQLite  
**Owner:** Project owner and designated reviewer  
**Status:** Mandatory review checklist; unchecked items are not assumed implemented.

Use one checklist per feature/PR. Mark each item **Pass**, **Fail**, **Not applicable (with reason)** or **Not verified**. A standard written in documentation is not evidence that a control is implemented.

## A. Identity and authentication

- [ ] Authentication is required for every private operation.
- [ ] Passwords use a modern password-hashing function; plaintext passwords are never stored or logged.
- [ ] Account recovery and invitations use expiring, single-use, hashed tokens.
- [ ] Session invalidation occurs after credential recovery, account suspension or membership revocation as required.
- [ ] Cookie flags, session lifetime and secret configuration are reviewed.
- [ ] Platform-owner identity is distinct from school-level authority.
- [ ] Authentication failures do not disclose sensitive account or tenant existence.

## B. Tenant isolation and authorization

- [ ] School scope is derived from authenticated server-side membership/context.
- [ ] Client-supplied school, campus, user, role and resource identifiers are treated as untrusted selectors.
- [ ] Every read, create, update, delete/archive, search, join, aggregate, export, download and bulk action enforces ownership.
- [ ] Campus scope is validated against its owning school.
- [ ] Role-based permissions and relevant resource attributes are checked server-side.
- [ ] Explicit deny and missing/unknown permission behavior fail closed.
- [ ] Suspended/inactive institutions and memberships are rejected consistently.
- [ ] Platform, organization, school and campus privileges are separated and audited.
- [ ] Cross-school references and guessed object identifiers are rejected without leaking record existence.
- [ ] Background jobs and integrations carry validated tenant context rather than trusting payload fields.
- [ ] Positive and negative tests cover at least two independent schools.

## C. Input, output and browser security

- [ ] Inputs are validated by type, length, format, enum and business rule at service boundaries.
- [ ] SQL uses parameterized values; dynamic identifiers use strict allowlists.
- [ ] Templates escape untrusted output; rich content has a documented sanitization policy.
- [ ] Cookie-authenticated state-changing requests are CSRF-protected.
- [ ] HTTP methods and status codes match the operation.
- [ ] Security headers and cache controls are appropriate for private data.
- [ ] Error responses omit stack traces, SQL, filesystem paths, secrets and private record details.
- [ ] Request size, pagination and resource consumption are bounded.

## D. File handling and exports

- [ ] Upload size, extension, content type and actual file signature are validated where appropriate.
- [ ] Filenames are normalized; files are stored outside executable/public paths where appropriate.
- [ ] Every file download checks current user, tenant, resource and permission.
- [ ] Export queries apply the same tenant and field-level rules as page views.
- [ ] CSV/spreadsheet output neutralizes formula injection.
- [ ] Temporary files and generated exports have controlled retention and access.
- [ ] Sensitive exports are audited.

## E. Database and data integrity

- [ ] Every SQLite connection enables and verifies foreign-key enforcement except for a specifically reviewed migration window.
- [ ] Tenant ownership is enforced in query predicates and relational constraints where feasible.
- [ ] Transactions protect multi-row business operations from partial writes.
- [ ] Duplicate, replay and concurrent-submission behavior is defined.
- [ ] Migrations are additive/idempotent where possible and preserve IDs, hashes, links and history.
- [ ] Any table rebuild has legacy fixtures, pre/post reconciliation, foreign-key checks and tested recovery.
- [ ] Migration execution is serialized and not raced by concurrent web workers.
- [ ] No production migration is run without a verified backup and explicit approval.
- [ ] Financial values are validated and audited; historical transactions are never fabricated from aggregate balances.

## F. Privacy, audit and internationalization

- [ ] Only necessary student, guardian, staff and finance attributes are collected and displayed.
- [ ] Sensitive fields are redacted from logs, analytics, support output and error traces.
- [ ] Sensitive administrative and financial mutations record actor, action, target, tenant, timestamp and safe context.
- [ ] Audit records cannot be silently altered by ordinary users.
- [ ] Retention, correction, export and deletion obligations are documented for the relevant jurisdiction.
- [ ] Country, region, currency, time zone, language and academic settings are configurable rather than hard-coded.
- [ ] Real student/guardian/payment data is not used in development or CI.

## G. Secrets, dependencies and infrastructure

- [ ] Secrets are supplied through environment/hosting secret storage and never committed.
- [ ] No credentials appear in logs, test output, artifacts or PR descriptions.
- [ ] Dependencies are pinned/managed and reviewed for known vulnerabilities before release.
- [ ] Rate limits and abuse controls protect login, invitations, recovery, onboarding and public endpoints.
- [ ] TLS, secure cookies, host configuration and proxy settings are reviewed for the deployment environment.
- [ ] Database storage durability, backup frequency and restore procedure are verified.
- [ ] Monitoring and health checks do not expose internal data.
- [ ] Staging and production secrets/data are separated.

## H. Testing and review evidence

- [ ] Focused tests cover success, invalid input, duplicate/replay, unauthenticated and unauthorized cases.
- [ ] Cross-tenant negative tests cover relevant reads and writes.
- [ ] Migration tests cover legacy schema and data preservation.
- [ ] Full regression command executed: `python -m unittest discover -s tests -v`.
- [ ] CI passes on the exact PR head commit for Python 3.11 and 3.14.
- [ ] Manual browser/mobile/accessibility checks are recorded where relevant.
- [ ] Backup/restore rehearsal is recorded where data or schema is affected.
- [ ] Security-sensitive changes receive independent review.
- [ ] Remaining limitations and residual risks are linked in the PR/backlog.

## Mandatory escalation

A **Fail** in authentication, tenant isolation, authorization, migration/data integrity, secret handling or sensitive-data exposure blocks acceptance of the affected capability. A **Not verified** result is not a pass. Do not merge or deploy without the approvals required by the repository's governance and release standards.

### Review record

- Feature/backlog ID:
- PR and exact head SHA:
- Reviewer:
- Date:
- Failed/not-verified controls:
- Evidence links:
- Residual risks and owner:
- Acceptance decision:
