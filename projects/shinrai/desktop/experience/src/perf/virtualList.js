/**
 * Simple windowing helper for large lists (virtualized render contract).
 * @param {unknown[]} items
 * @param {{ start: number, count: number }} window
 */
export function sliceWindow(items, window) {
  const start = Math.max(0, Number(window.start) || 0);
  const count = Math.max(0, Number(window.count) || 0);
  return {
    total: items.length,
    start,
    items: items.slice(start, start + count),
  };
}
