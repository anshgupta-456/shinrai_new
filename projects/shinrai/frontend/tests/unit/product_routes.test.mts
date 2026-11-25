// Unit tests for src/lib/product-routes.ts
//
// Pure module: no network/db/subprocess/fs/time — already hermetic and deterministic.
// We test every exported symbol, every branch, happy paths, edge/boundary inputs,
// fail-closed paths, and the Edu⟂Corp separation invariant (no leakage between products).
//
// Run:
//   node --experimental-strip-types --test tests/unit/product_routes.test.mts

import { test } from "node:test";
import assert from "node:assert/strict";

import {
    PRODUCT_SLUGS,
    productToSlug,
    slugToProduct,
    productBase,
    productPath,
    parseProductFromPath,
    ownerProductForSegment,
    redirectProductForPath,
    pinnedShellRedirect,
    CORP_ONLY_SEGMENTS,
    EDU_ONLY_SEGMENTS,
    FACTORY_ONLY_SEGMENTS,
} from "../../src/lib/product-routes.ts";

// ---------------------------------------------------------------------------
// PRODUCT_SLUGS — the canonical slug list
// ---------------------------------------------------------------------------

test("PRODUCT_SLUGS contains corporate, education, and factory in order", () => {
    assert.deepEqual([...PRODUCT_SLUGS], ["corporate", "education", "factory"]);
    assert.equal(PRODUCT_SLUGS.length, 3);
});

test("PRODUCT_SLUGS has no extraneous / leaked products", () => {
    // Edu⟂Corp separation at the routing layer: only these two SKUs exist.
    assert.equal(PRODUCT_SLUGS.includes("corporate" as never), true);
    assert.equal(PRODUCT_SLUGS.includes("education" as never), true);
    assert.equal(PRODUCT_SLUGS.includes("admin" as never), false);
    assert.equal(PRODUCT_SLUGS.includes("" as never), false);
});

// ---------------------------------------------------------------------------
// productToSlug — Product -> ProductSlug (total over the Product union)
// ---------------------------------------------------------------------------

test("productToSlug maps education -> education", () => {
    assert.equal(productToSlug("education"), "education");
});

test("productToSlug maps corporate -> corporate", () => {
    assert.equal(productToSlug("corporate"), "corporate");
});

test("productToSlug is total — every Product slug round-trips", () => {
    for (const slug of PRODUCT_SLUGS) {
        // slug is a valid Product value as well (same string set).
        assert.equal(productToSlug(slug), slug);
    }
});

test("productToSlug fail-closed: any non-education value defaults to corporate", () => {
    // The implementation is `product === "education" ? "education" : "corporate"`.
    // Anything that is not literally "education" must NOT silently become education
    // (which would be a cross-product leak). It falls back to corporate.
    assert.equal(productToSlug("anything" as never), "corporate");
    assert.equal(productToSlug("EDUCATION" as never), "corporate"); // case-sensitive
    assert.equal(productToSlug(" education" as never), "corporate"); // whitespace
    assert.equal(productToSlug("education " as never), "corporate");
    assert.equal(productToSlug(null as never), "corporate");
    assert.equal(productToSlug(undefined as never), "corporate");
    assert.equal(productToSlug(0 as never), "corporate");
});

// ---------------------------------------------------------------------------
// slugToProduct — string -> Product | null (fail-closed parser)
// ---------------------------------------------------------------------------

test("slugToProduct maps corporate -> corporate", () => {
    assert.equal(slugToProduct("corporate"), "corporate");
});

test("slugToProduct maps education -> education", () => {
    assert.equal(slugToProduct("education"), "education");
});

test("slugToProduct fail-closed: unknown slug -> null", () => {
    assert.equal(slugToProduct("admin"), null);
    assert.equal(slugToProduct("Corporate"), null); // case-sensitive
    assert.equal(slugToProduct("EDUCATION"), null);
    assert.equal(slugToProduct(""), null);
    assert.equal(slugToProduct(" corporate"), null);
    assert.equal(slugToProduct("corporate "), null);
    assert.equal(slugToProduct("corporate/email"), null);
    assert.equal(slugToProduct("教育"), null); // JA — slugs are canonical Latin
});

test("slugToProduct round-trips with productToSlug for both products", () => {
    for (const slug of PRODUCT_SLUGS) {
        const product = slugToProduct(slug);
        assert.notEqual(product, null);
        assert.equal(productToSlug(product!), slug);
    }
});

