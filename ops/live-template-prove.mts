/**
 * live-template-prove.mts — the framing on the wire comes from the MANIFEST.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 *   SHINRAI_SPARK_URL=http://127.0.0.1:8900 SHINRAI_SPARK_TOKEN=... \
 *     node --import ./projects/shinrai/BE/node_modules/tsx/dist/loader.mjs ops/live-template-prove.mts
 *
 * Asks the running Spark for the framing bound to the `genius` ROLE and renders a prompt
 * with it. The point is what this script does NOT contain: no family name, no template
 * table, no fallback. If the binding in deploy/model-plane/bindings.yaml changes to a
 * model that frames turns differently, the output below changes and no code does.
 *
 * Checks the strings actually arrived rather than only that a call succeeded — an empty
 * framing would render a prompt that looks fine and means nothing to the engine.
 */
import {
    renderWithTemplate,
    templateForAlias,
} from "../projects/shinrai/BE/src/lib/chatTemplate.ts";

const ROLE = process.argv[2] ?? "genius";

const template = await templateForAlias(ROLE);
if (!template) {
    console.error(`FAIL: role '${ROLE}' publishes no chat_template`);
    process.exit(1);
}

console.log(`role         : ${ROLE}`);
console.log(`system_role  : ${template.system_role}`);
console.log(`user framing : ${JSON.stringify(template.user)}`);
console.log(`stop         : ${JSON.stringify(template.stop ?? [])}`);

const prompt = renderWithTemplate(template, [
    { role: "system", content: "You are terse." },
    { role: "user", content: "Hello." },
]);
console.log(`rendered     : ${JSON.stringify(prompt)}`);

const failures: string[] = [];
if (!template.user.prefix) failures.push("user framing has no prefix — nothing frames the turn");
if (!(template.stop ?? []).length) failures.push("no stop sequence declared");
if (!prompt.includes("You are terse.")) failures.push("the system prompt did not survive rendering");
if (!prompt.includes("Hello.")) failures.push("the user turn did not survive rendering");
if (!prompt.endsWith(template.generation_prefix ?? "")) {
    failures.push("the prompt does not hand the floor to the model");
}

if (failures.length) {
    for (const f of failures) console.error(`FAIL: ${f}`);
    process.exit(1);
}
console.log("\nPASS: the prompt framing came from the manifest, resolved by role");
