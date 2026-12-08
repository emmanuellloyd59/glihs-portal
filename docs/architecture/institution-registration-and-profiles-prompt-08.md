# Prompt 08 — Institution Registration and Institutional Profiles

**Project:** Digital Education Ecosystem  
**Repository:** `emmanuellloyd59/glihs-portal`  
**Prompt:** Stage 2, Prompt 08 of 60  
**Implementation branch:** `feature/prompt-08-institution-registration-profiles`  
**Base commit:** `1cd7191208e7d2b2b784aac78ba9ddc04af22c00`  
**Status:** In progress; implementation and verification are not yet accepted

## 1. Executive summary

The repository already contains a Flask + SQLite School Network, international onboarding wizard, school identity/membership system, and scoped authorization. Prompt 08 therefore extends those systems rather than creating a second institution registry or replacing the `schools` table.

The existing `schools.id` remains the institution/tenant identity. Draft applications remain separate until verified submission. Approved institutions continue through the existing review and activation lifecycle. School groups remain relationships between institutions and do not combine tenant data.

This implementation adds profile extensions, profile version history, staged sensitive-field changes, country configuration fields, broader duplicate screening and review, and existing-account administrator linking. It does not claim full completion of document upload, public directory, external legal verification, or contact re-verification.

## 2. Existing-system audit

### Existing components retained

| Area | Existing implementation | Prompt 08 assessment |
|---|---|---|
| Institution identity | `schools` table, stable integer IDs and legacy fields | Retained as authoritative tenant identity |
| Registration draft | `onboarding_applications` | Separate from active institution records |
| Email verification | Hashed one-time token and `email_verified` | Required before application submission |
| Resume access | Hashed resume token, expiry and reference | Private, applicant-held credential |
| Country requirements | `country_requirement_profiles` | Extended additively |
| Service selection | `onboarding_service_catalog` and `school_service_requests` | Retained |
| Review lifecycle | Existing School Network status transitions | Retained |
| Administrator identity | `users`, `school_memberships`, `membership_invitations` | Existing-account linking added to onboarding invitation path |
| Audit | `onboarding_events` and `school_network_audit` | Reused and extended |
| Abuse prevention | HMAC-derived IP/email rate limits and honeypot | Retained |
| Email delivery | Notification outbox and bounded SMTP dispatch | Retained |

### Important legacy gaps

- The legacy `POST /api/v1/schools` and HTML registration paths remain for backward compatibility. They are rate limited, but they do not require the wizard's applicant email-verification step. They must not be described as equivalent to the verified wizard.
- The pre-existing duplicate check compared only institution name or registration number. It did not provide a private candidate-review queue.
- The pre-existing onboarding administrator invitation flow rejected an existing account and had no revocation endpoint.
- The existing school profile was primarily stored directly on `schools`; it did not provide a dedicated education profile or profile version snapshots.
- The application did not have a secure supporting-document upload/storage workflow.

## 3. Registration workflow

The existing wizard remains the canonical enhanced registration path:

1. Applicant chooses a configured country.
2. Applicant enters institution identity, location, contact and proposed administrator details.
3. Applicant enters optional educational levels, education system, curriculum references, instruction languages, services and establishment date.
4. Applicant saves a draft and receives a private resume token; applicant email verification is queued separately.
5. Applicant verifies the email using the one-time verification token.
6. Applicant resumes and edits the draft using the reference and resume token.
7. Server validates configured country/category rules and the requested services.
8. Duplicate candidates are screened. A possible match is referred to private platform review; no automatic merge occurs.
9. A verified, valid application creates a pending, inactive school record and its profile extension.
10. Platform reviewers continue using the existing review/approval/activation lifecycle.
11. An initial administrator is invited after institution activation.
12. The institution configures its workspace using existing configuration-completion checks.

Draft applications are not institution workspaces. New institutions remain inactive until approved and activated.

## 4. Institution profile model

The existing `schools` table remains authoritative for tenant identity, official name, registration identity, ownership, core contact and location fields.

The additive `school_institution_profiles` table stores fields that do not belong in the legacy core record:

- Public display name.
- Establishment date.
- Educational levels served.
- Education system.
- Curriculum references.
- Languages of instruction.
- Institution services.
- Private asset key placeholder for a future logo-storage integration.
- Public visibility and approved public-field allowlist.
- Profile verification status.
- Profile version and update timestamp.

A one-to-one profile row is initialized for existing institutions and for newly inserted schools. Existing school IDs and rows are not rewritten.

### Profile versioning

