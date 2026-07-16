/** One low-priority, process-local queue shared by Memory Fabric work. */
let chain: Promise<void> = Promise.resolve();

export function enqueueMemoryWork(job: () => Promise<void>): void {
    chain = chain.then(job).catch((err) => {
        // eslint-disable-next-line no-console
        console.warn("[memory] job failed (isolated):", err instanceof Error ? err.message : err);
    });
}
