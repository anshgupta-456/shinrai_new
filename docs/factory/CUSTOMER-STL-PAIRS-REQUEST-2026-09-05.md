# Request to the customer: 15–20 drawing + STL pairs

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-05** · Status: **draft for the founder to send** — not sent.
Why: `CAD-ARCHITECTURE-PLAN-2026-09-05.md` §7 item 1, now the blocking gate per
`PHASE0-BOX-RUN-2026-09-05.md`.

The Japanese text is the one to send; the English is the same letter for internal reading.
Placeholders in 〔brackets〕. §4 is a one-page spec that can be attached or pasted below the
signature. §5 is internal only — do not send.

---

## 1. Japanese (the letter to send)

**件名：図面と加工済み部品データ（STL）ご提供のお願い**

〔会社名〕
〔部署名〕〔お名前〕様

いつも大変お世話になっております。
スリスティバース合同会社の〔氏名〕でございます。

現在開発を進めております図面自動読み取り機能につきまして、その精度を客観的に測定する
ための評価用データをお願いできればと存じます。

**■ 現状について（率直に申し上げます）**

現在お預かりしております「図面＋STL」の対データは、5件のみでございます。
直近の測定（2026年9月4日）では、弊社が生成した3D形状が実物と一致したものは
**5件中0件**という結果でした。

原因はそれぞれ個別に特定できており、対策も進めております。
ただ、5件という件数では、**「対策が効いたのか」「たまたまその5件に当たっただけなのか」
を区別することができません。**
また、5件では簡単・普通・複雑それぞれの精度を分けて把握することもできない状況です。

数字を都合よく見せるのではなく、正直に測定し、改善を数字で確認しながら進めてまいりたい
と考えております。そのために必要な件数と難易度の幅を確保させていただきたく、
今回のお願いに至った次第でございます。

**■ お願いの内容**

具体的には、**図面と、その図面から実際に加工された部品の3Dデータ（STL）を対にしたもの**
を、**15〜20件**ほどご提供いただけないでしょうか。

**■ お願いしたいもの（2点のみ）**

1. 図面（PDF）— 実際にお受け取りになった状態のままで結構です。
2. その図面から加工された部品のSTLファイル（mm単位）。

**■ 追加の作業は一切不要です**

寸法の書き出し、注釈の追加、ファイルの整理などは必要ございません。
すでにお手元にあるファイルを、そのままお送りいただくだけで十分です。
弊社側で図面とSTLを突き合わせて自動的に採点いたしますので、正解を人手で
ご用意いただく必要がないことが、この方法の利点でございます。

**■ 選定のお願い**

難易度が偏りますと測定の意味が薄れてしまいますので、可能な範囲で以下の配分を
目安にお選びいただけますと大変助かります。

| 難易度 | ご提供いただきたい件数 |
|---|---|
| 簡単 | 6〜8件 |
| 普通 | 6〜8件 |
| 複雑 | 4〜6件 |

**■ 対応付けについて**

図面とSTLのファイル名の先頭部分を揃えていただけますと、そのまま取り込めます。
（例：`bracket.pdf` と `bracket.stl`）
ファイル名の変更が難しい場合は、「この図面にはこのSTL」という対応を一行ずつ
ご記載いただくだけで結構です。こちらで対応付けいたします。

**■ 1点だけご確認をお願いしたい事項**

図面の内容と実際の加工内容に相違がある場合（現場でのご判断による変更、
お客様との調整による寸法変更など）は、その旨を一言お知らせいただけますと幸いです。
図面どおりに読めているかを測る目的のため、相違の有無が分かりませんと
評価を誤ってしまう可能性がございます。

また、1枚の図面に複数の部品（①②③など）が描かれているものが含まれる場合は、
STLがどの部品に対応するかをお知らせください。

**■ （もし可能であれば）CAD出力のPDFについて**

スキャンされた図面よりも、CADから直接PDFとして出力された図面のほうが、
線や寸法を正確に読み取ることができます。
今回お選びいただく中に、CAD出力のPDFが残っているものがございましたら、
スキャン版ではなくそちらをお送りいただけますと、より精度の高い測定が可能になります。
（スキャン版しかない場合は、そのままで全く問題ございません。）

**■ データの取り扱い**

