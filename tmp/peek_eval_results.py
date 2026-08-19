import csv
from pathlib import Path

p = Path(r"D:\Ansh Gupta\downloads\SHINRAI\evaluation\outputs_handwritten\results.csv")
with p.open(encoding="utf-8") as fh:
    rows = list(csv.DictReader(fh))
print("n", len(rows))
for r in rows[:5]:
    print(
        r["question_id"],
        "err=" + (r.get("error") or "")[:80],
        "dense=" + r.get("dense_used", ""),
        "rerank=" + r.get("rerank_used", ""),
        "pred=" + (r.get("predicted_answer") or "")[:60].replace("\n", " "),
    )
