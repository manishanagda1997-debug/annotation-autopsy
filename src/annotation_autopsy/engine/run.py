"""One engine run over a whole input (Requirements 1, 6.5, 8 and 12): mode checks, inputs, candidates, budget gate,
judgement per case, the final-record invariant, dossiers and the Run_Record."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from annotation_autopsy.engine.candidates import FIELD_MAPPING_PATH, build_candidates, mapping_rules
from annotation_autopsy.engine.config import CONFIGURATIONS_PATH, GitState, parse_configurations
from annotation_autopsy.engine.dossier import CaseOutcome, build_dossier, dossier_bytes
from annotation_autopsy.engine.fixed_checks import assert_final_pair
from annotation_autopsy.engine.guideline import load_guideline, load_manifest
from annotation_autopsy.engine.inputs import InvestigationInput, case_inputs
from annotation_autopsy.engine.judge import (
    DEV_SPEND_CAP_USD, EngineContext, RunStopped, cache_key, cache_validity, call_for, context_problem, gate_problem, judge_case, maximum_spend,
)
from annotation_autopsy.engine.modes import Mode, RunPaths, check_paths, create_run_folders, open_checked_input, run_id, split_row
from annotation_autopsy.engine.precheck import guideline_found, prechecks
from annotation_autopsy.engine.prompt import user_text
from annotation_autopsy.engine.records import CaseRecord, RunRecord, write_new
from annotation_autopsy.engine.relations import load_relations
from annotation_autopsy.model_answers.budget import Ledger
from annotation_autopsy.model_answers.config import PriceRecord
from annotation_autopsy.model_answers.providers.base import Provider, Transport

CODE_VERSION = "engine-0.1"


@dataclass
class RunDeps:
    git: GitState
    provider: Provider
    transport: Transport
    api_key: str
    ledger: Ledger
    price: PriceRecord
    read: Callable[[Path], bytes] = lambda p: p.read_bytes()
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)
    commit: str | None = None
    app_items: list[InvestigationInput] | None = None
    price_sha256: str = ""  # SHA-256 of the engine price file the budget used


def completed_run_exists(configuration: str) -> Callable[[Path], bool]:
    def check(record_folder: Path) -> bool:
        for path in sorted(record_folder.glob("*/run_record.json")) if record_folder.is_dir() else []:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("complete") and data.get("configuration") == configuration:
                return True
        return False
    return check


def run_engine(mode: Mode, root: Path, paths: RunPaths, configuration_name: str, deps: RunDeps, out: Callable[[str], None]) -> RunRecord:
    root = root.resolve()
    config_raw = deps.read(root / CONFIGURATIONS_PATH)
    check_paths(mode, root, paths, deps.git, config_raw, completed_run_exists(configuration_name))
    configs = parse_configurations(config_raw)
    configuration = configs.get(configuration_name)
    manifest = load_manifest(root)
    guideline = load_guideline(root, manifest, "1.0")
    relations = load_relations(root, guideline)
    mapping = mapping_rules((root / FIELD_MAPPING_PATH).read_text(encoding="utf-8"))
    if mode is Mode.APP_IMPORT:
        items, input_sha = list(deps.app_items or []), hashlib.sha256(b"app_import").hexdigest()
    else:
        data = open_checked_input(mode, root, paths, deps.read)
        input_sha = hashlib.sha256(data).hexdigest()
        _, seal_date = split_row(root, mode.value, deps.read)
        items = case_inputs(paths.input, reviewed_at=f"{seal_date}T00:00:00Z")
    rid = run_id(mode, configuration_name, configs.sha256, deps.now())
    ctx = EngineContext(configuration_name, configuration, configs.sha256, deps.provider, deps.transport, deps.api_key, deps.ledger,
                        deps.price, rid, paths.cache, paths.record / rid / "calls", guideline, relations, now=deps.now,
                        spend_cap_usd=DEV_SPEND_CAP_USD if mode is Mode.DEV else None)
    plans = []
    for item in items:
        found = guideline_found(item.requested_guideline_version, manifest)
        callable_case = found and item.reviewer.availability == "available" and item.qc_reason is not None
        candidates = build_candidates(item.disputed_field, item.qc_reason or "", item.bot_response, guideline, relations, mapping,
                                      configuration.bm25_top_k) if callable_case else []
        plans.append((item, found, callable_case, [c.clause_id for c in candidates]))
    per_case, users = [], []
    for item, _found, callable_case, ids in plans:
        if callable_case:
            user = user_text(item.judgement_view(), ids, guideline)
            users.append((user, ids))
            call = call_for(ctx, user)
            per_case.append((call, cache_validity(ctx, cache_key(ctx, call))))
    too_big = context_problem(configuration, users, guideline)
    if too_big:
        raise RunStopped(too_big)
    problem = gate_problem(deps.ledger, maximum_spend(configuration, deps.price, per_case))
    if problem:
        raise RunStopped(problem)
    output_folder, record_folder = create_run_folders(paths, rid)
    run = RunRecord(rid, mode.value, configuration_name, configs.sha256, deps.commit, input_sha, [i.case_key for i, *_ in plans],
                    price_sha256=deps.price_sha256)
    generated_at = deps.now().strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        for item, found, callable_case, ids in plans:
            rec = CaseRecord(item.case_key, "judgement", "", "", [], 0, [], False, False,
                             missing_cited_rules=list(prechecks(item.qc_reason or "", guideline).missing_cited_rules))
            if not found:
                outcome = CaseOutcome("guideline_not_found", "insufficient_evidence", "no_rule_decides", None,
                                      guideline_status="version_not_found" if item.requested_guideline_version else "not_provided")
            elif not callable_case:
                outcome = CaseOutcome("reviewer_record_unavailable", "insufficient_evidence", "no_rule_decides", None)
            else:
                checked = judge_case(ctx, item, ids, rec)
                if checked is None:
                    failed = tuple(dict.fromkeys(f for attempt in rec.failed_checks for f in attempt))
                    outcome = CaseOutcome("engine_failure", "insufficient_evidence", "no_rule_decides", None, failed,
                                          tuple(rec.missing_cited_rules))
                else:
                    outcome = CaseOutcome("override" if checked.fixed_basis else "judgement", checked.outcome or "",
                                          checked.outcome_basis or "", checked, (), tuple(rec.missing_cited_rules))
                    rec.deciding_clauses = list(checked.deciding_clauses)
                    rec.fixed_basis, rec.model_values = checked.fixed_basis, checked.model_values
                    if checked.judgement is not None:
                        jj = checked.judgement
                        rec.cited_rules = list(dict.fromkeys([*jj.deciding_rules, *jj.other_relevant_rules]))
                        rec.quotes = [{"rule": q.rule, "text": q.text} for q in jj.rule_quotes]
            rec.path, rec.outcome, rec.outcome_basis = outcome.path, outcome.outcome, outcome.outcome_basis
            rec.engine_failure = outcome.path == "engine_failure"
            assert_final_pair(rec.outcome, rec.outcome_basis)  # every path, immediately before the record is written
            dossier = build_dossier(outcome, item, guideline, relations, rid, generated_at, CODE_VERSION, configs.sha256)
            safe = item.case_key.replace("/", "_")
            write_new(record_folder / "cases" / f"{safe}.json", rec.to_json())
            (output_folder / f"{safe}.dossier.json").write_bytes(dossier_bytes(dossier))
            run.add(rec)
        run.complete = mode is not Mode.APP_IMPORT
    except RunStopped as stop:
        run.stopped_reason = str(stop)
    write_new(record_folder / "run_record.json", run.to_json())
    out(f"{rid}: {len(plans)} cases, outcomes {dict(sorted(run.outcome_counts.items()))}, Engine_Failures {run.engine_failures}, "
        f"calls {run.calls}, cache hits {run.cache_hits}, cost {run.cost_usd:.6f} USD" + (f"; stopped: {run.stopped_reason}" if run.stopped_reason else ""))
    return run
