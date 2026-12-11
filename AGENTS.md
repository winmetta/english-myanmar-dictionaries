# English–Myanmar dictionary data

This repository builds a reviewable English–Burmese dictionary using Gemini.
Read README.md before changes. Keep generated text, input provenance, model and
review status. Never represent unreviewed machine output as verified Burmese.
Do not include private dictionary definitions in prompts.
Do not commit credentials, raw dumps, private source data or SQLite databases.
Track JSONL source records and model provenance in Git; generated SQLite databases
belong in GitHub Releases after review. Full JSON database exports are local
previews. Run `python3 -m unittest discover -s tests -v`. Follow workspace rules
for cloud writes, repository settings, commits and publication.

The dictionary data is licensed CC BY-SA 4.0 (LICENSE-DATA.md); code is MIT.
Do not add non-commercial or otherwise incompatible data, and keep upstream
attribution (DATA-LICENSES.md).

The web page's letter files come from a release database with `python3 -m src.web_files`
(README, "Build the web page's letter files"); they keep each record's own review status. The Burmese → English files come from `python3 -m src.reverse_files`
(README, "Build the web page's Burmese → English files"); their match key in `src/match_key.py` is
shared with the page and tested against `tests/vectors/match-key.json`, so change both together.

CI runs `checks`; Dependabot checks GitHub Actions monthly.

## Gemini dictionary generation

- Use `agy`, Google's command-line agent tool (signed in with a Google account),
  for requested Gemini generation. Before a run,
  check the signed-in account and service, available models with `agy models`,
  and remaining quota with `agy usage`. Check the applicable plan, overage
  settings and estimated cost; quota percentages do not prove a zero charge.
  For paid Google Cloud runs, verify the effective identity, project,
  organization and linked billing account under the workspace rules. Obtain
  the approvals those rules require. Never start an unapproved batch or
  automatically switch to paid overages when quota is exhausted.
- Default to the least expensive available Gemini model and low reasoning
  effort. Check current model availability and pricing or quota consumption
  rather than assuming a model is cheapest.
  `gemini-4-hydrogen-low` was used for the pilots and is a practical low-effort
  starting point when comparative costs are unavailable, not a verified
  cheapest model. Use a different model or effort when the user specifies it;
  report the choice and flag quality concerns for review. `agy models` lists
  model IDs; `agy --effort low` applies to a direct CLI session, while the
  existing batch generator passes `--model` only. Select a low-effort model ID
  with that generator. A requested ID does not prove which model was served.
- Review selected input headwords first. Use everyday American English (`en-US`)
  unless the user asks otherwise. The ranked runner requests a few distinct
  common senses per headword in one array request per new batch. Existing
  per-headword and independently supplied single-sense requests remain supported.
  Do not send private dictionary definitions or unrelated private material.
- Use `src.multisense` for the ranked headword prompt; `src.prompt` supports legacy single-sense prompts. Request a natural short Burmese
  translation, a separate Burmese explanation of the supplied English sense,
  and a concise English usage note where appropriate. Use standard Myanmar
  Unicode, preserve the intended sense and register, and allow an explicit
  null and uncertainty note instead of guessing. Do not invent examples or
  pronunciation; add them only if requested and the schema supports them.
- Use `src.batch_runner` to select ranked headwords and prepare a headword-only
  batch with source metadata. For an approved run, use the runner with the chosen
  model. Legacy single-sense inputs use `src.generate_senses` and `src.import_single`.
  See README for commands. Do not overwrite prior inputs, outputs, requests or responses.
  Resume only with the same manifest, input, prompt and requested model; if a
  saved process output or envelope is invalid, preserve it and investigate
  before retrying within the authorized scope. Check quota during longer runs.
- Preserve the exact request, original response and envelope, hashes, model
  requested, input/source provenance and review status. Keep editorial changes
  separate from original Gemini output. The runner archives JSONL and builds a fresh local registry; legacy batch imports
  also create a local review database. Build the release database from those records.
  Preserve the run directory
  until the archived records are verified; do not claim a release includes the
  batch before confirming it was built from those records. Build the local
  registry with `src.headword_registry` to inspect versioned sense status.
- Validate structure, Unicode and translation quality, and flag uncertain or
  unnatural results. Use the `burmese-pali-orthography` skill for Burmese text.
  Automated checks do not establish linguistic accuracy or complete Unicode
  correctness. Keep generated entries unreviewed here; review takes place in a
  separate web app. Follow workspace rules before publication.

## Tracking headword and sense progress

- Selection uses NGSL rank first, then Ornagai headwords with an exact Wiktionary
  match in alphabetical order (tier 2), one tier per batch. There is no tier 3:
  do not add the full Wiktionary list without the user's decision. See README.
- The source pool is `data/candidates/`: the dated compressed Wiktionary
  English headword list, Ornagai candidates and ranked NGSL 1.2 headwords.
  NGSL is CC BY-SA 4.0; retain its attribution and terms. Preserve source and
  snapshot metadata. These lists include rare words and inflections; source
  membership or a casefold match does not establish sense or translation.
- Batch files in `data/batches/` record selected headwords and, for legacy batches, English senses;
  `data/entries/*.jsonl` contains archived generated senses and their review
  statuses. Track progress per sense, not merely per headword: a word can have
  several meanings, and one generated sense does not complete the word.
- Build a fresh local registry with `src.headword_registry` as in README. It
  refuses to overwrite an existing
  file; choose a new path, and keep SQLite out of Git. See README for the
  registry tables and source-coverage limits. Rebuild after source records or
  batch files change; an older registry does not update itself.
- In the registry, `headword_sources` tracks source and match type, `senses`
  tracks archived generated senses and their entry and explanation review
  statuses, `batch_senses` tracks legacy selected senses, and `batch_headwords`
  tracks multi-sense selections and archived counts. `generated` means a matching source record exists, not that the
  translation is correct or approved for learners. A selected sense may have
  been generated locally but not archived yet; inspect the run directory and
  review database before describing it as unprocessed or resubmitting it.
  `master_headwords` and `ngsl_ranks` expose NGSL's original rank. Query with
  explicit ordering as shown in README; rank does not prove a sense is useful.
- For an interrupted run, the response directory's manifest binds the input,
  model and prompt. The saved per-sense files track local progress and allow
  the generator to reuse completed results. Import and verify the results,
  archive them as JSONL, then rebuild the registry. Retain the originals and
  distinguish an archived result from a native-speaker-reviewed result.
- `data/excluded-headwords.json` lists headwords deliberately left out (batch ID
  and reason). Add one only after inspecting a saved response in which a single
  headword is unusable and the rest is valid; never use it to hide a bad batch.
  Selection, coverage checks and the registry honour it.
- Before selecting a new batch, check existing archived senses and pending
  batch/run files to avoid duplicate requests. Preparation and generation check
  archived records, other batch files and `dist/` run requests; pass
  `--run-root` for each additional run location. Missing run files or unlisted
  locations cannot be checked. Multi-sense requests match normalized headwords;
  single-sense requests match normalized headword, part of speech and English
  sense text. Paraphrased senses still need human review.
  Preparation accepts exact Wiktionary headwords, including ones absent from
  Ornagai. Record Ornagai only for an exact spelling.
