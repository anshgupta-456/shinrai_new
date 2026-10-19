"""Scan fixtures whose ground truth is EXACT because the text is drawn from known strings (needs Pillow + numpy).

The silver-GT fixtures (make_scan_fixture.py) take their truth from a born-digital PDF's text layer, which can miss most of a page
(085.gt.txt holds ~1,400 of ~2,000 real characters), so a correct reading scores a low precision. Here the page is rendered from the
strings that are also written to <name>.gt.txt, so recall AND precision are real. Each fixture also lists the exact facts a business
user would copy out of it (ids, amounts, dates, addresses) in <name>.facts.json; the run scores those separately.

  python3 eval/make_exact_fixtures.py --out eval/fixtures_exact [--sans NotoSansCJK-Regular.ttc --serif NotoSerifCJK-Regular.ttc]
"""
from __future__ import annotations

import argparse
import io
import json
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, M = 2480, 3508, 200  # A4 at 300 dpi
FONT_DIR = "/usr/share/fonts/opentype/noto/"


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


class Page:
    def __init__(self):
        self.img = Image.new("RGB", (W, H), "white")
        self.d = ImageDraw.Draw(self.img)
        self.y = M

    def line(self, text: str, f, gap=26, x=M, fill="black"):
        self.d.text((x, self.y), text, font=f, fill=fill)
        self.y += f.size + gap

    def table(self, rows: list[list[str]], f, col_w: list[int]):
        row_h = f.size + 44
        x0 = M
        for r, row in enumerate(rows):
            x = x0
            for c, cell in enumerate(row):
                self.d.rectangle([x, self.y, x + col_w[c], self.y + row_h], outline="black", width=3)
                self.d.text((x + 18, self.y + 20), cell, font=f, fill="black")
                x += col_w[c]
            self.y += row_h
        self.y += 30


def scan_look(img: Image.Image, seed: int) -> Image.Image:
    """Rotated a little, tinted paper, blurred, noisy and JPEG-compressed: a phone/copier scan, not a render."""
    rnd = random.Random(seed)
    img = img.rotate(rnd.uniform(0.8, 1.2) * rnd.choice([-1, 1]), resample=Image.BICUBIC, fillcolor="white", expand=False)
    arr = np.asarray(img).astype(np.float32)
    arr = arr * np.array([0.96, 0.95, 0.90], dtype=np.float32)
    arr += np.random.default_rng(seed).normal(0, 7, arr.shape)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.7))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=50)
    return Image.open(io.BytesIO(buf.getvalue())).convert("RGB")


