import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";

const config = readFileSync(path.join(import.meta.dirname, "../../next.config.ts"), "utf8");

test("Core only redirects Factory routes to the independent product hostname", () => {
    assert.match(config, /NEXT_PUBLIC_FACTORY_BASE.*https:\/\/factory\.shristyverse\.com/u);
    assert.match(config, /source:\s*"\/factory"[\s\S]*destination:\s*`\$\{factoryPublicBase\}\/factory\/`/u);
    assert.match(config, /source:\s*"\/factory\/:path\*"[\s\S]*destination:\s*`\$\{factoryPublicBase\}\/factory\/:path\*`/u);
    assert.doesNotMatch(config, /FACTORY_PROXY_TARGET|factory-open-design-proxy|__Secure-shinrai-factory-session/u);
});
