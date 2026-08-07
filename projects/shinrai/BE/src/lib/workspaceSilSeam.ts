/**
 * workspaceSilSeam.ts — Core → SIL public HTTP bridge for Workspace Recipe Runtime.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Lives outside `lib/workspace/` so the architecture fence can keep banning
 * direct silClient imports inside WR modules. Recipe Runtime may only request
 * SIL recipe execution through this seam — never Spark internals.
 */
export {
    createSilRun,
    silConfigured,
    SilUnavailable,
    type SilRunRequest,
    type SilRunResult,
} from "./silClient.ts";
