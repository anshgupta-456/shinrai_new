# Shinrai Design candidate backup and restore drill

The Corporate and Education candidate is backed up as one crash-consistency
boundary. The boundary is literal and fail-closed: one platform identity volume,
three product-auth volumes, nine Corporate volumes, and eight Education volumes.
A partially present set is never treated as a smaller successful backup. The
same exact `0/21` or `21/21` boundary helper is used by the snapshot and campus
doctor; `1..20/21` always
fails.

`ops/ws-shinrai-design-candidate-backup.sh` discovers every container attached to
the 21 named volumes, verifies its Compose ownership, pauses every running writer,
copies the volume bytes and the exact credential/configuration files selected by
the mode-0600 candidate environment, and resumes only the containers it paused. It rejects a
restarting writer, an attachment race, a foreign container, a non-local volume,
links or special files, a mountpoint outside the exact Docker volume path, a
protected path outside `/home/dev/.shinrai` or `/mnt/d/secrets`, a duplicate
protected path, or an ownership/mode mismatch. The environment is parsed as
literal `KEY=absolute-path` records and is never sourced. This is a
crash-consistent snapshot; SQLite WAL files are captured beside their databases.

After writers resume, the script discovers SQLite databases by their file header
instead of filename, runs `PRAGMA integrity_check` on every database, builds the
archive, records per-volume inventories plus protected-file path hashes, content
hashes, modes, and logical bytes, and SHA-256 binds the entire archive. A
generation becomes visible only through an atomic directory rename and an atomic
`LATEST` update under
`/var/lib/shinrai-backups/shinrai-design-candidate`. Completed generations are
root-owned, group-readable, and mode 0550/0440; the deployment operator cannot
rewrite them. The script never prunes generations and never chmods or chowns the
shared `/run/lock` directory. Its lock lives in the dedicated root-controlled
`/run/lock/shinrai-design` subtree.

Run the snapshot on the WS only after the candidate is deployed:

```bash
sudo /home/dev/projects/shinrai-ws/ops/ws-shinrai-design-candidate-backup.sh
```

The non-destructive drill verifies the manifest and archive digest, rejects unsafe
members, extracts only into a newly created directory below `/tmp`, recomputes all
volume and protected-file inventories, and reruns every SQLite integrity check. It
does not invoke Docker and cannot create, replace, mount, or remove a live volume:

```bash
/home/dev/projects/shinrai-ws/ops/ws-shinrai-design-candidate-restore-drill.sh
```

`--generation YYYYMMDDTHHMMSSZ-PID` verifies an immutable older generation.
`--keep-scratch` is for an operator-led inspection and prints the fresh scratch
path; without it, only that temporary scratch tree is removed.

The daily campus job runs this snapshot before either restic repository. It asks
the snapshot tool for the validated canonical protected-file inventory and adds
those exact custom paths to restic without sourcing the environment or printing
secret values. The root-owned verified generations and protected files are
therefore covered both by the generation archive and the encrypted E: and F:
restic repositories. Model-attestation material remains a separate restic path.
The commands print paths and verification counts only; they never print secret
bytes.

Promotion gates:

- the 21-volume snapshot succeeds;
- both encrypted restic repositories accept the generation and protected paths;
- the scratch restore drill passes against the resulting generation;
- no live volume is created, replaced, deleted, or used as a restore target.
