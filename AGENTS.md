# English–Myanmar dictionary

This repository builds a reviewable English–Burmese dictionary using Gemini.
Read README.md before changes. Keep generated text, input provenance, model and
review status. Never represent unreviewed machine output as verified Burmese.
Do not include the backup repository's private dictionary definitions in prompts.
Do not commit credentials, raw dumps, private source data or SQLite databases.
Track JSONL source records and model provenance in Git; generated SQLite databases
belong in GitHub Releases after review. Full JSON database exports are local previews. Run
`python3 -m unittest discover -s tests -v`. Follow workspace rules for cloud
writes, repository settings, commits and publication.

CI runs `checks`; Dependabot checks GitHub Actions monthly.
