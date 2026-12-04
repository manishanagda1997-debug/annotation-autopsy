# Annotation Autopsy

Annotation Autopsy is a local investigation app for teams that run data-annotation quality control. When a QC reviewer rejects an annotator's answer, the dispute is often settled by opinion. This app checks the decision against the written guideline and shows the relevant rules and text, so a person can review the evidence and make a fair decision. It also shows work-pattern evidence that can come from heavy AI or automation use, for a human to check. It holds two tools, and a company can use either one on its own or both together:

- **Annotation Autopsy** investigates a disputed QC decision. The engine reads the conversation, the annotation, the QC reviewer's reason and a written guideline, and returns one of four outcomes with the guideline clauses and the exact text spans that support it. The dossier also shows peer, expert and timing context where it is available. A person then records the decision: uphold, overturn, more information needed or refer for second review.
- **AI and Behaviour Watch** helps reviewers examine work-pattern flags and activity observations. Each flag shows its evidence, what the signal supports and what it cannot establish. Reviewers can record an outcome and, where eligible, give feedback on an evidence item. Activity observations remain separate from pattern flags. Feedback appears on a separate Rule Review page and never changes a rule automatically.

Neither tool decides anything about a person. Every engine outcome and every watch flag is a starting point for a human decision.

## Demo

Demo video (under 3 minutes): https://youtu.be/Swmr8DjfClg

## Quick start

Requirements: Python 3.13 and the pinned packages in `requirements.txt` (exact versions; `requirements-lock.txt` holds the full lock).

Windows PowerShell:

```
git clone https://github.com/manishanagda1997-debug/annotation-autopsy.git
cd annotation-autopsy
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python scripts/run_app.py --demo
```

macOS or Linux:

```
git clone https://github.com/manishanagda1997-debug/annotation-autopsy.git
cd annotation-autopsy
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/run_app.py --demo
```

Then open `http://127.0.0.1:5000`. No login is needed.

- The app binds to `127.0.0.1` only and makes no outbound connection.
- `--demo` uses a constructed demonstration bundle, a temporary decisions folder and a temporary protected store for demo outcomes and feedback, so nothing in the repository is written.
- Try **Annotation Autopsy → Import → Select a submission → read the dossier → Record a human decision**, then **AI and Behaviour Watch → Watch report → open a flag → record "Concern not supported" with feedback → Feedback and Rule Review**.
- The Engine dev results page reads the committed scores in `results/engine/dev_metrics.json` and checks them against the run records, which stay outside the repository. To show it on a machine that holds them, set `AA_ENGINE_DEV_RECORD_FOLDER` and `AA_ENGINE_DEV_OUTPUT_FOLDER` before starting the app; without them the page stays in its pending state.

## The four investigation outcomes

| Outcome | Meaning |
|---|---|
| `supported` | An applicable rule shows the recorded answer is wrong in the way the QC reason says. |
| `contradicted` | An applicable rule shows the recorded answer is correct on the point the QC reason raises. |
| `conflicting_or_ambiguous` | Two applicable rules give opposite answers, or a rule is too vague to decide the point. |
| `insufficient_evidence` | No applicable rule decides the point the QC reason raises. |

The definitions are frozen in `benchmark/protocol.md`, section 4.

## How the project is built

The work runs in stages, each with its own specification under `.kiro/specs/`, its own tests and its own committed records.

| Stage | What it produces |
|---|---|
| Data foundation | The DICES-350 safety-rating data, validated and split, with the demonstration safety guideline v1.0 and its field mapping. |
| Study datasets | Further public annotation datasets (PrivacyAlign, JudgmentBench, CrowdSpeech, GoEmotions, Measuring Hate Speech, Summarize from Feedback, HelpSteer3 and MobileJudgeBench) collected under pinned revisions, licence checks and SHA-256 verification, each with a published validation summary (see `NOTICE`). |
| Model answers | Five AI models answer the same questions human annotators answered; every answer and token count is recorded. |
| Pattern analysis | Fourteen activity patterns tested on simulated workers and five real datasets, including checks against other simulated patterns and honest controls, plus a fairness check. |
| Watch report | Keyed, salted references for simulated annotators, coverage records per dataset and the flags shown in the app. |
| Investigation app | Import, select, dossier and human decision, with accessibility and journey tests. |
| Dev benchmark | 20 sealed development cases, blind-labelled by an annotator. |
| Rubric evaluation | One human annotator and four models on the same 24 controlled rubric items. |
| Investigation engine | A frozen engine scored on the dev split; the single held-out run follows once the held-out set is complete. |
| Results in the app | Home page, both tool sections, How it works pages, results pages, constructed timeline, alert cards, outcome form with corrections, feedback and rule review. |
| Live activity recorder | A small Chrome extension and a Live session page that record one's own practice session: the task page hidden, the browser window losing focus, the answer length changing and visits to listed AI services, shown event by event with a person deciding. Specified under `.kiro/specs/live-activity-recorder/`; built and covered by automated tests (the live, extension and watch tests pass), with its wording approved. A first check in Chrome confirms that the extension loads and shows its first-run notice, popup, separate notice for each mode and settings page; the full hands-on Chrome checklist is future work. |

