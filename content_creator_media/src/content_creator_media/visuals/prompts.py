from content_creator_media.models import Scene

MAX_PROMPT_CHARS = 1500


def build_prompt(scene: Scene, style: str | None) -> str:
    """The text sent to an AI generator for one scene.

    Uses the scene director's visual prompt; for older storyboards without one it falls back to the
    visual direction and footage keywords. The configured style is added so every scene matches.
    """
    prompt = scene.visual_prompt.strip()
    if not prompt:
        parts = [scene.visual_direction.strip()]
        if scene.footage_keywords:
            parts.append(", ".join(scene.footage_keywords))
        prompt = ". ".join(p for p in parts if p)
    if style and style.strip():
        prompt = f"{prompt}. Style: {style.strip()}"
    return prompt[:MAX_PROMPT_CHARS]
