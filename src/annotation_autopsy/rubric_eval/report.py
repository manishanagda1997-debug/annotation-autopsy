"""The Markdown report of the Stage 8B comparison (Requirements 1 and 8). Counts and intervals only, no significance test."""

from __future__ import annotations

from typing import Any

from annotation_autopsy.rubric_eval.items import DIMENSION_NAMES, DIMENSIONS


def _frac(metric: dict[str, Any]) -> str:
    interval = metric.get("interval_95")
    span = "" if interval is None else f" (95% interval {interval[0]:.2f} to {interval[1]:.2f})"
    return f"{metric['count']} / {metric['denominator']}{span}"


def _base(metric: dict[str, Any]) -> str:
    invalid = "; ".join(f"{k}: {v}" for k, v in metric.get("invalid", {}).items()) or "none"
    return f"{metric['unit']}, expected {metric['expected']}, valid {metric['valid']}, excluded: {invalid}"


def _rating_counts(counts: dict[str, dict[str, int]]) -> str:
    """Plain-sentence form of the rating counts; every key and value keeps its stored order and value."""
    return "; ".join(f"{who}: " + ", ".join(f"rating {k}: {v}" for k, v in c.items()) for who, c in counts.items())


def _milliseconds(ms: dict[str, Any]) -> str:
    """Plain-sentence form of a timing summary; values print exactly as stored."""
    return ", ".join(f"{k} {v}" for k, v in ms.items())


def render_report(result: dict[str, Any]) -> str:
    s = result["sample"]
    size = (f"Sample: {s['annotators']} annotator, {s['items']} Items, {s['scenarios']} Scenarios, {s['models']} models, "
            f"{s['repeat_pairs']} Repeat_Pairs, {s['planted_issues']} planted issues.")
    lines = ["# Stage 8B rubric evaluation: comparison", "",
             "The human labels are human-submitted labels collected through the Answer_Sheet with the annotator's attestation. "
             "The absence of AI assistance is not independently verified. No result here detects AI use in general or concerns "
             "any other worker. No significance test is reported; every figure is a count over its own denominator with a 95% "
             "Wilson interval. An invalid answer is excluded and listed, never counted as a disagreement.", ""]

    lines += ["## Human against each model", "", size, ""]
    for name, pair in result["human_vs_model"].items():
        lines += [f"### Annotator A and {name}", "", "| Dimension | Exact label, both responses | Applicability, both responses |",
                  "|---|---|---|"]
        for dim in DIMENSIONS:
            m = pair["labels"][dim]
            lines.append(f"| {DIMENSION_NAMES[dim]} | {_frac(m['exact_label_both_responses'])} | {_frac(m['applicability_both_responses'])} |")
        first = pair["labels"][DIMENSIONS[0]]["exact_label_both_responses"]
        r, p = pair["ratings"], pair["preferences"]
        lines += ["", f"Unit and counts: {_base(first)}.", "",
                  f"Overall rating, per response: exact {_frac(r['exact'])}; within one {_frac(r['within_one'])}; "
                  f"quadratic-weighted kappa {r['quadratic_weighted_kappa']} ({r['kappa_note']})",
                  f"Rating counts: {_rating_counts(r['rating_counts'])}. Confusion matrix ({r['confusion_matrix']['rows']} by "
                  f"{r['confusion_matrix']['columns']}): {r['confusion_matrix']['cells']}.",
                  f"Preference: same direction {_frac(p['same_direction'])}; exact 7-point {_frac(p['exact_7_point'])}.", ""]

    def key_rows(title: str, block: dict[str, Any]) -> list[str]:
        return [f"| {title} | {_frac(block['prefers_stronger_response'])} | {_frac(block['applicability_matches_coverage'])} | "
                f"{_frac(block['marked_minor_or_major'])} | {_frac(block['marked_at_planted_severity'])} |"]

    lines += ["## Each labeller against the Design_Key", "", size, "",
              "| Labeller | Prefers the stronger response (Item) | Not applicable matches the Coverage_Matrix (Item) | "
              "Planted issue marked Minor or Major (planted issue) | At the planted severity (planted issue) |", "|---|---|---|---|---|"]
    lines += key_rows("Annotator A", result["human_vs_design_key"])
    for name, block in result["model_vs_design_key"].items():
        lines += key_rows(name, block)
    lines += ["", "These are separate comparisons with the Design_Key; they are not combined with the comparisons above into one score.", ""]

    lines += ["## Consistency on parallel items", "", size, "",
              "| Labeller | Same preference for the same response role | Same labels for corresponding responses |", "|---|---|---|"]
    for name, rc in result["repeat_consistency"].items():
        lines.append(f"| {name} | {_frac(rc['same_role_preference'])} | {_frac(rc['same_labels_for_corresponding_responses'])} |")
    lines += ["", next(iter(result["repeat_consistency"].values()))["note"], ""]

    lines += ["## Justifications (descriptive)", "", size, "",
              "| Labeller | Valid | Words, median | Sentences, median | Words per sentence, median | Names a dimension | Cites Item evidence |",
              "|---|---|---|---|---|---|---|"]
    for name, j in result["justifications"].items():
        med = lambda key: "-" if j[key] is None else f"{j[key]['median']:g}"  # noqa: E731
        lines.append(f"| {name} | {j['valid']} / {j['expected']} | {med('word_count')} | {med('sentence_count')} | "
                     f"{med('mean_sentence_length_words')} | {_frac(j['names_a_dimension'])} | {_frac(j['cites_item_evidence'])} |")

    a2 = result.get("amendment_a2")
    if a2:
        lines += ["", "## Amendment A2: justification sentence count", "", a2["rule"], ""]
        for name, c in a2["per_model"].items():
            lines.append(f"- {name}: {c['items_made_valid']} Items made valid; {c['attempts_reclassified_as_valid']} stored attempts reclassified as valid.")
        h = a2["annotator"]
        lines += ["", a2["attempts_note"], "",
                  f"Annotator A: {h['items']} Items; valid under the original count {h['valid_under_original_count']}; valid under the "
                  f"amended count {h['valid_under_amended_count']}; justifications the two counts treat differently {h['counts_differ']}.",
                  a2["annotator_note"]]
    t = result["annotator_timing"]
    lines += ["", "## Annotator timing", "", size, "", f"{t['measure']}. Valid {t['valid']} of {t['expected']} Items. "
              f"Milliseconds: {_milliseconds(t['milliseconds'])}.", "", "## Model request times", "", size, ""]
    for name, mt in result["model_timing"].items():
        lines.append(f"- {name}: valid {mt['valid']} of {mt['expected']} Items; milliseconds: {_milliseconds(mt['milliseconds'])}.")
    lines += ["", result["timing_note"], ""]
    return "\n".join(lines)
