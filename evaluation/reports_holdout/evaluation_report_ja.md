---
title: "SHINRAI 文書RAG 評価報告書"
date: "2026年08月21日"
organization: "スリスティバース合同会社（SHRISTYVERSE G.K）"
version: "1.0"
---

# SHINRAI 文書RAG 評価報告書

## 文書管理情報

| 項目 | 内容 |
|---|---|
| 文書名 | SHINRAI 文書RAG 評価報告書 |
| 作成日 | 2026年08月21日 |
| 作成日時（UTC） | 2026-08-21 07:25:52 UTC |
| 作成 | SHINRAI 評価フレームワーク（自動生成） |
| 発行 | スリスティバース合同会社（SHRISTYVERSE G.K） |
| 版 | 1.0 |
| 機密区分 | 社内限 |
| 評価対象 | SHINRAI Corporate 文書RAG（product: `corporate`） |

## 要旨（エグゼクティブサマリー）

- 本評価では、**61** 件の質問（データセット 1 種）に対し、SHINRAI 文書RAGパイプライン（モード `full`、検索経路 `gbrain_direct`）の性能を測定しました。
- 取込済みドキュメント **45** 件（全 **45** ページ）、OCR検証 **0/0** 件合格、失敗フラグ付き質問 **12** / 61 件です。
- 回答正答率 **0.8361**、ヒット率 **0.9508**、Recall@5 **0.9508**、引用正確率 **0.9672**、平均合計レイテンシ **23157.8 ms**（P95 43106.0 ms）です。
- OCRプレフライトは **合格**（doc_lane: ``）です。

## 1. 目的

本評価の目的は、SHINRAI オンプレミス文書RAGパイプラインについて、スキャンPDF（20〜30ページ規模）を対象とした **OCR → 索引 → 検索 → 回答 → 引用** の一連処理が設計どおり動作していることを定量的に確認し、必要に応じて **現行モデルと前回モデルの A/B 比較** により性能変化を記録することです。

## 2. 実施内容（評価プロセス）

以下の工程を順に実施しました。

| 順序 | 工程 | スクリプト | 概要 |
|---|---|---|---|
| 1 | スキャンPDFコーパス生成 | `make_scanned_pdfs.py` | 20〜30ページの画像のみPDF（OCR強制）をローカル生成 |
| 2 | OCR接続プレフライト | `check_ocr.py` | 画像のみプローブPDFを投入し、OCRレーン接続を検証 |
| 3 | データセット準備 | `prepare_dataset.py` | 評価用ドキュメント一覧・メタデータを整備 |
| 4 | ドキュメント取込 | `ingest_documents.py` | Sidecar OCR → チャンク分割 → 埋め込み → GBrain 索引 |
| 5 | OCR per-doc 検証 | `check_ocr.py` | 各スキャン文書のOCRシグナル・文字密度を確認 |
| 6 | 質問自動生成 | `generate_questions.py` | 取込後テキストから根拠付きQAをGenius LLMで生成 |
| 7 | 評価実行 | `run_evaluation.py` | 検索・回答・引用を計測（full / retrieval_only） |
| 8 | 指標集計 | `compute_metrics.py` | 回答・検索・引用・レイテンシ指標を集計 |
| 9 | 報告書生成 | `generate_report.py` | 本報告書およびグラフ・HTMLを出力 |
| 10 | A/B比較（任意） | `compare_runs.py` | 現行モデルと前回ベースライン metrics.json を比較 |

> **注記：** 本フレームワークは SHINRAI 本番コードを変更せず、既存 HTTP API のみを呼び出すクライアントです。

## 3. 測定環境および条件

| 項目 | 設定値 |
|---|---|
| API ベース URL | `http://127.0.0.1:3001` |
| 評価モード | `full` |
| 検索経路 | `gbrain_direct` |
| GBrain URL | `http://127.0.0.1:8210` |
| top_k | 8 |
| 回答F1閾値 | 0.5 |
| データセット | custom |
| OpenAI/Genius（質問生成） | `gemma-4-26B-A4B-it-Q4_0` |

## 4. OCR 接続検証結果

- **プレフライト：** 合格 （OCRシグナル: True、doc_lane: ``）
- **スキャン文書：** 0 件合格 / 0 件 （不合格 0 件）

## 5. データセットおよび取込概要

