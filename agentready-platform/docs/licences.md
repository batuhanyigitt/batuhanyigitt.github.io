# Licences of third-party packages

Checked on 24 December 2026 against `requirements-platform.txt` and `console/package-lock.json` (production packages).

| Licence | Where | What it means for a hosted service |
| --- | --- | --- |
| MIT, BSD, ISC, Apache-2.0, PSF, 0BSD | nearly every package | Free to use. Keep the notices when the package itself is handed over. |
| LGPL-3.0 | `psycopg` (database), `sharp`'s `libvips` (images in Next.js) | Used unchanged as libraries. Nothing of our code has to be published. |
| MPL-2.0 | `certifi`, `pathspec` | Used unchanged. Only changes to those files would have to be published. |
| OFL-1.1 | the fonts Figtree and Bricolage Grotesque (`@fontsource-variable/…`) | Free in commercial products. They come from our own server; nothing is loaded from Google. The fonts alone may not be sold. |
| CC-BY-4.0 | `caniuse-lite` | Browser data for the build. |

| CC-BY-4.0 | `commerceflow-ai/src/commerceflow/domain/places`: postcodes and towns from [GeoNames](https://www.geonames.org) | Free to use when GeoNames is named. The order page names it. |

No package is under the GPL or AGPL. The WordPress plugin is GPL-2.0-or-later, because it runs inside WordPress. It is
the only part that customers receive, and it holds no calculation: `gateway/tests/test_package.py` checks its content.

Check again after adding a package: `pip install pip-licenses && pip-licenses`, and the `license` fields in the lock file.
