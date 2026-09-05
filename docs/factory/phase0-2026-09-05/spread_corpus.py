from __future__ import annotations
import json, sys
from pathlib import Path
FACTORY = Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (FACTORY, FACTORY/"kernel", FACTORY/"vision"): sys.path.insert(0,str(p))
import cv2, numpy as np, pypdfium2 as pdfium
DPI=200.0
def spread(img):
    _,ink=cv2.threshold(img,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    minlen=max(20,int(round(8.0*DPI/25.4)))
    segs=cv2.HoughLinesP(ink,1,np.pi/720.0,threshold=50,minLineLength=minlen,maxLineGap=3)
    if segs is None or len(segs)<8: return None
    segs=segs[:,0,:]
    dx=segs[:,2]-segs[:,0]; dy=segs[:,3]-segs[:,1]; L=np.hypot(dx,dy)
    ang=np.degrees(np.arctan2(dy,dx))%90.0
    hist,edges=np.histogram(ang,bins=180,range=(0,90),weights=L)
    dom=(edges[hist.argmax()]+edges[hist.argmax()+1])/2.0
    d=np.abs(ang-dom); d=np.minimum(d,90.0-d); tot=L.sum()
    w1=float(L[d<=1.0].sum()/tot); w5=float(L[d<=5.0].sum()/tot)
    return {"n":int(len(segs)),"w1":w1,"w5":w5,"spread":w5-w1}
base=Path(r"D:\Ansh Gupta\downloads\SHINRAI\cad_drawings"); tmp=Path(sys.argv[1]); tmp.mkdir(parents=True,exist_ok=True)
tiers={"easy":"簡単-20260905T074322Z-1-001","standard":"普通-20260905T074324Z-1-001","complex":"複雑-20260905T074356Z-1-001"}
rows=[]
for tier,folder in tiers.items():
    for pdf in sorted((base/folder).rglob("*.pdf")):
        doc=pdfium.PdfDocument(str(pdf)); best=None
        for pi in range(min(len(doc),4)):
            png=tmp/"s.png"
            try: doc[pi].render(scale=DPI/72.0).to_pil().convert("L").save(png)
            except Exception: continue
            s=spread(cv2.imread(str(png),cv2.IMREAD_GRAYSCALE))
            if s and (best is None or s["n"]>best["n"]): best=s; best["page"]=pi+1
        if best: rows.append({"tier":tier,"name":pdf.name,**best})
json.dump(rows,open(sys.argv[2],"w",encoding="utf-8"),indent=2,ensure_ascii=False)
vals=sorted(r["spread"] for r in rows)
sys.stdout.write(f"n={len(rows)} files with >=8 segments\n")
sys.stdout.write("spread deciles: "+" ".join(f"{vals[int(q*(len(vals)-1))]:.3f}" for q in [0,.1,.2,.3,.4,.5,.6,.7,.8,.9,1])+"\n")
for lo,hi in ((0,.02),(.02,.05),(.05,.10),(.10,.20),(.20,1.01)):
    c=[r for r in rows if lo<=r["spread"]<hi]
    sys.stdout.write(f"  spread [{lo:.2f},{hi:.2f}): {len(c):>3}  " + ", ".join(r["name"][:16] for r in c[:4]) + "\n")
