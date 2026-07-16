# Factory BE

Owned surface: Factory-local authentication, mailbox intake, relational project
catalog, immutable evidence, promotion journal, and audit APIs.

- Auth gateway: Factory-owned authentication service
- Mail and project intake: Factory-owned intake service
- Edge/API policy: Factory-owned deployment boundary

The pinned engine daemon is an implementation dependency behind this boundary;
it does not own SHINRAI authentication, mail credentials, or project routing.
