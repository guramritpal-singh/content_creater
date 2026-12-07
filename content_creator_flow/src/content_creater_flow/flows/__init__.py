"""The workflow: which agent works when, and what is checked in between.

content_flow.py   the graph: producer, research team, fact-check, script, production team, review, save
research_team.py  putting the researchers' sections, sources and doubtful claims together (plain text)
checks.py         plain-code checks on what the agents write: length, scenes, title, cited links
"""

from content_creater_flow.flows.content_flow import ContentFlow, ContentState

__all__ = ["ContentFlow", "ContentState"]