`school_profile_versions` stores a versioned JSON snapshot of the core institution record and its profile extension. Existing schools receive a baseline snapshot. New schools receive a baseline before their first versioned update. Version history is readable only by authorized school users or platform administrators.

### Sensitive changes

Changes to institution name, legal name, institution category/classification, ownership, owner, registration identifier, country and official contact email are staged in `school_profile_change_requests` when requested by a school-scoped administrator. A platform owner must approve or reject the request. The older school profile PATCH route rejects school-scoped attempts to bypass this review path.

Other allowed profile extension fields and non-sensitive profile fields are validated server-side and recorded in version history and the School Network audit log. The legacy school PATCH endpoint also records profile versions when the profile schema is initialized. A scoped administration page is available at `/school-network/institutions/{school_id}/profile`; it edits profile fields and displays version history.

## 5. International configuration

Country records are configuration data, not legal advice or an assertion of regulatory compliance.

The country profile now supports:

- Country-specific administrative-area choices.
- Institution categories enabled for a country.
- Supported instruction languages.
- Document requirement identifiers/labels.
- Date-format guidance.
- International phone-format guidance.
- Existing region and registration-number requirements.
- Existing configurable required-field rules and version counter.

The current application still stores the region as a text field with configured datalist suggestions. Country-specific date and phone values are guidance; date input is normalized to ISO `YYYY-MM-DD` before storage. Full localized formatting and multilingual UI translation remain future work.

## 6. Duplicate detection and review

Duplicate screening normalizes case, Unicode compatibility characters and punctuation/spacing before comparing candidate details within the same country (with a cautious legacy-null-country candidate scope).

Signals include:

- Institution name.
- Registration identifier.
- Official contact email.
- Website host/domain.
- Phone plus city.
- Physical address plus city.

A match creates one or more `onboarding_duplicate_reviews` records. The applicant receives a generic non-disclosing response. Only authorized platform staff can inspect candidate institution IDs and signal types, then resolve each review as `confirmed_duplicate` or `not_duplicate`.

No institution is automatically merged or deleted. The current matching is deterministic exact-normalized screening, not probabilistic fuzzy matching or external registry verification.

## 7. Initial administrator ownership

Two distinct paths are supported:

### New account

- Invitation token is random and only its hash is stored.
- Invitation expires after 72 hours.
- New account creation occurs only after institution activation.
- Password must meet the existing minimum length.
- A school-scoped `school_admin` membership is created.
- Platform-owner privileges are not granted.

### Existing account

- Existing active account email must match the invitation email.
- The onboarding invitation creates a `membership_invitations` record instead of a second `users` record.
- The invitee signs in to the existing account and accepts through the existing identity-membership workflow.
- Existing platform-owner or inactive accounts are not accepted through this path.

### Revocation

Platform operators can revoke either invitation type using an explicit invitation-type path. New-account invitations are marked with `revoked_at`; existing-account membership invitations transition to `revoked`. The acceptance path rejects revoked invitations.

## 8. Tenant isolation and privacy

- Draft applications require the applicant's resume token for read/update access.
- Public endpoints do not return draft or review-queue details.
- Duplicate candidate details are visible only to authorized platform reviewers.
- School profile endpoints reuse the existing scoped School Network authorization check.
- School administrators cannot access another institution's profile by changing the numeric school identifier.
- Public profile access requires an active institution, explicit visibility, and an allowlisted field selection.
- Sensitive identity changes are staged for platform review.
- Campus administrators do not receive a new institution-wide ownership capability from this change.

Cross-tenant access tests cover two independent institutions. This is a focused verification of the new profile endpoints, not a certification of every legacy route in the application.

## 9. Database changes and compatibility

All changes are additive SQLite-compatible table creation, indexes, triggers and guarded `ALTER TABLE ADD COLUMN` operations.

New structures:

- `school_institution_profiles`
- `school_profile_versions`
- `school_profile_change_requests`
- `onboarding_duplicate_reviews`
- Additional country-profile configuration columns.
- `school_admin_invitations.revoked_at`

Existing tables retained:

- `schools`
- `users`
- `school_memberships`
- `membership_invitations`
- `onboarding_applications`
- `country_requirement_profiles`
- `school_contacts`
- `school_network_audit`

No production database was migrated or inspected by this code change. No production records, account credentials or password hashes were modified. PostgreSQL compatibility and RLS remain disabled and out of scope.

## 10. Supporting documents, logos and file safety

**Not implemented in this iteration.**

Country document requirement labels can be configured and shown to applicants/reviewers, but no public file-upload route has been added. A secure upload workflow requires a confirmed private object-storage provider, tenant-scoped object keys, size/type allowlists, malware scanning/quarantine, authorization on download, retention/deletion policy and operational monitoring. The current repository does not establish all those controls. Adding uploads to the app's local filesystem or exposing unscanned files would be unsafe, especially on ephemeral hosting.

