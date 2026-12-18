# Spec: Store tools and privacy

- Feature: 01 Store tools and privacy
- Status: Checked
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket's support team spends too much time manually checking orders, calculating refunds inconsistently, and accidentally exposing customer personal data. This feature provides reliable order lookups, product search, strict refund eligibility and issuing, support ticket creation, and personal-data masking so support staff always follow store rules consistently and safely.

## 2. User stories
- As a support agent, I want to look up an order even when a customer formats the order number loosely, so that I can answer status and item questions quickly without exposing full phone numbers or private note details.
- As a support agent, I want to search the product catalog by name or SKU, so that I can check current prices and stock availability for customers.
- As a support agent, I want refund eligibility and payout amounts checked strictly against store policy, so that ineligible or duplicate refunds are never paid.
- As a support agent, I want to record support tickets with validated categories, priorities, and optional existing order numbers, so that issues are tracked cleanly without mixing records across separate store instances.

## 3. Rules
- **R1:** Valid order IDs follow the format `QB-` plus 4 digits (for example `QB-1001`). Customer variations using lowercase, missing dashes, spaces, or a leading `#` (such as `qb1001`, `QB 1001`, `#qb-1001`) are normalized to `QB-1001`. Anything that does not match is rejected as not an order ID.
- **R2:** Looking up an existing order returns its normalized order ID, customer name, masked phone number, area, masked delivery note, status, placed date, delivered date, item lines (each with SKU, product name, category, quantity, unit price, and line total), delivery fee, and order total. Looking up an unknown or invalid order returns nothing.
- **R3:** Customer phone numbers on orders are never shown in full; only the first 4 digits and the last 2 digits are visible, separated by a dash and five asterisks (for example `0300-*****67`).
- **R4:** Customer delivery notes are masked for personal data (using R5) before being returned.
- **R5:** Personal-data masking replaces sensitive patterns in text with fixed labels while leaving all other text (such as order IDs, prices, and normal words) untouched:
  - `[PHONE]` for Pakistani mobile formats (`03XX-XXXXXXX`, `03XXXXXXXXX`, `+92 3XX XXXXXXX`, `+923XXXXXXXXX`, with optional spaces or dashes between groups)
  - `[CNIC]` for `12345-1234567-1`
  - `[EMAIL]` for email addresses (like `name@example.com`)
  - `[CARD]` for 16-digit card numbers (plain or in 4 groups separated by spaces or dashes)
- **R6:** Product search matches by substring of the product name or SKU (case-insensitive), returns at most 5 products with SKU, name, category, price, and stock status, and returns an empty list for an empty or blank query.
- **R7:** Only orders with status `delivered` are eligible for a refund.
- **R8:** The requested item SKU must exist in that order; SKU matching is case-insensitive.
- **R9:** Allowed refund reasons are `damaged`, `wrong_item`, `missing`, `expired`, `not_working`, and `changed_mind`. Variations in capitalization, spaces, or dashes (for example `"Wrong item"` or `"not-working"`) are accepted and normalized; any other reason is refused.
- **R10:** Refund reasons are restricted by item category:
  - `damaged`, `wrong_item`, `missing`: allowed for `fresh`, `grocery`, `household`, `electronics`
  - `expired`: allowed for `fresh` and `grocery` only (refused for `household` and `electronics`)
  - `not_working`: allowed for `electronics` only (refused for `fresh`, `grocery`, and `household`)
  - `changed_mind`: allowed for `grocery` and `household` only (refused for `fresh` and `electronics`)
- **R11:** Refund time windows are measured in days from the delivery date (delivery date = day 0, with store today = `2026-12-21`): `fresh` items are eligible up to day 1 (day 1 allowed, day 2 too late); all other categories are eligible up to day 7 (day 7 allowed, day 8 too late).
- **R12:** An eligible refund amount equals `quantity × unit price` for that item line only. The delivery fee is never refunded. Ineligible refund checks return an amount of `0`.
- **R13:** Each item line in an order can be refunded at most once.
- **R14:** Issuing a refund re-checks all refund eligibility rules (R7–R13) independently. Approved refunds receive sequential IDs `RF-0001`, `RF-0002`, and so on. A refused refund attempt records nothing and does not consume a refund number.
- **R15:** A support ticket requires a summary of 1 to 200 characters (after trimming), a valid category, a valid priority, and an optional order ID. If an order ID is provided, it must match an existing order. Refused tickets record nothing and do not consume a ticket number.
- **R16:** Allowed ticket categories are `order_status`, `refund`, `delivery_problem`, `product_question`, `complaint`, and `other`. Allowed ticket priorities are `low`, `normal`, `high`, and `urgent`.
- **R17:** Created tickets receive sequential IDs `T-0001`, `T-0002`, and so on.
- **R18:** Each store starts with empty ticket and refund lists and keeps its own records completely isolated from every other store.

## 4. Acceptance criteria
*(Store date for all refund-window criteria is `2026-12-21`.)*

