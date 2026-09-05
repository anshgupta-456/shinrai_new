from __future__ import annotations
import sys
from pathlib import Path
FACTORY = Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (FACTORY, FACTORY/"kernel", FACTORY/"vision"): sys.path.insert(0,str(p))
import cv2, numpy as np, pypdfium2 as pdfium
from vision.engineering_parser.ink_faces import MIN_FACE_FRAC, MAX_FACE_FRAC, MAX_SPAN_FRAC
DPI=200.0
pdf=Path(sys.argv[1]); pg=int(sys.argv[2]); out=Path(sys.argv[3]); tag=sys.argv[4]
doc=pdfium.PdfDocument(str(pdf))
pil=doc[pg-1].render(scale=DPI/72.0).to_pil().convert("L")
png=out/f"{tag}_raw.png"; pil.save(png)
img=cv2.imread(str(png),cv2.IMREAD_GRAYSCALE)
_,ink=cv2.threshold(img,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
sealed=cv2.morphologyEx(ink,cv2.MORPH_CLOSE,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(3,3)))
h,w=sealed.shape[:2]; page=float(w*h)
bg=(sealed==0).astype(np.uint8)
n,labels,stats,_c=cv2.connectedComponentsWithStats(bg,connectivity=4)
best=None
for lab in range(1,n):
    x,y,cw,ch,area=(int(v) for v in stats[lab][:5])
    if x==0 or y==0 or x+cw>=w or y+ch>=h: continue
    if cw/w>MAX_SPAN_FRAC and ch/h>MAX_SPAN_FRAC: continue
    f=area/page
    if MIN_FACE_FRAC<=f<=MAX_FACE_FRAC and (best is None or f>best[0]): best=(f,lab)
vis=cv2.cvtColor(img,cv2.COLOR_GRAY2BGR)
if best:
    mask=(labels==best[1]).astype(np.uint8)*255
    cnts,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(vis,cnts,-1,(0,0,255),4)
    sys.stdout.write(f"{tag}: face frac={best[0]:.4f}\n")
else:
    sys.stdout.write(f"{tag}: no face\n")
cv2.imwrite(str(out/f"{tag}.png"), cv2.resize(vis,(w//2,h//2)))
