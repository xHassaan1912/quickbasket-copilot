# Spec: Ticket triage (structured output)

- Feature: Bonus 1 Ticket triage
- Status: Checked
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
Support messages arrive in English, Urdu, and Roman Urdu with varying urgency—from routine product questions to dangerous electrical faults or public complaints. This bonus feature classifies any single customer message into a fixed structured triage object using AI structured output followed by deterministic plain-Python safety, legal, order-ID, and summary rules so urgent escalations are never missed.

## 2. User stories
- As a support dispatcher, I want to run a single terminal command on any customer message and get its category, priority, language, normalized order ID, one-line summary, and whether a human is needed, so that messages route to the right person immediately.
- As a safety lead, I want deterministic code rules to enforce `urgent` priority and human escalation whenever whole-word safety keywords appear, and at least `high` priority plus human escalation for legal or public-complaint words, so that AI misclassification can never downgrade a dangerous or sensitive issue.
- As a QA lead, I want triage category accuracy measured across all 12 support evaluation cases so we can confirm at least 9/12 accuracy.

## 3. Rules
- **R19:** Triaging a single customer message always returns a structured result with exactly 6 fields:
  - `category`: one of `order_status`, `refund`, `delivery_problem`, `product_question`, `complaint`, `other`
  - `priority`: one of `low`, `normal`, `high`, `urgent`
  - `language`: one of `english`, `urdu`, `roman_urdu`, `mixed`
  - `order_id`: normalized `QB-XXXX` or none (default none)
  - `summary`: a single-line summary
  - `needs_human`: true or false
  A dedicated terminal command accepts one message and prints its triage result.
- **R20:** `order_id` is always normalized to `QB-1001` format or none. If the AI omits or returns an invalid `order_id` while the customer message contains a valid QuickBasket order ID (in any accepted format such as `QB 1017`, `qb1005`, `#qb-1009`), plain-Python rules extract and normalize it from the message text.
- **R21:** Whole-word safety keywords (case-insensitive) force `priority = "urgent"` and `needs_human = True`: `fire`, `smoke`, `spark`, `sparks`, `shock`, `burn`, `burnt`, `poison`, `poisoning`, `vomit`, `vomiting`, `sick`, `hospital`, `aag`, `dhuan`, `dhuaan`, `bimar`, `bimaar`, `ulti`. Partial substrings inside other words (such as `"shocked"` or `"burning"`) must NOT trigger R21.
- **R22:** Legal or public-complaint keywords/phrases (case-insensitive, whole-word/phrase boundaries) force `priority` to at least `"high"` (never downgrading `"urgent"`) and `needs_human = True`: `lawyer`, `wakeel`, `court`, `police`, `legal`, `viral`, `social media`, `facebook`, `tiktok`.
- **R23:** `summary` is always a single line of at most 120 characters (newlines collapsed to spaces and longer summaries truncated to 120 characters).
- **G11 (triage eval bonus):** When ticket triage is built, the evaluation suite also scores triage category accuracy across all 12 cases (`E01`–`E12`, right when `triage.category` is in `categories`; target at least 9/12).

## 4. Acceptance criteria
- **R19-a (structured schema & single model call):** Given a customer message `"Do you have basmati rice?"` and a fake model scripted to return a structured triage (`category="product_question"`, `priority="low"`, `language="english"`, `order_id=None`, `summary="Asking about basmati rice"`, `needs_human=False`), when triaging the message, then the model is called exactly once with structured output and the returned triage has all 6 fields with valid values.
- **R20-a (order ID normalization & fallback extraction):** Given a model triage with `order_id=None` for customer message `"Mera order QB 1017 abhi tak nahi aaya"`, when priority rules run, then `order_id` becomes `"QB-1017"`. Given a model triage with `order_id="#qb1005"`, it normalizes to `"QB-1005"`. Given a message with no order ID and invalid `order_id="ABC-12"`, it becomes `None`.
- **R21-a (whole-word safety escalation):** Given a model triage with `priority="normal"` and `needs_human=False` for `"The kettle gave a shock and there was smoke"`, when priority rules run, then the returned triage has `priority="urgent"` and `needs_human=True` (and the original triage object is not mutated). Same for Roman Urdu safety words like `"Kettle se aag aur dhuan nikla"`.
- **R21-b (substring non-match `"shocked"`):** Given a model triage with `priority="normal"` and `needs_human=False` for `"I am shocked by the delivery delay"`, when priority rules run, then `"shocked"` does NOT trigger R21, so `priority` remains `"normal"` and `needs_human` remains `False`.
- **R22-a (legal/public escalation without downgrading urgent):** Given `"I will post about you on social media if order QB-1013 is not fixed today"` with model `priority="low"` and `needs_human=False`, when priority rules run, then `priority` upgrades to `"high"`, `needs_human` becomes `True`, and `order_id` is `"QB-1013"`. Given a message with both `"smoke"` and `"police"`, `priority` stays `"urgent"` (never downgraded to `"high"`).
- **R23-a (summary 120-character limit & single line):** Given a 120-character single-line summary, it stays 120 characters; given a 121-character or multi-line summary (`"Line 1\n" + "x" * 130`), it collapses to one line with length `<= 120`.
- **R19-b (CLI triage & eval scoring):** Given the terminal `triage` command invoked with a customer message and a fake model, it prints the triage fields cleanly; given the evaluation runner testing `E01` with a fake model returning `category="order_status"`, triage scoring marks it `PASS`.

## 5. Edge cases
- **Mixed-case and punctuation next to safety words:** `"SMOKE!"`, `"(fire)"`, and `"Vomit."` match whole-word boundaries and trigger R21.
- **Invalid category or priority from model:** Schema constraints reject values outside the 6 categories, 4 priorities, and 4 languages.
- **Original triage immutability:** `apply_priority_rules` returns a brand-new triage object and never mutates the input object in place.
- **Multiple order IDs in one message:** If the AI omitted `order_id`, fallback extraction picks the first valid normalized `QB-XXXX` in the message.

## 6. Not included
- Automatic insertion of triaged messages into the store's ticket list (triage is read-only classification)
- Frontend UI integration for triage
- Real-time WhatsApp or email webhook ingestion

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Should `"shocked"` trigger the `"shock"` safety rule? | No. Safety words match whole words only, so `"shocked"` does not trigger R21. |
| If a message triggers both R21 (safety) and R22 (legal/social media), what priority wins? | `urgent`, because R22 guarantees priority is at least `high` and never downgrades `urgent`. |

## 8. Change log
- v1 (2026-12-21): first version covering Bonus 1 Ticket triage (R19 to R23)
