from __future__ import annotations
import re,sys
from pathlib import Path
F=Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (F,F/"kernel",F/"vision"): sys.path.insert(0,str(p))
import cv2,pypdfium2 as pdfium,httpx
from vision.engineering_parser.ink_loops import loop_candidates
from vision.engineering_parser import loop_binding
from factory_kernel.dimension_binding import PositionedLinear, bind_plate_extent
OCR="http://192.168.2.69:8829/ocr"; DPI=200.0
_NUM=re.compile(r"^\s*(\d{1,4}(?:\.\d{1,2})?)\s*$")
base=Path(r"D:\Ansh Gupta\downloads\SHINRAI\cad_drawings"); tmp=Path(sys.argv[1]); tmp.mkdir(parents=True,exist_ok=True)
CASES=[("簡単-20260905T074322Z-1-001/簡単/143-260702-6003-CAD-143_熊谷理機工業　株式会社_66390001_0001.pdf",1),
       ("簡単-20260905T074322Z-1-001/簡単/182-260302-1823-NAM-88280001_0001.pdf",1)]
for rel,pg in CASES:
    f=base/rel
    if not f.exists(): sys.stdout.write(f"MISSING {rel}\n"); continue
    doc=pdfium.PdfDocument(str(f)); png=tmp/"w.png"
    doc[pg-1].render(scale=DPI/72.0).to_pil().convert("L").save(png)
    with open(png,"rb") as fh:
        items=httpx.post(OCR,files={"file":("p.png",fh.read(),"image/png")},data={"language":"japan"},timeout=180.0).json().get("results") or []
    img=cv2.imread(str(png),cv2.IMREAD_GRAYSCALE); h,w=img.shape[:2]
    nums=[(i.get("text"),i.get("bbox")) for i in items if _NUM.match(str(i.get("text") or ""))]
    sys.stdout.write(f"\n{f.name[:40]}  ocr_items={len(items)} bare_numbers={len(nums)}\n")
    sys.stdout.write("   sample texts: "+", ".join(repr(str(i.get('text'))[:10]) for i in items[:12])+"\n")
    lins=[PositionedLinear(value=float(_NUM.match(t).group(1)),bbox=(b[0]/w,b[1]/h,b[2]/w,b[3]/h)) for t,b in nums if b]
    cands,_n=loop_candidates(png,dpi=DPI)
    sys.stdout.write(f"   candidates={len(cands)}\n")
    for c in sorted(cands,key=lambda c:-c.area_frac)[:3]:
        eb=bind_plate_extent(c.bbox,lins)
        sys.stdout.write(f"     {c.id} area={c.area_frac:.4f} bbox={[round(v,3) for v in c.bbox]} -> w={eb.width.value if eb.width else None} h={eb.height.value if eb.height else None} cand={eb.candidates} notes={list(eb.notes)[:3]}\n")
