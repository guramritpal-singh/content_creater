"""Visual providers: where each scene's picture or clip comes from.

stock.py (Pexels), fal.py and replicate.py (AI image or video) all implement VisualProvider;
generate.py picks one, falls back when it fails and keeps the safety cap; manifest.py remembers
the result per scene so a resumed job does not pay twice.
"""

from content_creater_flow.media.visuals.generate import build_provider, generate_visuals
from content_creater_flow.media.visuals.manifest import load_all
from content_creater_flow.media.visuals.types import (
    ProviderUnavailable,
    Visual,
    VisualError,
    VisualProvider,
)

__all__ = [
    "ProviderUnavailable",
    "Visual",
    "VisualError",
    "VisualProvider",
    "build_provider",
    "generate_visuals",
    "load_all",
]
