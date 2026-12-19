import { useStore } from '@nanostores/react'
import { useEffect } from 'react'

import { FileDiffPanel } from '@/components/chat/diff-lines'
import { DiffSkeleton, TreeSkeleton } from '@/components/chat/skeletons'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { DiffCount } from '@/components/ui/diff-count'
import { SegmentedControl } from '@/components/ui/segmented-control'
import { Tip } from '@/components/ui/tooltip'
import { useDelayedTrue } from '@/hooks/use-delayed-true'
import { useI18n } from '@/i18n'
import { sessionTitle } from '@/lib/chat-runtime'
import { displayPath } from '@/lib/display-path'
import { cn } from '@/lib/utils'
import { $panesFlipped } from '@/store/layout'
import { notifyError } from '@/store/notifications'
import { $projectTree } from '@/store/project-tree'
import {
  $reviewDiff,
  $reviewDiffLoading,
  $reviewFiles,
  $reviewHistoryLoading,
  $reviewIsRepo,
  $reviewLoading,
  $reviewPinnedChatId,
  $reviewRevertTarget,
  $reviewScope,
  $reviewScopeCwd,
  $reviewSelectedPath,
  $reviewTreeMode,
  $reviewView,
  cancelRevert,
  clearReviewSelection,
  closeReview,
  confirmRevert,
  refreshReview,
  refreshReviewHistory,
  requestRevert,
  setReviewView,
  stageReviewFile,
  toggleReviewTreeMode,
  unstageReviewFile
} from '@/store/review'
import { $scmBranchesLoading, $scmStashesLoading, $scmTagsLoading, refreshScmRefs } from '@/store/scm-refs'
import { $cronSessions, $messagingSessions, $sessions, $unlistedSessionOwnerRows } from '@/store/session'
import { loadedSessionRow } from '@/store/session-states'
import { usePortalShell } from '@/store/shell-variant'

import { SidebarPanelLabel } from '../../shell/sidebar-label'
import { PaneEmptyState, RightSidebarSectionHeader } from '../index'

import { ReviewFileTree } from './file-tree'
import { ReviewHistory } from './history'
import { ReviewScmRail } from './scm-rail'
import { ReviewScopeRow } from './scope-row'
import { ReviewShipBar } from './ship-bar'

// Compact header/diff action buttons — micro hit targets packed tight, matching
// the rest of the app's icon-action rows.
const ACTION_BTN = 'size-5'

/** Classic caps the selected diff under the tree, as on main; the redesign's tool panel gives it
 *  the larger share. */
function useReviewDiffSize(): string {
  return usePortalShell() ? 'min-h-0 flex-[2]' : 'max-h-[55%] shrink-0'
}

