from crewai import Agent, Crew, Process, Task
from crewai.agents.agent_builder.base_agent import BaseAgent
from crewai.project import CrewBase, agent, crew, task

from content_creater_flow.llm import build_llm
from content_creater_flow.models import Storyboard

# Workflow step -> the task that performs it.
STEP_TASKS = {
    "research": "research_task",
    "script": "script_task",
    "storyboard": "scene_task",
    "packaging": "packaging_task",
}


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
        """The full crew. The flow uses run_step() instead, so each step can be resumed."""
        return Crew(
            agents=self.agents,
            tasks=self.tasks,
            process=Process.sequential,
            verbose=True,
        )

    def _task_for(self, step: str) -> Task:
        """The step's task, ready to run. A {revision_notes} placeholder is added at the end of its prompt:
        empty on a first attempt, and the problems found plus the earlier attempt on a revision. It is
        filled in as an input value, so braces in the notes (a storyboard's JSON) are left alone."""
        task = next(t for t in self.crew().tasks if t.name == STEP_TASKS[step])
        if "{revision_notes}" not in task.description:
            task.description = f"{task.description}\n\n{{revision_notes}}"
        return task

    def run_step(self, step: str, inputs: dict):
        """Run one step as its own one-agent crew and return its TaskOutput.

        Earlier steps' outputs come in through `inputs` ({research}, {script}, {storyboard}),
        so any step can be re-run alone from saved checkpoints. `revision_notes` (optional) asks the
        agent to fix problems found in an earlier attempt.
        """
        task = self._task_for(step)
        inputs = {"revision_notes": "", **inputs}
        single = Crew(
            agents=[task.agent],
            tasks=[task],
            process=Process.sequential,
            verbose=True,
        )
        return single.kickoff(inputs=inputs).tasks_output[0]