// ---------------------------------------------------------------------------
// productBase — Product -> "/<slug>"
// ---------------------------------------------------------------------------

test("productBase returns slash-prefixed slug", () => {
    assert.equal(productBase("corporate"), "/corporate");
    assert.equal(productBase("education"), "/education");
});

test("productBase fail-closed default routes to /corporate", () => {
    assert.equal(productBase("rogue" as never), "/corporate");
});

// ---------------------------------------------------------------------------
// productPath — Product + segment -> "/<slug>/<segment>"
// ---------------------------------------------------------------------------

test("productPath joins base and bare segment", () => {
    assert.equal(productPath("corporate", "email"), "/corporate/email");
    assert.equal(productPath("education", "grading"), "/education/grading");
});

test("productPath strips a single leading slash from segment", () => {
    assert.equal(productPath("corporate", "/email"), "/corporate/email");
    assert.equal(productPath("education", "/exams"), "/education/exams");
});

test("productPath strips only ONE leading slash (regex ^\\/ )", () => {
    // The regex /^\//  removes a single leading slash; a double slash leaves one behind.
    assert.equal(productPath("corporate", "//email"), "/corporate//email");
});

test("productPath with empty segment yields trailing slash", () => {
    assert.equal(productPath("corporate", ""), "/corporate/");
    assert.equal(productPath("education", ""), "/education/");
});

test("productPath with lone slash segment collapses to trailing slash", () => {
    assert.equal(productPath("corporate", "/"), "/corporate/");
});

test("productPath preserves nested segments untouched", () => {
    assert.equal(productPath("corporate", "files/123"), "/corporate/files/123");
    assert.equal(productPath("education", "/exams/new"), "/education/exams/new");
});

test("productPath preserves query/hash and JA segments verbatim", () => {
    assert.equal(productPath("corporate", "brain?q=信頼"), "/corporate/brain?q=信頼");
    assert.equal(productPath("education", "grading#top"), "/education/grading#top");
});

test("productPath fail-closed default base for unknown product", () => {
    assert.equal(productPath("rogue" as never, "email"), "/corporate/email");
});

// ---------------------------------------------------------------------------
// parseProductFromPath — pathname -> Product | null
// ---------------------------------------------------------------------------

test("parseProductFromPath matches bare product root", () => {
    assert.equal(parseProductFromPath("/corporate"), "corporate");
    assert.equal(parseProductFromPath("/education"), "education");
});

test("parseProductFromPath matches product root with trailing slash", () => {
    assert.equal(parseProductFromPath("/corporate/"), "corporate");
    assert.equal(parseProductFromPath("/education/"), "education");
});

test("parseProductFromPath matches product with sub-segments", () => {
    assert.equal(parseProductFromPath("/corporate/email"), "corporate");
    assert.equal(parseProductFromPath("/education/grading/new"), "education");
    assert.equal(parseProductFromPath("/corporate/brain?q=x"), "corporate");
});

test("parseProductFromPath fail-closed: non-product paths -> null", () => {
    assert.equal(parseProductFromPath("/"), null);
    assert.equal(parseProductFromPath(""), null);
    assert.equal(parseProductFromPath("/login"), null);
    assert.equal(parseProductFromPath("/settings"), null);
});

test("parseProductFromPath requires the boundary: prefix-only must NOT match", () => {
    // /^\/(corporate|education)(\/|$)/ — the (\/|$) guards against substring leaks.
    assert.equal(parseProductFromPath("/corporated"), null);
    assert.equal(parseProductFromPath("/educational"), null);
    assert.equal(parseProductFromPath("/corporate-x"), null);
});

test("parseProductFromPath requires a leading slash (anchored ^\\/)", () => {
    assert.equal(parseProductFromPath("corporate"), null);
    assert.equal(parseProductFromPath("corporate/email"), null);
});

test("parseProductFromPath is case-sensitive (canonical slugs only)", () => {
    assert.equal(parseProductFromPath("/Corporate"), null);
    assert.equal(parseProductFromPath("/EDUCATION/grading"), null);
});

