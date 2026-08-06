/**
 * desktopMintBoot.ts — Core boot wiring for desktop-owned mint.
 *
 * Electron main (or keyBroker) injects SHINRAI_MOAT_SECRET + sets
 * SHINRAI_MOAT_MINT_EXTERNAL=1. At Core boot we register a mint handler from
 * that injected secret so mintActionIntent works while signActionIntent still
 * refuses (sole-signer gate).
 */
import {
    createMintHandlerWithSecret,
    getMoatMintHandler,
    isExternalMoatMint,
    setMoatMintHandler,
} from "./actionIntent.ts";
import { moatSecret } from "./moat.ts";

/**
 * When EXTERNAL mint is on, register handler from injected SHINRAI_MOAT_SECRET.
 * No-op when EXTERNAL is off or a handler is already registered (tests / IPC).
 * @returns true if a handler is active afterward
 */
export function installDesktopMintFromEnv(
    env: NodeJS.ProcessEnv = process.env,
): boolean {
    if (!isExternalMoatMint(env)) return false;
    if (getMoatMintHandler()) return true;
    const secret = moatSecret();
    if (secret === null) return false;
    setMoatMintHandler(createMintHandlerWithSecret(secret));
    return getMoatMintHandler() !== null;
}
