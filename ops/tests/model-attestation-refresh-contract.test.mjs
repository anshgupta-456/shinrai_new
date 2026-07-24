import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const root = new URL("../../", import.meta.url);
const read = (path) => readFile(new URL(path, root), "utf8");

const [corporate, education, factory, service, timer, refresh, attester, deploy] = await Promise.all([
  read("projects/Shinrai-Corporate/deploy/docker-compose.yml"),
  read("projects/Shinrai-Education/deploy/docker-compose.yml"),
  read("projects/Shinrai-Factory-Edition/deploy/docker-compose.yml"),
  read("ops/systemd/shinrai-model-attestation-refresh.service"),
  read("ops/systemd/shinrai-model-attestation-refresh.timer"),
  read("ops/ws-model-runtime-attestation-refresh.sh"),
  read("ops/ws-model-runtime-attestation.sh"),
  read("ops/ws-shinrai-design-candidate-deploy.sh")
]);

test("edition proxies mount only the read-only public attestation directory", () => {
  for (const [name, compose] of Object.entries({ corporate, education, factory })) {
    assert.match(
      compose,
      /\$\{SHINRAI_MODEL_ATTESTATION_PUBLIC_DIR:\?source the public model-attestation directory\}:\/run\/model-attestation:ro/u,
      name
    );
    assert.match(compose, /SHINRAI_MODEL_RUNTIME_ATTESTATION_FILE: \/run\/model-attestation\/runtime-attestation\.json/u, name);
    assert.match(compose, /SHINRAI_MODEL_ATTESTATION_PUBLIC_KEY_FILE: \/run\/model-attestation\/ed25519-public\.pem/u, name);
    assert.doesNotMatch(compose, /ed25519-private|ATTESTATION_PRIVATE|\/private(?:\/|\b)|model_runtime_attestation:/u, name);
  }
});

test("root-owned timer runs the bounded refresh as dev from an exact admitted checkout", () => {
  assert.match(service, /^User=dev$/mu);
  assert.match(service, /^Group=dev$/mu);
  assert.match(service, /^SupplementaryGroups=docker$/mu);
  assert.match(service, /^WorkingDirectory=\/home\/dev\/projects\/shinrai-ws$/mu);
  assert.match(service, /^Environment=SHINRAI_WS_ROOT=\/home\/dev\/projects\/shinrai-ws$/mu);
  assert.match(service, /^ExecStart=\/usr\/bin\/env bash \/home\/dev\/projects\/shinrai-ws\/ops\/ws-model-runtime-attestation-refresh\.sh$/mu);
  assert.match(service, /^ProtectSystem=strict$/mu);
  assert.match(service, /^ProtectHome=read-only$/mu);
  assert.match(service, /^ReadWritePaths=\/home\/dev\/\.shinrai\/model-attestation$/mu);
  assert.equal((service.match(/^ReadWritePaths=/gmu) ?? []).length, 1);
  assert.doesNotMatch(service, /^ReadWritePaths=(?:\/|\/home|\/home\/dev)$/mu);
  assert.match(timer, /^OnUnitActiveSec=10min$/mu);
  assert.match(timer, /^Persistent=true$/mu);

  assert.match(deploy, /local unit_dir="\/etc\/systemd\/system"/u);
  assert.match(deploy, /realpath -e -- "\$REPO"/u);
  assert.match(deploy, /\/home\/dev\/\\\.shinrai\/releases\/\[a-z0-9\._-\]\+\/\[a-f0-9\]\{40\}/u);
  assert.match(deploy, /git -C "\$REPO" rev-parse HEAD/u);
  assert.match(deploy, /git -C "\$REPO" status --porcelain=v1 --untracked-files=all/u);
  assert.match(deploy, /sed "s\|\/home\/dev\/projects\/shinrai-ws\|\$REPO\|g"/u);
  assert.match(deploy, /grep -Fc "\$REPO" "\$service_stage"\)".*== "3"/u);
  assert.match(deploy, /sudo install -m 0644 "\$service_stage"/u);
  assert.match(deploy, /sudo systemctl enable --now shinrai-model-attestation-refresh\.timer/u);
  assert.doesNotMatch(deploy, /systemctl --user/u);
});

test("automatic refresh can inspect and sign but cannot mutate Docker runtime state", () => {
  assert.match(refresh, /"\$ATTESTER" refresh[\s\S]*"\$ATTESTER" verify/u);
  assert.match(refresh, /SHINRAI_MODEL_ATTESTATION_LOCK_HELD=1 "\$ATTESTER" refresh/u);
  assert.match(refresh, /SHINRAI_MODEL_ATTESTATION_LOCK_HELD=1 "\$ATTESTER" verify/u);
  assert.match(attester, /LOCK_FILE="\$\{SHINRAI_MODEL_ATTESTATION_REFRESH_LOCK:-\$ATTESTATION_ROOT\/refresh\.lock\}"/u);
  assert.match(attester, /flock -w 120 8/u);
  assert.match(attester, /docker inspect llm-genius/u);
  assert.match(attester, /--attestation "\$ATTESTATION"/u);
  assert.match(attester, /--env "\$RUNTIME_ENV"/u);
  assert.doesNotMatch(attester, /runtime-attestation\.stage|runtime-env\.stage/u);
  assert.doesNotMatch(`${refresh}\n${attester}`, /docker\s+(?:compose|restart|start|stop|kill|rm|exec|run|update|pull|push)\b/u);
  assert.match(attester, /PRIVATE_ROOT=.*\/private/u);
  assert.match(attester, /PUBLIC_ROOT=.*\/public/u);
});