## Evaluation design

The engine is measured on a constructed QC challenge built from DICES-350. `benchmark/protocol.md` is frozen; every later change is recorded at its end with its date and reason.

- **Two splits.** 20 dev cases and 40 held-out cases, five and ten per outcome. Every conversation appears in at most one case, and the 350 conversations are split into a dev reserve and a held-out reserve before any family plan exists (`benchmark/conversation_reserves.json`).
- **Blind second labelling.** Dev cases are labelled blind by an annotator who never sees the plan, the candidate lists, the author files or the gold key before the lock. Held-out cases follow the same process. Agreement is reported as author–annotator agreement, never as independent expert validation.
- **Commitment before labelling.** Each labelling round publishes a commitment record (hashes of the author files, case input and blank sheet) before the sheet goes to the labeller, and the pushed record is checked with Git before the answers are locked.
- **Sealing.** A split is sealed only when every disagreement is settled; the SHA-256 of its case input and gold key are recorded in `benchmark/split_hashes.md`.
- **Held-out protection.** The held-out material stays outside the repository until it is sealed. The engine is frozen with the Git tag `engine-v1` before the single held-out run.

### Engine configurations

Two engine configurations are frozen in `data/engine/configurations.json`: an external model and a local model run through Ollama. The local configuration runs at 100% CPU on the available machine, with no GPU. In two dev attempts, 31 of 35 and then 21 of 21 model calls reached the frozen 180-second timeout, and both runs were stopped. Under the dated amendment of 2026-12-04 in `benchmark/protocol.md`, the scored evaluation uses the external configuration only. The local configuration stays defined and frozen, the stopped runs are kept unchanged as diagnostic evidence, and no score is reported for it. This says nothing about the accuracy of the local model; it only records that the local configuration was not feasible on this hardware.

### Dev split agreement

The dev split is labelled blind by an annotator in three rounds before it is sealed. Outcome agreement with the author is 14 of 20 in round 1 (kappa 0.60), 19 of 20 in round 2 (kappa 0.93) and 20 of 20 in round 3 (kappa 1.00). Round 1 is the first-sight figure; rounds 2 and 3 relabel every case after the cases changed, and the same annotator labels them. The annotator works only from the blank answer sheet and the guideline, is not shown the expected outcomes and does not view this repository. For the record, the round 1 agreement report, which lists the expected outcome of every case, was committed to this public repository before round 2. One case is replaced after round 1, and one after round 2 under the dated amendment of 2026-12-04 in `benchmark/protocol.md`. Each adjudication decision is recorded in `benchmark/dev/adjudication_entries.r<N>.jsonl`.

## Results

### Engine, dev split (20 sealed cases, external configuration)

| Measure | Result |
|---|---|
| Macro-F1 (95% interval) | 0.5747 (0.3447 to 0.7589) |
| Correct outcome | 11 of 20 |
| No engine answer (declined, counted as errors) | 3 of 20 |
| Fabricated citations | 0 |
| Rule-reference validity (cited rules that exist in the guideline) | 1.0 |
| Quote fidelity (quotes that match the guideline text exactly) | 1.0 |
| Expected-rule recall | 0.8235 |

