import { useCallback, useState } from "react";
import {
  JobRecord,
  previewUrl,
  scadUrl,
  submitIr,
  uploadSketch,
} from "./api";

const SAMPLE_IR = {
  units: "mm",
  view: "front",
  entities: [{ kind: "rect", id: "plate", corner: [0, 0], width: 100, height: 60 }],
  features: [{ kind: "hole", id: "h1", center: [50, 30], diameter: 8 }],
  ops: [{ kind: "extrude", profile: "plate", height: 12 }],
};

export default function App() {
  const [job, setJob] = useState<JobRecord | null>(null);
  const [scad, setScad] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const handleFile = useCallback(async (file: File | null) => {
    if (!file) return;
    setBusy(true);
    setError(null);
    setCopied(false);
    try {
      const result = await uploadSketch(file);
      setJob(result);
      if (result.scad) setScad(result.scad);
      else if (result.id) {
        const text = await fetch(scadUrl(result.id)).then((r) => r.text());
        setScad(text);
      }
    } catch (err) {
      const body = err as JobRecord;
      setJob(body);
      setError(body.errors?.join("; ") || body.clarify?.map((c) => c.message_en).join("; ") || "Upload failed");
    } finally {
      setBusy(false);
    }
  }, []);

  const runSample = useCallback(async () => {
    setBusy(true);
    setError(null);
    setCopied(false);
    try {
      const result = await submitIr(SAMPLE_IR);
      setJob(result);
      if (result.scad) setScad(result.scad);
      else if (result.id) {
        const text = await fetch(scadUrl(result.id)).then((r) => r.text());
        setScad(text);
      }
    } catch (err) {
      const body = err as JobRecord;
      setError(body.errors?.join("; ") || "Sample failed");
    } finally {
      setBusy(false);
    }
  }, []);

  const copyScad = useCallback(async () => {
    const text = scad || (job?.id ? await fetch(scadUrl(job.id)).then((r) => r.text()) : "");
    if (!text) return;
    await navigator.clipboard.writeText(text);
    setCopied(true);
  }, [job, scad]);

  return (
    <div className="page">
      <header>
        <h1>FACTORY</h1>
        <p>Hand-drawn sketch → validated OpenSCAD + preview (on-prem)</p>
      </header>

      <section className="panel">
        <div className="actions">
          <label className="btn">
            Upload sketch
            <input
              type="file"
              accept="image/png,image/jpeg,image/webp"
              hidden
              disabled={busy}
              onChange={(e) => void handleFile(e.target.files?.[0] ?? null)}
            />
          </label>
          <button type="button" disabled={busy} onClick={() => void runSample()}>
            Run sample IR
          </button>
        </div>
        {busy && <p className="muted">Processing…</p>}
        {error && <p className="error">{error}</p>}
        {job?.clarify?.length ? (
          <ul className="clarify">
            {job.clarify.map((c) => (
              <li key={c.code}>{c.message_en}</li>
            ))}
          </ul>
        ) : null}
      </section>

      <div className="grid">
        <section className="panel">
          <h2>Preview</h2>
          {job?.id && job.status === "ready" ? (
            <img src={previewUrl(job.id)} alt="OpenSCAD preview" className="preview" />
          ) : (
            <div className="placeholder">Upload a sketch or run the sample IR</div>
          )}
        </section>

        <section className="panel">
          <div className="row">
            <h2>OpenSCAD</h2>
            <button type="button" disabled={!job?.id && !scad} onClick={() => void copyScad()}>
              {copied ? "Copied" : "Copy script"}
            </button>
          </div>
          <pre className="scad">{scad || "// generated script appears here"}</pre>
        </section>
      </div>

      <footer>
        <small>
          API: {import.meta.env.VITE_FACTORY_API_URL || "/api (proxy)"} · Job: {job?.id ?? "—"}
        </small>
      </footer>
    </div>
  );
}