- 評価質問数：**61**（正解付き 61、検索正解付き 61）
- データセット：custom
- 取込マニフェスト：全 **45** 件（成功 45、失敗 0）
- OCR 有効（取込メタ）：**45** 件、合計 **45** ページ
- 文書別評価行数：**23**

## 6. 評価結果

### 6.1 総合指標（回答）

| 指標 | 全体 |
|---|---|
| 完全一致（Exact Match） | 0.0000 |
| トークンF1 | 0.2717 |
| 回答正答率（F1閾値以上） | 0.8361 |


### 6.2 総合指標（検索・引用）

| 指標 | 全体 |
|---|---|
| Recall@5 | 0.9508 |
| Recall@10 | 0.9672 |
| Precision@5 | 0.1902 |
| MRR | 0.8862 |
| ヒット率 | 0.9508 |
| 引用正確率 | 0.9672 |


### 6.3 データセット別指標

**回答**

| 指標 | 全体 | custom |
|---|---|---|
| 完全一致（Exact Match） | 0.0000 | 0.0000 |
| トークンF1 | 0.2717 | 0.2717 |
| 回答正答率（F1閾値以上） | 0.8361 | 0.8361 |


![回答品質](charts/answer.png)

**検索・引用**

| 指標 | 全体 | custom |
|---|---|---|
| Recall@5 | 0.9508 | 0.9508 |
| Recall@10 | 0.9672 | 0.9672 |
| Precision@5 | 0.1902 | 0.1902 |
| MRR | 0.8862 | 0.8862 |
| ヒット率 | 0.9508 | 0.9508 |
| 引用正確率 | 0.9672 | 0.9672 |


![検索品質](charts/retrieval.png)

### 6.4 文書別指標（抜粋）

| 文書 | データセット | 質問数 | 正答率 | Recall@5 | レイテンシms | 引用 |
|---|---|---|---|---|---|---|
| hw_img_en_hw2022_02_19 | custom | 3 | 1.0 | 1.0 | 30258.85 | 1.0 |
| hw_img_en_hw2022_02_20 | custom | 3 | 0.6667 | 1.0 | 17973.13 | 1.0 |
| hw_img_en_hw2022_02_22 | custom | 3 | 1.0 | 1.0 | 23323.12 | 1.0 |
| hw_img_en_hw2022_02_25 | custom | 3 | 1.0 | 1.0 | 16851.85 | 1.0 |
| hw_img_en_hw2022_02_26 | custom | 3 | 0.6667 | 0.3333 | 32706.4 | 0.3333 |
| hw_img_en_hw2022_03_IMG_20211001_134456 | custom | 3 | 1.0 | 1.0 | 18586.89 | 1.0 |
| hw_img_en_hw2022_04_IMG_20211001_134414 | custom | 3 | 0.6667 | 1.0 | 34120.67 | 1.0 |
| hw_img_en_hw2022_05_IMG_20211001_134323 | custom | 3 | 0.6667 | 1.0 | 22762.21 | 1.0 |
| hw_img_en_hw2022_06_IMG_20211001_135123 | custom | 3 | 1.0 | 1.0 | 18519.55 | 1.0 |
| hw_img_en_hw2022_07_IMG_20211001_134902 | custom | 3 | 1.0 | 1.0 | 48433.33 | 1.0 |
| hw_img_en_hw2022_09_356 | custom | 3 | 0.6667 | 1.0 | 16756.36 | 1.0 |
| hw_img_en_hw2022_10_306 | custom | 2 | 0.5 | 1.0 | 29294.1 | 1.0 |
| hw_pdf_CseGyan-Cpp-Notes-17 | custom | 2 | 1.0 | 1.0 | 15036.95 | 1.0 |
| hw_pdf_CseGyan-Cpp-Notes-18 | custom | 2 | 1.0 | 0.5 | 19852.83 | 1.0 |
| hw_pdf_CseGyan-Cpp-Notes-19 | custom | 3 | 1.0 | 1.0 | 16542.44 | 1.0 |
| hw_pdf_CseGyan-Cpp-Notes-2 | custom | 3 | 0.6667 | 1.0 | 20361.15 | 1.0 |
| hw_pdf_CseGyan-Cpp-Notes-20 | custom | 2 | 0.5 | 1.0 | 13924.28 | 1.0 |
| hw_pdf_CseGyan-Cpp-Notes-3 | custom | 3 | 1.0 | 1.0 | 18707.09 | 1.0 |
| hw_pdf_CseGyan-Cpp-Notes-4 | custom | 1 | 1.0 | 1.0 | 14105.77 | 1.0 |
| hw_pdf_CseGyan-Cpp-Notes-5 | custom | 2 | 1.0 | 1.0 | 16450.6 | 1.0 |
| hw_pdf_CseGyan-Cpp-Notes-6 | custom | 2 | 1.0 | 1.0 | 14993.47 | 1.0 |
| hw_pdf_CseGyan-Cpp-Notes-7 | custom | 3 | 1.0 | 1.0 | 17118.07 | 1.0 |
| hw_pdf_CseGyan-Cpp-Notes-9 | custom | 3 | 0.3333 | 1.0 | 40116.88 | 1.0 |


