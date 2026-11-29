# School Website CMS

The CMS extends the centralized school website engine. All CMS records are scoped by both `school_id` and `website_id`; it does not read or join confidential student, parent, finance or staff ERP tables.

## Content types and workflow

Supported types: pages, articles, announcements, events, galleries and documents. New content starts as `draft`. Editors submit it to `review`; a reviewer records an approval or rejection; authorized publishers then publish immediately or set an ISO-8601 schedule. Scheduled records remain private until the due-publication endpoint processes them. Published items can be archived. Revision snapshots are recorded before edits, publication, archive and restoration; restoration returns a prior snapshot to draft and never silently republishes it.

## Tenant APIs

All management endpoints require authentication, an active school context, a website belonging to that school and the applicable website-management permission or editor grant.

- `GET/POST /api/school-websites/<website_id>/cms/content`
- `PATCH /api/school-websites/<website_id>/cms/content/<content_id>`
- `POST .../<content_id>/submit`, `/approve`, `/publish`, `/archive`
- `GET .../<content_id>/revisions`, `POST .../<content_id>/restore/<revision_id>`
- `POST/GET /api/school-websites/<website_id>/cms/media`
- `GET/POST /api/school-websites/<website_id>/cms/menus`
- `GET/POST /api/school-websites/<website_id>/cms/blocks`
- `POST /api/school-websites/<website_id>/cms/editors`
- `POST /api/school-websites/<website_id>/cms/publish-due`

Public content is read only from published records at `/school-sites/<website_slug>/content/<content_type>/<slug>`. Public navigation is exposed only for published websites. Media is private by default and can be fetched publicly only when explicitly marked public and its website is published.

## Media safety

Uploads are stored outside the static web root using random server-generated names. Original names are sanitized; extension and file signature must agree; only JPEG, PNG, WebP and PDF are accepted; the limit is 5 MiB; images require alternative text. Unrecognized types, executable formats and SVG are rejected. Private media has no public download route.

## Scheduled publishing operations

A trusted scheduler should call the authenticated `publish-due` endpoint for each website using an authorized publisher account. The endpoint publishes only that website's due records. Configure a scheduler in the hosting environment before relying on scheduled publication in production.

## Operational notes

Schema creation is additive and idempotent. Media files live under `instance/school_website_media/<school_id>/<website_id>/`; production must use persistent private storage and backups for this directory. Review deployment storage, backup retention, file-serving headers, and a production migration rehearsal before release.
