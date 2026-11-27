#!/usr/bin/env node
/**
 * Boot a SHINRAI runtime composition and keep it serving until SIGTERM/SIGINT.
 * Unlike the stdio JSON-RPC bin, stdin is not the lifetime: the runtime is a
 * long-lived HTTP service started in the background by SHINRAI's bring-up.
 *
 * Usage: snh-shinrai-gateway <path/to/shinrai-runtime.cordis.yml>
 *
 * @module @shristyverse/snh-shinrai-gateway/bin
 */

import { existsSync } from 'node:fs'
import { boot, installFailLoud, resolveConfigPath } from '@shristyverse/snh-app-boot'

/* v8 ignore start -- process wiring over the tested gateway */
const NAME = 'snh-shinrai-gateway'
installFailLoud(NAME)

const requested = process.env['SNH_CORDIS_CONFIG'] || process.argv[2]
const configPath = requested === undefined || requested === '' ? undefined : resolveConfigPath(requested, undefined)
if (configPath === undefined || !existsSync(configPath)) {
  process.stderr.write(`usage: ${NAME} <path/to/shinrai-runtime.cordis.yml> (or SNH_CORDIS_CONFIG)\n`)
  process.exit(1)
}

const ctx = await boot(NAME, configPath, undefined, undefined, undefined)
let exiting = false
async function shutdown(code: number): Promise<void> {
  if (exiting) return
  exiting = true
  try {
    await ctx.fiber.dispose()
  } finally {
    process.exit(code)
  }
}
process.on('SIGTERM', () => { void shutdown(0) })
process.on('SIGINT', () => { void shutdown(130) })
/* v8 ignore stop */
