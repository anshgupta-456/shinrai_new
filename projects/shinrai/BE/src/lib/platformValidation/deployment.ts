/**
 * Deployment topology validation — local / laptop+Spark / enterprise / GPU appliance.
 */

import type { DeploymentTopology, ValidationCheck } from "./types.ts";
import { listDeployProfiles, matchDeployProfile } from "../platformIntegration/profiles.ts";
import { validatePlatformConfig } from "../platformIntegration/config.ts";

export function runDeploymentValidation(
    env: NodeJS.ProcessEnv = process.env,
): ValidationCheck[] {
    const checks: ValidationCheck[] = [];
    const cfg = validatePlatformConfig(env);
    const matched = matchDeployProfile(env);
    const profiles = listDeployProfiles();

    checks.push({
        id: "deploy.config_base",
        suite: "deployment",
        status: cfg.ok ? "pass" : "fail",
        message: cfg.ok
            ? "platform config ok"
            : cfg.issues
                  .filter((i) => i.severity === "error")
                  .map((i) => i.message)
                  .join("; "),
    });

    checks.push({
        id: "deploy.profile_catalogue",
        suite: "deployment",
        status: profiles.length === 3 ? "pass" : "fail",
        message: `profiles=${profiles.map((p) => p.profile_id).join(",")}`,
    });

    checks.push({
        id: "deploy.matched_profile",
        suite: "deployment",
        status: "pass",
        message: `matched=${matched.profile_id} score=${matched.score}`,
        detail: matched,
    });

    checks.push(...validateTopology("local_workstation", env));
    checks.push(...validateTopology("laptop_spark_server", env));
    checks.push(...validateTopology("enterprise", env));
    checks.push(...validateTopology("gpu_appliance", env));

    // Forbidden programmes must never be on in any deploy
    for (const banned of [
        "SHINRAI_PLUGIN_RUNTIME",
        "SHINRAI_MARKETPLACE",
        "SHINRAI_ENTERPRISE_EXTENSIONS",
    ]) {
        checks.push({
            id: `deploy.forbidden.${banned}`,
            suite: "deployment",
            status: env[banned] === "1" ? "fail" : "pass",
            message: env[banned] === "1" ? `${banned} must stay OFF` : `${banned} off`,
        });
    }

    return checks;
}

function validateTopology(
    topology: DeploymentTopology,
    env: NodeJS.ProcessEnv,
): ValidationCheck[] {
    const checks: ValidationCheck[] = [];
    switch (topology) {
        case "local_workstation": {
            const ready =
                env.SHINRAI_LOCAL_FIRST === "1" && !!env.SHINRAI_DATA_ROOT;
            checks.push({
                id: "deploy.local_workstation",
                suite: "deployment",
                status: ready ? "pass" : env.SHINRAI_LOCAL_FIRST === "1" ? "fail" : "skip",
                message: ready
                    ? "LOCAL_FIRST + DATA_ROOT ready"
                    : env.SHINRAI_LOCAL_FIRST === "1"
                      ? "LOCAL_FIRST set without DATA_ROOT"
                      : "not in local_first mode",
            });
            break;
        }
        case "laptop_spark_server": {
            const spark = !!env.SHINRAI_SPARK_URL;
            const brain =
                env.SHINRAI_LOCAL_FIRST === "1" ||
                !!env.SHINRAI_BRAIN_URL ||
                !!env.SHINRAI_FACTORY_BRAIN_URL;
            checks.push({
                id: "deploy.laptop_spark_server",
                suite: "deployment",
                status: spark ? (brain ? "pass" : "warn") : "skip",
                message: spark
                    ? brain
                        ? "Spark URL set + brain plane available"
                        : "Spark URL set but brain plane missing"
                    : "SHINRAI_SPARK_URL unset",
            });
            break;
        }
        case "enterprise": {
            const localOff = env.SHINRAI_LOCAL_FIRST !== "1";
            const requireMap = env.SHINRAI_SPARK_REQUIRE_MAP === "1";
            const wrOff = env.SHINRAI_WORKSPACE_RUNTIME !== "1";
            checks.push({
                id: "deploy.enterprise",
                suite: "deployment",
                status: localOff ? (requireMap ? "pass" : "warn") : "skip",
                message: localOff
                    ? requireMap
                        ? wrOff
                            ? "enterprise posture: local-first off, spark map required, WR off"
                            : "enterprise: WR on — ensure soak + ACL acknowledgment"
                        : "recommend SHINRAI_SPARK_REQUIRE_MAP=1"
                    : "LOCAL_FIRST on — not enterprise topology",
            });
            break;
        }
        case "gpu_appliance": {
            const spark = !!env.SHINRAI_SPARK_URL;
            const brain = !!env.SHINRAI_BRAIN_URL || !!env.SHINRAI_FACTORY_BRAIN_URL;
            checks.push({
                id: "deploy.gpu_appliance",
                suite: "deployment",
                status: spark && brain ? "pass" : spark || brain ? "warn" : "skip",
                message:
                    spark && brain
                        ? "Spark + GBrain URLs configured for appliance"
                        : "set SHINRAI_SPARK_URL and SHINRAI_BRAIN_URL for GPU appliance",
            });
            break;
        }
    }
    return checks;
}
