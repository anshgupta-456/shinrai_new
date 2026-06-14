---
name: define-goal
description: Turn a fuzzy request into a concrete, verifiable objective before acting. Use when the user asks to set a goal, define an objective, clarify what "done" means, or when a request is broad/ambiguous enough that committing to a measurable outcome first would prevent rework. Do NOT force this on ordinary, well-scoped tasks — just do those directly. This skill only shapes the objective; it neither plans the steps (see create-plan) nor performs any outward action.
metadata:
  short-description: Shape intent into a measurable, verifiable goal
  producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
---

# Define Goal (目標を定義する)

## Overview
Shape the user's intent into an objective you can pursue honestly inside SHINRAI.
Prefer a **measurable outcome** with explicit evidence over a description of activity.
A good goal says what will be *true* and how you will *prove* it — not what you will do.

This skill defines the objective only. It does not produce a step plan (use
**create-plan**), and it never sends, schedules, writes, or commits anything —
every outward action stays behind the approve-then-send moat.

## When to use
- The user explicitly asks to set/define/clarify a goal or success criteria.
- A request is broad or ambiguous and picking a wrong interpretation would cost rework.
- Skip it for ordinary, already-scoped work — do that directly.

## Workflow
1. **Restate the outcome in concrete terms.** Name:
   - the specific result that will be true when finished;
   - the artifact/system/recipient involved (a drafted reply, a published exam, a
     grounded answer, a calendar event…);
   - how completion is **verified** (the user approves the draft, the citation
     resolves to a highlighted bbox, the test passes, the figure matches a source);
   - what is explicitly **in scope** and **out of scope** when ambiguity would matter.
2. **Make it measurable.** Replace "improve / handle / look into" with a checkable
   condition: a number, a yes/no state, a named deliverable, or an approval event.
3. **Bound the asking.** Ask at most one or two clarifying questions, and only when a
   wrong guess would be expensive. Otherwise state your assumption and proceed.
4. **Respect the SHINRAI invariants in the goal itself:**
   - Any outward action (send/schedule/write/commit) completes via an **approved
     draft**, never by the agent directly — so "send the email" really means "draft
     the email for approval."
   - Stay within the user's **(tenant, product)** namespace; never assume access to
     another tenant's or the other product's data.
   - Claims about documents must be **citable** (resolve to a source bbox), not asserted.
5. **Confirm the goal in the user's language** (JA → 敬語, EN → English), then hand off
   to **create-plan** if the goal needs multiple steps.

## Output shape
State the goal as a short, testable sentence plus its verification, e.g.:
- *"Goal: a Japanese reply to the Canon invoice email is **drafted and approved**,
  quoting the ¥ amount from the attached PDF (verified by the citation resolving to
  the figure on page 2). Out of scope: paying the invoice."*
- *「目標: 添付PDFの金額を引用した日本語の返信ドラフトを作成し、承認を得る（引用が
  該当ページの数値に解決することで検証）。範囲外: 支払い処理。」*

## Anti-patterns
- A goal that describes effort ("review the inbox") instead of an outcome
  ("a triaged inbox where every urgent thread has a drafted reply awaiting approval").
- Inventing missing details (recipient, time, amount) to make a request look complete —
  ask instead.
- A goal that implies acting without approval, crossing namespaces, or uncited claims.