test("parseProductFromPath does not match product slug deeper in path (Edu⟂Corp anchor)", () => {
    // A corporate path must never be parsed as education just because the
    // education slug appears later in the URL — anchoring prevents cross-product leak.
    assert.equal(parseProductFromPath("/corporate/education"), "corporate");
    assert.equal(parseProductFromPath("/education/corporate"), "education");
    assert.equal(parseProductFromPath("/foo/corporate"), null);
});

test("parseProductFromPath round-trips with productBase", () => {
    for (const slug of PRODUCT_SLUGS) {
        const product = slugToProduct(slug)!;
        const base = productBase(product);
        assert.equal(parseProductFromPath(base), product);
    }
});

// ---------------------------------------------------------------------------
// CORP_ONLY_SEGMENTS / EDU_ONLY_SEGMENTS — the separation invariant
// ---------------------------------------------------------------------------

test("FACTORY_ONLY_SEGMENTS holds exactly the factory-only surfaces", () => {
    assert.equal(FACTORY_ONLY_SEGMENTS.has("cases"), true);
    assert.equal(FACTORY_ONLY_SEGMENTS.has("drawings"), true);
    assert.equal(FACTORY_ONLY_SEGMENTS.has("sketch"), true);
    assert.equal(FACTORY_ONLY_SEGMENTS.has("quotes"), true);
    assert.equal(FACTORY_ONLY_SEGMENTS.size, 4);
});

test("CORP_ONLY_SEGMENTS holds exactly the corporate-only surfaces", () => {
    assert.equal(CORP_ONLY_SEGMENTS.has("email"), false); // email is shared by Corporate + FACTORY
    assert.equal(CORP_ONLY_SEGMENTS.has("calendar"), true);
    assert.equal(CORP_ONLY_SEGMENTS.has("meetings"), true);
    assert.equal(CORP_ONLY_SEGMENTS.has("projects"), true); // Projects (docs/PROJECTS-PLAN.md) are Corporate only
    assert.equal(CORP_ONLY_SEGMENTS.size, 3);
});

test("EDU_ONLY_SEGMENTS holds exactly the education-only surfaces", () => {
    assert.equal(EDU_ONLY_SEGMENTS.has("grading"), true);
    assert.equal(EDU_ONLY_SEGMENTS.has("exams"), true);
    assert.equal(EDU_ONLY_SEGMENTS.size, 2);
});

test("Corp⟂Factory separation: factory-only segments never appear in corp-only set", () => {
    for (const seg of FACTORY_ONLY_SEGMENTS) {
        assert.equal(
            CORP_ONLY_SEGMENTS.has(seg),
            false,
            `factory-only segment "${seg}" must not appear in corp-only set`,
        );
    }
});

test("Edu⟂Corp separation: the two segment sets are disjoint (zero leak)", () => {
    for (const seg of CORP_ONLY_SEGMENTS) {
        assert.equal(
            EDU_ONLY_SEGMENTS.has(seg),
            false,
            `corp-only segment "${seg}" must not appear in edu-only set`,
        );
    }
    for (const seg of EDU_ONLY_SEGMENTS) {
        assert.equal(
            CORP_ONLY_SEGMENTS.has(seg),
            false,
            `edu-only segment "${seg}" must not appear in corp-only set`,
        );
    }
});

test("Separation sets reject foreign / unknown segments (fail-closed membership)", () => {
    assert.equal(CORP_ONLY_SEGMENTS.has("grading"), false); // edu surface
    assert.equal(EDU_ONLY_SEGMENTS.has("email"), false); // shared corporate/factory surface
    assert.equal(CORP_ONLY_SEGMENTS.has("files"), false); // shared, neither-only
    assert.equal(EDU_ONLY_SEGMENTS.has("brain"), false);
    assert.equal(CORP_ONLY_SEGMENTS.has(""), false);
    assert.equal(EDU_ONLY_SEGMENTS.has("EMAIL"), false); // case-sensitive
});

test("ownerProductForSegment treats drawings/sketch/quotes as FACTORY-only and email as shared", () => {
    assert.equal(ownerProductForSegment("drawings"), "factory");
    assert.equal(ownerProductForSegment("sketch"), "factory");
    assert.equal(ownerProductForSegment("quotes"), "factory");
    assert.equal(ownerProductForSegment("calendar"), "corporate");
    assert.equal(ownerProductForSegment("meetings"), "corporate");
    assert.equal(ownerProductForSegment("grading"), "education");
    assert.equal(ownerProductForSegment("exams"), "education");
    assert.equal(ownerProductForSegment("email"), null);
    assert.equal(ownerProductForSegment("files"), null);
});

