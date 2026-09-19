"""Spec gate 3, for real: how many PRINTED drawings get a BOUND boundary?

Uses the live PaddleOCR server on the H200 (:8829) for the numbers, the loop lane for the
geometry, and choose_boundary for the answer. A file counts only when a callout actually
binds — never because a candidate exists.
"""
from __future__ import annotations
import json, re, sys
from pathlib import Path
F=Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (F, F/"kernel", F/"vision"): sys.path.insert(0,str(p))
import cv2, numpy as np, pypdfium2 as pdfium, httpx
from vision.engineering_parser.ink_loops import loop_candidates
from vision.engineering_parser.ink_faces import part_face
from vision.engineering_parser.sketch_verdict import page_verdict
from vision.engineering_parser import loop_binding
from factory_kernel.dimension_binding import PositionedLinear
OCR="http://192.168.2.69:8829/ocr"; DPI=200.0; MAXP=3
_NUM=re.compile(r"^\s*(\d{1,4}(?:\.\d{1,2})?)\s*$")

def ocr(png):
    try:
        with open(png,"rb") as fh:
            r=httpx.post(OCR,files={"file":(png.name,fh.read(),"image/png")},data={"language":"japan"},timeout=180.0)
        r.raise_for_status(); return r.json().get("results") or []
    except Exception as e:
        return [{"__error__":str(e)[:80]}]

def linears_from(items,w,h):
    # the module's own parser now: NFKC-folded, so full-width digits are not invisible
    return loop_binding.parse_linears(items,(w,h))

base=Path(r"D:\Ansh Gupta\downloads\SHINRAI\cad_drawings"); tmp=Path(sys.argv[1]); tmp.mkdir(parents=True,exist_ok=True)
tiers={"easy":"簡単-20260905T074322Z-1-001","standard":"普通-20260905T074324Z-1-001","complex":"複雑-20260905T074356Z-1-001"}
rows=[]
for tier,folder in tiers.items():
    for pdf in sorted((base/folder).rglob("*.pdf")):
        doc=pdfium.PdfDocument(str(pdf))
        row={"tier":tier,"name":pdf.name,"verdict":"unknown","bound":False,"how":None,"face":False,"mm_per_px":None,"notes":[]}
        for pi in range(min(len(doc),MAXP)):
            png=tmp/"g3.png"
            try: doc[pi].render(scale=DPI/72.0).to_pil().convert("L").save(png)
            except Exception: continue
            v=page_verdict(png,dpi=DPI)
            if row["verdict"]=="unknown": row["verdict"]=v.verdict
            if part_face(png,dpi=DPI)[0]: row["face"]=True
            cands,_n=loop_candidates(png,dpi=DPI)
            if not cands: continue
            items=ocr(png)
            if items and "__error__" in items[0]:
                row["notes"]=[items[0]["__error__"]]; continue
            img=cv2.imread(str(png),cv2.IMREAD_GRAYSCALE); h,w=img.shape[:2]
            dias=loop_binding.parse_diameters([{"text":i.get("text"),"bbox":i.get("bbox")} for i in items])
            lins=linears_from(items,w,h)
            res=loop_binding.choose_boundary(cands,dias,lins)
            if res.bound:
                row.update(bound=True,mm_per_px=round(res.mm_per_px,5) if res.mm_per_px else None,
                           how="diameter" if any(n.startswith("anchor=") for n in res.notes) else "linear",
                           notes=res.notes[:3])
                break
            row["notes"]=res.notes[:3]
        rows.append(row)
        sys.stdout.write(f"{row['verdict']:<8} {'BOUND('+str(row['how'])+')' if row['bound'] else 'unbound':<16} {row['name'][:34]}\n"); sys.stdout.flush()
json.dump(rows,open(sys.argv[2],"w",encoding="utf-8"),indent=2,ensure_ascii=False)
sys.stdout.write("\n=== GATE 3 (real OCR, real binding) ===\n")
sys.stdout.write(f"{'verdict':<9}{'files':>7}{'ink_faces':>11}{'BOUND':>8}{'  by dia/lin'}\n")
for v in ("printed","mixed","sketch","unknown"):
    g=[r for r in rows if r["verdict"]==v]
    if not g: continue
    f=sum(1 for r in g if r["face"]); b=[r for r in g if r["bound"]]
    d=sum(1 for r in b if r["how"]=="diameter"); l=sum(1 for r in b if r["how"]=="linear")
    sys.stdout.write(f"{v:<9}{len(g):>7}{f:>6} {100*f//len(g):>3}%{len(b):>4} {100*len(b)//len(g):>3}%   {d}/{l}\n")
