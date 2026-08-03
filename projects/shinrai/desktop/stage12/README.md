# Stage 12 — Hardening soak + chaos

Gate: 200 open/close → baseline RSS · chaos · fleet telemetry · minimum spec · **fleet RSS governor**

```bash
npm install
npm run gate
npm run gate:electron-rss   # Electron app.getAppMetrics → FleetRssGovernor
```

**RSS governor (DT-1 follow-on):** `src/rssGovernor.js` — §1.5 footprint states + §25 process budgets; maps Electron metrics → main/renderer/core/workers; graduated actions; mapped vectors excluded from 1.6 GB ceiling. Hermetic in `npm run gate`; live Electron probe via `gate:electron-rss`.