test("redirectProductForPath moves exclusive pages to the owning product", () => {
    assert.equal(redirectProductForPath("corporate", "/corporate/drawings"), "factory");
    assert.equal(redirectProductForPath("education", "/education/quotes"), "factory");
    assert.equal(redirectProductForPath("factory", "/factory/calendar"), "corporate");
    assert.equal(redirectProductForPath("corporate", "/corporate/grading"), "education");
    assert.equal(redirectProductForPath("factory", "/factory/drawings"), null);
    assert.equal(redirectProductForPath("factory", "/factory/email"), null);
    assert.equal(redirectProductForPath("corporate", "/corporate/email"), null);
});

test("pinnedShellRedirect leaves the workstation switcher alone", () => {
    assert.equal(pinnedShellRedirect("corporate", "/corporate/email", null), null);
    assert.equal(pinnedShellRedirect(null, "/login", null), null);
});

test("pinnedShellRedirect bounces other SKU URLs onto the licensed product", () => {
    assert.deepEqual(pinnedShellRedirect("corporate", "/corporate/email", "education"), {
        product: "education",
        segment: "email",
    });
    assert.deepEqual(pinnedShellRedirect("corporate", "/corporate/calendar", "education"), {
        product: "education",
        segment: "home",
    });
    assert.deepEqual(pinnedShellRedirect(null, "/", "education"), {
        product: "education",
        segment: "home",
    });
    assert.equal(pinnedShellRedirect("education", "/education/grading", "education"), null);
});

// ---------------------------------------------------------------------------
// ADDED — adversarial gap-fill (coverage critic)
// ---------------------------------------------------------------------------

test("PRODUCT_SLUGS is exactly the {corporate, education, factory} set — no missing, no extra", () => {
    const actual = new Set<string>(PRODUCT_SLUGS as readonly string[]);
    assert.equal(actual.size, 3);
    assert.equal(actual.has("corporate"), true);
    assert.equal(actual.has("education"), true);
    assert.equal(actual.has("factory"), true);
    for (const s of PRODUCT_SLUGS) {
        assert.equal(s === "corporate" || s === "education" || s === "factory", true);
    }
});

test("PRODUCT_SLUGS values are themselves the canonical strings (no typos)", () => {
    assert.equal(PRODUCT_SLUGS[0], "corporate");
    assert.equal(PRODUCT_SLUGS[1], "education");
    assert.equal(PRODUCT_SLUGS[2], "factory");
});

test("productToSlug fail-closed across more non-string / object types", () => {
    // Anything that is not strictly === "education" must default to corporate.
    assert.equal(productToSlug(true as never), "corporate");
    assert.equal(productToSlug(false as never), "corporate");
    assert.equal(productToSlug(NaN as never), "corporate");
    assert.equal(productToSlug({} as never), "corporate");
    assert.equal(productToSlug([] as never), "corporate");
    assert.equal(productToSlug(["education"] as never), "corporate");
    // A boxed/String-wrapped value is !== the primitive "education".
    assert.equal(productToSlug(new String("education") as never), "corporate");
    assert.equal(productToSlug(Symbol("education") as never), "corporate");
    // Full-width / homoglyph latin must not be coerced to the canonical slug.
    assert.equal(productToSlug("ｅｄｕｃａｔｉｏｎ" as never), "corporate");
});

test("productToSlug never returns a slug outside PRODUCT_SLUGS (closed range)", () => {
    const inputs = ["education", "corporate", "rogue", "", "EDUCATION", null, undefined, 0];
    for (const inp of inputs) {
        const out = productToSlug(inp as never);
        assert.equal((PRODUCT_SLUGS as readonly string[]).includes(out), true);
    }
});

test("slugToProduct fail-closed across whitespace/newline/full-width/numeric-string", () => {
    assert.equal(slugToProduct("\tcorporate"), null);
    assert.equal(slugToProduct("corporate\n"), null);
    assert.equal(slugToProduct("ｃｏｒｐｏｒａｔｅ"), null); // full-width latin
    assert.equal(slugToProduct("0"), null);
    assert.equal(slugToProduct("null"), null);
    assert.equal(slugToProduct("undefined"), null);
    assert.equal(slugToProduct("corporateeducation"), null); // concatenation must not match either
});

