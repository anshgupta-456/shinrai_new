# SHINRAI RAG — Evaluation Report

_Generated 2026-08-21T07:25:52+00:00 · mode `full` · retrieval via `gbrain_direct`_

## 1. Executive Summary

- Evaluated **61** questions across **1** dataset(s) in `full` mode (retrieval via `gbrain_direct`).
- Answer accuracy (F1≥0.5): **0.8361** · Exact Match 0.0000 · token-F1 0.2717.
- Retrieval: Hit Rate **0.9508** · Recall@5 0.9508 · Recall@10 0.9672 · MRR 0.8862.
- Citation accuracy **0.9672** · avg total latency 23157.8 ms · P95 43106.0 ms.
- Failures flagged: **12** / 61.

## 2. Dataset Summary

- Questions: **61** (with gold answer: 61, with retrieval ground-truth: 61)
- Datasets: custom
- Documents evaluated: 23

## 3. Overall Metrics

**Answer**

| metric | overall |
|---|---|
| exact_match | 0.0000 |
| token_f1 | 0.2717 |
| answer_accuracy | 0.8361 |
| numeric_accuracy | 0.8710 |


**Retrieval**

| metric | overall |
|---|---|
| recall@5 | 0.9508 |
| recall@10 | 0.9672 |
| precision@5 | 0.1902 |
| mrr | 0.8862 |
| hit_rate | 0.9508 |
| citation_accuracy | 0.9672 |


## 4. Metrics per Dataset

**Answer**

| metric | overall | custom |
|---|---|---|
| exact_match | 0.0000 | 0.0000 |
| token_f1 | 0.2717 | 0.2717 |
| answer_accuracy | 0.8361 | 0.8361 |
| numeric_accuracy | 0.8710 | 0.8710 |


![Answer quality](charts/answer.png)


**Retrieval**

| metric | overall | custom |
|---|---|---|
| recall@5 | 0.9508 | 0.9508 |
| recall@10 | 0.9672 | 0.9672 |
| precision@5 | 0.1902 | 0.1902 |
| mrr | 0.8862 | 0.8862 |
| hit_rate | 0.9508 | 0.9508 |
| citation_accuracy | 0.9672 | 0.9672 |


![Retrieval quality](charts/retrieval.png)


**Retrieval health (lane usage — degraded mode)**

| metric | overall | custom |
|---|---|---|
| dense_used_rate | 1.0000 | 1.0000 |
| rerank_used_rate | 1.0000 | 1.0000 |
| degraded_rate | 0.0000 | 0.0000 |
| abstain_rate | 0.0000 | 0.0000 |


_`dense_used_rate`/`rerank_used_rate` = fraction of queries where that lane fired; `degraded_rate` = a lane silently fell back (embed/rerank down); `abstain_rate` = honest no-evidence responses._


## 5. Metrics per Document

| document | dataset | n | accuracy | recall@5 | latency_ms | citation_acc |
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


## 6. Latency Analysis

| metric | overall | custom |
|---|---|---|
| avg_retrieval_latency_ms | 251.7 | 251.7 |
| retrieval_latency_p50_ms | 242.0 | 242.0 |
| retrieval_latency_p95_ms | 327.0 | 327.0 |
| retrieval_latency_p99_ms | 375.9 | 375.9 |
| avg_generation_latency_ms | 1241.0 | 1241.0 |
| generation_latency_p50_ms | 63.2600 | 63.2600 |
| generation_latency_p95_ms | 13632.4 | 13632.4 |
| generation_latency_p99_ms | 13698.6 | 13698.6 |
| avg_total_latency_ms | 23157.8 | 23157.8 |
| total_latency_p50_ms | 17899.2 | 17899.2 |
| total_latency_p95_ms | 43106.0 | 43106.0 |
| total_latency_p99_ms | 86475.2 | 86475.2 |


![Latency](charts/latency.png)


## 7. Chunk Statistics

| scope | docs | avg_size | median_size | avg/doc | total | dup_ratio | avg_retrieved_len | overlap_chars |
|---|---|---|---|---|---|---|---|---|
| overall | 44 | 605.0 | 479.0 | 1.98 | 87 | 0.1102 | 605.0 | 55.3 |
| custom | 44 | 605.0 | 479.0 | 1.98 | 87 | 0.1102 | 605.0 | 55.3 |


_Chunk sizes / duplicates / overlap are observed via retrieved chunks; chunk count per document is exact (ingest manifest)._


## 8. Failure Analysis

Total flagged failures: **12**

| category | count | share |
|---|---|---|
| Wrong answer | 9 | 75.0% |
| No relevant chunk retrieved | 2 | 16.7% |
| Wrong retrieval | 1 | 8.3% |


**Status taxonomy (M0)** — every sample classified (61 total):

| status | count | share |
|---|---|---|
| PASS | 50 | 82.0% |
| RETRIEVAL_MISS | 2 | 3.3% |
| GENERATION_WRONG | 9 | 14.8% |


## 9. Top Improvements (best-answered)

| dataset | F1 | question | expected | predicted |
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


## 10. Top Failures

| dataset | reason | question | expected | predicted | F1 |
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


## 11. Recommendations

- 2 question(s) retrieved no relevant chunk at all — an indexing/coverage gap rather than ranking; verify those docs indexed.
- P95 total latency is high (43106.0 ms > 20000): use `retrieval_only` mode for large sweeps, or profile generation latency.
