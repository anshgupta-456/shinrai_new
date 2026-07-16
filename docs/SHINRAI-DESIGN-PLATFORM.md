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
Corporate ─ compose workspace · ground knowledge · consolidate memory · draft communications · prepare meetings
Education ─ compose coursework · ground knowledge · consolidate memory · review grading · author exams
Factory   ─ compose workspace · coordinate work · consolidate memory · reconstruct drawings · review engineering · author CAD request
```

The model and reviewers can draft and reconcile workspace artifacts. They
cannot grant approval authority. Email sends, calendar changes, grade commits,
publishing, manufacturing release, and export stay in the owning product API
and require its explicit confirmation contract.

Factory is the first active edition. Corporate and Education are source-ready
candidates. Their stopped legacy services are rollback state outside the
platform until live browser, migration, and soak acceptance completes; they are
not alternate agent engines.

Memory Fabric is a core contract, not a shared data service. Corporate and
Education each persist a separate source-linked ledger in their own data volume
and mirror recall only through their own GBrain. The Factory edition carries
the same skill and adapter contract, but its standalone runtime activation is
accepted separately so the proven Factory data and CAD path remain untouched.

## Backup and restore boundary

The candidate release gate includes the 16 exact identity, Corporate, and
Education named volumes as one crash-consistency boundary. See
`docs/SHINRAI-DESIGN-BACKUP-RESTORE.md` for the atomic snapshot, every-SQLite
integrity verification, encrypted restic coverage, and fresh-scratch restore
drill. The restore tooling has no path that writes into a live Docker volume.

Public surfaces use only Shinrai Design and the edition's SHINRAI product name.
Private license and source-provenance metadata remains available to operators
for compliance and reproducible builds.
