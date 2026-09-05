"""No weight filter at all: what does the FULL ink enclose?"""
from __future__ import annotations
import sys
from pathlib import Path
FACTORY = Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (FACTORY, FACTORY/"kernel", FACTORY/"vision"): sys.path.insert(0,str(p))
import cv2, numpy as np, pypdfium2 as pdfium
from vision.engineering_parser.ink_faces import MIN_FACE_FRAC, MAX_FACE_FRAC, MAX_SPAN_FRAC, thick_kernel_px
DPI=200.0

def faces(mask, topn=3):
    h,w=mask.shape[:2]; page=float(w*h)
    if int(cv2.countNonZero(mask))==0: return []
    bg=(mask==0).astype(np.uint8)
    n,_l,stats,_c=cv2.connectedComponentsWithStats(bg,connectivity=4)
    out=[]
    for lab in range(1,n):
        x,y,cw,ch,area=(int(v) for v in stats[lab][:5])
        if x==0 or y==0 or x+cw>=w or y+ch>=h: continue
        if cw/w>MAX_SPAN_FRAC and ch/h>MAX_SPAN_FRAC: continue
        f=area/page
        if MIN_FACE_FRAC<=f<=MAX_FACE_FRAC: out.append(f)
    return sorted(out,reverse=True)[:topn]

CASES=[
 ("ring 233(fail)","簡単-20260905T074322Z-1-001/簡単/233-260402-9654-NGN-64350001_0001.pdf",1),
 ("054   (fail)","簡単-20260905T074322Z-1-001/簡単/054-260302-7031-DUY-DUY-88370001_0001.pdf",1),
 ("074   (fail)","簡単-20260905T074322Z-1-001/簡単/074-260302-7013-DUY-074-大富精機-DUY-88250001_0001.pdf",1),
 ("179p2 (fail)","複雑-20260905T074356Z-1-001/複雑/179-260302-3634-FD-54070001_0001.pdf",2),
 ("013   (hand)","普通-20260905T074324Z-1-001/普通/013-260303-4586-HT-90210001_0001.pdf",1),
 ("250   (OK)","簡単-20260905T074322Z-1-001/簡単/250-260625-969-BIN-250-CAD-250_鈴木缶機工業株式会社_82640001_0001.pdf",1),
 ("182   (OK)","簡単-20260905T074322Z-1-001/簡単/182-260302-1823-NAM-88280001_0001.pdf",1),
]
base=Path(r"D:\Ansh Gupta\downloads\SHINRAI\cad_drawings"); tmp=Path(sys.argv[1]); tmp.mkdir(parents=True,exist_ok=True)
sys.stdout.write(f"{'case':<16}{'thick(now)':>26}{'full ink':>26}\n")
for tag,rel,pg in CASES:
    f=base/rel
    if not f.exists(): sys.stdout.write(f"{tag:<16} MISSING\n"); continue
    doc=pdfium.PdfDocument(str(f)); png=tmp/"f.png"
    doc[pg-1].render(scale=DPI/72.0).to_pil().convert("L").save(png)
    img=cv2.imread(str(png),cv2.IMREAD_GRAYSCALE)
    _,ink=cv2.threshold(img,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    k=thick_kernel_px(DPI)
    o=cv2.morphologyEx(ink,cv2.MORPH_OPEN,cv2.getStructuringElement(cv2.MORPH_RECT,(k,k)))
    thick=cv2.dilate(o,cv2.getStructuringElement(cv2.MORPH_RECT,(3,3)),iterations=1)
    # full ink, sealed only against antialiasing pinholes
    sealed=cv2.morphologyEx(ink,cv2.MORPH_CLOSE,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(3,3)))
    a=faces(thick); b=faces(sealed)
    sys.stdout.write(f"{tag:<16}{str([round(x,4) for x in a]):>26}{str([round(x,4) for x in b]):>26}\n")
