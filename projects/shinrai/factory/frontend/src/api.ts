/** Direct API base — long renders bypass FE dev proxy when set. */
export function apiBase(): string {
  const direct = import.meta.env.VITE_FACTORY_API_URL ?? import.meta.env.VITE_DIMDRAFT_API_URL;
  if (direct) return direct.replace(/\/+$/, "");
  return "/api";
}

export type JobRecord = {
  id: string;
  status: string;
  scad?: string | null;
  errors?: string[];
  clarify?: Array<{ code: string; message_en: string; message_ja?: string }>;
  ir?: Record<string, unknown> | null;
};

export async function uploadSketch(file: File): Promise<JobRecord> {
  const form = new FormData();
  form.append("file", file);
  const resp = await fetch(`${apiBase()}/jobs`, { method: "POST", body: form });
  const body = (await resp.json()) as JobRecord;
  if (!resp.ok) throw body;
  return body;
}

export async function submitIr(ir: Record<string, unknown>): Promise<JobRecord> {
  const resp = await fetch(`${apiBase()}/jobs/from-ir`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(ir),
  });
  const body = (await resp.json()) as JobRecord;
  if (!resp.ok) throw body;
  return body;
}

export function previewUrl(jobId: string): string {
  return `${apiBase()}/jobs/${jobId}/preview?t=${Date.now()}`;
}

export function scadUrl(jobId: string): string {
  return `${apiBase()}/jobs/${jobId}/scad`;
}
