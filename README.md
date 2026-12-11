# English–Myanmar dictionary data

The [`english-myanmar-dictionary-data`](https://github.com/winmetta/english-myanmar-dictionary-data)
repository builds a source-attributed English-to-Burmese dictionary drafted with
Gemini for human review. The first pilot has 30 English headwords and 53 senses. It is unreviewed
and is not ready for learners; review is a separate process from publishing. The requested English variety is
American English (`en-US`); neither that label nor the Burmese text has been
independently verified.

## Data and distribution

The dictionary data is licensed under [CC BY-SA 4.0](LICENSE-DATA.md); the code is
MIT. See [DATA-LICENSES.md](DATA-LICENSES.md) for upstream sources and open points.

The Git repository contains the source input list, JSONL dictionary records,
prompts, scripts and tests.
SQLite databases are kept out of Git history. Like
[pali-myanmar-dictionaries](https://github.com/winmetta/pali-myanmar-dictionaries),
a future GitHub Release can carry a compressed `.db.zst`, `manifest.json`,
`SHA256SUMS` and release notes. No release has been published. The current local
candidate is `dist/pilot-from-json.db`; earlier databases remain under `dist/`.
JSONL source records are tracked; full JSON exports of SQLite are local previews.

The original English headwords in `data/pilot-headwords.json` were selected
from English Wiktionary via Wiktextract / Kaikki. Each word has a Wiktionary
link, and the file records the source dump date and SHA-256. This list is a
hand-picked pilot, not a frequency list or the complete English Wiktionary.
The model saw English headwords and later English senses; it did not receive
Burmese definitions from the older dictionaries. The source records and SQLite database retain source references, original pilot
entries, editorial notes, AI responses and review statuses. See [DATA-LICENSES.md](DATA-LICENSES.md) before distribution.

## Build the SQLite database from source records

`data/entries/pilot.jsonl` holds one record per English sense. Each retains the
editorial entry, original translation, explanation, raw model response, requested
model, response checksums and the response envelope from `agy`, Google's command-line agent tool, which runs the Gemini model the data is generated with after a Google sign-in. The input list
and source metadata live in `data/pilot-headwords.json` and
`data/source-metadata.json`; the original initial response and envelope are in
`data/runs/`. The exact full CLI request was not captured for the pilot: the
per-sense request strings are marked as reconstructions, and the original initial
prompt is preserved separately. Do not present reconstructed requests or requested
model IDs as independently verified execution records.

```sh
python3 -m src.build_dictionary --data data --output dist/dictionary.db
python3 -m src.package_release --database dist/dictionary.db \
  --output dist/release-0.1.0
```

The database keeps each batch's full response once in `response_envelopes`;
`source_provenance_records` points to it by checksum, and the `source_provenance`
view joins them, so a query still returns the request and the envelope text for
every sense. (Storing the envelope on every sense row made the database about
15 GB.)

The builder reads every `.jsonl` file in `data/entries/`, checks identifiers,
response checksums and matching sense inputs, and refuses to overwrite an output.
New batch headwords obtain source information from their batch and the recorded
Wiktionary snapshot; the builder verifies an exact Wiktionary match and records
Ornagai separately when the same spelling occurs there.
Keep original model responses separate from editorial corrections, retain explicit
review status and verify raw material for private information before adding it.
Edit the explanation fields while retaining `raw_response` and its checksum;
set a non-`unreviewed` editorial status when the values differ from the original.
Generation from a new run stores the exact submitted prompt in a `.request.txt`
file. New records must preserve that request and response envelope alongside the
editorial entry, following the existing JSONL record format.

## Recreate the input list

### NGSL common-word priority

`data/candidates/ngsl-1.2.jsonl` contains 2,809 headwords and their original
SFI ranks from the NGSL 1.2 statistics file. Its metadata records attribution,
license, upstream download and checksums. The list was reduced to headwords and
ranks; see [DATA-LICENSES.md](DATA-LICENSES.md) for CC BY-SA 4.0 terms. The
ranking is general English frequency, not a measure of American speech or of a
particular sense's usefulness to Burmese learners. The publisher also provides
52 supplementary unranked words, which are not included in this list.

### Ornagai candidates

`data/candidates/ornagai-v2.jsonl` is a headword-only candidate list from the
2010 Ornagai V2 sample database. It preserves source spellings, including
affixes, duplicates of words with different casing, and annotations; inclusion
does not mean a candidate is a suitable learner headword. The first line records
source hashes and the Wiktionary snapshot. Each following line records exact and
casefolded headword presence in the English Wiktextract dump. A match does not
establish matching senses or Burmese translations. This list does not feed the
release builder automatically.

The source files used to recreate the candidate list are local inputs; they
are not needed to use the checked-in list. From the repository root, create the
ignored cache and download the original Ornagai archive:

```sh
mkdir -p .cache
curl --fail --location \
  https://raw.githubusercontent.com/saturngod/ornagai-V2/master/sample-database/dictionary2.sql.zip \
  --output .cache/ornagai-dictionary2.sql.zip
```

The upstream file is [`dictionary2.sql.zip`](https://github.com/saturngod/ornagai-V2/tree/master/sample-database).
To reproduce the checked-in candidates, its SHA-256 must be
`79b7fe6d764d66e31f2b01a536615277e193c7032ec0f84a8fe3429998bddee1`.
The upstream URL may change its contents; verify the checksum after downloading.

The third input, `master-review-verified.db`, is a locally built private review
database, **not an upstream download**. It contains source definitions with
unresolved rights. Obtain an authorized copy of the database used for the
original comparison from its custodian, and place it at
`.cache/master-review-verified.db`. For example, if it is already on your
computer, copy it from its actual location:

```sh
cp /path/to/master-review-verified.db .cache/master-review-verified.db
```

Keep it local and do not commit or publish it. The comparison requires its
`ornagai` source hash to match the downloaded archive. The input database is not
needed to build the dictionary from the checked-in JSONL records. If the
original database is unavailable, the exact candidate list cannot be recreated
using the command below; the archive and Wiktionary dump alone are insufficient.

Download the matching Wiktionary dump as described in the next section, then
verify the input checksums and recreate the candidates:

```sh
shasum -a 256 .cache/ornagai-dictionary2.sql.zip .cache/raw-wiktextract-data.jsonl.gz
python3 -m src.ornagai_candidates \
  --review-db .cache/master-review-verified.db \
  --ornagai-archive .cache/ornagai-dictionary2.sql.zip \
  --wiktionary-dump .cache/raw-wiktextract-data.jsonl.gz \
  --dump-date 2026-10-01 --output dist/ornagai-candidates.jsonl
```

For the checked-in snapshot, the Wiktionary dump SHA-256 must be
`5ff2c072f8099f2d2ce484bd6957bf179f046d2ad37bc36555edf8bb84cb5291`.
The script checks the review database's recorded archive hash and refuses to
overwrite the output. See [DATA-LICENSES.md](DATA-LICENSES.md) before sharing
the candidate list or any source data.

### Wiktionary pilot

Download the compressed English-language edition raw JSONL from
[Kaikki's raw downloads](https://kaikki.org/dictionary/rawdata.html). Check the
dump date on that page before downloading; this URL serves a changing snapshot.
Run from the repository root:

```sh
mkdir -p .cache
curl --fail --location https://kaikki.org/dictionary/raw-wiktextract-data.jsonl.gz \
  --output .cache/raw-wiktextract-data.jsonl.gz
```

To reproduce the checked-in data, the download must match the 2026-10-01 dump
and the SHA-256 above. A later download may differ even if the URL is unchanged;
use the retained matching snapshot if the current download no longer matches.
For a new snapshot, record its actual date and checksum and use new output paths.

```sh
python3 -m src.pilot_from_dump --dump .cache/raw-wiktextract-data.jsonl.gz \
  --dump-date 2026-10-01 --output dist/pilot-headwords-rebuilt.json
```

This scans the full dump for the 30 predefined words with Burmese translations,
records its checksum and links, and does not copy definitions into the output.
The earlier `src.pilot` also supports an existing Wiktextract SQLite extract,
but it is not required for a fresh clone. The original selected list is tracked.

The full English headword list is stored separately as
`data/candidates/wiktionary-en-2026-10-01.jsonl.gz`. It contains JSON strings,
one exact case-sensitive headword per line, with no definitions. Its companion
metadata file records the dump date, source and checksums. Recreate it from the
same dump with:

```sh
python3 -m src.wiktionary_headwords \
  --dump .cache/raw-wiktextract-data.jsonl.gz \
  --dump-date 2026-10-01 --output dist/wiktionary-en.jsonl.gz \
  --metadata dist/wiktionary-en.metadata.json
```

The snapshot includes inflections, phrases, names and uncommon entries; it is
not a list of common American English vocabulary. Keep Wiktionary attribution
and applicable data terms described in [DATA-LICENSES.md](DATA-LICENSES.md).

## Generate and review

### Ranked batch runner

The runner reserves the next NGSL headwords in rank order, excluding words
with archived senses, pending batches, saved local requests or other runner
reservations. It deliberately selects at the headword level: an already-used
word may have other senses that this first-pass runner leaves for later. Run
from the repository root; each selection receives a new batch ID:

```sh
python3 -m src.batch_runner status
batch_id=$(python3 -m src.batch_runner select --count 100)
printf "%s\n" "$batch_id"
```

`data/selections/<batch-id>.json` records the reserved headwords and ranks.

Selection has two tiers. Tier 1 is NGSL rank order. When no NGSL headword is
left, tier 2 takes Ornagai V2 headwords that exactly match an English
Wiktionary headword, in alphabetical order (casefold, then exact spelling).
Only headwords are used, never Ornagai definitions. A batch draws from one tier
only and never mixes them; `select` stops with an error if the current tier has
fewer headwords than `--count`. A tier-2 selection records `tier: ornagai`, the
Ornagai file checksum and each word's alphabetical position. The pool includes
rare words, inflections and some phrases: source membership says nothing about
how common or useful a word is. There is no tier 3: the remaining English
Wiktionary headwords are deliberately not selectable. `status` shows the
eligible count for each tier and `generated_all_tiers`.
IDs are assigned automatically from the local date and a sequence number.
Prepare the headword-only batch, then run it only after checking the account,
service, model, quota, cost and required approvals:

```sh
python3 -m src.batch_runner prepare --batch "$batch_id"
python3 -m src.batch_runner run --batch "$batch_id" --model MODEL_ID
```

The batch records the selection and source metadata, without supplied meanings.
Each new batch makes one Gemini request containing all selected headwords and
asks for a JSON array with up to three distinct everyday American English senses
and Burmese translations and explanations for each word. Results are unreviewed;
review happens in a separate web app. The runner stores the exact request and
one JSONL record per sense at `data/entries/<batch-id>.jsonl`. The original
complete response envelope is saved once in `data/runs/<batch-id>-batch-envelope.json`,
with a checksum and headword/sense indexes in each record. It validates the
entire array before archiving. Existing batches prepared without `request_mode`
continue to use one request per headword. It rebuilds a local registry at
`dist/batch-runner/<batch-id>/registry.db`. Build the release database from
these source records using `src.build_dictionary`; nothing is published.

Resume with the same batch, model and response directory. A saved request with
no process output is an uncertain attempt and stops without another request.
Invalid, truncated or incomplete output is preserved for investigation, not retried automatically.
If every other headword in a saved response is valid and a single headword is
unusable (for example a typo entry with no sense), record it in
`data/excluded-headwords.json` with its batch ID and a reason, then run the same
command again: it archives the rest from the saved response with no new request,
skips only headwords excluded for that batch, and the registry marks them
`excluded`. Excluded headwords are never selected again.
A single large response may reach model output limits even when its input fits
the context window; a failed request is not automatically split or resubmitted. If the
archive exists but registry building failed, preserve it and build a new registry
with `src.headword_registry`. Keep all run directories and pass `--run-root PATH`
before the subcommand for every additional run location: missing locations
cannot be checked for duplicates. Existing single-sense batches remain supported;
`prepare --senses FILE` retains the independently supplied legacy workflow.
The registry's `batch_headwords` tracks these selections and archived sense
counts; `batch_senses` continues to track legacy selected senses.

Batch preparation accepts any exact headword in the recorded Wiktionary snapshot,
including words absent from Ornagai. Ornagai is attributed only when its source
contains the exact spelling; casefolded matches do not establish an exact match.
Wiktionary matching is also case-sensitive: choose an actual spelling from the
snapshot, rather than an arbitrary change in capitalization.

`data/batches/daily-us-001.json` is a manually selected next batch of 30
everyday headwords, with one independently written English sense apiece. All
are exact headword matches in both Ornagai and the recorded Wiktionary dump;
the list is not a frequency ranking. It excludes the original pilot headwords.
The English senses and resulting Burmese output require review. Prepare its
local SQLite input, without generating any model responses, with:

```sh
python3 -m src.prepare_batch --batch data/batches/daily-us-001.json \
  --output dist/daily-us-001-input.db
```

This file can be supplied to `src.generate_senses` and `src.import_single`
after an approved run. A successful batch import automatically archives the
responses and builds a fresh local registry, using new output paths:

```sh
python3 -m src.import_single --source dist/input-review.db \
  --responses dist/new-run --model MODEL_ID --output dist/new-review.db \
  --archive data/entries/new-batch.jsonl --registry dist/new-registry.db
```

This preserves exact captured requests and envelopes alongside the original
response and review status. None of the three outputs may already exist. If
registry building fails after archiving, keep the archive and review database;
run `src.headword_registry` with a new output path to recover. If archiving
fails, preserve the review database and run `src.archive_batch` manually after
resolving the cause, then build a fresh registry. The builder consumes these source records. The
30 results from `daily-us-001` have been archived in
`data/entries/daily-us-001.jsonl`; the originals also remain in the local run.

### Headword registry

Build an index of the versioned source files for local review:

```sh
python3 -m src.headword_registry --data data --output dist/headword-registry.db
```

`headwords` lists exact source spellings; `headword_sources` records source,
snapshot hash and exact or casefold match. `senses` records generated senses
and their separate entry and explanation review statuses. `batch_senses` tracks
selected inputs and whether a matching generated source record exists. Status
reflects versioned records only: an unarchived local response is not counted as
generated. Casefold matches do not establish identical case or senses. The
registry covers the full English headword list in the dated Wiktionary extract,
Ornagai candidates, the pilot and batches. A headword without a generated sense
is not evidence that
all possible senses are missing or complete.

The `master_headwords` view includes the union of all source spellings and the
NGSL rank where there is an exact match. Use an explicit ordering to put ranked
common words first, followed by the remaining headwords alphabetically:

```sql
SELECT headword, ngsl_rank FROM master_headwords
ORDER BY ngsl_rank IS NULL, ngsl_rank, headword;
```

NGSL-only spellings appear in this view but batch preparation still requires an
exact Wiktionary headword. No casefolded spelling is silently treated as an
exact source match. Registry databases are local and must be rebuilt after the
source files change.

```sh
python3 -m src.prompt --headword bank --part-of-speech noun \
  --english-sense 'a business that keeps and lends money' \
  --output dist/bank-prompt.txt
```

For an approved run, `src.generate_senses` submits one sense at a time to the
signed-in `agy` tool. It binds each new response directory to the source
checksum, requested model and prompt version. It reuses completed responses and
existing envelopes; an invalid envelope stops the run without submitting another
request. Preserve that envelope and choose a new response directory if a retry
is necessary. Existing pilot responses predate manifests and cannot be resumed
as a new run; their raw text is retained in the source records. The requested
model is not proof of the model actually served.

```sh
python3 -m src.generate_senses --source dist/input-review.db \
  --responses dist/new-run --model MODEL_ID
python3 -m src.import_single --source dist/input-review.db \
  --responses dist/new-run --model MODEL_ID --output dist/new-review.db \
  --archive data/entries/new-batch.jsonl --registry dist/new-registry.db
```

The generator and importer skip senses that already have explanations; existing
responses and corrections remain unchanged. The importer verifies the run
manifest and exact sense inputs, records each run in `generation_runs`, keeps
the old database unchanged, and marks new explanations unreviewed. Before cloud
runs follow the workspace's account, billing and approval rules. The prior
`agy` pilot incurred substantial agent-context overhead; assess quota and
cost before using this approach at scale. The validator checks output structure,
not accuracy or complete Unicode correctness. A Burmese speaker must review it.

Batch preparation and generation check archived source records, other batch
files and saved `*.request.txt` files under `dist/` before submitting new
requests. Generation also checks the response directory's parent, and holds a
workspace lock so CLI runs do not submit concurrently. Pass `--run-root PATH`
to both commands for each additional directory that holds local runs. Keep
`data/entries/`, `data/batches/` and all local run roots available; the checks
cannot detect runs stored elsewhere or removed files. A matching headword,
part of speech and English sense is compared after Unicode normalization,
casefolding and whitespace normalization. Paraphrased meanings are not detected
automatically and still need editorial review. Conflicts stop the operation;
resolve them by inspecting and preserving the existing records, rather than
automatically retrying or deleting them.

Resume an interrupted run with its original input, model and response directory.
An existing response or saved process output is reused; a saved request without
an outcome is treated as uncertain and stops instead of issuing another call.
Rebuilding an already archived batch's input is allowed, but a fresh generation
run for its archived senses is blocked. The registry counts archived results;
local request files can represent an attempted request rather than a success.

To create a local JSON preview, run:

```sh
python3 -m src.export_json --database dist/new-review.db --output dist/preview.json
```

## Prepare a release candidate

Install `zstd` with the workspace tool manager if unavailable. To package a
review candidate without overwriting an existing directory:

```sh
python3 -m src.package_release --database dist/dictionary.db \
  --output dist/release-0.1.0
```

Releases use SemVer, read from the `VERSION` file and tagged `vX.Y.Z`. While
the version starts with `0` the data is a pre-release. Bump the major version for
a schema change that breaks queries, the minor version when batches or headwords
are added, and the patch version for fixes or merged review edits. The manifest
`format` (`english-myanmar-dictionary-v1`) is the schema version and is separate
from the data version. The package includes a manifest with the version, source
commit, counts and checksums, the data license
([CC BY-SA 4.0](LICENSE-DATA.md)) and its attribution notice. The current candidate
is unreviewed; a release must label it as unreviewed machine output, not a
verified dictionary. Human review is a separate process and is not a condition
of publishing. Publishing a GitHub Release is a production
change and requires explicit approval for the concrete release.

## Build the web page's letter files

The English–Myanmar Dictionary page in
[winmetta-platform](https://github.com/winmetta/winmetta-platform)
(`docs/english-myanmar-dictionary.md` §6) reads slim JSON files, not the
database. Build them from a release database into a new folder; the command
refuses to overwrite one:

```sh
python3 -m src.web_files --database dist/dictionary.db \
  --output dist/web-v0.1.0 --archive
```

The folder holds `manifest.json` (format version `1`, the release tag from
`VERSION`, the files with their sense counts), one file per first letter
(`a.json` … `z.json`, `other.json`), `LICENSE-DATA.md` and, with `--archive`,
`SHA256SUMS` plus a reproducible `dist/web-v0.1.0.tar.gz`. A letter whose file
would pass `--max-bytes` (default 800,000) is split by its second letter
(`sa.json`; `s-rest.json` for headwords with no letter second). Each sense keeps
its own `review_status` as `status`; the builder never marks anything reviewed.
The sense ID is the lowercase hexadecimal of the headword's UTF-8 bytes, a dash
and the sense index, and the builder refuses an empty required field or a
duplicate ID. The file shapes are what the page's `contract.ts` reads. Build
from a database built with `src.build_dictionary` from the checked-in records,
and say so in the release notes.

Measured on the 0.1.0 records (28,106 senses, 2026-12-10): 96 files, 10.7 MB
unpacked, 1.9 MB as `.tar.gz`, the largest file about 600 KB.

## Build the web page's Burmese → English files

The same page can look a word up by its Burmese meaning (`docs/english-myanmar-dictionary.md` §13).
`src.reverse_files` indexes each Burmese gloss by a match key (`src/match_key.py`: canonical mark
order, NFC, ဥ folded to ဉ, digits folded, spaces removed; the page computes the same key and both
are tested against `tests/vectors/match-key.json`) and writes shards named by a prefix of that key.
A shard splits by the next code point while it is over `--max-bytes` (default 300,000). Build it
from the same release database as the letter files:

```sh
python3 -m src.reverse_files --database dist/dictionary.db \
  --output dist/web-reverse-v0.1.0 --archive
```

The folder holds `manifest.json` (format version `1`, `keyVersion`, the release tag, the files
with their prefixes and sense counts), `u<hex code points>.json` shards, `LICENSE-DATA.md` and,
with `--archive`, `SHA256SUMS` plus a reproducible `.tar.gz`. A shard holds complete sense
records, the same as the letter files (same ID, same `status`), each with `m`: its
`[key, stem, kind]` entries in that shard (kind 0 is a gloss alternative, 1 a word inside it). A
sense with several alternatives is in every shard one of them falls in. Senses without a gloss are
only in the letter files. The folder is published under the release folder as `reverse/`.

Measured on the 0.1.0 records (2026-12-11): 430 files, 14.8 MB unpacked, 2.4 MB as `.tar.gz`, the
largest file 295 KB, every one of the 28,085 senses that has a gloss present, and the sense IDs
equal to the letter files'.

## Verify

```sh
python3 -m unittest discover -s tests -v
```

GitHub Actions runs `checks`; Dependabot checks GitHub Actions monthly. No
runtime or package versions are pinned in this repository.
