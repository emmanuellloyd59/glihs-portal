# School Admissions and Engagement

The admissions module is an independent tenant-scoped subsystem connected to the existing public school website. It never places applicant PII or applicant files in public CMS content or public website page records.

## Per-school configuration

A school administrator, registrar or admissions officer with the \`student.manage_admissions\` permission configures:
- Admissions enabled/disabled state and up to 12 separately named intake periods, each with its own UTC ISO-8601 opening/closing timestamps and academic year.
- A bounded form schema (field keys, labels, input types, required flags and select options).
- Consent wording/version and retention period (30–3650 days).

An enabled intake period must have valid opening and closing timestamps. Public applications are accepted only while at least one enabled period is currently open. When an academic year is attached to a period, applicants must select an academic year with an open period.

## Public website forms and endpoints

- \`GET /school-sites/<website_slug>/admissions/apply\` — responsive, accessible public admissions form with status tracking and supporting-document upload.
- \`GET /school-sites/<website_slug>/admissions/config\` — public form definition, open/closed state, period names and CSRF token.
- \`POST /school-sites/<website_slug>/admissions/applications\` — submit application; returns a one-time tracking token and reference.
- \`POST /school-sites/<website_slug>/admissions/applications/<reference>/documents\` — applicant uploads with reference and tracking token.
- \`POST /school-sites/<website_slug>/admissions/track\` — minimal status view after token verification.
- \`POST /school-sites/<website_slug>/admissions/withdraw\` — applicant withdrawal using the tracking token.
- \`GET /school-sites/<website_slug>/contact/request\` — public contact form.
- \`POST /school-sites/<website_slug>/inquiries\` and \`/contact-requests\`.
- \`POST /school-sites/<website_slug>/events/<event_slug>/register\` — only published CMS events accept registrations.

Use the CSRF token returned by the public configuration endpoint (or embedded in the form) for POST requests. Keep the tracking token private; it is shown only once on submission.

## School administrator endpoints

- \`GET/PUT /api/school-websites/<website_id>/admissions/config\`
- \`GET /api/school-websites/<website_id>/admissions/applications\`
- \`GET /api/school-websites/<website_id>/admissions/applications/<application_id>\`
- \`PATCH /api/school-websites/<website_id>/admissions/applications/<application_id>/decision\`
- \`GET /api/school-websites/<website_id>/admissions/applications/<application_id>/documents/<document_id>\`
- \`GET /api/school-websites/<website_id>/admissions/engagement\`
- \`POST /api/school-websites/<website_id>/admissions/retention/purge\`

All administrator routes require an active membership in the selected school and the \`student.manage_admissions\` permission. Application submissions are assigned to an active admissions officer first, then registrar, school administrator or principal in the owning school. No cross-school forwarding occurs.

## Security and retention

- Applicant records, consent snapshots, tracking-token hashes, decisions and documents are separate from public CMS content and SIS student records.
- Each query is scoped by both school and website IDs.
- Tracking tokens are high-entropy, stored as SHA-256 hashes and compared in constant time.
- Applicant files are stored outside the static web root under random server-generated names. Only PDF, JPEG and PNG with matching file signatures are accepted; the limit is 5 MiB and the per-application limit is 10 documents.
- Private document download requires authenticated school admissions permission. Public routes never serve applicant documents.
- Consent is required. A honeypot and per-source/per-school rate limit (five submissions per 15 minutes) reduce automated abuse; IP addresses are HMAC-hashed and short-lived rate events are deleted after 24 hours.
- Applications and engagement requests receive a retention expiry. Authorized school administrators can purge expired records and associated files. Withdrawn applications receive a 30-day retention window.
- The configured retention period is a school policy setting, not a legal determination. Each institution must set it to comply with its applicable privacy and education laws.

## Operational release notes

Schema creation is additive and idempotent. Production must provide persistent private storage and backups for \`instance/private_admissions_documents\`. Configure HTTPS, CSRF handling and monitoring before public launch. This module records submissions and assigns them to authorized staff; it does not claim that email/SMS notifications have been delivered. Notification integrations can be added after a provider is configured.
