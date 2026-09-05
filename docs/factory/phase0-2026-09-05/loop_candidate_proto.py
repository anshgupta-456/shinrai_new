"""Feasibility: fill holes, then OPEN THE FILLED REGION (safe: it is solid, not a stroke).

The measured failures all come from opening STROKES, which erodes curves into dashes. A
filled region is a blob: an opening removes thin leaders and text spurs from it without
breaking anything. Does that recover the ring's OUTER boundary?
"""
from __future__ import annotations
import sys
from pathlib import Path
FACTORY = Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (FACTORY, FACTORY/"kernel", FACTORY/"vision"): sys.path.insert(0,str(p))
import cv2, numpy as np, pypdfium2 as pdfium
DPI=200.0

def fill_open(ink, open_mm=1.2, seal_mm=0.4, bridge_mm=1.8):
    h,w=ink.shape[:2]
    # SEAL first: a thresholded thin curve has antialiasing pinholes, and a single
    # pinhole connects the interior to the page exterior so nothing is enclosed.
    ks=max(3,int(round(seal_mm*DPI/25.4)))
    ink=cv2.morphologyEx(ink,cv2.MORPH_CLOSE,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(ks,ks)))
    # fill every background region that does not touch the page border
    bg=(ink==0).astype(np.uint8)
    n,labels,stats,_c=cv2.connectedComponentsWithStats(bg,connectivity=4)
    outside=set()
    for lab in range(1,n):
        x,y,cw,ch,_a=(int(v) for v in stats[lab][:5])
        if x==0 or y==0 or x+cw>=w or y+ch>=h: outside.add(lab)
    filled=ink.copy()
    keep=np.isin(labels, [l for l in range(1,n) if l not in outside])
    filled[keep]=255
    # bridge thin construction-line cuts; must be >= the opening below or the
    # opening erodes the bridge away again (measured).
    kb=max(3,int(round(bridge_mm*DPI/25.4)))
    filled=cv2.morphologyEx(filled,cv2.MORPH_CLOSE,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(kb,kb)))
    k=max(3,int(round(open_mm*DPI/25.4)))
    opened=cv2.morphologyEx(filled,cv2.MORPH_OPEN,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(k,k)))
    return opened,k

def regions(mask, page_area, lo=0.005, hi=0.9):
    n,labels,stats,_c=cv2.connectedComponentsWithStats(mask,connectivity=8)
    out=[]
    for lab in range(1,n):
        x,y,cw,ch,area=(int(v) for v in stats[lab][:5])
        f=area/page_area
        if lo<=f<=hi: out.append((f,lab,(x,y,cw,ch)))
    return sorted(out,reverse=True), labels

pdf=Path(sys.argv[1]); pg=int(sys.argv[2]); out=Path(sys.argv[3]); tag=sys.argv[4]
doc=pdfium.PdfDocument(str(pdf))
pil=doc[pg-1].render(scale=DPI/72.0).to_pil().convert("L")
raw=out/f"{tag}_r.png"; pil.save(raw)
img=cv2.imread(str(raw),cv2.IMREAD_GRAYSCALE)
_,ink=cv2.threshold(img,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
opened,k=fill_open(ink)
h,w=ink.shape[:2]
regs,labels=regions(opened,float(w*h))
sys.stdout.write(f"{tag}: open_px={k} regions={len(regs)}\n")
vis=cv2.cvtColor(img,cv2.COLOR_GRAY2BGR)
for i,(f,lab,bb) in enumerate(regs[:3]):
    m=(labels==lab).astype(np.uint8)*255
    cnts,_=cv2.findContours(m,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    c=max(cnts,key=cv2.contourArea)
    (cx,cy),rad=cv2.minEnclosingCircle(c)
    peri=cv2.arcLength(c,True); circ=4*np.pi*cv2.contourArea(c)/(peri*peri) if peri else 0
    sys.stdout.write(f"   #{i} frac={f:.4f} bbox_px={bb[2]}x{bb[3]} minEnclosingD={2*rad:.0f}px circularity={circ:.3f}\n")
    cv2.drawContours(vis,[c],-1,[(0,0,255),(0,160,0),(255,0,0)][i],4)
cv2.imwrite(str(out/f"{tag}.png"), cv2.resize(vis,(w//2,h//2)))