## 7. A/B 比較（現行モデル vs 前回モデル）

- ベースライン：`未設定`
- 現行：`evaluation/outputs_handwritten/metrics_holdout.json`

_ベースライン metrics.json が未設定、または compare_runs.py 未実行のため、A/B比較はありません。_

## 8. レイテンシ分析

| 指標 | 全体 | custom |
|---|---|---|
| 平均検索レイテンシ（ms） | 251.7 | 251.7 |
| retrieval_latency_p50_ms | 242.0 | 242.0 |
| retrieval_latency_p95_ms | 327.0 | 327.0 |
| retrieval_latency_p99_ms | 375.9 | 375.9 |
| 平均生成レイテンシ（ms） | 1241.0 | 1241.0 |
| generation_latency_p50_ms | 63.2600 | 63.2600 |
| generation_latency_p95_ms | 13632.4 | 13632.4 |
| generation_latency_p99_ms | 13698.6 | 13698.6 |
| 平均合計レイテンシ（ms） | 23157.8 | 23157.8 |
| total_latency_p50_ms | 17899.2 | 17899.2 |
| total_latency_p95_ms | 43106.0 | 43106.0 |
| total_latency_p99_ms | 86475.2 | 86475.2 |


![レイテンシ](charts/latency.png)

## 9. チャンク統計

| スコープ | 文書数 | 平均サイズ | 中央値 | 文書あたり | 合計 | 重複率 |
|---|---|---|---|---|---|---|
| overall | 44 | 605.0 | 479.0 | 1.98 | 87 | 0.1102 |
| custom | 44 | 605.0 | 479.0 | 1.98 | 87 | 0.1102 |


## 10. 失敗分析

失敗フラグ付き：**12** 件

| 分類 | 件数 | 構成比 |
|---|---|---|
| Wrong answer | 9 | 75.0% |
| No relevant chunk retrieved | 2 | 16.7% |
| Wrong retrieval | 1 | 8.3% |

### 10.1 良好事例（上位）