test("slugToProduct returns ONLY the matched product (no cross-product confusion)", () => {
    // Guards the two separate if-branches: corporate must never yield education and vice versa.
    assert.equal(slugToProduct("corporate"), "corporate");
    assert.notEqual(slugToProduct("corporate"), "education");
    assert.equal(slugToProduct("education"), "education");
    assert.notEqual(slugToProduct("education"), "corporate");
});

test("productBase emits a value that round-trips through parseProductFromPath for BOTH products", () => {
    // Already covered for slugToProduct round-trip; here pin productBase directly.
    assert.equal(parseProductFromPath(productBase("corporate")), "corporate");
    assert.equal(parseProductFromPath(productBase("education")), "education");
});

test("productPath strips ONLY a leading forward-slash, not other leading chars", () => {
    // The regex is /^\// — a backslash, dot, tab, or space leading char is preserved verbatim.
    assert.equal(productPath("corporate", "\\email"), "/corporate/\\email");
    assert.equal(productPath("corporate", "./email"), "/corporate/./email");
    assert.equal(productPath("corporate", " email"), "/corporate/ email");
    assert.equal(productPath("education", "\tgrading"), "/education/\tgrading");
});

test("productPath fail-closed base also applies when segment carries a leading slash", () => {
    // Combines the unknown-product fallback with the leading-slash strip branch.
    assert.equal(productPath("rogue" as never, "/email"), "/corporate/email");
    assert.equal(productPath("rogue" as never, ""), "/corporate/");
});

test("productPath does not leak the education base for an unknown product", () => {
    // Fail-closed must default to corporate, never to the edu surface.
    assert.notEqual(productPath("education-ish" as never, "x"), "/education/x");
    assert.equal(productPath("education-ish" as never, "x"), "/corporate/x");
});

test("parseProductFromPath: query/hash immediately after slug is NOT a boundary -> null", () => {
    // GOTCHA pinned: the boundary group is (\/|$), so it requires a '/' or end-of-string.
    // A bare "/corporate?tab=1" or "/corporate#x" does NOT parse as a product.
    assert.equal(parseProductFromPath("/corporate?q=x"), null);
    assert.equal(parseProductFromPath("/education?tab=1"), null);
    assert.equal(parseProductFromPath("/corporate#top"), null);
    assert.equal(parseProductFromPath("/education#h"), null);
});

test("parseProductFromPath: leading double-slash is not anchored product -> null", () => {
    assert.equal(parseProductFromPath("//corporate"), null);
    assert.equal(parseProductFromPath("//education/grading"), null);
});

test("parseProductFromPath: dot or dash directly after slug is not a boundary -> null", () => {
    assert.equal(parseProductFromPath("/corporate."), null);
    assert.equal(parseProductFromPath("/education."), null);
    assert.equal(parseProductFromPath("/corporate_x"), null);
});

test("parseProductFromPath returns the FIRST anchored product, never the deeper one (Edu⟂Corp)", () => {
    // Reinforce that the capture group binds to the leading slug exactly.
    assert.equal(parseProductFromPath("/education/email/corporate"), "education");
    assert.equal(parseProductFromPath("/corporate/grading/education"), "corporate");
});

test("parseProductFromPath handles whitespace/JA noise paths fail-closed", () => {
    assert.equal(parseProductFromPath(" /corporate"), null); // leading space breaks anchor
    assert.equal(parseProductFromPath("/教育"), null);
    assert.equal(parseProductFromPath("/企業/email"), null);
});

test("CORP_ONLY and EDU_ONLY sets are non-empty and contain only string segments", () => {
    assert.equal(CORP_ONLY_SEGMENTS.size > 0, true);
    assert.equal(EDU_ONLY_SEGMENTS.size > 0, true);
    for (const s of CORP_ONLY_SEGMENTS) assert.equal(typeof s, "string");
    for (const s of EDU_ONLY_SEGMENTS) assert.equal(typeof s, "string");
});

test("Edu⟂Corp: no segment is simultaneously in both sets (union size == sum of sizes)", () => {
    // Disjointness restated as a counting invariant — catches any future shared add.
    const union = new Set<string>([...CORP_ONLY_SEGMENTS, ...EDU_ONLY_SEGMENTS]);
    assert.equal(union.size, CORP_ONLY_SEGMENTS.size + EDU_ONLY_SEGMENTS.size);
});
