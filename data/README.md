# Snapchat Memories Storage Policy Timeline (2025-2026) and `memories_history.json` Schema

This dataset documents the verified text revisions of Snapchat's official Help Center article *"How do I manage my Memories storage?"* (article ID `41291271694228`) between September 2025 and October 2026, paired with a machine-readable JSON Schema (Draft 2020-12) describing the `json/memories_history.json` index file inside Snapchat My Data exports.

## Contents

| File | Format | Description |
| --- | --- | --- |
| `snapchat-memories-storage-policy-timeline.csv` | CSV (UTF-8, RFC 4180) | Chronological version log (Versions A through F plus API creation timestamp) with Wayback Machine capture URLs, verbatim quotes, and rule deltas |
| `snapchat-memories-history.schema.json` | JSON Schema Draft 2020-12 | Formal schema for `json/memories_history.json` (`Saved Media` array, UTC date formats, `Media Type`, `Location`, download URL fields) |
| `README.md` | Markdown | Methodology, column dictionary, verification limits, and license |

## Collection methodology

The policy timeline was compiled on 2026-10-23 from 25 Internet Archive Wayback Machine captures and the live public Zendesk Help Center API (`en-us` and `fr-fr`) for:

`https://help.snapchat.com/hc/en-us/articles/41291271694228-How-do-I-manage-my-Memories-storage`

For each Wayback capture, the raw server-rendered HTML (`id_` modifier) was retrieved, the article body (`div.article-body` up to `article-csat`) was stripped of HTML tags, whitespace was normalized, and the resulting text was hashed to group identical captures into six distinct versions (A through F).

Constants observed across all six versions (A to F):
- 5 GB complimentary Memories storage limit
- Paid tiers at 100 GB (Memories-only), 250 GB (Snapchat+), and 5 TB (Snapchat+ Platinum), with Lens+ added in Version F
- Explicit right to download Memories outside the app

Major policy revisions documented in the CSV:
- **Version A -> B (2026-01-14 to 2026-02-06):** Removed the sentence *"More recent Snaps that are over the storage limit will be deleted."* Changed post-cancellation language from *"deleted"* to *"affected"*. Added *"paid Annual or Monthly"* to storage tiers.
- **Version D -> E (2026-07-07 to 2026-07-11):** Expanded Snapchat+ Family Plan storage benefits from the Family Plan admin alone to every member on the plan.
- **Version E -> F (2026-08-06 to 2026-10-01):** Replaced *"what happens to my Memories?"* with an explicit *"No. Snapchat will not automatically delete your Memories because you do not upgrade."* Introduced January 2027 archiving as thumbnails for Memories older than one year outside the oldest 5 GB, added the 12-month temporary storage commitment, removed the 48-hour post-cancellation window, published US 100 GB pricing (`$1.99/month` or `$20/year`), and added Lens+.

## CSV column dictionary

| Column | Meaning |
| --- | --- |
| `version_id` | Identifier (`PRE-A` for API creation metadata; `A` through `F` for distinct captured text hashes) |
| `observation_type` | `api_metadata_only`, `wayback_capture_verified`, or `wayback_and_api_verified` |
| `first_observed_utc` | Earliest verified UTC timestamp for this version |
| `last_observed_utc` | Latest verified UTC timestamp for this version (for Version F, date of live API confirmation) |
| `wayback_capture_count` | Number of archived captures matching this exact normalized text |
| `reference_wayback_url` | Permanent Wayback Machine URL for the earliest capture of this version |
| `live_article_url` | Canonical Snapchat Help Center URL |
| `free_tier_limit` | Stated complimentary storage allowance |
| `over_limit_outcome` | Stated behavior for accounts above 5 GB without a paid plan |
| `cancellation_rule` | Stated behavior after cancelling a paid storage plan while over 5 GB |
| `archiving_start_date` | Stated start date for archiving (`absent` in A-E; `January 2027` in F) |
| `twelve_month_notice_commitment` | Stated temporary storage commitment (`absent` in A-E; 12 months + advance in-app notice in F) |
| `plans_and_us_pricing` | Storage tiers and published US pricing (if present in that version) |
| `family_plan_rule` | Storage eligibility on Snapchat+ Family Plans |
| `exact_verbatim_quote` | Verbatim English excerpt copied directly from the captured article body |
| `delta_from_previous_version` | Summary of wording and rule changes relative to the prior version |

## Known gaps and verification limits

- **2025-09-16 to 2025-09-30:** The Zendesk API reports `created_at: 2025-09-16T21:24:35Z`, but no Wayback Machine capture was available for the first 14 days.
- **2026-08-06 to 2026-10-01:** No English Wayback capture exists between Version E (`2026-08-06T03:47:07Z`) and Version F (`2026-10-01T10:34:08Z`). The Zendesk API reports `edited_at: 2026-09-08T20:36:26Z` (`en-us`) and `2026-09-10T13:42:21Z` (`fr-fr`), suggesting Version F went live around 2026-09-08, though Zendesk does not expose a public revision log and an intermediate edit between August 6 and October 1 cannot be ruled out.
- **French historical text:** Only the live `fr-fr` API version (matching Version F verbatim in substance) was verified. Historical `fr-fr` Wayback captures exist in the CDX index (`2025-12-30` to `2026-04-14`) but were not fetched in this release.

## Related documentation

- Version-by-version policy analysis: https://getmemoriesout.com/en/guides/memories-storage-rule-history
- `memories_history.json` field reference: https://getmemoriesout.com/en/guides/memories-history-json

## Citation

François (2026). *Snapchat Memories Storage Policy Timeline (2025-2026) and memories_history.json Schema* (Version 1.0.0) [Data set]. Zenodo.

## License

Creative Commons Attribution 4.0 International (CC-BY-4.0).
