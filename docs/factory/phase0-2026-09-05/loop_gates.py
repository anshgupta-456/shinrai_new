"""Spec gates 2 and 3 for the loop lane, on the real corpus. Geometry only, no OCR."""
from __future__ import annotations
import json, sys
from pathlib import Path
F=Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (F, F/"kernel", F/"vision"): sys.path.insert(0,str(p))
import cv2, numpy as np, pypdfium2 as pdfium
from vision.engineering_parser.ink_faces import part_face
from vision.engineering_parser.ink_loops import loop_candidates
from vision.engineering_parser.sketch_verdict import page_verdict
DPI=200.0; MAXP=6

def poly_iou(a,b,shape):
    m1=np.zeros(shape,np.uint8); m2=np.zeros(shape,np.uint8)
    cv2.fillPoly(m1,[np.array(a,np.int32)],255); cv2.fillPoly(m2,[np.array(b,np.int32)],255)
    inter=int(cv2.countNonZero(cv2.bitwise_and(m1,m2))); uni=int(cv2.countNonZero(cv2.bitwise_or(m1,m2)))
    return inter/uni if uni else 0.0

base=Path(r"D:\Ansh Gupta\downloads\SHINRAI\cad_drawings"); tmp=Path(sys.argv[1]); tmp.mkdir(parents=True,exist_ok=True)
tiers={"easy":"簡単-20260905T074322Z-1-001","standard":"普通-20260905T074324Z-1-001","complex":"複雑-20260905T074356Z-1-001"}
rows=[]
for tier,folder in tiers.items():
    for pdf in sorted((base/folder).rglob("*.pdf")):
        doc=pdfium.PdfDocument(str(pdf))
        best={"tier":tier,"name":pdf.name,"face":False,"loop":False,"iou":None,"verdict":"unknown","circ":None,"area":None}
        for pi in range(min(len(doc),MAXP)):
            png=tmp/"g.png"
            try: doc[pi].render(scale=DPI/72.0).to_pil().convert("L").save(png)
            except Exception: continue
            v=page_verdict(png,dpi=DPI)
            if best["verdict"]=="unknown": best["verdict"]=v.verdict
            face,_fn=part_face(png,dpi=DPI)
            cands,_cn=loop_candidates(png,dpi=DPI)
            top=max(cands,key=lambda c:c.area_frac) if cands else None
            if face and not best["face"]:
                best["face"]=True
                if cands:
                    img=cv2.imread(str(png),cv2.IMREAD_GRAYSCALE); h,w=img.shape[:2]
                    fp=[(x*w,y*h) for x,y in face.polygon]
                    # BEST over the candidate SET, not the largest: the spec's premise is
                    # that binding picks, so the question is whether the right region is
                    # present at all — "largest" is the heuristic this lane exists to drop.
                    best["iou"]=round(max(poly_iou(fp,[(x*w,y*h) for x,y in c.polygon],(h,w)) for c in cands),3)
                    best["iou_top"]=round(poly_iou(fp,[(x*w,y*h) for x,y in top.polygon],(h,w)),3) if top else None
                    best["rank"]=1+sorted(range(len(cands)),key=lambda i:-poly_iou(fp,[(x*w,y*h) for x,y in cands[i].polygon],(h,w)))[0]
            if top and not best["loop"]:
                best["loop"]=True; best["circ"]=round(top.circularity,3); best["area"]=round(top.area_frac,4)
            if best["face"] and best["loop"]: break
        rows.append(best)
json.dump(rows,open(sys.argv[2],"w",encoding="utf-8"),indent=2,ensure_ascii=False)
def pct(a,b): return f"{100*a//b if b else 0}%"
sys.stdout.write("GATE 3 — a boundary candidate at all, by sketch verdict\n")
sys.stdout.write(f"{'verdict':<9}{'files':>7}{'ink_faces':>11}{'loop lane':>11}\n")
for v in ("printed","mixed","sketch","unknown"):
    g=[r for r in rows if r["verdict"]==v]
    if not g: continue
    f=sum(1 for r in g if r["face"]); l=sum(1 for r in g if r["loop"])
    sys.stdout.write(f"{v:<9}{len(g):>7}{f:>6} {pct(f,len(g)):>4}{l:>6} {pct(l,len(rows and g)):>4}\n")
f=sum(1 for r in rows if r["face"]); l=sum(1 for r in rows if r["loop"])
sys.stdout.write(f"{'ALL':<9}{len(rows):>7}{f:>6} {pct(f,len(rows)):>4}{l:>6} {pct(l,len(rows)):>4}\n")
ious=[r["iou"] for r in rows if r["iou"] is not None]
sys.stdout.write(f"\nGATE 2 — agreement with ink_faces where it fires (n={len(ious)})\n")
if ious:
    ious.sort()
    sys.stdout.write(f"  IoU min={ious[0]:.3f} median={ious[len(ious)//2]:.3f} max={ious[-1]:.3f}\n")
    sys.stdout.write(f"  >=0.95: {sum(1 for i in ious if i>=0.95)}  >=0.80: {sum(1 for i in ious if i>=0.80)}  <0.50: {sum(1 for i in ious if i<0.50)}\n")
