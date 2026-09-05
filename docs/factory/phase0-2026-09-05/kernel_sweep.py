"""Is the opening kernel simply too small for scanned ink? Sweep it and see."""
from __future__ import annotations
import json, sys
from pathlib import Path
FACTORY = Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (FACTORY, FACTORY / "kernel", FACTORY / "vision"):
    sys.path.insert(0, str(p))
import cv2, numpy as np
from vision.engineering_parser.ink_faces import MIN_FACE_FRAC, MAX_FACE_FRAC, MAX_SPAN_FRAC
DPI = 200.0
KS = (3, 4, 5, 6, 7, 8, 10, 12, 14)

def faces_at(img, k):
    _, ink = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    opened = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    thick = cv2.dilate(opened, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)), iterations=1)
    if int(cv2.countNonZero(thick)) == 0:
        return 0.0, "no_thick_ink"
    h, w = thick.shape[:2]; page = float(w*h)
    bg = (thick == 0).astype(np.uint8)
    n, _l, stats, _c = cv2.connectedComponentsWithStats(bg, connectivity=4)
    best = 0.0
    for lab in range(1, n):
        x, y, cw, ch, area = (int(v) for v in stats[lab][:5])
        if x == 0 or y == 0 or x+cw >= w or y+ch >= h: continue
        if cw/w > MAX_SPAN_FRAC and ch/h > MAX_SPAN_FRAC: continue
        f = area/page
        if MIN_FACE_FRAC <= f <= MAX_FACE_FRAC: best = max(best, f)
    return best, ""

survey = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
base = Path(r"D:\Ansh Gupta\downloads\SHINRAI\cad_drawings")
tmp = Path(sys.argv[2]); tmp.mkdir(parents=True, exist_ok=True)
tiers = {"easy":"簡単-20260905T074322Z-1-001","standard":"普通-20260905T074324Z-1-001","complex":"複雑-20260905T074356Z-1-001"}
import pypdfium2 as pdfium
misses = [r for r in survey if not r["pages_with_face"]]
picked = []
for t in ("easy","standard","complex"):
    picked += [r for r in misses if r["tier"]==t][:6]
wins = {k:0 for k in KS}
print("tier      " + " ".join(f"k{k:<5}" for k in KS))
firsts=[]
for frow in picked:
    m = list((base/tiers[frow["tier"]]).rglob(frow["name"]))
    if not m: continue
    doc = pdfium.PdfDocument(str(m[0]))
    png = tmp/"k.png"
    doc[0].render(scale=DPI/72.0).to_pil().convert("L").save(png)
    img = cv2.imread(str(png), cv2.IMREAD_GRAYSCALE)
    cells=[]; first=None
    for k in KS:
        f,_ = faces_at(img,k)
        if f>0:
            wins[k]+=1
            if first is None: first=k
        cells.append(f"{f:.3f}" if f>0 else "  -  ")
    firsts.append(first)
    print(f"{frow['tier']:<9} " + " ".join(f"{c:<6}" for c in cells) + f" {frow['name'][:20]}")
print("\nin-band face found, per opening kernel (n=%d):" % len(picked))
for k in KS: print(f"  k={k:<3}: {wins[k]}")
from collections import Counter
print("first k that works:", dict(Counter(firsts)))
