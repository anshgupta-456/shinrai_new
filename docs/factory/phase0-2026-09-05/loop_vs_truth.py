"""The first graded test of the loop lane: its bound boundary against the customer's STL.

For each pair, bind a boundary (diameter or linear), convert the candidate's pixel extent
to mm at the recovered scale, and compare with the two in-plane extents of the ground-truth
solid. Thickness is not an outline property and is excluded.
"""
from __future__ import annotations
import re,sys
from pathlib import Path
F=Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (F,F/"kernel",F/"vision",F/"eval"): sys.path.insert(0,str(p))
import cv2,pypdfium2 as pdfium,httpx
from stl_ground_truth import metrics
from vision.engineering_parser.ink_loops import loop_candidates
from vision.engineering_parser import loop_binding
OCR="http://192.168.2.69:8829/ocr"; DPI=200.0; MAXP=3

def ocr(png):
    with open(png,"rb") as fh:
        r=httpx.post(OCR,files={"file":(png.name,fh.read(),"image/png")},data={"language":"japan"},timeout=240.0)
    r.raise_for_status(); return r.json().get("results") or []

base=Path(r"D:/Ansh Gupta/downloads/SHINRAI/cad_drawings/stl/stl")
tmp=Path(sys.argv[1]); tmp.mkdir(parents=True,exist_ok=True)
sys.stdout.write(f"{'pair':<20}{'bound':>7}{'implied WxH mm':>22}{'truth WxH mm':>18}{'err':>9}\n")
rows=[]
for pdf in sorted(base.glob("*.pdf")):
    stl=pdf.with_suffix(".stl")
    if not stl.exists(): continue
    t=metrics(stl); tb=sorted(t.bounds_mm,reverse=True)[:2]
    doc=pdfium.PdfDocument(str(pdf)); best=None
    for pi in range(min(len(doc),MAXP)):
        png=tmp/"v.png"
        try: doc[pi].render(scale=DPI/72.0).to_pil().convert("L").save(png)
        except Exception: continue
        cands,_n=loop_candidates(png,dpi=DPI)
        if not cands: continue
        items=ocr(png)
        img=cv2.imread(str(png),cv2.IMREAD_GRAYSCALE); h,w=img.shape[:2]
        dias=loop_binding.parse_diameters([{"text":i.get("text"),"bbox":i.get("bbox")} for i in items])
        lins=loop_binding.parse_linears(items,(w,h))
        res=loop_binding.choose_boundary(cands,dias,lins)
        if res.bound and res.mm_per_px:
            c=next(c for c in cands if c.id==res.boundary_id)
            pw=(c.px_bbox[2]-c.px_bbox[0])-c.stroke_px
            ph=(c.px_bbox[3]-c.px_bbox[1])-c.stroke_px
            got=sorted([pw*res.mm_per_px, ph*res.mm_per_px],reverse=True)
            err=max(abs(g-r)/r for g,r in zip(got,tb))
            best=(got,err,res.notes[:2],c.level)
            break
    if best:
        got,err,notes,lvl=best
        sys.stdout.write(f"{pdf.stem:<20}{'YES':>7}{f'{got[0]:.1f} x {got[1]:.1f}':>22}{f'{tb[0]:.0f} x {tb[1]:.0f}':>18}{err*100:>8.0f}%\n")
        rows.append((pdf.stem,err))
    else:
        sys.stdout.write(f"{pdf.stem:<20}{'no':>7}{'-':>22}{f'{tb[0]:.0f} x {tb[1]:.0f}':>18}{'-':>9}\n")
        rows.append((pdf.stem,None))
ok=[r for r in rows if r[1] is not None and r[1]<=0.02]
sys.stdout.write(f"\nbound: {sum(1 for r in rows if r[1] is not None)}/{len(rows)}   within 2%: {len(ok)}/{len(rows)}\n")
