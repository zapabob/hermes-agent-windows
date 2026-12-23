// The source-development composition (`pnpm run build`); the compiler consumes prepared inputs.
import { execFileSync } from 'node:child_process'
import { cpSync, existsSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { parseArgs } from 'node:util'
import { isMain, repoRoot } from '../../../scripts/build/frontend-common.mjs'
import { buildDesktop } from '../../../scripts/build/desktop.mjs'
import { nativeInputsComplete } from './prepared-native-deps.mjs'

function winCheckoutPath(path) {
  const resolved = resolve(path)
  if (process.platform !== 'win32' || !/^[dD]:/.test(resolved)) return resolved
  const onC = `C:${resolved.slice(2)}`
  return existsSync(onC) ? onC : resolved
}

export async function buildSourceDesktop({ source = repoRoot, icons, run = execFileSync } = {}) {
  source = winCheckoutPath(source)
  const app = join(source, 'apps/desktop')
  const step = (script, args = []) => run(process.execPath, [join(source, script), ...args], { cwd: app, stdio: 'inherit' })
  step('apps/desktop/scripts/assert-root-install.mjs')
  // Stamp before the flavored icons land: they overwrite committed files, and
  // the stamp's git check would then call the checkout dirty.
  step('apps/desktop/scripts/write-build-stamp.mjs')
  // Default-brand icons are committed; only flavored release builds pass --icons.
  icons = winCheckoutPath(icons ?? source)
  if (icons !== source) {
    // electron-builder consumes packaging artwork in the workspace. Copy the
    // prepared pixels; do not create another Python environment to redraw them.
    cpSync(join(icons, 'apps/desktop/assets'), join(app, 'assets'), { recursive: true })
  }
  // locales/_keys.desktop.json is a committed artifact (i18n-keys.test.mjs pins it to en.ts);
  // the build must not write into the checkout — a dirty tree breaks `hermes update`.
  // The native inputs carry their own receipt (inputs identity + tree digest): restaging the
  // same sources recompiles two universal helpers for identical bytes on every update.
  const nativeDeps = join(app, 'build/native-deps')
  if (!nativeInputsComplete({ source, nativeDeps })) step('apps/desktop/scripts/stage-native-deps.mjs')
  await buildDesktop({
    source,
    icons,
    stamp: join(app, 'build/install-stamp.json'),
    nativeDeps,
    out: join(app, 'dist'),
  })
}


if (isMain(import.meta.url)) {
  const { values } = parseArgs({ options: { icons: { type: 'string' } } })
  await buildSourceDesktop(values)
}