お預かりしたデータは、弊社内の閉じた環境（オンプレミス）でのみ使用いたします。
外部のクラウドサービス等に送信することは一切ございません。
評価が完了しました後は、ご指示に応じて削除、または返却いたします。

お忙しいところ恐縮ですが、ご検討のほど何卒よろしくお願い申し上げます。

〔署名〕

---

## 2. English (same letter, for internal reading)

**Subject: Request for drawing + machined-part (STL) pairs**

Dear 〔name〕,

We are developing the automatic drawing-reading capability, and to measure its accuracy
objectively we would like to ask for evaluation data.

**Where we stand, candidly**

We currently hold only five drawing + STL pairs. At the most recent measurement
(4 September 2026), the number of those where the solid we generated matched the actual
part was **zero of five**.

We have identified the individual causes and are working through each of them. But with
five pairs we **cannot tell whether a fix worked or whether we simply got lucky on those
five** — nor can we see the accuracy of easy, standard and complex drawings separately.

We would rather measure ourselves honestly and watch the number move than present a
flattering one. Securing enough pairs, across enough difficulty, is what this request is
for.

**What we are asking for**

Specifically: **15–20 pairs, each being one drawing together with the 3D data (STL) of the
part actually machined from it.**

**What we need — two things only**

1. The drawing (PDF), exactly as you received it.
2. The STL of the part machined from that drawing, in millimetres.

**No additional work is required.** No dimensions to write out, no annotation, no tidying
of files. Sending the files you already have is enough. We score the drawing against the
STL automatically, so nobody has to prepare an answer key by hand — that is the point of
asking this way.

**Selection.** So the measurement is not skewed by difficulty, we would be grateful if the
selection could roughly follow: **easy 6–8 · standard 6–8 · complex 4–6.**

**Pairing.** If the drawing and the STL share the same filename stem (`bracket.pdf` /
`bracket.stl`) we can ingest them directly. If renaming is inconvenient, a one-line list
saying which STL belongs to which drawing is entirely sufficient.

**One thing to confirm.** Where the machined part differs from the drawing — a change made
on the shop floor, or a dimension agreed with the client afterwards — please tell us. We are
measuring whether we read the drawing correctly, so an unflagged deviation would make us
score ourselves wrong.

And where a single sheet carries several parts (①②③), please say which part the STL is.

**If available: CAD-exported PDFs.** We can read lines and dimensions far more accurately
from a PDF exported directly from CAD than from a scan. If any of the drawings you select
still exist as CAD-exported PDFs, sending those rather than the scanned versions would give
us a considerably better measurement. If only scans exist, that is perfectly fine.

**Handling.** The data is used only inside our own closed on-premises environment and is
never sent to any external cloud service. When the evaluation is complete we will delete or
return it as you prefer.

With thanks,
〔signature〕

---

## 3. Why 15–20, and why pairs

Worth having ready if they ask "why not just tell us what you need to know?":

A drawing on its own tells us nothing about whether we read it correctly — someone has to
decide what the right answer was, which costs an engineer an hour per drawing and puts our
own interpretation in the answer key. **A drawing plus the part that was actually machined
from it is a graded exam with the answers attached, at zero labelling cost.** We compare the
solid we produce against theirs: envelope, then volume, then internal features.

Fifteen to twenty is the smallest number that supports a per-tier gate: with 4–6 complex
pairs a single failure moves the complex rate by ~20 points, which is coarse but honest;
below that a rate is not a measurement. We currently have five.

---

## 4. Attachment — the one-page spec

Small enough to paste under the signature. Everything here is what the scorer actually
requires, nothing aspirational.

**日本語**

- STL形式：バイナリ・ASCIIのどちらでも構いません。
- 単位：**mm**。
- 1ファイルにつき1部品。アセンブリ（組立体）ではなく、単体の部品としてお願いします。
- 閉じたメッシュ（水密）でお願いします。開いたメッシュでは体積が正しく計算できません。
- **向きは問いません。** 部品が寝ていても立っていても、同じ部品として扱います。
- 図面は受領時のままのPDFで結構です。ページ数が多い場合（メールの転送履歴など）、
  図面が何ページ目にあるかをお知らせいただけると助かりますが、必須ではありません。

**English**

