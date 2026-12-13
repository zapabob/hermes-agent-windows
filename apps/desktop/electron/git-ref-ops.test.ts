import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

import { afterEach, test } from 'vitest'

import {
  branchCreate,
  branchDelete,
  branchRename,
  fetchRepo,
  listStashes,
  listTags,
  pullRepo,
  stashApply,
  stashCreate,
  stashDrop,
  tagCreate,
  tagDelete
} from './git-ref-ops'

const gitBinary = 'git'

function fixtureGit(args: string[], options: { cwd?: string; stdio?: 'ignore' } = {}) {
  return execFileSync(gitBinary, args, { ...options, windowsHide: true })
}

const tempDirs: string[] = []

function sleep(ms: number) {
  return new Promise(resolve => setTimeout(resolve, ms))
}

async function rmRetry(dir: string) {
  // Windows can hold a temp dir handle open briefly after the last git
  // subprocess exits; retry instead of failing the whole test file on it.
  for (let attempt = 0; attempt < 4; attempt += 1) {
    try {
      fs.rmSync(dir, { force: true, recursive: true })

      return
    } catch {
      if (attempt === 3) {
        throw new Error(`Failed to remove temp dir: ${dir}`)
      }

      await sleep(150)
    }
  }
}

afterEach(async () => {
  for (const dir of tempDirs.splice(0)) {
    await rmRetry(dir)
  }
})

// A repo with one committed tracked file. Stash tests modify it.
function makeRepo() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'hermes-desktop-git-ref-'))

  tempDirs.push(dir)
  fixtureGit(['init', '-q', '-b', 'main'], { cwd: dir })
  fixtureGit(['config', 'user.email', 'hermes-test@example.com'], { cwd: dir })
  fixtureGit(['config', 'user.name', 'Hermes Test'], { cwd: dir })
  fs.writeFileSync(path.join(dir, 'tracked.txt'), 'one\n')
  fixtureGit(['add', 'tracked.txt'], { cwd: dir })
  fixtureGit(['commit', '-qm', 'initial'], { cwd: dir })

  return dir
}

// A pair of repos: a "remote" with `main` plus a clone of it. Used for
// fetch/pull tests. The caller must remove them.
function seedRemoteAndClone(label) {
  const remoteDir = fs.mkdtempSync(path.join(os.tmpdir(), `hermes-${label}-remote-`))
  const cloneDir = fs.mkdtempSync(path.join(os.tmpdir(), `hermes-${label}-clone-`))

  tempDirs.push(remoteDir, cloneDir)
  fixtureGit(['init', '-q', '-b', 'main', remoteDir])
  fixtureGit([
    '-C',
    remoteDir,
    '-c',
    'user.email=hermes@localhost',
    '-c',
    'user.name=Hermes',
    'commit',
    '--allow-empty',
    '-m',
    'root'
  ])
  fixtureGit(['clone', '-q', remoteDir, cloneDir])

  return { cloneDir, remoteDir }
}

function remoteHead(remoteDir) {
  return fixtureGit(['-C', remoteDir, 'rev-parse', 'HEAD']).toString().trim()
}

test('listTags: empty on a fresh repo and on a non-repo path', async () => {
  const dir = makeRepo()

  assert.deepEqual(await listTags(dir, gitBinary), [])

  const nonRepo = fs.mkdtempSync(path.join(os.tmpdir(), 'hermes-nonrepo-tags-'))

  tempDirs.push(nonRepo)
  assert.deepEqual(await listTags(nonRepo, gitBinary), [])
})

test('listStashes: empty when nothing is stashed', async () => {
  assert.deepEqual(await listStashes(makeRepo(), gitBinary), [])
})

test('tagCreate: creates a lightweight tag at HEAD and lists it', async () => {
  const dir = makeRepo()

  await tagCreate(dir, 'v1.0', null, gitBinary)

  const tags = await listTags(dir, gitBinary)

  assert.equal(tags.length, 1)
  assert.equal(tags[0].name, 'v1.0')
  assert.equal(tags[0].sha, fixtureGit(['-C', dir, 'rev-parse', 'HEAD']).toString().trim())
})

