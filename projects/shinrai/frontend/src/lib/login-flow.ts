import type { Product } from "./i18n";

export type LoginLane = Product | "factory";

export function requestedFactoryLauncher(next: string | null): boolean {
    return next === "/factory";
}

export function initialLoginLane(next: string | null, preferredProduct: Product): LoginLane {
    return requestedFactoryLauncher(next) ? "factory" : preferredProduct;
}

/**
 * Factory is a standalone service, not a Core product namespace. Its launcher
 * therefore obtains the existing rich Core password session used by the
 * Factory auth bridge without ever minting a fictional `factory` Core token.
 */
export function authProductForLoginLane(lane: LoginLane): Product {
    return lane === "factory" ? "corporate" : lane;
}