| データセット | F1 | 質問 | 期待 | 予測 |
|---|---|---|---|---|
| custom | 0.774 | According to the document page 64, what is the definition of Inheritance? | when One Class Access the property (data member and member function) of another Class | Inheritance is defined as when one class accesses the property (data member and member function) of another class [1]. |
| custom | 0.722 | In the C++ Tutorials document by W. I, what is the sequence of data types provided for implicit casting? | Char → Sort in → Int → unsigned in → long ind → float → double → long double etc. | The sequence of data types provided for implicit casting is Char → Sort in → Int → unsigned in → long ind → float → double → long double etc. [1] |
| custom | 0.69 | According to the text regarding film production income, when do film producers take the biggest part of their money? | from first days and weeks of showing films in cinema | Film producers take the biggest part of their money from the first days and weeks of showing films in cinema [1]. |
| custom | 0.667 | In the 2007 Wrying Test 1 report regarding European goods transportation, what percentage of manufactured goods were transported by rail? | 15% | 15% [1]. |
| custom | 0.667 | In the 2005 data regarding goods transported in Eastern Europe, what percentage of metal goods was delivered by rail? | 35% | 35% [1] |
| custom | 0.667 | In the 2008 report on goods transported between countries in Eastern Europe, what percentage of metals were delivered by rail? | 35% | 35% [1]. |
| custom | 0.667 | According to the notes by Kailash Joshi, what is the definition of Encapsulation? | Binding (or wrapping) Code and data together into a Single Unit | According to the notes by Kailash Joshi, Encapsulation is the binding or wrapping of code and data together into a single unit [1]. |
| custom | 0.643 | According to the CSE Gyan C++ Tutorials, what is the definition of a Token? | The Smallest element of a program that is meaningful to the compiler | A Token is the smallest element of a program that is meaningful to the compiler and acts as the building blocks of a program [1]. |
| custom | 0.579 | According to the C++ Tutorials document by W. I, what is the definition of Type Casting or Type Conversion? | a Conversion from one Primitive data type to another primitive data type | According to the C++ Tutorials document by W. I, Type Casting or Type Conversion is basically a conversion from one primitive data type to another primitive dat |
| custom | 0.545 | In the C++ Tutorials document, what is the syntax provided for a single line comment? | // single line comment | The syntax provided for a single line comment is `//` [1]. |
| custom | 0.5 | What tools are used in C++ to achieve abstraction according to the Kailiah software notes? | abstract Class and interface | To achieve abstraction in C++, abstract Class and interface are used [1]. |
| custom | 0.476 | In the 1998 Australian school qualification comparison diagram, what percentage of men obtained a higher degree compared to women? | 60% the men and 10% the women | 60% of men and 10% of women obtained the highest level of education—the hapers degree grad [1]. |
| custom | 0.462 | According to the C++ Tutorials document, what is the syntax used for an output statement? | cout << "output statement"; | The syntax used for an output statement is cout << "output statement"; [1]. |
| custom | 0.457 | Based on the text containing the identifier 'armlin', why is C++ considered a mid-level programming language? | We can do both Systems Programming and build large-scale user application | C++ is considered a mid-level programming language because it allows you to perform both Systems Programming and build large-scale user applications [1]. |
| custom | 0.455 | In the document associated with 'Camlin', how does the text describe the portability of C++ programs? | can be in many machines with little bit or no change | C++ programs are described as "Machine Independent or Portable" [1]. The text states that they can be in many machines with little or no change, but notes that  |
| custom | 0.4 | According to the 2007 Wrying Test 1 data, how many times more machinery was transported by rail than by road in Europe? | six times more | Machinery was transported by rail six times more than by road [1]. |
| custom | 0.4 | According to the 1998 Australian data, what was the percentage difference between men and women in undergraduate qualifications? | 71% the women and 85% the men | The percentage difference in undergraduate qualifications between men and women was 14%, with 71% for women and 85% for men [1]. |
| custom | 0.4 | According to the chart regarding past school qualifications in Australia in compliance with gender 1999, what percentage of men have a vocational diploma? | nearly 90% | Nearly 90% of men have a vocational diploma [1]. |
| custom | 0.333 | According to the text 'The best people's of fans always stay true when money', what do some discussions like? | Tarantino | Some discussions like Tarantino [1]. |
| custom | 0.333 | In the C++ Tutorials document, what is the value assigned to the double variable x? | 1.2 | The value assigned to the `double` variable `x` is 1.2 [1]. |


### 10.2 失敗事例（上位）

