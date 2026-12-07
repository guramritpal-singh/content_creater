"""A job with the research team and the fact-check on, through the API and the database."""

from content_creater_backend.persistence.repositories import artifacts as artifact_repo
from content_creater_flow.models import Claim, FactCheck


def test_a_job_with_the_fact_check_on_sends_a_claim_back_and_stores_everything(client, wait_for, fakes, monkeypatch):
    monkeypatch.setenv("ENGINE_FACTCHECK_ROUNDS", "1")
    flagged = Claim(claim="It hits -40 every year", section="data", verdict="wrong", fix="The January average is about -12.")
    fakes.responses = {
        "research_data": ["Winters hit -40 every year.", "January averages about -12."],
        "factcheck": [FactCheck(claims=[flagged]), FactCheck(claims=[])],
    }

    job_id = client.post("/jobs", json={"topic": "Alberta winters"}).json()["id"]
    job = wait_for(job_id, "completed")

    steps = {s["key"]: s for s in job["steps"]}
    assert steps["research"]["status"] == steps["factcheck"]["status"] == "done"
    assert steps["factcheck"]["detail"] == "Checked 1 claim(s); sent back to Data; all supported now"
    assert artifact_repo.get_artifact(job_id, "research_data") == "January averages about -12."
    final = artifact_repo.get_artifact(job_id, "factcheck")
    assert "January averages about -12." in final and "-40 every year" not in final
    assert [s for s, _ in fakes.calls].count("research_data") == 2  # sent back once, to the one who wrote it


def test_a_job_with_the_producer_and_the_review_on_stores_the_plan_and_sends_the_scenes_back(client, wait_for, fakes, monkeypatch):
    from content_creater_flow.models import Decision, Direction, Issue, Plan, Review, Send

    monkeypatch.setenv("ENGINE_PRODUCER", "on")
    monkeypatch.setenv("ENGINE_REVIEW_ROUNDS", "1")
    fakes.responses = {
        "plan": [Plan(researchers=[Direction(agent="topic", instruction="Why Arctic air reaches Alberta")], factcheck=False)],
        "crosscheck": [Review(issues=[Issue(target="storyboard", problem="Scene 4 has nothing to show")]), Review(issues=[])],
        "decide": [Decision(sends=[Send(agent="storyboard", instruction="Give scene 4 a visual")])],
    }

    job_id = client.post("/jobs", json={"topic": "Alberta winters"}).json()["id"]
    job = wait_for(job_id, "completed")

    steps = {s["key"]: s for s in job["steps"]}
    assert steps["plan"]["detail"] == "Researchers: Subject; no fact-check needed"
    assert steps["factcheck"]["status"] == "skipped"
    assert steps["crosscheck"]["detail"] == "Found 1 problem(s); sent back: Storyboard; all resolved"
    assert steps["thumbnail"]["status"] == "done"
    assert artifact_repo.get_artifact(job_id, "thumbnail") == "thumbnail output for Alberta winters"
    assert "Storyboard" in artifact_repo.get_artifact(job_id, "crosscheck")
    assert [s for s, _ in fakes.calls if s.startswith("research_")] == ["research_topic"]
    assert [s for s, _ in fakes.calls].count("storyboard") == 2
