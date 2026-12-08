"""Copy the committed baseline data so tests never see in-progress local batches."""
import shutil
from pathlib import Path

KEEP = {
    'batches': {'daily-us-001.json'},
    'entries': {'daily-us-001.jsonl', 'pilot.jsonl'},
    'runs': {'pilot-agy-generated-envelope.json', 'pilot-response.json'},
    'selections': set(),
}


def _ignore(directory, names):
    keep = KEEP.get(Path(directory).name)
    if keep is None or Path(directory).parent.name != 'data':
        return []
    return [name for name in names if name not in keep]


def copy_baseline(destination, source='data'):
    shutil.copytree(source, destination, ignore=_ignore)
    return Path(destination)