| データセット | 理由 | 質問 | 期待 | 予測 | F1 |
|---|---|---|---|---|---|
| custom | No relevant chunk retrieved | What region is listed in the text for the year 2223? | the European Union | I cannot find any mention of the year 2223 in the provided text. All available documents refer to FY2023. | 0.0 |
| custom | Wrong answer | In the text discussing musician and film producer income, from what source do musicians take their biggest benefit? | concerts | Musicians and producers receive a large amount of money from participating in shows, programs, and advertisements [1]. | 0.0 |
| custom | Wrong answer | Based on the 1605 eastern Europe data, what percentage of metals is transferred by road? | 196 | I cannot find a specific percentage for the amount of metals transferred by road in the 1605 data provided. The available text [1] only mentions that there is a "triple higher percentage of metals transferred by rail" compared to the figures for another mode of transportation, but it does not provid | 0.0 |
| custom | Wrong answer | In the 2005 Eastern Europe transport data, what percentage of machinery goods was transported by road? | 12 per cent | 2% [1]. | 0.0 |
| custom | Wrong answer | In the 1998 Australian comparison of qualifications, what was the percentage of women who achieved a bachelor's degree? | 35% | 47% [2] | 0.0 |
| custom | Wrong answer | In the 1999 Australian school qualifications data, what is the percentage of women who have a bachelor's degree? | 55% | The provided data for 1999 states that the percentage of women with a bachelor's degree is "155% is 47%" [1], which appears to be a misread or typographical error in the source. | 0.0 |
| custom | Wrong answer | What are the three names listed at the end of the CSE Gyan C++ Tutorials document? | Gomlin, Camlin, Kalish Jothi |  | 0.0 |
| custom | No relevant chunk retrieved | In which world region does the text discuss changes in the unemployment rate for the year 2014? | the European Union | The provided texts discuss changes in the unemployment rate between 2014 and 2015 for several world regions:  *   **Middle East**: The rate decreased, dropping from 27% in 2014 to 9.6% in 2015 [1], or from 17% in 2014 to 9.6% in 2015 [7]. *   **Latin America**: The rate declined, specifically from 8 | 0.034 |
| custom | Wrong answer | According to the C++ Tutorials document, what is the definition of a Class provided by Kailish 2014? | the building blocks that leads to object-oriented programming | According to [1], a class is a user-defined data type that holds its own data members and member functions, which can be accessed and used by creating an instance of that class. | 0.105 |
| custom | Wrong answer | In the CSE Gyan C++ Tutorials, what are the specific examples provided for keywords that include 'auto' and 'double'? | auto, cause, double, break, close, if, for, goto, do, long, static, void, return, int switch, union, while, char etc. | For the keywords mentioned in the CSE Gyan C++ Tutorials:  *   **auto**: The text lists **auto** as a keyword (a reserved word with a fixed meaning) [1], but it does not provide a specific usage example for it. *   **double**: A specific example is provided in an explicit type casting demonstration  | 0.111 |
| custom | Wrong retrieval | What specific brand name is mentioned twice in the C++ Tutorials document? | Camlin | The brand name mentioned twice in the C++ Tutorials document is Camlin [1, 2, 4, 5, 6, 7, 8]. | 0.111 |
| custom | Wrong answer | In the C++ Tutorials document, what is the specific syntax used to define the main method? | return-type main() | The specific syntax for the main method in C++ includes a return type, the name `main`, parentheses `()`, and an opening bracket `{` [1]. Examples from the tutorials demonstrate the usage of `int main()` [2, 3]. | 0.2 |


## 11. 判定（合否）

設定した基準値に対する総合判定は以下のとおりです。

| 判定項目 | 測定値 | 基準 | 判定 |
|---|---|---|---|
| 回答正答率 | 0.8361 | ≥ 0.60 | 合格 |
| ヒット率 | 0.9508 | ≥ 0.70 | 合格 |
| 引用正確率 | 0.9672 | ≥ 0.70 | 合格 |
| P95合計レイテンシ（ms） | 43106.0 | ≤ 20000 ms | 不合格 |


## 12. 考察

本結果は、指定コーパスおよび自動生成質問に基づく **再現可能なベンチマーク** です。スキャンPDF評価では OCR 品質が検索・回答の上限要因となり得るため、第4章 OCR 検証と第10章 失敗分析を併せて解釈してください。A/B 比較はモデル切替前後の相対変化の記録であり、単独の絶対合格判定には用いません。

## 13. 改善提案

- 2 件で関連チャンクが取得できませんでした。索引カバレッジを確認してください。
- P95 合計レイテンシが高い（43106.0 ms > 20000 ms）。大規模スイープでは retrieval_only モードの利用を検討してください。

## 14. 付録

### 14.1 出力ファイル一覧

| 名称 | パス |
|---|---|
| 質問一覧 | `evaluation\outputs_handwritten\questions_holdout.csv` |
| 取込マニフェスト | `evaluation\outputs_handwritten\ingest_manifest.csv` |
| 評価結果 | `evaluation\outputs_handwritten\results_holdout.csv` |
| 指標JSON | `evaluation\outputs_handwritten\metrics_holdout.json` |
| OCRレポート | `evaluation\outputs_handwritten\ocr_report.csv` |
| A/B比較CSV | `evaluation\outputs_handwritten\ab_comparison_holdout.csv` |
| ドキュメント別指標 | `evaluation\outputs_handwritten\document_metrics_holdout.csv` |
| 失敗分析 | `evaluation\outputs_handwritten\failure_analysis_holdout.csv` |
| チャンク統計 | `evaluation\outputs_handwritten\chunk_statistics_holdout.csv` |


### 14.2 設定スナップショット（metrics.json 内 config）

```json
{
  "f1_threshold": 0.5,
  "k_values": [
    5,
    10
  ],
  "primary_k": 5,
  "percentiles": [
    50,
    95,
    99
  ],
  "semantic_enabled": false,
  "numeric_tolerant": true,
  "numeric_rel_tol": 0.01,
  "numeric_abs_tol": 0.5,
  "span_containment": true
}
```

---

*以上*
