# Plan: Ticket triage (structured output)

- Spec: specs/04-triage/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Implement `TicketTriage` (Pydantic `BaseModel`), `apply_priority_rules(triage, text)` (pure plain Python returning a new `TicketTriage`), and `triage_message(text, model)` (single `model.with_structured_output(TicketTriage)` call followed by `apply_priority_rules`) in `copilot/triage.py` matching `TECH-REQUIREMENTS.md` Section 4 exactly. Add the `triage "message"` subcommand to `copilot/cli.py`, and extend `evals/run_evals.py` to also evaluate triage category accuracy on `evals/cases.jsonl` (without breaking any existing eval functions). Keep all contract files and 72 existing tests intact.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/triage.py` | new | `TicketTriage`, `apply_priority_rules(triage, text)`, and `triage_message(text, model)` (R19–R23) |
| `copilot/cli.py` | changed | Add `triage "message"` subcommand (`python -m copilot.cli triage "message"`) |
| `evals/run_evals.py` | changed | Add `evaluate_triage_case`, run triage scoring on `cases.jsonl` during `run_all_evals`, and show triage score/column in `evals/results.md` |
| `tests/test_triage.py` | new | 8 offline unit tests covering R19–R23, `"shocked"` boundary, CLI `triage`, and triage eval scoring using `FakeChatModel` |

## 3. Data
`TicketTriage` Pydantic schema (exact fields from `TECH-REQUIREMENTS.md` Section 4):
```python
class TicketTriage(BaseModel):
    category: Literal["order_status", "refund", "delivery_problem", "product_question", "complaint", "other"]
    priority: Literal["low", "normal", "high", "urgent"]
    language: Literal["english", "urdu", "roman_urdu", "mixed"]
    order_id: str | None = None
    summary: str
    needs_human: bool
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `TicketTriage` (`copilot/triage.py`) | 6 typed fields | Validated Pydantic model | R19 |
| `apply_priority_rules(triage, text)` (`copilot/triage.py`) | `TicketTriage`, customer `text` | New `TicketTriage` after order ID normalization/fallback, safety urgent escalation, legal high escalation, and 120-char single-line summary | R20, R21, R22, R23 |
| `triage_message(text, model)` (`copilot/triage.py`) | customer `text`, `BaseChatModel` | `TicketTriage` from one `model.with_structured_output(TicketTriage)` call + `apply_priority_rules` | R19–R23, R29 |
| `format_triage(triage)` & `cli triage` (`copilot/cli.py`) | `"message"` CLI arg | Prints structured triage fields cleanly | R19 |
| `evaluate_triage_case(case, model)` (`evals/run_evals.py`) | support case dict, `BaseChatModel` | Triage result dict (`passed = triage.category in case["categories"]`) | G11 |

## 5. Screens
Terminal command:
```text
uv run python -m copilot.cli triage "The kettle gave a shock and there was smoke"
```
Prints:
```text
Ticket Triage:
  category     complaint
  priority     urgent
  language     english
  order_id     None
  needs_human  True
  summary      Customer reports electric shock and smoke from kettle
```

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_R19a_triage_message_calls_structured_output_once_and_validates_schema` | R19-a | `tests/test_triage.py` |
| `test_R20a_apply_priority_rules_normalizes_and_extracts_order_id` | R20-a | `tests/test_triage.py` |
| `test_R21a_safety_words_escalate_to_urgent_and_needs_human_immutably` | R21-a | `tests/test_triage.py` |
| `test_R21b_shocked_is_not_a_whole_safety_word` | R21-b | `tests/test_triage.py` |
| `test_R22a_legal_and_public_words_escalate_to_at_least_high` | R22-a | `tests/test_triage.py` |
| `test_R23a_summary_collapses_newlines_and_caps_at_120_chars` | R23-a | `tests/test_triage.py` |
| `test_R19b_cli_triage_prints_structured_fields` | R19-b (CLI) | `tests/test_triage.py` |
| `test_G11_triage_eval_scoring_and_report` | R19-b, G11 | `tests/test_triage.py` |

## 7. Risks
- **Substring false positives in R21/R22:** Use `\b` word boundaries on every safety and legal keyword (`\bshock\b` matches `"shock"` and `"shock!"`, never `"shocked"`).
- **Mutating input `TicketTriage`:** Use `triage.model_copy(update=...)` inside `apply_priority_rules` so a brand-new `TicketTriage` is always returned.
- **Order ID regex in free text:** Match `(?<![A-Za-z0-9])#?qb[\s-]?\d{4}(?!\d)` so `QB-10001` does not partially match `QB-1000`.
