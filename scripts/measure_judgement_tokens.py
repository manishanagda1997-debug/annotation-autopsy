"""Measure the real token count of the largest valid Judgement with the configured model's own tokeniser.

The provider reports the input tokens of a request, and the same text costs the same tokens as output. The script sends
two requests per configuration: a baseline with the user text ``x`` and a measurement whose user text is the largest valid
Judgement (``engine.prompt.largest_valid_judgement``, full JSON). The difference is the token count of that JSON. Each
request asks for at most 16 output tokens. Without ``--live`` it only prints the character count, the Stage 4 conservative
estimate and the maximum cost, and sends nothing.

The run ID starts with ``measure-``, so the spend counts towards the project cap and not towards the Stage 9 engine
allocation. Prints counts and costs only. The key is read only from the environment variable that ``providers.json`` names.

``--mode generate`` measures generated output instead: one request with the configuration's own settings (output limit,
reasoning, temperature, ``num_ctx``) and the Judgement schema asks the model to return the largest valid Judgement
unchanged. It reports the provider's output and reasoning token counts, the finish reason, whether the answer is a complete
valid Judgement and whether it equals the fixture.

Exit codes: 0 done; 2 invalid arguments; 3 refused (no key, no price record, budget refused); 4 a request failed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from annotation_autopsy.engine.config import ENGINE_PRICES_PATH, load_configurations  # noqa: E402
from annotation_autopsy.engine.judge import CUT_OFF_REASONS, settings_for  # noqa: E402
from annotation_autopsy.engine.prompt import Judgement, judgement_schema, largest_valid_judgement  # noqa: E402
from annotation_autopsy.model_answers.budget import AttemptKey, BudgetError, Ledger, bucket_for_attempt, estimate_tokens, max_cost  # noqa: E402
from annotation_autopsy.model_answers.config import PriceRecord, Settings  # noqa: E402
from annotation_autopsy.model_answers.gates import LEDGER_PATH  # noqa: E402
from annotation_autopsy.model_answers.providers.attempt import run_attempt, settled_cost  # noqa: E402
from annotation_autopsy.model_answers.providers.base import STRUCTURED_MODE, CallSpec  # noqa: E402
from annotation_autopsy.model_answers.providers.registry import default_registry  # noqa: E402

SYSTEM = "Reply with the JSON object {\"ok\": \"ok\"} and nothing else."
SCHEMA = {"type": "object", "properties": {"ok": {"type": "string"}}, "required": ["ok"], "additionalProperties": False}
OUTPUT_TOKENS = 16
GENERATE_SYSTEM = "You copy JSON exactly. Your answer is the given JSON object, unchanged."


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="measure_judgement_tokens.py", allow_abbrev=False)
    parser.add_argument("--configuration", required=True, choices=["external", "local"])
    parser.add_argument("--mode", choices=["input", "generate"], default="input")
    parser.add_argument("--live", action="store_true", help="send the requests (the external ones are billed)")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    configuration = load_configurations(REPO_ROOT).get(args.configuration)
    text = json.dumps(largest_valid_judgement(), ensure_ascii=False)
    prices = [PriceRecord.model_validate(p) for p in json.loads((REPO_ROOT / ENGINE_PRICES_PATH).read_text(encoding="utf-8"))["prices"]]
    found = [p for p in prices if p.provider == configuration.provider and p.model_id == configuration.model_id]
    if len(found) != 1:
        print("REFUSED exactly one price record is needed", file=sys.stderr)
        return 3
    price = found[0]
    settings = Settings(temperature=configuration.temperature, max_output_tokens=OUTPUT_TOKENS, structured_output_mode=STRUCTURED_MODE,
                        reasoning_setting="none" if configuration.provider == "openai" else configuration.reasoning_setting,
                        connect_timeout_s=20.0, read_timeout_s=180.0, max_attempts=1, num_ctx=configuration.num_ctx)
    if args.mode == "generate":
        settings = settings_for(configuration).model_copy(update={"read_timeout_s": 900.0, "max_attempts": 1})
        user = f"Return exactly this JSON object as your answer, unchanged, character for character:\n{text}"
        calls = [CallSpec("engine_token_measure", configuration.model_id, GENERATE_SYSTEM, user, judgement_schema(), settings)]
    else:
        calls = [CallSpec("engine_token_measure", configuration.model_id, SYSTEM, user, SCHEMA, settings) for user in ("x", text)]
    costs = [max_cost(estimate_tokens("\n".join((c.system, c.user, json.dumps(c.schema)))), c.settings.max_output_tokens, price)
             for c in calls]
    print(f"largest valid Judgement: {len(text)} characters, Stage 4 conservative estimate {estimate_tokens(text)} tokens, "
          f"maximum cost of the requests {sum(costs):.6f} USD")
    if not args.live:
        return 0
    provider = default_registry().get(configuration.provider)
    key = ""
    if not getattr(provider, "local", False):
        variable = {e["provider"]: e["key_env"] for e in
                    json.loads((REPO_ROOT / "data/model_answers/providers.json").read_text(encoding="utf-8"))["providers"]}[configuration.provider]
        key = os.environ.get(variable, "")
        if not key.strip():
            print(f"REFUSED environment variable {variable} is not set", file=sys.stderr)
            return 3
    from model_transport import send  # noqa: PLC0415 - network only for a live run
    ledger = Ledger(REPO_ROOT / LEDGER_PATH)
    run_id = f"measure-judgement-{args.mode}-{args.configuration}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    counts = []
    for index, (call, cost) in enumerate(zip(calls, costs), start=1):
        attempt_key = AttemptKey(run_id, f"measure-{index}", 1)
        try:
            ledger.reserve(bucket_for_attempt(1), attempt_key, configuration.provider, cost)
        except BudgetError as error:
            print(f"REFUSED budget: {error}", file=sys.stderr)
            return 3
        result = run_attempt(provider, send, call, key)
        if result.request_sent:
            ledger.record_actual(attempt_key, settled_cost(result, price, cost))
        else:
            ledger.record_unsent_failure(attempt_key)
        if args.mode == "generate":
            answer = result.answer_text or ""
            try:
                valid = Judgement.model_validate_json(answer, strict=True) is not None
            except ValueError:
                valid = False
            same = valid and json.loads(answer) == json.loads(text)
            print(f"{configuration.model_id}: output tokens {result.usage.output_tokens}, of which reasoning "
                  f"{result.usage.reasoning_tokens}, limit {configuration.max_output_tokens}; finish reason {result.finish_reason}, "
                  f"cut off {result.finish_reason in CUT_OFF_REASONS}; complete valid Judgement {valid}; equals the fixture {same}; "
                  f"input tokens {result.usage.input_tokens}; error {result.error_class.value if result.error_class else None}; "
                  f"run {run_id}")
            return 0 if result.usage.output_tokens is not None else 4
        if result.usage.input_tokens is None:
            print(f"FAILED request {index}: no input token count ({result.error_class.value if result.error_class else 'no usage'})",
                  file=sys.stderr)
            return 4
        counts.append(result.usage.input_tokens)
    print(f"{configuration.model_id}: baseline {counts[0]} input tokens, with the Judgement {counts[1]}, "
          f"so the largest valid Judgement is about {counts[1] - counts[0]} tokens (limit {configuration.max_output_tokens}); "
          f"run {run_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
