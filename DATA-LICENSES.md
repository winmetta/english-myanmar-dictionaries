# Data provenance and reuse

The repository's MIT license covers repository code, not all dictionary data.
The pilot uses English headwords selected from English Wiktionary via
[Kaikki/Wiktextract](https://kaikki.org/dictionary/rawdata.html), with per-entry
links and source metadata in the input list and database. See
[Wiktionary copyrights](https://en.wiktionary.org/wiki/Wiktionary:Copyrights)
and retain appropriate attribution and terms when distributing source-derived
content. The 53 Burmese explanations and translations are AI-generated drafts;
their copyright status and distribution terms have not been decided. Do not
assume that model output is exclusively owned or free of third-party rights.
No license is asserted for the pilot dataset as a whole. Resolve the intended
release terms before publishing.

The [New General Service List 1.2](https://www.newgeneralservicelist.com/new-general-service-list)
by Charles Browne, Brent Culligan and Joseph Phillips is licensed under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The candidate
file retains only headwords and SFI ranks from the upstream statistics CSV;
its metadata records the source, transformation and checksums. Preserve this
attribution, license link and change notice when sharing the list or derived
material. Consider the share-alike terms before distributing a combined dataset;
the code's MIT license does not override the NGSL license.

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