export function ReviewPane() {
  const { t } = useI18n()
  const c = t.statusStack.coding
  const panesFlipped = useStore($panesFlipped)
  const files = useStore($reviewFiles)
  const loading = useStore($reviewLoading)
  const isRepo = useStore($reviewIsRepo)
  const selectedPath = useStore($reviewSelectedPath)
  const diff = useStore($reviewDiff)
  const diffLoading = useStore($reviewDiffLoading)
  const scope = useStore($reviewScope)
  const pinned = useStore($reviewScopeCwd)
  const view = useStore($reviewView)
  // The first scope is set before the pane opens. Its change listener only
  // refreshes an already open pane, so load references on entry as well.
  useEffect(() => {
    if (view === 'scm') {
      void refreshScmRefs()
    }
  }, [view])
  const historyLoading = useStore($reviewHistoryLoading)
  // Stage / unstage / revert and the ship bar act on the working tree, so they
  // only apply to the uncommitted scope; branch / last-turn are read-only.
  const isUncommitted = scope === 'uncommitted'

  const diffSize = useReviewDiffSize()
  const selectedFile = files.find(file => file.path === selectedPath)
  const hasFiles = files.length > 0
  // A repo (or a load that may reveal one) gets the header + scope chrome; the
  // SCM rail keeps the header (refresh button) even outside a repo.
  const showChrome = loading || historyLoading || isRepo || view === 'scm'
  // Delay the skeletons so fast loads (most project switches) just blank → content
  // instead of flashing a jarring loading state.
  const showTreeSkeleton = useDelayedTrue(loading && !hasFiles)
  const showDiffSkeleton = useDelayedTrue(diffLoading)

  return (
    <aside
      aria-label={c.review}
      className={cn(
        'before:pointer-events-none relative flex h-full w-full min-w-0 flex-col overflow-hidden border-(--ui-stroke-secondary) bg-(--ui-sidebar-surface-background) pt-(--titlebar-height) text-(--ui-text-tertiary)',
        panesFlipped
          ? 'border-r shadow-[inset_-0.0625rem_0_0_color-mix(in_srgb,white_18%,transparent)]'
          : 'border-l shadow-[inset_0.0625rem_0_0_color-mix(in_srgb,white_18%,transparent)]'
      )}
      data-slot="review-pane"
    >
      {showChrome && <ReviewToolbar hasFiles={hasFiles} isUncommitted={isUncommitted} />}

      {pinned && (
        <div className="truncate px-2.5 py-1 font-mono text-[0.68rem] text-(--ui-text-secondary)" title={pinned}>
          {displayPath(pinned)}
        </div>
      )}
      {showChrome && view === 'changes' && <ReviewScopeRow />}

      {showChrome && <ReviewPinnedChat />}

      {view === 'history' ? (
        <ReviewHistory />
      ) : view === 'scm' ? (
        <ReviewScmRail />
      ) : showChrome ? (
        hasFiles ? (
          <ReviewFileTree />
        ) : showTreeSkeleton ? (
          <TreeSkeleton />
        ) : loading ? (
          <div className="min-h-0 flex-1" />
        ) : (
          <PaneEmptyState label={t.rightSidebar.noDiffs} />
        )
      ) : (
        // No repo at all → same terse empty state, just without the chrome.
        <PaneEmptyState label={t.rightSidebar.noDiffs} />
      )}

      {/* Selected file's diff — reuses the shiki-highlighted FileDiffPanel. */}
      {view === 'changes' && selectedFile && (
        <div className={cn('flex flex-col border-t border-(--ui-stroke-secondary)', diffSize)} data-slot="review-diff">
          <div className="flex items-center gap-1 px-2.5 py-1.5" data-suppress-pane-reveal-side="">
            <span
              className="min-w-0 flex-1 truncate font-mono text-[0.66rem] text-(--ui-text-secondary)"
              title={displayPath(selectedFile.path)}
            >
              {displayPath(selectedFile.path)}
            </span>
            <DiffCount added={selectedFile.added} className="text-[0.64rem] leading-4" removed={selectedFile.removed} />
            {isUncommitted && (
              <Tip label={selectedFile.staged ? c.unstage : c.stage}>
                <Button
                  aria-label={selectedFile.staged ? c.unstage : c.stage}
                  className={ACTION_BTN}
                  onClick={() =>
                    void (
                      selectedFile.staged ? unstageReviewFile(selectedFile.path) : stageReviewFile(selectedFile.path)
                    ).catch(err => notifyError(err, c.stage))
                  }
                  size="icon-xs"
                  variant="ghost"
                >
                  <Codicon name={selectedFile.staged ? 'remove' : 'add'} size="0.8rem" />
                </Button>
              </Tip>
            )}
            <Button
              aria-label={c.close}
              className={ACTION_BTN}
              onClick={clearReviewSelection}
              size="icon-xs"
              variant="ghost"
            >
              <Codicon name="close" size="0.8rem" />
            </Button>
          </div>
          <div className="min-h-0 flex-1 overflow-auto px-1 pb-1">
            {diffLoading ? (
              showDiffSkeleton ? (
                <DiffSkeleton />
              ) : null
            ) : diff ? (
              <FileDiffPanel className="mx-0 mb-0 h-full max-h-none" diff={diff} path={selectedFile.path} virtualized />
            ) : (
              <div className="py-6 text-center text-[0.66rem] text-muted-foreground/60">{c.noDiff}</div>
            )}
          </div>
        </div>
      )}

      {view === 'changes' && <ReviewShipBar />}

      <RevertConfirmation />
    </aside>
  )
}

interface ReviewToolbarProps {
  hasFiles: boolean
  isUncommitted: boolean
}

