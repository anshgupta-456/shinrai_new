---
name: shinrai-review-education-grading
description: Evaluate SHINRAI Education submissions against authenticated rubrics and source evidence, calculate scores, draft learner feedback, and prepare approval-gated grade commits. Use for rubric construction, answer-sheet review, re-grading consistency checks, score explanations, and grading drafts that require a teacher decision.
---

# Review Education Grading

1. Confirm the submission, rubric, source material, and answer key belong to the authenticated Education tenant.
2. Identify the exact submission and rubric version. Stop when either identity is missing or ambiguous.
3. Score each criterion separately. Show the awarded points, maximum points, rubric rule, submission evidence, and concise rationale.
4. Calculate totals deterministically and verify the sum. Never infer an unreadable answer or silently repair a rubric.
5. Separate correctness feedback from style suggestions. Mark low-confidence evidence, OCR uncertainty, rubric conflict, and re-grade disagreement for teacher review.
6. Expose only the minimum learner data needed for the decision.
7. If a durable result is requested, prepare only a `grading_commit` approval draft with the submission identifier, score breakdown, feedback, evidence, and unresolved concerns.
8. Never approve, commit, publish, or release a grade or learner-facing feedback. State that the teacher-controlled moat owns the final decision.
