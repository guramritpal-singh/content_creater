"""The engine's agents write a storyboard; the media app reads one. They are separate models on purpose
(neither project imports the other), so this is where we check that they still describe the same thing."""

import re

import pytest

from content_creater_flow.models import Scene as EngineScene
from content_creater_flow.models import Storyboard as EngineStoryboard
from content_creator_media.models import Scene as MediaScene
from content_creator_media.models import Storyboard as MediaStoryboard


def _type(annotation) -> str:
    """A field's type as text, without module paths (the two projects' Scene classes live in different modules)."""
    return re.sub(r"[\w.]+\.(\w+)", r"\1", str(annotation))


def shape(model):
    """Each field's name, type, whether it is required and its default."""
    return {
        name: (_type(field.annotation), field.is_required(), None if field.is_required() else field.get_default(call_default_factory=True))
        for name, field in model.model_fields.items()
    }


def test_the_type_helper_keeps_class_names_and_drops_module_paths():
    assert _type(list[EngineScene]) == "list[Scene]" and _type(list[MediaScene]) == "list[Scene]"
    assert _type(int) == "<class 'int'>" or _type(int) == "int"


@pytest.mark.parametrize("engine,media", [(EngineScene, MediaScene), (EngineStoryboard, MediaStoryboard)])
def test_both_models_have_the_same_fields(engine, media):
    assert shape(engine) == shape(media), f"{engine.__name__}: the engine's and the media app's models have drifted apart"


def test_what_the_agents_write_is_what_the_media_app_reads():
    written = EngineStoryboard(scenes=[
        EngineScene(number=1, narration="Hello", on_screen_text="Hi", visual_direction="A sky", footage_keywords=["sky", "blue"],
                    visual_prompt="A wide blue sky", duration_seconds=7),
        EngineScene(number=2, narration="Bye", visual_direction="A sunset", duration_seconds=4),
    ])
    read = MediaStoryboard.model_validate_json(written.model_dump_json())  # the saved checkpoint, as the backend loads it
    assert read.model_dump() == written.model_dump()
    assert [s.footage_keywords for s in read.scenes] == [["sky", "blue"], []]


def test_the_json_schemas_agree_too():
    engine, media = EngineStoryboard.model_json_schema(), MediaStoryboard.model_json_schema()
    assert engine["$defs"]["Scene"]["properties"].keys() == media["$defs"]["Scene"]["properties"].keys()
    assert engine["$defs"]["Scene"]["required"] == media["$defs"]["Scene"]["required"]
