# Polyratings data dump (not committed)

Written by `scripts/fetch_polyratings.py`. Only this file is tracked; the dump itself is gitignored.

- Source: https://github.com/Polyratings/polyratings-data, branch `data`
- Pinned commit: `d17883428713b458a15d26a362d0f2994c12e888` (head of `data` on 2026-12-10)
- Download URL pattern: `https://raw.githubusercontent.com/Polyratings/polyratings-data/d17883428713b458a15d26a362d0f2994c12e888/<file>`
- Downloaded: 2026-12-10
- Licence: GNU Affero General Public License v3.0 (AGPL-3.0), the `LICENSE` file at the pinned commit
- Data: a daily dump of the Polyratings site (https://polyratings.dev): professors and their reviews

| File | Bytes | Git blob SHA-1 at the pinned commit |
|---|---|---|
| `professor-dump.json` | 70,202,724 | `dd71db8bcbb0105fad1f757e92385405fb98eabf` |
| `LICENSE` | 34,523 | `0ad25db4bd1d86c452db3f9602ccdbe172438f52` |
| `README.md` | 476 | `20267e597339ff739a05053df7e6489b63fb97df` |

`professor-list.json` (1,215,718 bytes, the list without reviews) is not downloaded; nothing reads it.

Derived per-course output: `data/processed/polyratings/` (AGPL-3.0, see its `LICENSE` and `NOTICE`).
