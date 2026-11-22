"""Fixed fixture for the flat-loader regression test (task 9.7, step 1; R9.15, R14.6).

Every value is invented and fixed. There is no random input, no clock and no real data. The
sources cover the flat path of ``load_dataset`` as it was before Judgement_List support:

* a CSV source (group ``main``) with a documented missing code, a research-only column, a
  Record_Grain linked table (``extra``), a Task_Grain linked table (``task_info``) in which task
  ``k1`` has two source records, and a ``model_input`` column;
* a JSONL source (group ``events``) whose nested list stays one JSON text cell, with a JSON
  ``null`` that is a documented missing code of its column and a number kept as exact text;
* a model evaluation CSV (group ``model_evaluation``) that gives the model evaluation table and
  the model explanation table.
"""
from __future__ import annotations

from pathlib import Path

from annotation_autopsy.ingest.study.field_mapping import GroupMapping, LinkedTableSpec, StudyMapping
from tests.support.study_loader_env import Env, FileSpec, build_env
from tests.support.study_mapping import make_column

DATASET_ID = "flatreg"
ATTRIBUTES_NAME = "flatreg_attributes_research_only.csv"

RATINGS_CSV = (
    "rater,item,kind,topic,prompt,answer,label,why,secs,region,severity,reviewer_note,dropme\n"
    'v01,k1,summary,lamps,"Summarise the lamp story, briefly",Lamp story short,keep,clear enough,14,north,S-1,n1,zed\n'
    "v01,k2,summary,kites,Summarise the kite story,Kite caf\u00e9 story,drop,NA,NA,north,S-2,NA,zed\n"
    'v02,k1,summary,lamps,"Summarise the lamp story, briefly",Lamp story brief,keep,tidy,22,south,S-3,n3,zed\n'
    " v03 ,k3,summary,boats,Summarise the boat story,Boat story,keep,fine,9,west,S-4,n4,zed\n"
)

EVENTS_JSONL = (
    '{"worker":"u01","item":"e1","labels":["red", "blue"],"comment":"short note","weight":3.50}\n'
    '{"worker":"u02","item":"e2","labels":[],"comment":null,"weight":1e2}\n'
    '{"worker":"u01","item":"e3","labels":["green"],"comment":"n/a","weight":0}\n'
)

MODEL_CSV = (
    "model,item,score,annotator,c_task,c_resp\n"
    "lm-one,k1,4,v01,task remark,response remark\n"
    "lm-one,k2,2,v02,task remark two,\n"
)


def flat_mapping() -> StudyMapping:
    main = (
        make_column("rater", target="shared.worker_id"),
        make_column("item", target="shared.task_id"),
        make_column("kind", target="shared.task_type"),
        make_column("topic", field_class="linked", target="linked.task_info", internal_name="topic"),
        make_column("prompt", field_class="linked", target="model_input.prompt"),
        make_column("answer", target="shared.human_response"),
        make_column("label", target="shared.label_value"),
        make_column("why", target="shared.reason", missing_codes=("NA",), note="invented note"),
        make_column("secs", target="shared.timing_value", missing_codes=("NA",)),
        make_column("region", field_class="research_only"),
        make_column("severity", field_class="linked", target="linked.extra", internal_name="severity"),
        make_column("reviewer_note", field_class="linked", target="linked.extra", internal_name="reviewer_note"),
        make_column("dropme", field_class="dropped"),
    )
    events = (
        make_column("worker", target="shared.worker_id"),
        make_column("item", target="shared.task_id"),
        make_column("labels", target="shared.label_value"),
        make_column("comment", target="shared.reason", missing_codes=("null",), note="invented note"),
        make_column("weight", field_class="linked", target="linked.extra", internal_name="weight"),
    )
    model = (
        make_column("model", field_class="linked", target="model_eval.model_id"),
        make_column("item", field_class="linked", target="model_eval.task_id"),
        make_column("score", field_class="linked", target="model_eval.score"),
        make_column("annotator", field_class="linked", target="model_eval.corresponding_annotator_ref"),
        make_column("c_task", field_class="linked", target="model_expl.task_comment"),
        make_column("c_resp", field_class="linked", target="model_expl.response_a"),
    )
    return StudyMapping(
        DATASET_ID,
        {
            "main": GroupMapping("main", main),
            "events": GroupMapping("events", events),
            "model_evaluation": GroupMapping("model_evaluation", model),
        },
        {"extra": LinkedTableSpec("extra", "record"), "task_info": LinkedTableSpec("task_info", "task")},
    )


def flat_files() -> list[FileSpec]:
    return [
        FileSpec("data/ratings.csv", "main", RATINGS_CSV),
        FileSpec("data/events.jsonl", "events", EVENTS_JSONL, "jsonl", None),
        FileSpec("data/models.csv", "model_evaluation", MODEL_CSV),
    ]


def build_flat_env(root: Path) -> Env:
    """Write the raw files under ``root`` and return the loader environment (no output yet)."""
    return build_env(root, dataset_id=DATASET_ID, mapping=flat_mapping(), files=flat_files())
