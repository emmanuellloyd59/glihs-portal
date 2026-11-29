# School Website Management Engine

The School Website Management Engine is a bounded capability in the existing Flask modular monolith. It gives each institution an independently branded public website while keeping public content separate from ERP records.

## Data boundaries

- `school_websites` owns a school's websites, globally unique public slugs, publication state, owner and theme.
- `school_website_pages` stores editable page content, a declarative section layout, navigation settings, and a separate immutable-for-publication snapshot.
- `school_website_page_revisions` stores versioned page snapshots for history and rollback.
- `school_website_domains` stores custom hostnames and verification state. Only platform owners can mark a domain verified after checking the required DNS TXT record outside the application.
- `school_website_audit` records website, page, publication and domain administration events.
- The public renderer reads only the published page snapshot and an allow-list of public institutional profile fields (`name`, `description`, public location and public contact details). Draft edits do not replace the currently published page. It never queries student, guardian, staff, attendance, grade, report-card, discipline or finance tables.

All schema creation is additive and idempotent. It does not rewrite school IDs, existing school profile data or ERP records.

## Permissions and ownership

- `school.manage_websites`: create websites, edit branding, manage pages and domains.
- `school.publish_websites`: publish and unpublish websites/pages.
- School owners, school administrators and principals receive these permissions through the existing scoped RBAC policy defaults. Explicit policy denies still override allows.
- A website has one owner user. Ownership transfers only to an active user attached to the same school (legacy school assignment or active school membership).
- Every management operation derives school scope from the authenticated request's active school context and filters all website/page/domain queries by both school and website IDs. Foreign tenant identifiers return 404.

## Routes

- `GET /school-websites/manage` — management workspace.
- `GET /school-websites/builder` — visual page builder with desktop, tablet and mobile previews.
- `GET /school-websites` — tenant-scoped website list (JSON).
- `POST /api/school-websites` — create a draft website and a draft home page.
- `GET/PATCH /api/school-websites/<website_id>` — read/update website metadata, owner and theme.
- `POST /api/school-websites/<website_id>/pages` — create a draft page.
- `PATCH /api/school-websites/<website_id>/pages/<page_id>` — save declarative page content/layout, navigation and publication state.
- `GET /api/school-websites/<website_id>/pages/<page_id>/builder` — load a page and its revision history.
- `GET /api/school-websites/<website_id>/pages/<page_id>/preview` — authenticated private preview.
- `POST /api/school-websites/<website_id>/pages/<page_id>/revisions/<revision_id>/restore` — restore a saved version as a draft.
- `POST /api/school-websites/<website_id>/publish` and `/unpublish` — control public availability.
- `POST /api/school-websites/<website_id>/domains` — register a pending custom domain and receive its DNS TXT proof value.
- `POST /api/school-websites/domains/<domain_id>/verify` — platform-owner action after independent DNS verification.
- `GET /school-sites/<website_slug>/<page_slug>` — public website by globally unique website slug.
- Verified custom domains resolve their request host to exactly one published website; an unknown page or unpublished page returns 404.

JSON mutation requests are protected by the application's global CSRF middleware and must send the CSRF token in `X-CSRFToken`. The management workspace does this automatically.

## Visual builder and safe content model

The builder uses JSON data for a fixed section catalog; it does not accept Python, JavaScript, arbitrary HTML, templates or server-side code. Supported reusable sections are hero banners, text/introduction, feature cards, images, calls to action, staff directories, news lists, event lists, admissions steps, academic programme grids and contact cards. Page starters are provided for home, about, admissions, academics, staff, news, events and contact pages.

Administrators can edit section text, add/remove/reorder sections, configure navigation visibility/order, select primary/secondary/accent/background/text colors, select approved typography presets, set an HTTPS logo and tagline, and preview at desktop, tablet and mobile widths. Staff, news and event entries are curated public content entered in the builder; they are not automatically populated from private ERP tables.

Image sections require alternative text. External images and links must use HTTPS; site-relative links are also allowed. Text is rendered with template auto-escaping. Images use lazy loading, page layouts are bounded to 30 sections and 12 items per section, and the public layout includes responsive and reduced-motion styles.

## Publication and rollback

Websites and pages start as drafts. A website cannot be published until its home page is published. A draft save to an already-published page does not change its live snapshot or public URL. Publishing copies the reviewed draft into its published snapshot; unpublishing clears that snapshot. Only published pages appear in public navigation. Restoring a previous version creates a new draft version and does not silently republish it.

Theme colors are validated hexadecimal values, typography is selected from a fixed allow-list, and logo URLs must use HTTPS.

## Verification limits

Automated tests cover additive/idempotent schema creation, public page resolution, unpublished/draft denial, cross-school routing, global slug uniqueness, pending/verified custom-domain behavior, visual-section rendering and escaping, draft/live snapshot separation, safe layout validation and non-disclosure of a private ERP sentinel. Domain ownership still requires an operator to verify DNS externally. Manual browser/accessibility review, production migration rehearsal and live custom-domain/TLS configuration are release tasks, not claims made by this implementation.
