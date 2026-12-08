# Data provenance and reuse

## License decision

The dictionary data is licensed under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) (see
[LICENSE-DATA.md](LICENSE-DATA.md)). The repository's code stays under the MIT
license in [LICENSE](LICENSE). Win Metta chose CC BY-SA, which allows commercial
use, because the headword sources (English Wiktionary and the New General Service
List) are themselves CC BY-SA 4.0 and a non-commercial term cannot be added to
adaptations of them. Share-alike applies: any adaptation of the data must be
released under CC BY-SA 4.0 or a compatible license, with attribution and a
notice of changes.

This choice covers the dictionary data, not publication. Readiness to publish
does not include human review: reviewing the AI-generated words is a separate
process. Records stay `unreviewed` until a native speaker reviews them, and a
published release must say so. The open points below must be settled before a
release is published.

## Upstream sources

The repository's MIT license covers repository code, not the dictionary data.
The pilot uses English headwords selected from English Wiktionary via
[Kaikki/Wiktextract](https://kaikki.org/dictionary/rawdata.html), with per-entry
links and source metadata in the input list and database. See
[Wiktionary copyrights](https://en.wiktionary.org/wiki/Wiktionary:Copyrights)
(CC BY-SA 4.0 and GFDL) and retain attribution when distributing source-derived
content. The model received English headwords only, never Wiktionary or Ornagai
definitions.

The [New General Service List 1.2](https://www.newgeneralservicelist.com/new-general-service-list)
by Charles Browne, Brent Culligan and Joseph Phillips is licensed under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The candidate
file retains only headwords and SFI ranks from the upstream statistics CSV;
its metadata records the source, transformation and checksums. Preserve this
attribution, license link and change notice when sharing the list or derived
material. Because the dataset is released under CC BY-SA 4.0, the share-alike terms
are met; the code's MIT license does not override the NGSL license.

The Ornagai V2 candidate list contains only headwords, not definitions. The
[upstream repository](https://github.com/saturngod/ornagai-V2) includes an
[MIT license](https://github.com/saturngod/ornagai-V2/blob/master/License),
Copyright (c) 2010 Htain Lin Shwe; we record MIT as the license published by
Ornagai. The repository also identifies MZ Dictionary as a source, so the MIT
label does not independently establish rights in every upstream contribution.
The [upstream notice](data/candidates/licenses/ornagai-v2-MIT.txt) accompanies
the candidate list; preserve it when distributing applicable material.
The converted definitions are local review material and must not be committed
or submitted in model prompts under this repository's current rules.

## AI-generated text and open points

- The English senses, Burmese translations and explanations were drafted by an
  AI model (`gemini-4-hydrogen-low` through the Antigravity CLI). Whether purely
  machine-generated text is protected by copyright varies by country. Win Metta
  does not take a position on this: the data is marked as AI-generated, and users
  must work out the copyright rules that apply to them. Win Metta licenses it
  under CC BY-SA 4.0 to the extent it holds any rights.
- Gemini terms (checked 2026-12-07, Gemini API Additional Terms effective
  2026-03-23, <https://aistudio.google.com/docs/terms>): Google does not claim
  ownership of generated content and does not ban sharing or licensing it; the
  user is responsible for its use. Users may not use the services to develop
  models that compete with them, so that restriction applies to Win Metta's own
  use and is not a license term of this dataset. Google may generate the same or
  similar content for others. Only headwords were sent to the model. Re-check
  these terms before each release, and check which terms apply to the account
  that ran the generation (a Workspace or Cloud account follows the terms its
  administrator accepted, which may be stricter on competing models).
- Still to check before publishing: a contributor agreement under which
  reviewers license their edits to Win Metta under the same license. The Ornagai
  headword list is MIT, but its upstream MZ Dictionary provenance is not
  independently established; only headwords are used.
- Do not describe the data as verified or reviewed unless a record's review status
  says so, whatever the license.
