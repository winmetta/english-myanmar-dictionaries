"""Bind one response directory to its input, requested model and prompt."""
import hashlib
import json
from pathlib import Path
from src.prompt import make_prompt


def manifest_for(source, model):
    return {'source_sha256': hashlib.sha256(Path(source).read_bytes()).hexdigest(),
            'requested_model': model,
            'prompt_sha256': hashlib.sha256(make_prompt('', '', '').encode('utf-8')).hexdigest()}


def verify_manifest(source, directory, model):
    manifest = json.loads((Path(directory) / 'manifest.json').read_text(encoding='utf-8'))
    if manifest != manifest_for(source, model):
        raise ValueError('Response manifest does not match the source, requested model or prompt')
    return manifest


def initialize_manifest(source, directory, model):
    path = Path(directory) / 'manifest.json'
    if path.exists():
        return verify_manifest(source, directory, model)
    if any(Path(directory).iterdir()):
        raise ValueError('Nonempty response directory has no manifest; preserve it and use a new directory')
    manifest = manifest_for(source, model)
    with path.open('x', encoding='utf-8') as f:
        json.dump(manifest, f, indent=2)
        f.write('\n')
    return manifest
