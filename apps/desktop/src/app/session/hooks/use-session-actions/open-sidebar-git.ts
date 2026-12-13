import { appViewForPath, NEW_CHAT_ROUTE, sessionRoute } from '@/app/routes'
import { desktopGitRoot } from '@/lib/desktop-fs'
import { gatewayActivationEpoch } from '@/store/gateway'
import { pickProjectFolder } from '@/store/projects'
import { revealReview, setReviewView } from '@/store/review'
import { $selectedStoredSessionId } from '@/store/session'
import { $focusedWorkspaceCwd } from '@/store/session-states'

// The Home chat has no working directory. Scope just this pane to the chosen
// repository, without changing the chat's cwd or creating a project.
export async function openSidebarGit(navigate: (to: string) => void) {
  const route = window.location.hash
  const epoch = gatewayActivationEpoch()
  const workspace = $focusedWorkspaceCwd.get()
  const changed = () => epoch !== gatewayActivationEpoch() || workspace !== $focusedWorkspaceCwd.get()
  let folder: string | undefined = workspace?.trim()
  if (!folder || !(await desktopGitRoot(folder))) {
    if (changed()) {
      return
    }
    folder = (await pickProjectFolder())?.trim()
  }
  if (!folder || changed() || route !== window.location.hash) {
    return
  }

  // The review pane is hosted by the chat workspace. Keep the current
  // session, and only leave a full page after a folder was accepted.
  if (appViewForPath(route.replace(/^#/, '')) !== 'chat') {
    const sessionId = $selectedStoredSessionId.get()

    navigate(sessionId ? sessionRoute(sessionId) : NEW_CHAT_ROUTE)
  }

  setReviewView('scm')
  revealReview(folder)
}