The profile table has a `logo_asset_key` placeholder only; it is not an upload feature. Do not mark document upload or logo management complete until the storage and scanning design is implemented and tested.

## 11. Defect and remediation register

| Severity | Finding | Remediation in this branch | Remaining action |
|---|---|---|---|
| High | Existing-account administrator invitation was rejected | Uses existing membership invitation and account-email match | Verify end-to-end in CI and browser |
| High | New administrator invitations could not be revoked | Added explicit revocation for both invitation types | Verify revocation and token replay tests |
| High | Sensitive identity fields could be changed through legacy profile PATCH | School-scoped changes now require reviewed profile-change request | Review role/scope combinations |
| High | Duplicate screening was narrow and had no reviewer queue | Added normalized signals and private review queue | Fuzzy matching/external registry review remain future work |
| Medium | Institution profile missed education attributes and version history | Added additive profile extension, snapshots and scoped administration page | Full campus-level profile administration remains separate |
| Medium | Country profile had limited configuration | Added categories, divisions, languages, document labels, date/phone guidance | Full localization and jurisdictional legal review remain |
| High / blocked | Supporting-document upload absent | Deliberately not implemented without private storage and scanning | Approve storage architecture and security controls before implementation |
| Medium | Contact email changes had no verification workflow | Sensitive change now requires platform review | Add separate contact re-verification before treating contact as verified |
| Medium | Public directory/search not implemented | Added only explicit-by-slug public profile retrieval | Directory discovery, moderation and search are separate work |

## 12. Test plan and evidence

The branch adds regression coverage for:

- Profile extension creation and version history.
- Public visibility defaults and field allowlisting.
- Sensitive identity change staging and platform approval.
- Legacy PATCH bypass prevention.
- Cross-institution profile access denial.
- New-account administrator invitation revocation.
- Existing-account membership linking without duplicate user creation.
- Existing-account invitation revocation.
- Country categories, divisions, language and document configuration.
- Education profile persistence during verified registration.
- Website-domain duplicate detection and private review queue.

The repository CI workflow runs:

```bash
python -m unittest discover -s tests -v
```

on Python 3.11 and 3.14. Exact-head verification for commit `10a84b3f49d4b57470db416ace72190aa0a02a2f` completed successfully:

- Push workflow run #1606: Python 3.11 and 3.14 passed; 283 tests per runtime.
- Pull-request workflow run #1607: Python 3.11 and 3.14 passed; 283 tests per runtime.

A passing CI run does not certify production storage, legal compliance, all legacy-route tenant isolation, real SMTP delivery or browser accessibility.

## 13. Acceptance matrix

| Prompt 08 criterion | Current status |
|---|---|
| Existing registration system audited | Documented |
| International registration process documented | Existing wizard retained and extended |
| Configurable institution categories and country requirements | Implemented in country profile API; test verification pending |
| Secure application submission and tracking | Existing verified/resumable workflow retained |
| Initial administrator ownership | New and existing-account paths implemented; test verification pending |
| Duplicate detection | Expanded and review queue implemented; test verification pending |
| Institutional profiles defined | Additive profile extension implemented |
| Profile updates controlled and auditable | Version history, sensitive review and scoped profile page implemented; test verification pending |
| Tenant isolation enforced and tested | Focused profile endpoint tests passed in the 283-test Python 3.11/3.14 CI matrix; full platform certification remains open |
| Existing records/workflows compatible | Additive SQLite changes; full 283-test regression suite passed on Python 3.11 and 3.14 |
| Verified issues corrected or documented | Findings and residual actions documented |

## 14. Required remaining gates

Prompt 08 must not be marked accepted until:

1. The complete Python 3.11 and 3.14 CI matrix passes on the exact final branch head. **Complete for commit `10a84b3` (283 tests per runtime).**
2. New tests and existing registration regression tests pass. **Complete for the exact tested commit.**
3. Profile-change authorization and existing-account invitations are reviewed against actual role scopes. **Implemented and covered by regression tests; independent security review remains required.**
4. The public profile and duplicate review routes receive an independent security review.
5. Browser and accessibility review of the expanded registration form is completed.
6. Secure supporting-document storage and logo upload are either implemented with verified controls or explicitly deferred by the project owner.
7. The project owner reviews the residual limitations and accepts the Prompt 08 deliverables.

No merge, deployment, production database migration, schema reset or PostgreSQL enablement is authorized by this implementation record.
