import { useCallback } from 'react'
import type { NavigateFunction } from 'react-router'

import { navigateToWorkspacePage } from '@/app/routes'
import { prepareDefaultNewSession } from '@/app/session/new-session-route'
import type { SidebarNavItem } from '@/app/types'
import { setWorkspaceScope } from '@/components/pane-shell/workspace-scope'
import { notifyError } from '@/store/notifications'

import { openSidebarGit } from './open-sidebar-git'

export function useSidebarSelection(navigate: NavigateFunction, startFreshSessionDraft: () => void) {
  return useCallback(
    (item: SidebarNavItem) => {
      if (item.action === 'git') {
        void openSidebarGit(navigate).catch(error => notifyError(error, 'Git'))

        return
      }

      if (item.action === 'new-session') {
        prepareDefaultNewSession()
        setWorkspaceScope('sessions')
        startFreshSessionDraft()

        return
      }

      if (item.route) {
        navigateToWorkspacePage(navigate, item.route)
      }
    },
    [navigate, startFreshSessionDraft]
  )
}
