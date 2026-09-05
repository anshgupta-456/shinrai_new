"""Does a LONGER minimum run separate printed geometry from hand-ruled?"""
from __future__ import annotations
import sys
from pathlib import Path
FACTORY = Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (FACTORY, FACTORY/"kernel", FACTORY/"vision"): sys.path.insert(0,str(p))
import cv2, numpy as np, pypdfium2 as pdfium
DPI=200.0
MMS=(5,10,15,20,30,40,60)

def frac_at(b, min_len):
    total=int(b.sum())
    if total==0: return 0.0
    covered=0
    for arr in (b, b.T):
        for row in arr:
            if not row.any(): continue
            idx=np.flatnonzero(np.diff(np.concatenate(([0], row.view(np.int8), [0]))))
            L=idx[1::2]-idx[0::2]
            covered+=int(L[L>=min_len].sum())
    return covered/(2.0*total)

CASES = [
 ("PRINT ring",  "簡単-20260905T074322Z-1-001/簡単/233-260402-9654-NGN-64350001_0001.pdf", 1),
 ("PRINT 054",   "簡単-20260905T074322Z-1-001/簡単/054-260302-7031-DUY-DUY-88370001_0001.pdf", 1),
 ("PRINT vec570","簡単-20260905T074322Z-1-001/簡単/570-260302-4566-YK-制作依頼 KN-RK20260227-1.pdf", 2),
 ("PRINT 074",   "簡単-20260905T074322Z-1-001/簡単/074-260302-7013-DUY-074-大富精機-DUY-88250001_0001.pdf", 1),
 ("HAND  013",   "普通-20260905T074324Z-1-001/普通/013-260303-4586-HT-90210001_0001.pdf", 1),
 ("HAND  008",   "複雑-20260905T074356Z-1-001/複雑/008-260702-3095-SK-MH-CAD-008_有限会社 秋山特殊鋼_66140001_0001.pdf", 1),
 ("MIXED 250",   "簡単-20260905T074322Z-1-001/簡単/250-260625-969-BIN-250-CAD-250_鈴木缶機工業株式会社_82640001_0001.pdf", 1),
]
base=Path(r"D:\Ansh Gupta\downloads\SHINRAI\cad_drawings"); tmp=Path(sys.argv[1]); tmp.mkdir(parents=True,exist_ok=True)
sys.stdout.write(f"{'case':<14}" + "".join(f"{m}mm    " for m in MMS) + "\n")
for tag, rel, pg in CASES:
    f=base/rel
    if not f.exists(): sys.stdout.write(f"{tag:<14} MISSING\n"); continue
    doc=pdfium.PdfDocument(str(f)); png=tmp/"r.png"
    doc[pg-1].render(scale=DPI/72.0).to_pil().convert("L").save(png)
    img=cv2.imread(str(png), cv2.IMREAD_GRAYSCALE)
    _,ink=cv2.threshold(img,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    b=(ink>0)
    cells=[]
    for mm in MMS:
        ml=max(8,int(round(mm*DPI/25.4)))
        cells.append(f"{frac_at(b,ml):.4f}")
    sys.stdout.write(f"{tag:<14}" + " ".join(f"{c:<8}" for c in cells) + "\n")