Per outcome, recall is 0.8 for `supported`, 0.6 for `contradicted`, 0.6 for `insufficient_evidence` and 0.2 for `conflicting_or_ambiguous`, the weakest class. Full figures are in `results/engine/dev_metrics.json` and on the Engine dev results page. Of the 20 cases, the engine gives the correct outcome in 11, a different outcome in 6, and no answer in 3. In those 3 cases the engine declines to answer rather than give a judgement it cannot check; "3 of 20" is not a score, and the scorer counts each of these cases as an error for its expected outcome, so the macro-F1 already includes them.

### Engine, held-out split

The held-out set was not completed within the hackathon time: 25 of the planned 40 cases are written and kept outside the repository under the protocol's held-out protection. No held-out run is made and no held-out score is reported. It continues after the hackathon under the same frozen protocol.

### Other results

Each has its denominators and intervals in its own report:

- **Pattern analysis** (`results/pattern_analysis/report.md`): on 264 simulated evaluation workers, each of the fourteen detectors fires on 6 of 6 workers of its own pattern and on no worker of any other pattern or honest control. Each detector also fires on every legitimate hard-case worker built to match a pattern (4 of 4 in each hard case), such as a fast expert or a platform time limit: a flag is a reason to look, never a finding. Simulated results are not real-world detection rates.
- **Model answers** (`results/model_answers/report.md`): 1,150 model-case results over 390 cases from four datasets; no figure is combined across datasets, and no result ranks the models.
- **Rubric evaluation** (`results/rubric_eval/report.md`): one annotator and four models on 24 items; the comparison does not detect AI use and says nothing about other workers.
- **Study datasets** (`results/study_datasets_validation/`): one validation summary per dataset, with counts only.

## Privacy and safety

- No worker ID, rater ID or demographic value is shown in the app. Watch references are salted HMAC values; the salt stays outside the repository.
- The activity design records no camera images, screen recordings, clipboard contents, keystroke content, AI prompts or page content. Paste events are character counts only.
- GoEmotions and Measuring Hate Speech text is sent only to the local model, because no documented permission covers sending it to an external provider.
- MobileJudgeBench screenshots are retained unchanged. They are not decoded, rendered, displayed or transmitted. Only `trajectory.json` and `ui_elements.json` are parsed for the sampled trajectories.
- The app interface binds to `127.0.0.1` and makes no outbound connection. Demonstration mode uses constructed data and makes no model calls. The external engine configuration, run from the command line, sends requests to its configured model provider.
- All fixed text in the app comes from a text catalogue. Wording that is not yet approved is never shown; the page shows a pending notice instead.

## Scope and limitations

- This is a demonstration. Watch flags in the app come from a simulated cohort, and the timeline is a constructed example. No live collector is installed and no real worker is monitored.
- The current activity records do not identify which tab, website or application took focus, and they hold no task start and submission timestamps or keystroke timing. AI use on a desktop app or a separate device cannot be observed directly.
- Any live use needs the company's own legal and privacy review, an appropriate lawful basis, prior information for annotators, and defined access and retention controls.
- The dev split holds 20 sealed cases, and its score is reported with its 95% interval. The held-out split (40 cases planned) is not complete at submission, so no held-out score is reported.
- The guideline is a demonstration guideline built from the DICES categories, not a production policy.
- When the held-out set is complete, its cases are second-labelled by a separate AI session, which is not an independent human expert.

## Future work

- Completing the hands-on Chrome checklist for the live activity recorder (`docs/live_recorder_manual_checklist.md`), then taking it from one's own practice session to a company's annotation platform, with notice to annotators and privacy safeguards.
- Carefully limited typing-rhythm records (timing only, never content) and a video-watch-time signal.
- Stronger handling of conflicting and ambiguous cases in the engine.
- Real-world evaluation of Watch with an appropriate lawful basis, prior information for annotators and suitable privacy safeguards.

## Built with Kiro

Every stage is planned as a Kiro spec (`.kiro/specs/<stage>/requirements.md`, `design.md`, `tasks.md`) before any code, and a task is ticked only when its tests pass. A save hook (`.kiro/hooks/fast-tests-on-save.json`, running `scripts/hook_tests.py`) runs the focused tests of the area being edited, and the steering files in `.kiro/steering/` (product, structure, tech) keep the wording and safety rules consistent across stages. The specs define numbered correctness properties, tested as property-based tests with Hypothesis.

## Data and licences

Dataset attributions, licences and the changes made by this project are listed in `NOTICE`. The code is under the Apache License 2.0 (`LICENSE`).

---
**Author**
Manisha Nagda
