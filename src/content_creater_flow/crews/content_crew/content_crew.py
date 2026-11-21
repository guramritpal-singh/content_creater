import os

from crewai import Agent, Crew, LLM, Process, Task
from crewai.agents.agent_builder.base_agent import BaseAgent
from crewai.project import CrewBase, agent, crew, task

from content_creater_flow.models import Storyboard


def build_llm() -> LLM:
    """Claude by default; set LLM_MODEL (and LLM_BASE_URL/LLM_API_KEY) to use another provider."""
    return LLM(
        model=os.getenv("LLM_MODEL", "anthropic/claude-sonnet-5-5"),
        base_url=os.getenv("LLM_BASE_URL") or None,
        api_key=os.getenv("LLM_API_KEY") or None,
        max_tokens=int(os.getenv("LLM_MAX_TOKENS", "4096")),
        temperature=0.7,
    )


@CrewBase
class ContentCrew:
    """YouTube content crew: research, script, storyboard, packaging."""

    agents: list[BaseAgent]
    tasks: list[Task]

    agents_config = "config/agents.yaml"
    tasks_config = "config/tasks.yaml"

    @agent
    def researcher(self) -> Agent:
        return Agent(
            config=self.agents_config["researcher"],  # type: ignore[index]
            llm=build_llm(),
        )

    @agent
    def scriptwriter(self) -> Agent:
        return Agent(
            config=self.agents_config["scriptwriter"],  # type: ignore[index]
            llm=build_llm(),
        )

    @agent
    def scene_director(self) -> Agent:
        return Agent(
            config=self.agents_config["scene_director"],  # type: ignore[index]
            llm=build_llm(),
        )

    @agent
    def packager(self) -> Agent:
        return Agent(
            config=self.agents_config["packager"],  # type: ignore[index]
            llm=build_llm(),
        )

    @task
    def research_task(self) -> Task:
        return Task(
            config=self.tasks_config["research_task"],  # type: ignore[index]
        )

    @task
    def script_task(self) -> Task:
        return Task(
            config=self.tasks_config["script_task"],  # type: ignore[index]
        )

    @task
    def scene_task(self) -> Task:
        return Task(
            config=self.tasks_config["scene_task"],  # type: ignore[index]
            output_pydantic=Storyboard,
        )

    @task
    def packaging_task(self) -> Task:
        return Task(
            config=self.tasks_config["packaging_task"],  # type: ignore[index]
        )

    @crew
    def crew(self) -> Crew:
        """Creates the YouTube Content Crew"""
        return Crew(
            agents=self.agents,
            tasks=self.tasks,
            process=Process.sequential,
            verbose=True,
        )