- STL: binary or ASCII, either is fine.
- Units: **millimetres**.
- One part per file — a single solid, not an assembly.
- A closed (watertight) mesh; volume cannot be computed from an open mesh.
- **Orientation does not matter** — a part modelled on its side is treated as the same part.
- The drawing as a PDF, as received. If it has many pages (a forwarded email thread, say),
  telling us which page holds the drawing is helpful but not required.

---

## 5. Internal notes — do not send

**The 0/5 is in the letter, by your decision (2026-09-05).** It sits in its own section
directly after the greeting, before the ask, so it functions as the reason for the request
rather than as a confession appended to it. Three things make it land that way:

* **The causes are stated as known.** "原因はそれぞれ個別に特定できており、対策も進めて
  おります" is true — `STL-RESCORE-2026-09-04.md` classifies all five, and every one has a
  code-side answer as of 2026-09-05. Without that sentence the number reads as helplessness.
* **The argument is n, not the score.** The load-bearing line is that five pairs cannot
  distinguish a real fix from luck, and cannot break accuracy out per tier. That is exactly
  what more pairs buy, so the bad number motivates the specific ask instead of raising a
  general doubt.
* **It is offered, not extracted.** "数字を都合よく見せるのではなく" — leading with an
  unflattering number is a credibility move, and it only works if we say it first.

Be ready for the obvious follow-up: *"if it is 0/5, is this worth continuing?"* The honest
answer, straight from `STL-RESCORE-2026-09-04.md` §1.1 — **1 pipeline defect (since fixed),
1 partial, 3 genuine reading failures.** None of it structural. The strongest single fact:
on `complex_1` the geometry was read **exactly** right (495 × 660 × 6 against a truth of
495 × 660 × 6) and the part failed only because hole enumeration ran away to 152 — which the
feature cap now bounds. Thickness was correct wherever it was read at all.

The fixes shipped on 2026-09-05 are unmeasured *precisely because* there are only five
pairs. That is the case for more data, not less. Do not promise a number by a date —
nothing has been measured on real drawings yet.

**If it needs to come out again**, delete the 現状について / "Where we stand" section from
each version; nothing else in the letter depends on it.

**Where each requirement comes from.**

| Ask | Source |
|---|---|
| mm, closed mesh, one solid, binary or ASCII | `eval/stl_ground_truth.py` — `metrics()` parses both, volume is a signed-tetrahedron sum over a closed mesh |
| orientation does not matter | `compare()` sorts the bounds before comparing, and reports orientation mismatch separately |
| matching filename stems | `eval/run_stl_gate.py` `find_pairs()` matches by stem, case-insensitively; unpaired files are reported, never silently dropped |
| tier spread 6–8 / 6–8 / 4–6 | the release gate is per-tier (easy ≥ 80 % / standard ≥ 60 % / complex ≥ 40 %) |
| flag drawing↔part deviations | otherwise a correct read scores as a failure against a part that was changed after the drawing |
| which ① part the STL is | multi-part sheets are the `complex_2` failure class; `part_catalog` needs to know which part it is being graded on |
| CAD-exported PDFs where they exist | measured 2026-09-05: only 4 of 69 real drawings are vector, 0 of the complex tier — the exact-ink lane is currently starved |

**When the pairs arrive.**

1. Drop them in one folder — `find_pairs` walks it recursively, so their own structure is fine.
2. `python eval/run_stl_gate.py --pairs <folder>` for the baseline score.
3. Then the real Phase 0: bring up the API with `FACTORY_ALLOW_SWITCH_OVERRIDES=1` and run
   `python eval/phase0_ab.py --pairs <folder> --jobs-dir <FACTORY_DATA_DIR>` — but size the
   configs against `gpurun --status` first. Four configs × 20 pairs is 80 VLM jobs and the
   box meters ~90 GPU-h/week; check the remaining budget before committing to all four.
4. Only then can `MIN_VIEW_IOU` be calibrated — it needs PASS and FAIL rows to separate, and
   today's run had no PASS rows at all.

**The other two asks in plan §7** are unchanged and independent of this letter: two hours of
an engineer to verify ten golden stubs, and box access. The golden-stub ask goes to an
engineer on our side or theirs — it is not part of this request and would dilute it.
