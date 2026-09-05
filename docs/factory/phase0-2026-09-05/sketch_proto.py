"""Prototype: does an axis-run statistic separate CAD prints from hand sketches?"""
from __future__ import annotations
import json, sys
from pathlib import Path
FACTORY = Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (FACTORY, FACTORY/"kernel", FACTORY/"vision"): sys.path.insert(0,str(p))
import cv2, numpy as np, pypdfium2 as pdfium
DPI=200.0

def axis_frac(img):
    _, ink = cv2.threshold(img,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    b = (ink>0)
    total = int(b.sum())
    if total == 0: return 0.0, 0
    min_len = max(8, int(round(5.0*DPI/25.4)))   # 5 mm
    covered = 0; runs = 0
    for arr in (b, b.T):
        # count pixels belonging to runs >= min_len, per row
        for row in arr:
            if not row.any(): continue
            idx = np.flatnonzero(np.diff(np.concatenate(([0], row.view(np.int8), [0]))))
            starts, ends = idx[0::2], idx[1::2]
            L = ends - starts
            keep = L >= min_len
            covered += int(L[keep].sum()); runs += int(keep.sum())
    return covered/ (2.0*total), runs   # /2: each pixel can be counted in both passes

CASES = [
 ("CAD-ring",   "簡単-20260905T074322Z-1-001/簡単/233-260402-9654-NGN-64350001_0001.pdf", 1),
 ("hand-013",   "普通-20260905T074324Z-1-001/普通/013-260303-4586-HT-90210001_0001.pdf", 1),
 ("hand-008",   "複雑-20260905T074356Z-1-001/複雑/008-260702-3095-SK-MH-CAD-008_有限会社 秋山特殊鋼_66140001_0001.pdf", 1),
 ("mixed-250",  "簡単-20260905T074322Z-1-001/簡単/250-260625-969-BIN-250-CAD-250_鈴木缶機工業株式会社_82640001_0001.pdf", 1),
 ("CAD-054",    "簡単-20260905T074322Z-1-001/簡単/054-260302-7031-DUY-DUY-88370001_0001.pdf", 1),
 ("CAD-vec570", "簡単-20260905T074322Z-1-001/簡単/570-260302-4566-YK-制作依頼 KN-RK20260227-1.pdf", 2),
]
base = Path(r"D:\Ansh Gupta\downloads\SHINRAI\cad_drawings")
tmp = Path(sys.argv[1]); tmp.mkdir(parents=True, exist_ok=True)
for tag, rel, pg in CASES:
    f = base/rel
    if not f.exists():
        sys.stdout.write(f"{tag:<12} MISSING\n"); continue
    doc = pdfium.PdfDocument(str(f))
    png = tmp/"s.png"
    doc[pg-1].render(scale=DPI/72.0).to_pil().convert("L").save(png)
    img = cv2.imread(str(png), cv2.IMREAD_GRAYSCALE)
    af, runs = axis_frac(img)
    sys.stdout.write(f"{tag:<12} axis_frac={af:.4f}  long_runs={runs:<6}\n")