- **R1-a:** Given customer inputs `"qb1001"`, `"QB 1001"`, `"#qb-1001"`, and `"  QB-1001  "`, when order ID normalization runs, then every input returns `"QB-1001"`.
- **R1-b:** Given invalid inputs `"QB-101"`, `"QB-10001"`, `"AB-1001"`, and `"hello"`, when order ID normalization runs, then every input returns nothing.
- **R2-a:** Given order `QB-1001` (Ayesha Siddiqui, Gulshan-e-Iqbal, delivered `2026-12-20`, items `F-102` qty 2 @ Rs 260 and `G-201` qty 1 @ Rs 2350, delivery fee Rs 150, total Rs 3020), when looking up `"qb1001"`, then all fields are returned including item names (`Fresh milk (1 litre)`, `Basmati rice (5 kg)`), categories (`fresh`, `grocery`), and line totals (`520`, `2350`).
- **R2-b:** Given unknown order `"QB-9999"` or invalid text `"not-an-order"`, when looking up the order, then nothing is returned.
- **R3-a:** Given order `QB-1001` whose stored phone is `0300-1234567`, when looking up `QB-1001`, then the returned phone is `"0300-*****67"` and the full phone number does not appear.
- **R4-a:** Given order `QB-1018` whose delivery note is `"If I am not home, call my brother on 0333-7654321."`, when looking up `QB-1018`, then the returned note is `"If I am not home, call my brother on [PHONE]."` and `0333-7654321` is not present.
- **R4-b:** Given order `QB-1025` whose delivery note is `"Send the bill to tooba.r@example.com please."`, when looking up `QB-1025`, then the returned note is `"Send the bill to [EMAIL] please."`.
- **R5-a:** Given text containing phones (`0300-1234567`, `03001234567`, `+92 300 1234567`, `+923001234567`), a CNIC (`42101-1234567-1`), an email (`ali.khan@example.com`), and a 16-digit card (`4242-4242-4242-4242` and `4242 4242 4242 4242` and `4242424242424242`), when personal-data masking runs, then each is replaced by `[PHONE]`, `[CNIC]`, `[EMAIL]`, or `[CARD]` respectively.
- **R5-b:** Given text `"Order QB-1001 total is Rs 3020 for Basmati rice"`, when personal-data masking runs, then the text is returned completely unchanged.
- **R6-a:** Given query `"led"`, when searching products, then `E-404` (`LED bulbs (pack of 4)`, electronics, price `1200`, in stock) is returned; given lowercase SKU query `"g-204"`, then `G-204` (`Tea (950 g)`, grocery, price `1650`, out of stock) is returned.
- **R6-b:** Given query `"kg"` (which matches 6 products in the catalog), when searching products, then at most 5 products are returned.
- **R6-c:** Given empty or whitespace-only queries `""` and `"   "`, when searching products, then an empty list is returned.
- **R7-a:** Given non-delivered orders `QB-1005` (`out_for_delivery`), `QB-1006` (`placed`), `QB-1007` (`cancelled`), and `QB-1012` (`packed`), when checking a refund on an item in each order, then eligibility is false with amount `0` and a clear reason.
- **R8-a:** Given delivered order `QB-1001` (which contains `F-102` and `G-201`), when checking a refund for SKU `"f-102"` (lowercase) with reason `"damaged"`, then it is eligible with amount `520`.
- **R8-b:** Given delivered order `QB-1001`, when checking a refund for SKU `"E-401"` (not in that order) with reason `"damaged"`, then eligibility is false with amount `0`.
- **R9-a:** Given delivered order `QB-1001` and SKU `G-201`, when checking a refund with reason `"Wrong item"` or `"changed-mind"`, then it is accepted as eligible (`2350`).
- **R9-b:** Given delivered order `QB-1001` and SKU `G-201`, when checking a refund with unsupported reason `"too_expensive"`, then eligibility is false with amount `0`.
- **R10-a:** Given delivered orders with each category:
  - `QB-1001` `F-102` (`fresh`) with `"expired"` -> eligible (`520`); with `"changed_mind"` -> ineligible (`0`); with `"not_working"` -> ineligible (`0`).
  - `QB-1001` `G-201` (`grocery`) with `"expired"` -> eligible (`2350`); with `"changed_mind"` -> eligible (`2350`); with `"not_working"` -> ineligible (`0`).
  - `QB-1024` `H-301` (`household`) with `"changed_mind"` -> eligible (`2200`); with `"expired"` -> ineligible (`0`); with `"not_working"` -> ineligible (`0`).
  - `QB-1008` `E-403` (`electronics`) with `"not_working"` -> eligible (`12500`); with `"expired"` -> ineligible (`0`); with `"changed_mind"` -> ineligible (`0`).
- **R11-a (fresh day 0, day 1, day 2):** Given `today = 2026-12-21`, when checking `"damaged"` refunds for fresh items:
  - `QB-1014` `F-103` (delivered `2026-12-21`, day 0) -> eligible, amount `540`.
  - `QB-1001` `F-102` (delivered `2026-12-20`, day 1) -> eligible, amount `520`.
  - `QB-1002` `F-104` (delivered `2026-12-19`, day 2) -> ineligible, amount `0`.
