import { capabilityScoped, hermesApi, type ProfileScope } from './client'

/** `gh` CLI readiness for the composer's GitHub suggestion pill (the gh-CLI
 *  skills are the GitHub integration; a hosted MCP needs a per-host OAuth
 *  app). Cached backend-side for five minutes. */
export interface GhAuthStatus {
  available: boolean
  authenticated: boolean
}

export function getGhAuthStatus(profile?: ProfileScope): Promise<GhAuthStatus> {
  return hermesApi<GhAuthStatus>({
    ...capabilityScoped(profile),
    path: '/api/git/gh-auth'
  })
}
