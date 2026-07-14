import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";

const config = readFileSync(path.join(import.meta.dirname, "../../next.config.ts"), "utf8");

test("Factory launcher remains local while its workspace is privately proxied", () => {
    assert.match(config, /source:\s*"\/factory\/:path\*"/u);
    assert.match(config, /type:\s*"cookie"/u);
    assert.match(config, /key:\s*"__Secure-shinrai-factory-session"/u);
    assert.match(config, /destination:\s*`\$\{factoryProxyTarget\}\/factory\/:path\*`/u);
    assert.match(config, /beforeFiles:/u);
    assert.match(config, /factory-open-design-proxy:7457/u);
    assert.match(config, /skipTrailingSlashRedirect:\s*true/u);
    assert.match(config, /source:\s*"\/api\/:path\*"[\s\S]*destination:\s*`\$\{factoryProxyTarget\}\/factory\/api\/:path\*`/u);
    assert.match(config, /source:\s*"\/artifacts\/:path\*"[\s\S]*destination:\s*`\$\{factoryProxyTarget\}\/factory\/artifacts\/:path\*`/u);
    assert.match(config, /source:\s*"\/frames\/:path\*"[\s\S]*destination:\s*`\$\{factoryProxyTarget\}\/factory\/frames\/:path\*`/u);
    assert.match(config, /source:\s*"\/agent-icons\/:path\*"[\s\S]*destination:\s*`\$\{factoryProxyTarget\}\/factory\/agent-icons\/:path\*`/u);
    assert.match(config, /source:\s*"\/remixicon\.woff2"[\s\S]*destination:\s*`\$\{factoryProxyTarget\}\/factory\/remixicon\.woff2`/u);
});
