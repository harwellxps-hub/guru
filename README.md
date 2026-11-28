# HarwellXPS Guru reference pages

Plain HTML copies of the HarwellXPS Guru element library and knowledge base, generated from the Guru Airtable base.

The interactive site is <https://www.harwellxps.guru>. It stays the main site. These pages exist so that search engines and AI systems that do not run JavaScript can read the same published content. Every page links back to the interactive view.

## How it works

- `build.py` reads the Guru base through the Airtable API and writes the site into `site/`. Standard-library Python, no dependencies.
- `.github/workflows/build.yml` runs it every night, on demand, and when `build.py` changes, then publishes with GitHub Pages.
- If the build fails, or produces fewer than 50 element pages, nothing is published and the previous version stays live.

## Settings

| Where | Name | Purpose |
| --- | --- | --- |
| Repository secret | `AIRTABLE_TOKEN` | Read-only token for the Guru base (`data.records:read`, `schema.bases:read`) |
| Repository variable | `SITE_URL` | Public address, for example `https://ref.harwellxps.guru`. Until it is set the site builds for the `github.io` preview address and every page is marked noindex |

## Rules the pages follow

The same display rules as the Softr element block: only rows marked Published, only chemical states marked Show on website, and a headline binding energy from calibrated reports when there are at least three, otherwise the all-reports value with a label.

Content is edited in Airtable, never here.

## Local build

```
AIRTABLE_TOKEN=... python3 build.py --out site
python3 build.py --from-dir fixtures --out site --min-elements 1   # offline, from saved JSON
```
