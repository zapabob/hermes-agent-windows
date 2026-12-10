import assert from 'node:assert/strict'
import os from 'node:os'
import path from 'node:path'

import { afterEach, test, vi } from 'vitest'

import { platformDefaultHermesHome, resolveDesktopHermesHome, resolveDesktopUserData } from './data-paths'
import { controlSocketPath } from './ssh-connection'

afterEach((): void => {
  vi.unstubAllEnvs()
})

test.skipIf(process.platform === 'win32')('local SSH sockets use the suffixed default root', (): void => {
  vi.stubEnv('HERMES_DATA_DIR_SUFFIX', 'magic-test')
  const socket: string = controlSocketPath('user', 'host', 22)

  assert.equal(path.dirname(socket), path.join(platformDefaultHermesHome(os.homedir()), 'desktop-ssh'))
})

test('default data roots append the suffix literally on each platform', (): void => {
  for (const platform of ['linux', 'darwin', 'win32'] as const) {
    const paths: typeof path = platform === 'win32' ? path.win32 : path.posix
    const home: string = platform === 'win32' ? 'C:\\Users\\test' : '/home/test'
    const local: string = paths.join(home, 'AppData', 'Local')
    const userData: string = paths.join(home, 'app-data', 'Hermes')
    const base: string = platform === 'win32' ? paths.join(local, 'hermes') : paths.join(home, '.hermes')

    for (const suffix of ['', '-asdfasdf', 'magic-test', ' spaced ']) {
      const env: NodeJS.ProcessEnv = { LOCALAPPDATA: local, HERMES_DATA_DIR_SUFFIX: suffix }

      assert.equal(platformDefaultHermesHome(home, env, platform), base + suffix)
      assert.equal(resolveDesktopUserData(userData, env), userData + suffix)
      assert.equal(
        resolveDesktopHermesHome({ home, env, platform, directoryExists: (): boolean => false }),
        base + suffix
      )
    }
  }
})

test('explicit homes and userData retain precedence, and suffixed Windows homes never use legacy state', (): void => {
  const home: string = '/home/test'

  const env: NodeJS.ProcessEnv = {
    HERMES_DATA_DIR_SUFFIX: 'magic-test',
    HERMES_HOME: '/explicit/home',
    HERMES_DESKTOP_USER_DATA_DIR: '/explicit/electron'
  }

  assert.equal(resolveDesktopUserData('/default/electron', env), path.resolve(env.HERMES_DESKTOP_USER_DATA_DIR!))
  assert.equal(resolveDesktopHermesHome({ home, env, platform: 'linux' }), env.HERMES_HOME)
  delete env.HERMES_HOME
  assert.equal(resolveDesktopHermesHome({ home, env, platform: 'linux' }), '/explicit/electron/hermes-home')

  const windowsHome: string = 'C:\\Users\\test'
  const windowsEnv: NodeJS.ProcessEnv = { HERMES_DATA_DIR_SUFFIX: 'magic-test' }
  const expected: string = path.win32.join(windowsHome, 'AppData', 'Local', 'hermesmagic-test')

  assert.equal(
    resolveDesktopHermesHome({
      home: windowsHome,
      env: windowsEnv,
      platform: 'win32',
      directoryExists: (): boolean => true
    }),
    expected
  )
  assert.equal(
    resolveDesktopHermesHome({
      home: windowsHome,
      env: windowsEnv,
      platform: 'win32',
      readWindowsHome: (): string => 'C:\\custom'
    }),
    'C:\\custom'
  )
})

test('Windows drive-alias HERMES_HOME spellings resolve to the native home identity', (): void => {
  const nativeIdentity: string = path.win32.resolve('C:\\Users\\User\\.hermes')

  for (const alias of ['/c/Users/User/.hermes', '/C/Users/User/.hermes', '/mnt/c/Users/User/.hermes', '/cygdrive/c/Users/User/.hermes']) {
    const env: NodeJS.ProcessEnv = { HERMES_HOME: alias }

    assert.equal(
      resolveDesktopHermesHome({ home: 'C:\\Users\\User', env, platform: 'win32', directoryExists: (): boolean => true }),
      nativeIdentity,
      `alias ${alias} must name the native home`
    )
  }

  // The registry-fed home rides the same identity seam.
  assert.equal(
    resolveDesktopHermesHome({
      home: 'C:\\Users\\User',
      env: {},
      platform: 'win32',
      readWindowsHome: (): string => '/c/Users/User/.hermes'
    }),
    nativeIdentity
  )

  // Translation happens before resolve, so the profiles-parent unwrap keeps
  // working for alias-spelled profile homes.
  assert.equal(
    resolveDesktopHermesHome({ home: 'C:\\Users\\User', env: { HERMES_HOME: '/c/Users/User/hermes/profiles/default' }, platform: 'win32' }),
    path.win32.resolve('C:\\Users\\User\\hermes')
  )

  // A tail-less drive alias names the drive root, mirroring the frozen helper.
  assert.equal(
    resolveDesktopHermesHome({ home: 'C:\\Users\\User', env: { HERMES_HOME: '/c' }, platform: 'win32' }),
    'C:\\'
  )
})

test('non-drive-alias homes are never rewritten by the Windows translation', (): void => {
  const nativeIdentity: string = path.win32.resolve('C:\\Users\\User\\.hermes')

  for (const raw of ['/home/User/.hermes', '/tmp/hermes-home', 'C:\\Users\\User\\.hermes', 'relative/home']) {
    const env: NodeJS.ProcessEnv = { HERMES_HOME: raw }
    const resolved: string = resolveDesktopHermesHome({ home: 'C:\\Users\\User', env, platform: 'win32', directoryExists: (): boolean => true })

    assert.equal(resolved, path.win32.resolve(raw), `${raw} must stay untouched by the alias translation`)
  }

  const env: NodeJS.ProcessEnv = { HERMES_HOME: '/home/User/.hermes' }
  assert.notEqual(
    resolveDesktopHermesHome({ home: 'C:\\Users\\User', env, platform: 'win32', directoryExists: (): boolean => true }),
    nativeIdentity,
    '/home-spelled homes must not adopt the native drive identity'
  )
})

test('POSIX drive-alias-looking homes are left untouched', (): void => {
  const env: NodeJS.ProcessEnv = { HERMES_HOME: '/c/Users/User/.hermes' }

  assert.equal(
    resolveDesktopHermesHome({ home: '/home/User', env, platform: 'linux' }),
    '/c/Users/User/.hermes'
  )
})