test('tagCreate: tags a specified target and rejects invalid names', async () => {
  const dir = makeRepo()

  fs.writeFileSync(path.join(dir, 'tracked.txt'), 'two\n')
  fixtureGit(['add', 'tracked.txt'], { cwd: dir })
  fixtureGit(['commit', '-qm', 'second'], { cwd: dir })

  await tagCreate(dir, 'v-old', 'HEAD~1', gitBinary)

  const tags = await listTags(dir, gitBinary)

  assert.equal(tags.length, 1)
  assert.equal(tags[0].sha, fixtureGit(['-C', dir, 'rev-parse', 'HEAD~1']).toString().trim())

  await assert.rejects(tagCreate(dir, 'bad..name', null, gitBinary))
  await assert.rejects(tagCreate(dir, 'has space', null, gitBinary))
})

test('tagDelete: removes a tag', async () => {
  const dir = makeRepo()

  await tagCreate(dir, 'v1.0', null, gitBinary)
  await tagDelete(dir, 'v1.0', gitBinary)

  assert.deepEqual(await listTags(dir, gitBinary), [])
})

test('branchCreate: creates a branch at HEAD', async () => {
  const dir = makeRepo()

  await branchCreate(dir, 'feature/one', null, gitBinary)

  const created = fixtureGit(['-C', dir, 'rev-parse', 'feature/one']).toString().trim()

  assert.equal(created, fixtureGit(['-C', dir, 'rev-parse', 'HEAD']).toString().trim())
})

test('branchCreate: base param branches off a specified commit', async () => {
  const dir = makeRepo()

  fs.writeFileSync(path.join(dir, 'tracked.txt'), 'two\n')
  fixtureGit(['add', 'tracked.txt'], { cwd: dir })
  fixtureGit(['commit', '-qm', 'second'], { cwd: dir })

  await branchCreate(dir, 'from-base', 'HEAD~1', gitBinary)

  assert.equal(
    fixtureGit(['-C', dir, 'rev-parse', 'from-base']).toString().trim(),
    fixtureGit(['-C', dir, 'rev-parse', 'HEAD~1']).toString().trim()
  )
})

test('branchCreate: rejects invalid branch names', async () => {
  const dir = makeRepo()

  await assert.rejects(branchCreate(dir, '-leading-dash', null, gitBinary))
  await assert.rejects(branchCreate(dir, 'bad..name', null, gitBinary))
  await assert.rejects(branchCreate(dir, '', null, gitBinary))
})

test('branchRename: renames a branch', async () => {
  const dir = makeRepo()

  await branchCreate(dir, 'old-name', null, gitBinary)
  await branchRename(dir, 'old-name', 'new-name', gitBinary)

  assert.equal(
    fixtureGit(['-C', dir, 'rev-parse', 'new-name']).toString().trim(),
    fixtureGit(['-C', dir, 'rev-parse', 'HEAD']).toString().trim()
  )
  assert.throws(() => fixtureGit(['-C', dir, 'rev-parse', '--verify', 'old-name'], { stdio: 'ignore' }))
})

test('branchRename: rejects a rename to an invalid name', async () => {
  const dir = makeRepo()

  await assert.rejects(branchRename(dir, 'main', 'bad..name', gitBinary))
})

test('branchDelete: deletes a merged branch', async () => {
  const dir = makeRepo()

  await branchCreate(dir, 'merged', null, gitBinary)
  await branchDelete(dir, 'merged', false, gitBinary)

  assert.throws(() => fixtureGit(['-C', dir, 'rev-parse', '--verify', 'merged'], { stdio: 'ignore' }))
})

test('branchDelete: refuses the checked-out branch', async () => {
  const dir = makeRepo()

  await assert.rejects(branchDelete(dir, 'main', false, gitBinary))
})

test('branchDelete: force-deletes an unmerged branch', async () => {
  const dir = makeRepo()

  await branchCreate(dir, 'unmerged', null, gitBinary)
  fixtureGit(['-C', dir, 'switch', 'unmerged'], { cwd: dir })
  fs.writeFileSync(path.join(dir, 'tracked.txt'), 'two\n')
  fixtureGit(['add', 'tracked.txt'], { cwd: dir })
  fixtureGit(['commit', '-qm', 'unmerged work'], { cwd: dir })
  fixtureGit(['-C', dir, 'switch', 'main'], { cwd: dir })

  // `-d` refuses an unmerged branch; `-D` goes through.
  await assert.rejects(branchDelete(dir, 'unmerged', false, gitBinary))
  await branchDelete(dir, 'unmerged', true, gitBinary)
  assert.throws(() => fixtureGit(['-C', dir, 'rev-parse', '--verify', 'unmerged'], { stdio: 'ignore' }))
})

