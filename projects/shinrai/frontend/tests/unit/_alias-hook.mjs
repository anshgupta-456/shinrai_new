// Module resolution hook: remap the path aliases that turnReducer.ts uses so it
// can be imported under `node --experimental-strip-types` without a bundler.
//   - @/components/trace/AgentThread  -> local hermetic stub (value: parseApprovalDraft)
//   - @core-events                    -> empty module (type-only at runtime)
// No real React/Next/CSS or network/fs is ever loaded. Fully deterministic.
import { pathToFileURL } from "node:url";

const HERE = pathToFileURL(import.meta.dirname + "/").href;

export async function resolve(specifier, context, nextResolve) {
    if (specifier === "@/components/trace/AgentThread") {
        return { url: HERE + "_alias-stub.mjs", shortCircuit: true };
    }
    if (specifier === "@core-events") {
        return { url: HERE + "_empty.mjs", shortCircuit: true };
    }
    if (specifier.startsWith("@/")) {
        // Any other @/ alias the source might pull in at runtime -> empty module.
        return { url: HERE + "_empty.mjs", shortCircuit: true };
    }
    return nextResolve(specifier, context);
}
