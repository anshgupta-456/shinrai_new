#!/usr/bin/env bash

# The Shinrai Design candidate backup boundary is intentionally literal. A
# partially populated boundary is a failed deployment, not a smaller backup.
# shellcheck disable=SC2034  # These constants are consumed by sourcing scripts.
SHINRAI_DESIGN_BACKUP_SCHEMA_VERSION=5
SHINRAI_DESIGN_BACKUP_ARCHIVE_NAME=data.tar.gz
SHINRAI_DESIGN_BACKUP_FACTORY_CAD_HMAC_KEY_PATH=/var/lib/shinrai/secrets/factory/cad-artifact-hmac-key
SHINRAI_DESIGN_BACKUP_FACTORY_CAD_HMAC_MANAGED_ANCESTORS=(
  "/var/lib/shinrai"
  "/var/lib/shinrai/secrets"
  "/var/lib/shinrai/secrets/factory"
)

SHINRAI_DESIGN_BACKUP_VOLUMES=(
  "identity|shinrai-design-candidate_shinrai-identity-candidate|shinrai-design-candidate|sqlite"
  "corporate-auth|shinrai-design-candidate_shinrai-corporate-auth-candidate|shinrai-design-candidate|sqlite"
  "education-auth|shinrai-design-candidate_shinrai-education-auth-candidate|shinrai-design-candidate|sqlite"
  "factory-auth|shinrai-design-candidate_shinrai-factory-auth-candidate|shinrai-design-candidate|sqlite"
  "corporate-data|shinrai-corporate_corporate-data|shinrai-corporate|sqlite"
  "corporate-memory|shinrai-corporate_corporate-memory|shinrai-corporate|sqlite"
  "corporate-blobs|shinrai-corporate_corporate-blobs|shinrai-corporate|files"
  "corporate-sessions|shinrai-corporate_corporate-sessions|shinrai-corporate|files"
  "corporate-grok-home|shinrai-corporate_corporate-grok-home|shinrai-corporate|files"
  "corporate-communications|shinrai-corporate_corporate-communications|shinrai-corporate|sqlite"
  "corporate-approvals|shinrai-corporate_corporate-approvals|shinrai-corporate|sqlite"
  "corporate-meeting|shinrai-corporate_corporate-meeting|shinrai-corporate|sqlite"
  "corporate-gbrain|shinrai-corporate_corporate-gbrain|shinrai-corporate|files"
  "education-data|shinrai-education_education-data|shinrai-education|sqlite"
  "education-memory|shinrai-education_education-memory|shinrai-education|sqlite"
  "education-blobs|shinrai-education_education-blobs|shinrai-education|files"
  "education-sessions|shinrai-education_education-sessions|shinrai-education|files"
  "education-grok-home|shinrai-education_education-grok-home|shinrai-education|files"
  "education-assessment|shinrai-education_education-assessment|shinrai-education|sqlite"
  "education-approvals|shinrai-education_education-approvals|shinrai-education|sqlite"
  "education-gbrain|shinrai-education_education-gbrain|shinrai-education|files"
)

# Every credential or recovery-critical configuration path accepted from the
# candidate environment is archived with the same generation as the quiesced
# volumes. Rows are:
# stable role | candidate-env key | required file mode | owner policy.
# Owner policy defaults to deployment-operator for backward-compatible tests.
# `factory-service` is allowed only for the four Factory auth-secret files.
# `root-service` is allowed only for the exact 32-byte CAD artifact-integrity
# authority and additionally requires root:root 0400/nlink-1 custody.
# `candidate-env` is the environment file itself; its path is supplied by the
# backup process rather than recursively read from its own contents.
SHINRAI_DESIGN_BACKUP_PROTECTED_FILES=(
  "candidate-env|__candidate_env__|600|operator"
  "operator-password|SHINRAI_OPERATOR_PASSWORD_FILE|600|operator"
  "identity-signing-private|SHINRAI_IDENTITY_SIGNING_PRIVATE_KEY_FILE|600|operator"
  "identity-assertion-public|SHINRAI_GATEWAY_ASSERTION_PUBLIC_KEY_FILE|644|operator"
  "factory-operator-password|SHINRAI_FACTORY_OPERATOR_PASSWORD_FILE|600|factory-service"
  "factory-session-signing-key|SHINRAI_FACTORY_SESSION_SIGNING_KEY_FILE|600|factory-service"
  "factory-cad-approval-signing-key|SHINRAI_FACTORY_CAD_APPROVAL_SIGNING_KEY_FILE|600|factory-service"
  "factory-cad-bridge-token|SHINRAI_FACTORY_CAD_BRIDGE_TOKEN_FILE|600|factory-service"
  "corporate-model-proxy-token|SHINRAI_CORPORATE_MODEL_PROXY_TOKEN_FILE|600|operator"
  "education-model-proxy-token|SHINRAI_EDUCATION_MODEL_PROXY_TOKEN_FILE|600|operator"
  "corporate-genius-upstream-token|SHINRAI_CORPORATE_GENIUS_UPSTREAM_TOKEN_FILE|600|operator"
  "education-genius-upstream-token|SHINRAI_EDUCATION_GENIUS_UPSTREAM_TOKEN_FILE|600|operator"
  "connector-credential-key|SHINRAI_CONNECTOR_CREDENTIAL_KEY_FILE|600|operator"
  "corporate-approval-key|SHINRAI_CORPORATE_APPROVAL_KEY_FILE|600|operator"
  "meeting-draft-signing-private|SHINRAI_MEETING_DRAFT_SIGNING_PRIVATE_KEY_FILE|600|operator"
  "meeting-draft-signing-public|SHINRAI_MEETING_DRAFT_SIGNING_PUBLIC_KEY_FILE|644|operator"
  "approval-execution-private|SHINRAI_APPROVAL_EXECUTION_PRIVATE_KEY_FILE|600|operator"
  "approval-execution-public|SHINRAI_APPROVAL_EXECUTION_PUBLIC_KEY_FILE|644|operator"
  "education-approval-key|SHINRAI_EDUCATION_APPROVAL_KEY_FILE|600|operator"
  "education-approval-execution-token|SHINRAI_EDUCATION_APPROVAL_EXECUTION_TOKEN_FILE|600|operator"
  "factory-cad-artifact-hmac-key|FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE|400|root-service"
  "factory-environment|FACTORY_OPEN_DESIGN_ENV|600|operator"
)

# Production credential files may be customized, but only within these two
# recovery-owned trees. The Factory CAD authority is on WSL ext4, never drvfs.
# Test mode may add one /tmp root without changing the production contract.
SHINRAI_DESIGN_BACKUP_APPROVED_PROTECTED_ROOTS=(
  "/home/dev/.shinrai"
  "/var/lib/shinrai/secrets"
)

shinrai_design_backup_print_contract() {
  printf '%s\n' "${SHINRAI_DESIGN_BACKUP_VOLUMES[@]}"
}

shinrai_design_backup_print_protected_contract() {
  printf '%s\n' "${SHINRAI_DESIGN_BACKUP_PROTECTED_FILES[@]}"
}
