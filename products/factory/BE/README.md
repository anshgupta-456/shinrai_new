# Factory BE

Owned surface: Factory-local authentication, mailbox intake, relational project
catalog, immutable evidence, promotion journal, and audit APIs.

- Auth gateway: `deploy/factory-open-design/auth-gateway/`
- Mail and project intake: `deploy/factory-open-design/mail-intake/`
- Edge/API policy: `deploy/factory-open-design/Caddyfile`

The pinned engine daemon is an implementation dependency behind this boundary;
it does not own SHINRAI authentication, mail credentials, or project routing.
