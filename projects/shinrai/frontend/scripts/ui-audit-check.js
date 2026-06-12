// In-browser UI audit — run via CDP Runtime.evaluate on each page.
(() => {
  const issues = [];
  const bodyStyle = getComputedStyle(document.body);
  const htmlStyle = getComputedStyle(document.documentElement);
  if (bodyStyle.overflow !== "hidden" && document.body.scrollHeight > window.innerHeight + 2) {
    issues.push("BODY_SCROLL_VIOLATION");
  }
  if (document.documentElement.scrollHeight > window.innerHeight + 2 && htmlStyle.overflow !== "hidden") {
    issues.push("HTML_SCROLL_VIOLATION");
  }
  const ellipsis = [...document.querySelectorAll("*")].filter(
    (el) => el.childNodes.length === 1 && el.textContent?.trim() === "…",
  );
  if (ellipsis.length) issues.push(`RAW_ELLIPSIS_LOADING:${ellipsis.length}`);
  const navLinks = [...document.querySelectorAll("a.shinrai-nav-link, a[class*='shinrai-nav-link']")];
  const path = location.pathname;
  const activeNav = navLinks.find((a) => a.className.includes("shinrai-nav-link-active"));
  if (navLinks.length && !activeNav && !path.includes("/education")) {
    issues.push("NO_ACTIVE_NAV");
  }
  const brokenImgs = [...document.images].filter((img) => img.naturalWidth === 0 && img.src);
  if (brokenImgs.length) issues.push(`BROKEN_IMAGES:${brokenImgs.length}`);
  const reactError = document.body.innerText.includes("Application error");
  if (reactError) issues.push("REACT_ERROR_BOUNDARY");
  return JSON.stringify({
    path,
    issues,
    hasNavIcons: !!document.querySelector("aside nav svg"),
    hasGlassPanel: !!document.querySelector(".glass-panel"),
    hasSkeleton: !!document.querySelector(".shinrai-skeleton"),
    title: document.title,
  });
})();