test('stashCreate: stashes working-tree changes and leaves the tree clean', async () => {
  const dir = makeRepo()

  fs.writeFileSync(path.join(dir, 'tracked.txt'), 'two\n')
  await stashCreate(dir, 'wip fixture', false, gitBinary)

  // git's autocrlf normalizes the checkout to CRLF on Windows; compare the
  // line endings stripped.
  assert.equal(fs.readFileSync(path.join(dir, 'tracked.txt'), 'utf8').replace(/\r\n/g, '\n'), 'one\n')

  const stashes = await listStashes(dir, gitBinary)

  assert.equal(stashes.length, 1)
  assert.equal(stashes[0].index, 0)
  assert.match(stashes[0].message, /wip fixture/)
})

test('stashCreate: includeUntracked sweeps new files too', async () => {
  const dir = makeRepo()

  fs.writeFileSync(path.join(dir, 'tracked.txt'), 'two\n')
  fs.writeFileSync(path.join(dir, 'new.txt'), 'brand new\n')
  await stashCreate(dir, 'with untracked', true, gitBinary)

  assert.equal(fs.existsSync(path.join(dir, 'new.txt')), false)
  assert.equal((await listStashes(dir, gitBinary)).length, 1)
})

test('stashApply: restores the stashed changes', async () => {
  const dir = makeRepo()

  fs.writeFileSync(path.join(dir, 'tracked.txt'), 'two\n')
  await stashCreate(dir, 'wip fixture', false, gitBinary)
  await stashApply(dir, 0, gitBinary)

  assert.equal(fs.readFileSync(path.join(dir, 'tracked.txt'), 'utf8').replace(/\r\n/g, '\n'), 'two\n')
})

test('stashDrop: removes a stash', async () => {
  const dir = makeRepo()

  fs.writeFileSync(path.join(dir, 'tracked.txt'), 'two\n')
  await stashCreate(dir, 'first', false, gitBinary)
  fs.writeFileSync(path.join(dir, 'tracked.txt'), 'three\n')
  await stashCreate(dir, 'second', false, gitBinary)

  assert.equal((await listStashes(dir, gitBinary)).length, 2)

  await stashDrop(dir, 0, gitBinary)

  // Stashes are LIFO: dropping 0 removes the newest ("second"), leaving the
  // older "first" stash behind.
  const stashes = await listStashes(dir, gitBinary)

  assert.equal(stashes.length, 1)
  assert.match(stashes[0].message, /first/)
})

test('stashApply: rejects a bad index and an empty stash', async () => {
  const dir = makeRepo()

  await assert.rejects(stashApply(dir, -1, gitBinary))
  await assert.rejects(stashApply(dir, 0, gitBinary))
})

test('fetchRepo: fetches new commits from the remote', async () => {
  const { cloneDir, remoteDir } = seedRemoteAndClone('fetch')

  try {
    fixtureGit([
      '-C',
      remoteDir,
      '-c',
      'user.email=hermes@localhost',
      '-c',
      'user.name=Hermes',
      'commit',
      '--allow-empty',
      '-m',
      'remote work'
    ])

    await fetchRepo(cloneDir, 'origin', gitBinary)

    assert.equal(fixtureGit(['-C', cloneDir, 'rev-parse', 'origin/main']).toString().trim(), remoteHead(remoteDir))
  } finally {
    fs.rmSync(cloneDir, { recursive: true, force: true })
    fs.rmSync(remoteDir, { recursive: true, force: true })
  }
}, 30_000)

test('pullRepo: fast-forwards the local branch', async () => {
  const { cloneDir, remoteDir } = seedRemoteAndClone('pull')

  try {
    fixtureGit([
      '-C',
      remoteDir,
      '-c',
      'user.email=hermes@localhost',
      '-c',
      'user.name=Hermes',
      'commit',
      '--allow-empty',
      '-m',
      'remote work'
    ])

    await pullRepo(cloneDir, false, gitBinary)

    assert.equal(fixtureGit(['-C', cloneDir, 'rev-parse', 'HEAD']).toString().trim(), remoteHead(remoteDir))
  } finally {
    fs.rmSync(cloneDir, { recursive: true, force: true })
    fs.rmSync(remoteDir, { recursive: true, force: true })
  }
}, 30_000)

test('pullRepo: rejects when no upstream is configured', async () => {
  const dir = makeRepo()

  await assert.rejects(pullRepo(dir, false, gitBinary))
})
