# /// script
# requires-python = ">=3.10"
# dependencies = ["requests", "reportlab", "python-docx"]
# ///
"""corporate_rag_prep.py — build the Corporate RAG eval corpus from EnronQA.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Source: EnronQA (MichaelR207/enron_qa_0922, test split) — real corporate e-mail from the
public Enron corpus, each e-mail carrying LLM-generated + filtered questions with gold
answers, rephrased questions and plausible-but-wrong answers. Questions are written to be
answerable only from that one e-mail, so the e-mail is the retrieval ground truth.

The corpus is sampled from several mailboxes (so the distractors are the same people's
other mail — the realistic hard case), deduplicated by body, and written out as a mix of
file types the Files lane accepts: .txt, born-digital .pdf, .docx and .md.

  uv run --script testdata/evals/corporate_rag_prep.py --out <dir> [--files 200]

A held-out set (fresh e-mails nothing was tuned on) samples other parts of the split and leaves out every e-mail of
an earlier corpus; --absent also writes questions whose e-mail is NOT in the corpus (same mailboxes, so the
distractors are close), for checking that an answer is refused when it cannot be found:

  uv run --script testdata/evals/corporate_rag_prep.py --out <dir2> --files 100 \
      --offsets 2250,6750,11250,15750,20250,24750,31500,40500,49500,58500,67500 \
      --exclude <dir>/manifest.json --absent 44
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from pathlib import Path

import requests

API = "https://datasets-server.huggingface.co/rows"
DATASET = "MichaelR207/enron_qa_0922"
# Spread over the split so several different mailboxes are sampled.
OFFSETS = [0, 9000, 18000, 27000, 36000, 45000, 54000, 63000, 72000, 4500, 13500, 22500]


def fetch(offset: int, length: int = 100) -> list[dict]:
    for attempt in range(5):
        r = requests.get(
            API,
            params={"dataset": DATASET, "config": "default", "split": "test", "offset": offset, "length": length},
            timeout=120,
        )
        if r.status_code == 200:
            return [x["row"] for x in r.json()["rows"]]
        time.sleep(3 * (attempt + 1))
    r.raise_for_status()
    return []


def norm_body(email: str) -> str:
    body = email.split("=====================================", 1)[-1]
    return re.sub(r"\s+", " ", body).strip().lower()


def safe(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-")[:60] or "email"


def write_pdf(path: Path, text: str) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    y = h - 50
    c.setFont("Helvetica", 10)
    for para in text.splitlines():
        line = para.replace("\t", "    ")
        # hard wrap at ~100 chars (Helvetica 10pt on A4 with 50pt margins)
        chunks = [line[i : i + 100] for i in range(0, len(line), 100)] or [""]
        for ch in chunks:
            if y < 50:
                c.showPage()
                c.setFont("Helvetica", 10)
                y = h - 50
            c.drawString(50, y, ch.encode("latin-1", "replace").decode("latin-1"))
            y -= 13
    c.save()


def write_docx(path: Path, text: str, subject: str) -> None:
    import docx

    d = docx.Document()
    d.add_heading(subject or "E-mail", level=1)
    for para in text.splitlines():
        d.add_paragraph(para)
    d.save(str(path))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--files", type=int, default=200)
    ap.add_argument("--offsets", help="comma-separated split offsets (default: the original corpus's)")
    ap.add_argument("--exclude", action="append", default=[], help="manifest.json of a corpus whose e-mails to leave out")
    ap.add_argument("--absent", type=int, default=0, help="questions whose e-mail is left out of the corpus")
    args = ap.parse_args()
    out = Path(args.out)
    (out / "files").mkdir(parents=True, exist_ok=True)
    offsets = [int(x) for x in args.offsets.split(",")] if args.offsets else OFFSETS

    seen: set[str] = set()
    for ex in args.exclude:
        seen |= {m["body_sha1"] for m in json.loads(Path(ex).read_text(encoding="utf-8"))}
    per_region = -(-args.files // len(offsets))
    absent_per_region = -(-args.absent // len(offsets)) if args.absent else 0
    picked: list[dict] = []
    left_out: list[dict] = []
    for off in offsets:
        rows = fetch(off) + fetch(off + 100)
        n = a = 0
        for r in rows:
            email = r.get("email") or ""
            body = norm_body(email)
            if not (400 <= len(email) <= 8000) or not r.get("questions") or not r.get("gold_answers"):
                continue
            h = hashlib.sha1(body.encode()).hexdigest()
            if h in seen:
                continue
            if n < per_region and len(picked) < args.files:
                seen.add(h)
                picked.append(r)
                n += 1
            elif a < absent_per_region and len(left_out) < args.absent:
                seen.add(h)
                left_out.append(r)
                a += 1
        print(f"offset {off}: kept {n}, left out {a} (users: {sorted({x['user'] for x in rows})[:4]})")

    kinds = ["txt"] * 9 + ["pdf"] * 5 + ["docx"] * 4 + ["md"] * 2  # 45/25/20/10 %
    manifest = []
    sources: dict[str, str] = {}
    for i, r in enumerate(picked):
        email = r["email"].replace("\r\n", "\n")
        subj = re.search(r"^Subject:\s*(.*)$", email, re.M)
        subject = subj.group(1).strip() if subj else ""
        kind = kinds[i % len(kinds)]
        name = f"{i + 1:03d}-{safe(subject)}.{kind}"
        p = out / "files" / name
        if kind == "pdf":
            write_pdf(p, email)
        elif kind == "docx":
            write_docx(p, email, subject)
        elif kind == "md":
            p.write_text(f"# {subject or 'E-mail'}\n\n```\n{email}\n```\n", encoding="utf-8", newline="\n")
        else:
            p.write_text(email, encoding="utf-8", newline="\n")
        sources[name] = email
        qs = []
        for j, q in enumerate(r["questions"]):
            qs.append(
                {
                    "question": q,
                    "rephrased": (r.get("rephrased_questions") or [None] * 99)[j] if j < len(r.get("rephrased_questions") or []) else None,
                    "gold": r["gold_answers"][j] if j < len(r["gold_answers"]) else "",
                    "alternates": (r.get("alternate_answers") or [[]] * 99)[j] if j < len(r.get("alternate_answers") or []) else [],
                    "incorrect": (r.get("incorrect_answers") or [[]] * 99)[j] if j < len(r.get("incorrect_answers") or []) else [],
                }
            )
        manifest.append(
            {
                "file": name,
                "kind": kind,
                "user": r["user"],
                "path": r["path"],
                "subject": subject,
                "chars": len(email),
                "words": len(email.split()),
                "body_sha1": hashlib.sha1(norm_body(email).encode()).hexdigest(),
                "questions": qs,
            }
        )
    (out / "source_texts.json").write_text(json.dumps(sources, ensure_ascii=False), encoding="utf-8")
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    nq = sum(len(m["questions"]) for m in manifest)
    print(f"wrote {len(manifest)} files, {nq} questions, {len({m['user'] for m in manifest})} mailboxes -> {out}")
    if left_out:
        # The first question of each left-out e-mail. Its answer is in no file of the corpus (bodies are deduplicated;
        # a forward or reply quoting it can still exist, so an "answered" case is checked by hand).
        absent = [
            {
                "qid": f"absent-{i + 1:03d}",
                "question": r["questions"][0],
                "gold": r["gold_answers"][0],
                "user": r["user"],
                "path": r["path"],
                "body_sha1": hashlib.sha1(norm_body(r["email"]).encode()).hexdigest(),
                "email": r["email"].replace("\r\n", "\n"),
            }
            for i, r in enumerate(left_out)
        ]
        (out / "absent.json").write_text(json.dumps(absent, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"wrote {len(absent)} questions whose e-mail is not in the corpus -> absent.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
