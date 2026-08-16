/** Encode/decode ULID-ish ids (Crockford base32, 26 chars). */
const CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";

export function ulid(now = Date.now()) {
  let t = now;
  let time = "";
  for (let i = 0; i < 10; i += 1) {
    time = CROCKFORD[t % 32] + time;
    t = Math.floor(t / 32);
  }
  let rand = "";
  for (let i = 0; i < 16; i += 1) {
    rand += CROCKFORD[Math.floor(Math.random() * 32)];
  }
  return time + rand;
}
