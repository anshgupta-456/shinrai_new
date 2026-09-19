import { test } from "node:test";
import assert from "node:assert/strict";

import { pipelineStageFromStatus } from "../../src/lib/factoryPipeline.ts";

test("proposed is a finished review, not another extracting tick", () => {
    assert.equal(pipelineStageFromStatus("proposed"), "clarify");
    assert.equal(pipelineStageFromStatus("needs_clarify"), "clarify");
    assert.equal(pipelineStageFromStatus("extracting"), "extracting");
    assert.equal(pipelineStageFromStatus("ready"), "ready");
});