def save(out: Path, name: str, pages: list[Image.Image], gt: list[str], facts: list[str]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    pages[0].save(out / f"{name}.scan.pdf", "PDF", resolution=300.0, save_all=True, append_images=pages[1:])
    (out / f"{name}.gt.txt").write_text("\n".join(gt) + "\n", encoding="utf-8")
    (out / f"{name}.facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=1), encoding="utf-8")


def invoice_ja(sans: str):
    f, big = font(sans, 44), font(sans, 72)
    p = Page()
    gt: list[str] = []

    def L(text, ff=f, **kw):
        p.line(text, ff, **kw)
        gt.append(text)

    L("請求書", big, gap=50)
    L("請求書番号: INV-2026-00410")
    L("発行日: 2026年10月17日")
    L("支払期限: 2026年11月30日")
    L("株式会社シュリスティバース 御中")
    L("〒100-0001 東京都千代田区千代田1-1")
    L("TEL: 03-1234-5678")
    L("下記の通りご請求申し上げます。", gap=40)
    rows = [["品名", "数量", "単価", "金額"],
            ["OCRサーバー保守費用", "3", "¥120,000", "¥360,000"],
            ["文書解析ライセンス", "12", "¥45,000", "¥540,000"],
            ["導入サポート作業", "8", "¥48,000", "¥384,000"]]
    p.table(rows, f, [900, 300, 450, 450])
    gt.extend(" ".join(r) for r in rows)
    L("小計 ¥1,284,000")
    L("消費税(10%) ¥128,400")
    L("合計金額 ¥1,412,400")
    L("お振込先: みずほ銀行 渋谷支店 普通 1234567", gap=40)
    L("備考: 振込手数料は貴社にてご負担ください。")
    L("担当: 山田 太郎 (yamada@example.co.jp)")
    facts = ["INV-2026-00410", "2026年10月17日", "2026年11月30日", "03-1234-5678", "¥360,000", "¥540,000", "¥384,000",
             "¥1,284,000", "¥128,400", "¥1,412,400", "1234567", "yamada@example.co.jp", "〒100-0001", "株式会社シュリスティバース"]
    return [p.img], gt, facts


def contract_en(sans: str):
    f, big = font(sans, 44), font(sans, 64)
    pages, gt = [], []
    p = Page()

    def L(text, ff=f, **kw):
        p.line(text, ff, **kw)
        gt.append(text)

    L("SERVICE AGREEMENT", big, gap=50)
    L("Purchase order PO-2026-7781 | Effective date: 30 November 2026")
    L("1. Scope. The Supplier shall provide document processing services to the Customer")
    L("   on the terms below. Fees are USD 48,500.00 per year, payable within 30 days.")
    L("2. Late payment. Overdue amounts accrue interest at 2.5% per month until paid.")
    L("3. Contacts. Billing questions: billing@shristyverse.example.com or +81 3 1234 5678.")
    L("4. Terms. The full terms are published at https://shristyverse.example.com/terms.")
    L("5. Term and renewal. This agreement runs for 24 months from the effective date and")
    L("   renews for successive 12 month periods unless either party gives 90 days notice.")
    L("6. Liability. Total liability is limited to the fees paid in the 12 months before", gap=40)
    L("   the claim, and excludes indirect or consequential loss of any kind.")
    pages.append(p.img)
    p = Page()
    L("7. Data. Customer data stays on the Customer's premises and is never sent to a third party.")
    L("8. Governing law. This agreement is governed by the laws of Japan.")
    L("Signed for the Supplier: K. Gupta    Date: 17 October 2026")
    L("Signed for the Customer: A. Tanaka   Date: 19 October 2026")
    pages.append(p.img)
    facts = ["PO-2026-7781", "30 November 2026", "USD 48,500.00", "2.5%", "billing@shristyverse.example.com", "+81 3 1234 5678",
             "https://shristyverse.example.com/terms", "24 months", "90 days", "17 October 2026", "19 October 2026"]
    return pages, gt, facts


def minutes_mixed(serif: str, sans: str):
    f, big = font(serif, 44), font(serif, 64)
    fs = font(sans, 44)
    p = Page()
    gt: list[str] = []

    def L(text, ff=f, **kw):
        p.line(text, ff, **kw)
        gt.append(text)

    L("週次ミーティング議事録 / Weekly Meeting Minutes", big, gap=50)
    L("日時 Date: 2026-10-17 15:00 - 16:00")
    L("出席者 Attendees: Gupta, 田中, Suzuki, 山田")
    L("議題 Agenda: OCR並列化 (parallel OCR) と RAG 精度の確認", gap=40)
    rows = [["Task", "Owner", "Due", "Status"],
            ["OCR並列化", "Gupta", "2026-10-24", "進行中 (In progress)"],
            ["精度レポート", "田中", "2026-10-31", "未着手 (Not started)"],
            ["Embedder 512 tokens", "Suzuki", "2026-11-07", "完了 (Done)"]]
    p.table(rows, fs, [700, 450, 520, 760])
    gt.extend(" ".join(r) for r in rows)
    L("決定事項 Decisions:")
    L("1. 3プロセスのOCRを本番に展開する (Deploy 3 OCR processes to production).")
    L("2. 次回レビューは 2026-11-14 に実施。予算 JPY 2,400,000 を承認。")
    facts = ["2026-10-17", "15:00", "2026-10-24", "2026-10-31", "2026-11-07", "2026-11-14", "JPY 2,400,000", "Gupta", "Suzuki",
             "田中", "山田", "進行中", "完了", "512 tokens"]
    return [scan_look(p.img, 7)], gt, facts


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="eval/fixtures_exact")
    ap.add_argument("--sans", default=FONT_DIR + "NotoSansCJK-Regular.ttc")
    ap.add_argument("--serif", default=FONT_DIR + "NotoSerifCJK-Regular.ttc")
    a = ap.parse_args()
    out = Path(a.out)
    save(out, "a_invoice_ja", *invoice_ja(a.sans))
    save(out, "b_contract_en", *contract_en(a.sans))
    save(out, "c_minutes_mixed_scanlook", *minutes_mixed(a.serif, a.sans))
    print("wrote", sorted(p.name for p in out.iterdir()))


if __name__ == "__main__":
    main()