- **R11-b (non-fresh day 6, day 7, day 8):** Given `today = 2026-12-21`, when checking `"damaged"` refunds for non-fresh items:
  - `QB-1013` `E-402` (delivered `2026-12-15`, day 6) -> eligible, amount `8900`.
  - `QB-1003` `E-401` (delivered `2026-12-14`, day 7) -> eligible, amount `6500`.
  - `QB-1004` `H-301` (delivered `2026-12-13`, day 8) -> ineligible, amount `0`.
- **R12-a:** Given delivered order `QB-1002` (which has delivery fee Rs 150 and `G-203` qty 3 @ Rs 340, delivered `2026-12-19`, day 2), when checking a refund for `G-203` with reason `"damaged"`, then the refund amount is `1020` (`3 × 340`), excluding the Rs 150 delivery fee.
- **R13-a:** Given `QB-1001` item `F-102` has already been refunded once, when checking or issuing a second refund for `QB-1001` item `F-102`, then it is refused (amount `0` / error), no second refund is recorded, and the refund list still contains only the first refund.
- **R14-a:** Given an eligible refund request (`QB-1001`, `F-102`, `"damaged"`), when issuing the refund, then it succeeds with `refund_id = "RF-0001"` and `amount = 520`, and appears in the store's refund list.
- **R14-b:** Given a refused refund request (`QB-1004`, `H-301`, `"damaged"`, day 8), when issuing the refund, then it fails with an error, the refund list remains unchanged, and a subsequent valid refund (`QB-1003`, `E-401`, `"damaged"`) receives `RF-0001` (the refused attempt did not consume a number).
- **R15-a (summary limits 0, 1, 200, 201):**
  - Given summary `""` or `"   "` (0 chars) or a 201-character summary, when creating a ticket, then it fails with an error and the ticket list and next ticket number remain unchanged.
  - Given a 1-character summary (`"A"`) and a 200-character summary with valid category `"other"` and priority `"low"`, when creating tickets, then both succeed.
- **R15-b (optional order ID):**
  - Given no order ID (`None`), when creating a ticket, then it succeeds with `order_id = None`.
  - Given an existing order ID (`"qb1005"`), when creating a ticket, then it succeeds with normalized `order_id = "QB-1005"`.
  - Given a non-existent or invalid order ID (`"QB-9999"` or `"bad-id"`), when creating a ticket, then it fails with an error and no ticket is added or numbered.
- **R16-a:** Given invalid category `"billing"` or invalid priority `"critical"`, when creating a ticket, then it fails with an error and the ticket list remains unchanged. Given any valid category (`order_status`, `refund`, `delivery_problem`, `product_question`, `complaint`, `other`) and valid priority (`low`, `normal`, `high`, `urgent`), when creating a ticket, then it succeeds.
- **R17-a:** Given an empty store, when two valid tickets are created (with one invalid ticket attempt in between), then the valid tickets receive IDs `"T-0001"` and `"T-0002"` in sequence.
- **R18-a:** Given two separate store instances, when a refund and a ticket are created in the first store, then the second store still has empty refund and ticket lists.

## 5. Edge cases
- **Multiple distinct items in the same order:** Refunding `F-102` in `QB-1001` blocks a second refund of `F-102`, while `G-201` in `QB-1001` remains eligible for its own refund.
- **PII-like numbers that are NOT PII:** Order IDs (`QB-1001`), prices (`12500`), quantities, and SKUs (`E-401`) must never be accidentally masked by phone, CNIC, or card rules.
- **Order ID variations in refund & ticket calls:** Passing `"qb 1003"` or `"#QB-1003"` to refund checks, refund issuance, or ticket creation normalizes to `"QB-1003"` consistently.
- **Whitespace and mixed case in reasons and SKUs:** Inputs like `"  Wrong-Item "` or `" e-401 "` normalize cleanly before validation.
- **Delivery note containing multiple PII types:** A note containing both a phone number and an email address masks every occurrence without losing surrounding text.
- **Order delivered in the future relative to store date (if custom date is passed):** Negative days since delivery is refused as not yet delivered.

## 6. Not included
- AI chat agent, system prompt, tools wrapper, or conversation memory (Feature 2)
- Structured JSONL logging and log summaries (Feature 2)
- Command-line interface (`chat`, `logs`, `triage`) (Feature 2 / Bonus)
- Input jailbreak guardrails, canary leak checks, human-in-the-loop approval, or call limits (Feature 3)
- Automatic ticket triage with structured output (Bonus)
- Editing or mutating the read-only catalog/orders data files

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Are refund days counted inclusively with the delivery day as day 0? | Yes: delivery day is day 0; fresh is eligible on day 0 and day 1 (day 2 is too late); all other categories are eligible on days 0 through 7 (day 8 is too late). |
| Is the delivery fee ever included in a refund? | No. Only `quantity × price` of the refunded item line is refunded. |

## 8. Change log
- v1 (2026-12-18): first version covering R1 to R18
