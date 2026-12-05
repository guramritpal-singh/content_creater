"""Putting the research team's work together: plain text handling, no model involved.

Three specialists each write a section of the research brief. The fact-checker can send claims back to
the specialist whose section they came from. These helpers build the one brief the scriptwriter reads.
"""

from content_creater_flow.models import Claim

# Specialist name -> heading of their section in the brief. The names are also what the fact-checker
# uses to say where a claim came from.
HEADINGS = {
    "topic": "Subject research",
    "data": "Data and facts",
    "myths": "Myths and audience questions",
}
LABELS = {"topic": "Subject", "data": "Data", "myths": "Myths"}  # for the progress line


def compose(sections: dict[str, str], sources: list[dict], unverified: list[Claim] | None = None) -> str:
    """The research brief: each specialist's section, what could not be verified, then the sources."""
    parts = [f"## {HEADINGS[name]}\n{sections[name].strip()}" for name in HEADINGS if sections.get(name, "").strip()]
    if unverified:
        lines = [f"- {c.claim} ({c.verdict}){': ' + c.fix if c.fix else ''}" for c in unverified]
        parts.append("## Unverified: do not state these as fact\n" + "\n".join(lines))
    if sources:
        parts.append("## Sources\n" + "\n".join(f"- {s['title']} - {s['url']}" for s in sources))
    return "\n\n".join(parts)


def merge_sources(known: list[dict], new) -> list[dict]:
    """`known` plus the pages in `new` (objects with url and title) that are not in it yet."""
    seen = {s["url"] for s in known}
    return known + [{"title": s.title, "url": s.url} for s in new if s.url not in seen]


def claim_problem(claim: Claim) -> str:
    """One claim as a problem for the specialist to fix."""
    fix = f" {claim.fix}" if claim.fix else ""
    return f'The fact-checker found this claim {claim.verdict}: "{claim.claim}".{fix}'


def by_section(claims: list[Claim]) -> dict[str, list[Claim]]:
    """The claims grouped by the specialist who wrote them. Claims from an unknown section are left out."""
    grouped: dict[str, list[Claim]] = {}
    for claim in claims:
        section = claim.section.strip().lower()
        if section in HEADINGS:
            grouped.setdefault(section, []).append(claim)
    return grouped
