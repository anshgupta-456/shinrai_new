"""Angle CONCENTRATION: printed geometry is drawn on exactly two axes; a hand scatters.

Skew-invariant by construction: we find the dominant axis (mod 90) and measure spread
AROUND it, so a page scanned 2 degrees crooked is still concentrated.
"""
from __future__ import annotations
import sys
from pathlib import Path
FACTORY = Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (FACTORY, FACTORY/"kernel", FACTORY/"vision"): sys.path.insert(0,str(p))
import cv2, numpy as np, pypdfium2 as pdfium
DPI=200.0

def stats(img):
    _,ink=cv2.threshold(img,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    minlen=max(20,int(round(8.0*DPI/25.4)))       # 8 mm: long enough to have an angle
    segs=cv2.HoughLinesP(ink,1,np.pi/720.0,threshold=50,minLineLength=minlen,maxLineGap=3)
    if segs is None or len(segs)==0: return None
    segs=segs[:,0,:]
    dx=segs[:,2]-segs[:,0]; dy=segs[:,3]-segs[:,1]
    L=np.hypot(dx,dy)
    ang=np.degrees(np.arctan2(dy,dx)) % 90.0      # mod 90: the two axes are one family
    # dominant axis = length-weighted circular-ish mode on [0,90)
    hist,edges=np.histogram(ang,bins=180,range=(0,90),weights=L)
    dom=(edges[hist.argmax()]+edges[hist.argmax()+1])/2.0
    d=np.abs(ang-dom); d=np.minimum(d,90.0-d)     # wrap
    tot=L.sum()
    return {
        "n": len(segs),
        "dom": dom,
        "w1": float(L[d<=1.0].sum()/tot),          # within 1 deg of the axis
        "w2": float(L[d<=2.0].sum()/tot),
        "w5": float(L[d<=5.0].sum()/tot),
    }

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
sys.stdout.write(f"{'case':<14}{'segs':>6}{'dom':>7}{'<=1deg':>9}{'<=2deg':>9}{'<=5deg':>9}\n")
for tag,rel,pg in CASES:
    f=base/rel
    if not f.exists(): sys.stdout.write(f"{tag:<14} MISSING\n"); continue
    doc=pdfium.PdfDocument(str(f)); png=tmp/"a.png"
    doc[pg-1].render(scale=DPI/72.0).to_pil().convert("L").save(png)
    s=stats(cv2.imread(str(png),cv2.IMREAD_GRAYSCALE))
    if s is None: sys.stdout.write(f"{tag:<14} no segments\n"); continue
    sys.stdout.write(f"{tag:<14}{s['n']:>6}{s['dom']:>7.1f}{s['w1']:>9.3f}{s['w2']:>9.3f}{s['w5']:>9.3f}\n")
