/**
 * Package-owned invariant companion for `@shristyverse/snh-shinrai-gateway`.
 * @module @shristyverse/snh-shinrai-gateway/invariant
 */

/* jscpd:ignore-start */
import type { Context } from '@shristyverse/cordis'
import type { InvariantInstaller } from '@shristyverse/snh-invariants'

const PACKAGE_NAME = '@shristyverse/snh-shinrai-gateway'

/** Cordis companion plugin name. */
export const name = 'shinrai-gateway-invariant'
/** Service required before the companion can reserve package ownership. */
export const inject = ['invariants']

/**
 * No runtime invariant: this HTTP gateway owns no durable package-local event
 * stream (runs are in memory and end with their agent); the gateway tests cover
 * its mapping from session events to the SHINRAI runtime contract.
 */
const install: InvariantInstaller = () => {}

/**
 * Register this package's invariant companion.
 * @param ctx - Cordis context carrying the invariant service.
 * @returns the installed registration's disposer after setup succeeds.
 */
export const apply = (ctx: Context): Promise<() => void> =>
  Promise.resolve(ctx.invariants.register(PACKAGE_NAME, install))
/* jscpd:ignore-end */
