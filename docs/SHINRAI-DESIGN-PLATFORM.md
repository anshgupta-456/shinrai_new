# Shinrai Design platform

Shinrai Design is SHINRAI's common product shell. Corporate, Education, and
Factory are editions selected by manifest, not independent application forks.

```text
Shinrai Design Core
├── Corporate edition ─ email, calendar, meetings, approvals, knowledge
├── Education edition ─ grading, exams, learner files, approvals, knowledge
└── Factory edition   ─ drawings, evidence, engineering review, CAD
```

Every edition binds four things before the runtime starts:

1. its public product name and route;
2. its product/tenant data namespace;
3. its Grok Build ACP agent and bounded read-only reviewers;
4. its authenticated authority for irreversible actions.

It also declares deterministic task routes. Each route binds one product task
to one `skill-creator`-validated package and the edition capabilities it owns.
Unknown task identifiers fail closed, and a product cannot pass validation when
one of its capabilities is not covered by a skill.

```text
Corporate ─ ground knowledge · draft communications · prepare meetings
Education ─ ground knowledge · review grading · author exams
Factory   ─ coordinate work · reconstruct drawings · review engineering · author CAD request
```

The model and reviewers can draft and reconcile workspace artifacts. They
cannot grant approval authority. Email sends, calendar changes, grade commits,
publishing, manufacturing release, and export stay in the owning product API
and require its explicit confirmation contract.

Factory is the first active edition. Corporate and Education are source-ready
candidate editions and keep their current workflow runtime as a compatibility
lane until live browser and migration acceptance is complete.

Public surfaces use only Shinrai Design and the edition's SHINRAI product name.
Private license and source-provenance metadata remains available to operators
for compliance and reproducible builds.
