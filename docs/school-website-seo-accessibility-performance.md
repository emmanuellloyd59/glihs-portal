# School Website SEO, Accessibility and Performance

SEO configuration is stored per website and per page. Sitemap generation, robots policies and field telemetry scope every query by both school and website IDs. Applicant and ERP data are never included.

## Implemented
- Website/page title, description, HTTPS canonical URL, robots policy, Open Graph title/description/type/image/locale and Twitter card metadata.
- Schema.org School JSON-LD generated only from public school profile fields.
- Per-website XML sitemap includes published pages only; pages marked noindex are omitted.
- Per-website robots.txt points to only that school's sitemap. It allows crawling so search engines can observe noindex metadata.
- Browser field telemetry for LCP, CLS and INP; private, permission-checked 30-day aggregate report.
- Semantic header/nav/main/footer, named navigation, skip link, keyboard focus visibility, responsive layouts, reduced-motion support, image alternative-text validation, lazy loading and asynchronous image decoding.
- Public HTML short-cache headers; authenticated/private admissions and ERP responses remain no-store.

## APIs
- GET/PUT /api/school-websites/<website_id>/seo
- PUT /api/school-websites/<website_id>/pages/<page_id>/seo
- GET /school-sites/<slug>/sitemap.xml
- GET /school-sites/<slug>/robots.txt
- POST /school-sites/<slug>/performance?path=/about
- GET /api/school-websites/<website_id>/performance

## Acceptance criteria
Automated tests verify tenant A/B sitemap isolation; unpublished sites are absent; noindex sites are omitted; page metadata remains tenant-specific; public pages expose canonical and JSON-LD metadata, semantic landmarks and a keyboard skip link; invalid canonical URLs and metric values are rejected; field measurements are stored against the correct website.

Production targets (not yet measured): mobile Lighthouse Performance >=85, Accessibility >=95; p75 LCP <=2.5s, INP <=200ms, CLS <=0.1; initial HTML <=100KB compressed; first-party CSS/JS <=100KB compressed; usable at 320px and on a throttled 400kbps/400ms connection. Run Lighthouse/WebPageTest on representative lower-end Android devices before release.

Current builder accepts external HTTPS image URLs, not uploaded/resized media. WebP/AVIF generation, responsive srcset/CDN transforms, automated axe/Lighthouse browser execution, and custom-domain root-level sitemap/robots aliases remain release follow-ups. No production deployment or database migration is performed by this PR.
