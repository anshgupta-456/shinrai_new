/**
 * One-shot Core → Spark laptop prove (SSH tunnel to H200 loopback :8900).
 * From projects/shinrai/BE:
 *   $env:SHINRAI_SPARK_URL='http://127.0.0.1:8900'; npx tsx spark-laptop-prove.ts
 */
import { sparkHealth, sparkEmbed, sparkRerank } from "./src/lib/sparkClient.ts";

async function main(): Promise<void> {
    const h = await sparkHealth();
    console.log("health", JSON.stringify(h));
    const emb = await sparkEmbed({ model: "embed", input: "core laptop prove" });
    console.log("embed_dim", emb.embeddings[0]?.length);
    const rr = await sparkRerank({
        model: "rerank",
        query: "cutover",
        passages: ["a", "spark cutover"],
    });
    console.log("rerank_n", rr.results?.length);
    console.log("CORE_OK");
}

main().catch((e) => {
    console.error("CORE_FAIL", e);
    process.exit(1);
});
