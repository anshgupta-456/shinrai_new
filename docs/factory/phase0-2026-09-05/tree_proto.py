"""Multi-level candidates via the ink's contour TREE: every loop is its own level."""
from __future__ import annotations
import sys
from pathlib import Path
F=Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (F,F/"kernel",F/"vision"): sys.path.insert(0,str(p))
import cv2, numpy as np, pypdfium2 as pdfium, math
DPI=200.0
def circ(c):
    p=cv2.arcLength(c,True)
    return 4*math.pi*cv2.contourArea(c)/(p*p) if p>0 else 0.0
pdf=Path(sys.argv[1]); pg=int(sys.argv[2]); out=Path(sys.argv[3]); tag=sys.argv[4]
want=[float(x) for x in sys.argv[5].split(",")] if len(sys.argv)>5 else []
doc=pdfium.PdfDocument(str(pdf))
pil=doc[pg-1].render(scale=DPI/72.0).to_pil().convert("L")
png=out/f"{tag}_r.png"; pil.save(png)
img=cv2.imread(str(png),cv2.IMREAD_GRAYSCALE); h,w=img.shape[:2]; page=float(w*h)
_,ink=cv2.threshold(img,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
seal=max(3,int(round(0.4*DPI/25.4)))
ink=cv2.morphologyEx(ink,cv2.MORPH_CLOSE,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(seal,seal)))
cnts,hier=cv2.findContours(ink,cv2.RETR_TREE,cv2.CHAIN_APPROX_SIMPLE)
hier=hier[0] if hier is not None else []
def depth(i):
    d=0; p=hier[i][3]
    while p!=-1: d+=1; p=hier[p][3]
    return d
rows=[]
for i,c in enumerate(cnts):
    a=cv2.contourArea(c)
    if a/page < 0.0008: continue
    d=depth(i)
    # odd depth = a HOLE in ink = an enclosed white region = a loop's interior
    if d%2==0: continue
    x,y,bw,bh=cv2.boundingRect(c)
    rows.append((a/page,d,i,(x,y,bw,bh),circ(c)))
rows.sort(reverse=True)
sys.stdout.write(f"{tag}: contours={len(cnts)} enclosed_white_regions={len(rows)}\n")
vis=cv2.cvtColor(img,cv2.COLOR_GRAY2BGR)
cols=[(0,0,255),(0,160,0),(255,0,0),(255,0,255),(0,200,200)]
for k,(af,d,i,bb,cc) in enumerate(rows[:8]):
    mark=""
    for wv in want:
        if abs(bb[2]-wv)<=max(12,0.03*wv) or abs(bb[3]-wv)<=max(12,0.03*wv): mark=" <== matches expected px"
    sys.stdout.write(f"   depth={d} area={af:.4f} bbox={bb[2]}x{bb[3]}px circ={cc:.3f}{mark}\n")
    if k<5: cv2.drawContours(vis,[cnts[i]],-1,cols[k],4)
cv2.imwrite(str(out/f"{tag}.png"),cv2.resize(vis,(w//2,h//2)))
