# Spec — multi-level candidates: a sheet nests containers, so propose at every level

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-05** · Status: **SPEC — feasibility-checked on two pages, not built**
Extends `LOOP-CANDIDATE-LANE-SPEC-2026-09-05.md` §2.1. Evidence for the problem: that
document's §12.1 and §13.2, and `PHASE2-INK-LANE-DIAGNOSIS-2026-09-05.md`.

---

## 1. The problem, stated exactly

The loop lane fills every enclosed region **once, globally**, and takes the connected
components of the result. That produces candidates at **one** level, and a drawing sheet
nests several:

```
page  ─►  sheet frame / form border  ─►  drawing panel  ─►  THE PART  ─►  bore, holes
```

Every container swallows what it contains when filled. Measured on `182-260302`, twice:

| fix | what happened |
|---|---|
| as built | the **form border** filled and became the only candidate, 0.776 of the page |
| + frame guard (§12) | border rejected → **no candidate at all**; the part was inside the table mass |
| + table-cell guard (§13) | 21 candidates, top is the **drawing panel** (0.571) — **the part absent** |

Three guards, three different containers, and the part never appears. It will not be fixed
by a fourth: **each sheet nests a different number of containers**, so no absolute depth,
size or coverage rule separates a container from a part. A guard tuned to reject the panel
on this sheet rejects a legitimately large part on the next.

---

## 2. What was rejected first, and why

**Raw contour-tree holes.** `cv2.findContours(RETR_TREE)` on the sealed ink gives the exact
nesting for free — odd-depth contours are enclosed white regions, one per loop — so the
obvious design is to take each as a candidate. Measured on the ring:

```
enclosed white regions = 26
largest: 816 x 745 px, circularity 0.169     <- the true part is a 949 px disc, circularity 0.878
```

The enclosed region inside `Ø61` is the annulus and bore **cut into fragments** by the
centrelines and the bolt circle, so its contour is a ragged shape three-quarters the size of
the part. **Filling is what makes a clean boundary**, and a raw hole is not filled. So the
levels must each be filled, not merely enumerated. The tree is still the right map of the
nesting; it is not the candidate.

---

## 3. The design: recursion, not a fourth guard

**Treat every container candidate as a new page.**

```
candidates(image, level):
    solids ← seal · fill · bridge · despur          (unchanged, §2.1 of the loop spec)
    for each solid component C:
        emit C as a candidate at `level`
        if C is a CONTAINER and level < MAX_LEVEL:
            crop the image to C's bbox, INSET by the boundary stroke so C's own
            outline becomes the crop's border and stops being a candidate
            candidates(crop, level + 1)              ← recurse
```

The inset is the mechanism: what was a container's boundary becomes the page border of the
sub-image, and the existing border rejection removes it. Everything inside is then analysed
by the same code with nothing above it — which is precisely the situation the lane already
handles well.

### 3.1 Feasibility — measured

Cropping `182` to its drawing panel and re-running the **unchanged** lane:

| | result |
|---|---|
| candidate 1 | **686 × 721 px, 13 inner regions — the 80 × 80 plate, R5 corners** |
| candidate 2 | **520 × 90 px — the side view**, as its own candidate |

Picture: `phase0-2026-09-05/182-recursion-finds-the-plate-and-side-view.png` (red = plate,
green = side view). Both are surfaced where global filling produced neither. The side view
arriving separately is a bonus the multi-view work in the plan's Phase 3 wants anyway.

The plate's outline is **imperfect** — it bulges where dimension lines attach and is notched
on the right where the 60.1 / 40 / 80 rows meet it. It is a candidate, not a verified
outline, and §6's gates decide whether that is good enough.

### 3.2 What makes a candidate a container

Recursion is attempted, not assumed. A candidate is worth recursing into when **all** hold:

* `area_frac ≥ CONTAINER_MIN_FRAC` (0.05) — a small blob contains nothing worth finding;
* it has `≥ CONTAINER_MIN_INNER` (3) inner regions — something is drawn inside it;
* `level < MAX_LEVEL` (3) — page → frame → panel → part is the deepest real sheet seen.

These bound the work; they do not decide anything about the part. A container that turns out
to hold nothing simply contributes no children.

### 3.3 What the candidate record gains

| field | meaning |
|---|---|
| `level` | 0 for the page, 1 inside a container, … |
| `parent` | the candidate id this one was found inside |
| `page_offset` | the crop's origin, so every polygon is reported in **page** coordinates |

Coordinates are normalised to the **page**, never the crop — a candidate whose polygon is
relative to a sub-image would silently corrupt every downstream mask and binding.

---

## 4. Binding across levels

Unchanged in mechanism (`choose_boundary`), with one addition and one prohibition.

**Addition — dedupe.** The same part can appear at two levels (as a component at level *n*
and again inside its container at *n+1*). Two candidates whose polygons agree at IoU ≥ 0.9
are one candidate; keep the **deeper** one, which is the one analysed with less above it,
and record the merge.

**Prohibition — level is not a rank.** Deeper is not more likely to be the part: a plate on
a bare sheet is level 0, and the same plate on a form is level 2. Binding decides, exactly as
§4.1 of the loop spec requires. **A candidate nothing binds to is still not a part**, at any
level, and the lane still returns no boundary rather than the largest or the deepest.

---

## 5. Cost, and the caps that bound it

Each level is another full pass (seal, fill, bridge, despur, components) over a sub-image.
Sub-images shrink, so the total is bounded by roughly `MAX_LEVEL` page-passes in the worst
case, but the candidate list can grow multiplicatively.

* `MAX_LEVEL` 3, `CONTAINER_MIN_FRAC` 0.05, `CONTAINER_MIN_INNER` 3 as above;
* the existing `MAX_CANDIDATES` (24) becomes a **total across levels**, applied after dedupe
  and ordered by area within level — and **`log()` what was dropped**, because a silent cap
  reads as "these were all the candidates";
* measure wall-clock per page before defaulting on: the ink lane runs on every page and this
  multiplies it.

---

## 6. Gates

1. **`182` regression, the reason this exists:** the 80 × 80 plate is a candidate, and the
   side view is a separate candidate.
2. **The ring does not regress:** `Ø61` still binds at level 0, circularity ≥ 0.85.
3. **No new false boundaries:** every gate-4 assertion holds unchanged — no binding, no
   boundary — and dedupe never promotes an unbound candidate.
4. **Bound rate on the 39 printed files** against today's **10 %**. This is the number the
   change exists to move.
5. **Cost:** median added wall-clock per page recorded, and a ceiling agreed before default-on.
6. **Goldens:** outline IoU ≥ 0.9 against hand-verified outlines — still Phase 2's real gate,
   still blocked on §7 item 2 of the plan.

Gates 1–5 are runnable when built. **Gate 6 is not**, and it remains the one that decides
whether any of this is correct rather than merely more productive.

---

## 7. Honest status

The recursion in §3 was checked by **cropping by hand** to one container on one page and
re-running the existing lane. It is not implemented: there is no container test, no dedupe,
no level bookkeeping, no coordinate remapping — and coordinate remapping is where this kind
of change usually goes wrong.

Three structural fixes today each doubled the bound rate (1 → 2 → 4 of 39) and none of them
was validated against a verified outline. This one would be the fourth. **The lane's history
in these documents records five preprocessing hypotheses that looked reasonable and were
wrong**, which is the argument for getting the ten golden stubs before building this, not
after.
