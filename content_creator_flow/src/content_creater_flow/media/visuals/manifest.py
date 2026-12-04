"""What was made for each scene, saved as visuals/manifest.json next to the files.

It is how a resumed job knows which scenes already have their AI picture (so they are not paid
for twice), and how the job page shows each scene's prompt, provider and any fallback.
"""

import json
import threading
from pathlib import Path

from content_creater_flow.media.visuals.types import Visual

MANIFEST_NAME = "manifest.json"
_lock = threading.Lock()


def _file(folder: Path) -> Path:
    return folder / MANIFEST_NAME


def load(folder: Path) -> dict[int, dict]:
    try:
        data = json.loads(_file(folder).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return {int(number): entry for number, entry in data.get("scenes", {}).items()}


def record(folder: Path, visual: Visual) -> None:
    """Save one scene's result. Safe to call from several threads at once."""
    entry = {
        "kind": visual.kind,
        "file": visual.path.name if visual.path else None,
        "provider": visual.provider,
        "model": visual.model,
        "prompt": visual.prompt,
        "note": visual.note,
    }
    with _lock:
        entries = load(folder)
        entries[visual.scene] = entry
        payload = {"scenes": {str(n): e for n, e in sorted(entries.items())}}
        temporary = _file(folder).with_suffix(".tmp")
        temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        temporary.replace(_file(folder))  # swap in whole, so a reader never sees half a file


def _to_visual(folder: Path, number: int, entry: dict) -> Visual | None:
    name = entry.get("file")
    path = folder / name if name else None
    if path is not None and (not path.exists() or path.stat().st_size == 0):
        return None  # the file is gone: treat the scene as not done
    return Visual(
        scene=number,
        kind=entry.get("kind"),
        path=path,
        provider=entry.get("provider", "plain"),
        model=entry.get("model"),
        prompt=entry.get("prompt"),
        note=entry.get("note"),
    )


def reusable(folder: Path, number: int, provider: str) -> Visual | None:
    """A scene's earlier result, but only if `provider` made it and its file is still there.

    Results from a fallback are deliberately not reused, so a resume gives the main provider
    another chance at those scenes.
    """
    entry = load(folder).get(number)
    if not entry or entry.get("provider") != provider or not entry.get("file"):
        return None
    return _to_visual(folder, number, entry)


def load_all(folder: Path) -> dict[int, Visual]:
    """Every scene that has a usable result (a file, or deliberately a plain background)."""
    visuals = {}
    for number, entry in load(folder).items():
        visual = _to_visual(folder, number, entry)
        if visual is not None:
            visuals[number] = visual
    return visuals
