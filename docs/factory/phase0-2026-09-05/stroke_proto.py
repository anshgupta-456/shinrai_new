"""Stroke-width filtering (distance transform + geodesic regrow) vs the square opening."""
from __future__ import annotations
import sys
from pathlib import Path
FACTORY = Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (FACTORY, FACTORY/"kernel", FACTORY/"vision"): sys.path.insert(0,str(p))
import cv2, numpy as np, pypdfium2 as pdfium
from vision.engineering_parser.ink_faces import (MIN_FACE_FRAC, MAX_FACE_FRAC, MAX_SPAN_FRAC, thick_kernel_px)
DPI=200.0

def thick_by_opening(ink,k):
    o=cv2.morphologyEx(ink,cv2.MORPH_OPEN,cv2.getStructuringElement(cv2.MORPH_RECT,(k,k)))
    return cv2.dilate(o,cv2.getStructuringElement(cv2.MORPH_RECT,(3,3)),iterations=1)

def thick_by_stroke(ink,k):
    # dist on the centreline = half the stroke width; a square kernel cannot fit inside a
    # diagonal stroke, a disc of radius k/2 can.
    dist=cv2.distanceTransform(ink,cv2.DIST_L2,5)
    seeds=((dist>=k/2.0).astype(np.uint8))*255
    if int(cv2.countNonZero(seeds))==0: return seeds
    # geodesic dilation: regrow the seeds back to full stroke width, never leaving the ink
    se=cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(3,3))
    cur=seeds
    for _ in range(int(np.ceil(k/2.0))+1):
        cur=cv2.bitwise_and(cv2.dilate(cur,se),ink)
    return cur

def best_face(thick):
    h,w=thick.shape[:2]; page=float(w*h)
    if int(cv2.countNonZero(thick))==0: return 0.0
    bg=(thick==0).astype(np.uint8)
    n,_l,stats,_c=cv2.connectedComponentsWithStats(bg,connectivity=4)
    best=0.0
    for lab in range(1,n):
        x,y,cw,ch,area=(int(v) for v in stats[lab][:5])
        if x==0 or y==0 or x+cw>=w or y+ch>=h: continue
        if cw/w>MAX_SPAN_FRAC and ch/h>MAX_SPAN_FRAC: continue
        f=area/page
        if MIN_FACE_FRAC<=f<=MAX_FACE_FRAC: best=max(best,f)
    return best

CASES=[
 ("ring 233(fail)","簡単-20260905T074322Z-1-001/簡単/233-260402-9654-NGN-64350001_0001.pdf",1),
 ("054   (fail)","簡単-20260905T074322Z-1-001/簡単/054-260302-7031-DUY-DUY-88370001_0001.pdf",1),
 ("074   (fail)","簡単-20260905T074322Z-1-001/簡単/074-260302-7013-DUY-074-大富精機-DUY-88250001_0001.pdf",1),
 ("179p2 (fail)","複雑-20260905T074356Z-1-001/複雑/179-260302-3634-FD-54070001_0001.pdf",2),
 ("250   (OK)","簡単-20260905T074322Z-1-001/簡単/250-260625-969-BIN-250-CAD-250_鈴木缶機工業株式会社_82640001_0001.pdf",1),
 ("182   (OK)","簡単-20260905T074322Z-1-001/簡単/182-260302-1823-NAM-88280001_0001.pdf",1),
]
base=Path(r"D:\Ansh Gupta\downloads\SHINRAI\cad_drawings"); tmp=Path(sys.argv[1]); tmp.mkdir(parents=True,exist_ok=True)
sys.stdout.write(f"{'case':<16}{'opening':>10}{'stroke':>10}\n")
for tag,rel,pg in CASES:
    f=base/rel
    if not f.exists(): sys.stdout.write(f"{tag:<16} MISSING\n"); continue
    doc=pdfium.PdfDocument(str(f)); png=tmp/"t.png"
    doc[pg-1].render(scale=DPI/72.0).to_pil().convert("L").save(png)
    img=cv2.imread(str(png),cv2.IMREAD_GRAYSCALE)
    _,ink=cv2.threshold(img,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    k=thick_kernel_px(DPI)
    a=best_face(thick_by_opening(ink,k)); b=best_face(thick_by_stroke(ink,k))
    sys.stdout.write(f"{tag:<16}{a:>10.4f}{b:>10.4f}\n")
