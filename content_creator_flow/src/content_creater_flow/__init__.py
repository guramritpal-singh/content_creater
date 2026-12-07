"""The content creator engine: the CrewAI agents that write the script, storyboard and title package.

Package layout:
    flows/     the workflow: the graph, how the research is put together, and the checks between agents
    crews/     the CrewAI agents and tasks (YAML config)
    models/    the agents' structured answers (storyboard, fact-check, plan, review)
    tools/     what the agents can call: web search and a safe page reader
    llm/       LLM selection: the gateway, the Anthropic API or the local Claude Code CLI
    runtime/   what a host plugs in (progress, checkpoints), the step list, and stop requests
    logs/      per-job logging
    settings.py  the engine's settings, read from the environment
    testing.py   a stand-in for the paid agent calls, for tests
    main.py      `uv run engine`: run the flow on its own

No web server, no database, no media production: the backend runs this engine and then the
content_creator_media app, which makes the voiceover, visuals and video from the storyboard.
"""
