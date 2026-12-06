# English–Myanmar dictionary

This repository builds a reviewable English–Burmese dictionary using Gemini.
Read README.md before changes. Keep generated text, input provenance, model and
review status. Never represent unreviewed machine output as verified Burmese.
Do not include the backup repository's private dictionary definitions in prompts.
Do not commit credentials, raw dumps, private source data or SQLite databases.
Track JSONL source records and model provenance in Git; generated SQLite databases
belong in GitHub Releases after review. Full JSON database exports are local
previews. Run `python3 -m unittest discover -s tests -v`. Follow workspace rules
for cloud writes, repository settings, commits and publication.

CI runs `checks`; Dependabot checks GitHub Actions monthly.

## Gemini dictionary generation

- Use Antigravity CLI (`agy`) for requested Gemini generation. Before a run,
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
- Review the input headwords and their independently written English senses
  first. Use everyday American English (`en-US`) unless the user asks
  otherwise. Each request must describe exactly one sense, with its headword,
  part of speech and English meaning. For a polysemous word, prepare separate
  senses and requests; a batch is a group of these single-sense requests.
  Do not send private dictionary definitions or unrelated private material.
- Use `src.prompt` for the structured prompt. Request a natural short Burmese
  translation, a separate Burmese explanation of the supplied English sense,
  and a concise English usage note where appropriate. Use standard Myanmar
  Unicode, preserve the intended sense and register, and allow an explicit
  null and uncertainty note instead of guessing. Do not invent examples or
  pronunciation; add them only if requested and the schema supports them.
- Prepare a batch input database with explicit source metadata, using an
  available preparation tool. For a single word, use a one-sense input
  database with the same workflow.
  Run `src.generate_senses` with a fresh response directory and the chosen
  model, then `src.import_single` into a new review database. See README for
  commands. Do not overwrite prior inputs, outputs, requests or responses.
  Resume only with the same manifest, input, prompt and requested model; if a
  saved process output or envelope is invalid, preserve it and investigate
  before retrying within the authorized scope. Check quota during longer runs.
- Preserve the exact request, original response and envelope, hashes, model
  requested, input/source provenance and review status. Keep editorial changes
  separate from original Gemini output. The batch importer creates a local
  review database; batch imports automatically archive JSONL and build a fresh
  local registry using new paths. Build the release database from those records.
  Preserve the run directory
  until the archived records are verified; do not claim a release includes the
  batch before confirming it was built from those records. Build the local
  registry with `src.headword_registry` to inspect versioned sense status.
- Validate structure, Unicode and translation quality, and flag uncertain or
  unnatural results. Use the `burmese-pali-orthography` skill for Burmese text.
  Automated checks do not establish linguistic accuracy or complete Unicode
  correctness. Keep generated entries unreviewed until a qualified Burmese
  speaker reviews them, and follow the workspace rules before publication.

## Tracking headword and sense progress

- The source pool is `data/candidates/`: the dated compressed Wiktionary
  English headword list, Ornagai candidates and ranked NGSL 1.2 headwords.
  NGSL is CC BY-SA 4.0; retain its attribution and terms. Preserve source and
  snapshot metadata. These lists include rare words and inflections; source
  membership or a casefold match does not establish sense or translation.
- Batch files in `data/batches/` record selected headwords and English senses;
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
  statuses, and `batch_senses` tracks selected senses and matches to archived
  results. `generated` means a matching source record exists, not that the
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
- Before selecting a new batch, check existing archived senses and pending
  batch/run files to avoid duplicate requests. Preparation and generation check
  archived records, other batch files and `dist/` run requests; pass
  `--run-root` for each additional run location. Missing run files or unlisted
  locations cannot be checked. Matching uses normalized headword, part of
  speech and English sense text; paraphrased senses still need human review.
  Preparation accepts exact Wiktionary headwords, including ones absent from
  Ornagai. Record Ornagai only for an exact spelling.