function ReviewToolbar({ hasFiles, isUncommitted }: ReviewToolbarProps) {
  const { t } = useI18n()
  const c = t.statusStack.coding
  const treeMode = useStore($reviewTreeMode)
  const view = useStore($reviewView)
  const loading = useStore($reviewLoading)
  const historyLoading = useStore($reviewHistoryLoading)
  const branchesLoading = useStore($scmBranchesLoading)
  const tagsLoading = useStore($scmTagsLoading)
  const stashesLoading = useStore($scmStashesLoading)
  // Any of the three SCM lists refilling spins the rail's refresh affordance.
  const scmLoading = branchesLoading || tagsLoading || stashesLoading

  return (
    <RightSidebarSectionHeader data-suppress-pane-reveal-side="">
      <div className="flex min-w-0 flex-1">
        {/* Pure self-naming label — redundant under a zone tab that already
            says "review", so the zone header hides it (styles.css). */}
        <SidebarPanelLabel data-pane-self-label="">{c.review}</SidebarPanelLabel>
      </div>
      <SegmentedControl
        className="mr-1"
        onChange={setReviewView}
        options={[
          { id: 'changes', label: c.changes },
          { id: 'history', label: c.history },
          { id: 'scm', label: c.scm }
        ]}
        sizing="content"
        value={view}
      />
      {view === 'changes' && (
        <>
          <Tip label={treeMode === 'tree' ? c.viewAsList : c.viewAsTree}>
            <Button
              aria-label={treeMode === 'tree' ? c.viewAsList : c.viewAsTree}
              className={ACTION_BTN}
              disabled={!hasFiles}
              onClick={toggleReviewTreeMode}
              size="icon-xs"
              variant="ghost"
            >
              <Codicon name={treeMode === 'tree' ? 'list-flat' : 'list-tree'} size="0.8125rem" />
            </Button>
          </Tip>
          <Tip label={c.stageAll}>
            <Button
              aria-label={c.stageAll}
              className={ACTION_BTN}
              disabled={!hasFiles || !isUncommitted}
              onClick={() => void stageReviewFile(null).catch(err => notifyError(err, c.stageAll))}
              size="icon-xs"
              variant="ghost"
            >
              <Codicon name="add" size="0.8125rem" />
            </Button>
          </Tip>
          <Tip label={c.revertAll}>
            <Button
              aria-label={c.revertAll}
              className={ACTION_BTN}
              disabled={!hasFiles || !isUncommitted}
              onClick={() => requestRevert(null)}
              size="icon-xs"
              variant="ghost"
            >
              <Codicon name="discard" size="0.8125rem" />
            </Button>
          </Tip>
        </>
      )}
      <Tip label={t.rightSidebar.refreshTree}>
        <Button
          aria-label={t.rightSidebar.refreshTree}
          className={ACTION_BTN}
          onClick={() => {
            if (view === 'history') {
              void refreshReviewHistory()
            } else if (view === 'scm') {
              void refreshScmRefs()
            } else {
              void refreshReview()
            }
          }}
          size="icon-xs"
          variant="ghost"
        >
          <Codicon
            name="refresh"
            size="0.8125rem"
            spinning={view === 'history' ? historyLoading : view === 'scm' ? scmLoading : loading}
          />
        </Button>
      </Tip>
      <Button aria-label={c.close} className={ACTION_BTN} onClick={closeReview} size="icon-xs" variant="ghost">
        <Codicon name="close" size="0.8125rem" />
      </Button>
    </RightSidebarSectionHeader>
  )
}

function RevertConfirmation() {
  const { t } = useI18n()
  const c = t.statusStack.coding
  const revertTarget = useStore($reviewRevertTarget)
  // `{ path: null }` → revert all; `{ path: '…' }` → revert one file.
  const revertingAll = revertTarget?.path == null

  return (
    <ConfirmDialog
      confirmLabel={revertingAll ? c.revertAll : c.revert}
      description={
        <>
          {revertingAll ? c.revertAllConfirm : c.revertConfirm}
          {!revertingAll && revertTarget?.path && (
            <span
              className="mt-2 block truncate font-mono text-[0.7rem] text-(--ui-text-secondary)"
              title={displayPath(revertTarget.path)}
            >
              {displayPath(revertTarget.path)}
            </span>
          )}
        </>
      }
      destructive
      // confirmRevert closes the dialog itself, then reverts in the
      // background — so the failure lands in a toast, not inline.
      dismissOnConfirm
      onClose={cancelRevert}
      onConfirm={() => confirmRevert().catch(err => void notifyError(err, c.revert))}
      open={revertTarget !== undefined}
      title={revertingAll ? c.revertAll : c.revert}
    />
  )
}

/** Names the chat this Review belongs to while another chat is focused: the pane keeps its chat's
 *  repo (it never jumps to the focused one), so the label says whose diff is on screen. */
function ReviewPinnedChat() {
  const { t } = useI18n()
  const pinned = useStore($reviewPinnedChatId)
  const title = useLoadedSessionTitle(pinned)

  if (!pinned) {
    return null
  }

  const label = title ? t.statusStack.coding.pinnedTo(title) : t.statusStack.coding.pinnedToOtherChat

  return (
    <div
      className="flex min-w-0 items-center gap-1.5 px-3 pb-1.5 text-[0.7rem] text-(--ui-text-tertiary)"
      data-slot="review-pinned-chat"
      data-suppress-pane-reveal-side=""
    >
      <Codicon aria-hidden name="pinned" size="0.75rem" />
      <span className="min-w-0 truncate" title={label}>
        {label}
      </span>
    </div>
  )
}

/** A chat's title from every slice the sidebar has loaded (recents, cron, messaging, unlisted rows,
 *  and the project tree, where an older tile's row often lives), re-read when any of them lands. */
function useLoadedSessionTitle(storedSessionId: null | string): null | string {
  useStore($sessions)
  useStore($cronSessions)
  useStore($messagingSessions)
  useStore($unlistedSessionOwnerRows)
  useStore($projectTree)

  const row = storedSessionId ? loadedSessionRow(storedSessionId) : undefined

  return row ? sessionTitle(row) : null
}
