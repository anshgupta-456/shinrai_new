/**
 * Child for Q3 Electron utilityProcess probe.
 * MessagePort events are MessageEvents — payload is in `.data`.
 */
process.parentPort.once("message", (e) => {
  try {
    const ports = e.ports || [];
    const p = ports[0];
    if (!p) {
      process.stderr.write("stage0-child: no port transferred\n");
      process.exit(2);
      return;
    }
    p.on("message", (ev) => {
      const msg = ev && Object.prototype.hasOwnProperty.call(ev, "data") ? ev.data : ev;
      if (msg && msg.type === "ping") {
        p.postMessage({ type: "pong", i: msg.i });
      }
    });
    p.start();
    p.postMessage({ type: "ready" });
  } catch (err) {
    process.stderr.write(`stage0-child error: ${err}\n`);
    process.exit(3);
  }
});
