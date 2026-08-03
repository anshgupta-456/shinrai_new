/**
 * Published minimum machine spec (§1.5 / Stage 12 gate).
 */
export const MINIMUM_SPEC = Object.freeze({
  published: true,
  minimum: {
    cores: 4,
    ram_gb: 8,
    free_disk_gb: 10,
  },
  recommended: {
    cores: 8,
    ram_gb: 16,
    storage: "SSD",
  },
  footprint_targets_mb: {
    idle_no_workspace: 260,
    one_workspace_20k_idle: 420,
    active_chat_retrieval: 700,
    hard_ceiling_gb: 1.6,
  },
  notes:
    "A product whose data plane lives on the client and whose system requirements are unstated will be deployed onto 4 GB fleet laptops and blamed for it.",
});

export function assertMinimumSpecPublished(spec = MINIMUM_SPEC) {
  return (
    spec.published === true &&
    spec.minimum.cores >= 4 &&
    spec.minimum.ram_gb >= 8 &&
    spec.minimum.free_disk_gb >= 10 &&
    spec.recommended.ram_gb >= 16
  );
}
