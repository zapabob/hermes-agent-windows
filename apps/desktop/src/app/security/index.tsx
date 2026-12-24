import { useStore } from '@nanostores/react'
import type * as React from 'react'
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'

import { $apiRequestScope } from '@/api/client'
import { updateSecurityTools } from '@/api/security'
import { PAGE_INSET_X } from '@/app/layout-constants'
import { PageHeader } from '@/app/redesign/page-header'
import { PageSectionHeader } from '@/app/redesign/page-section'
import { PageLoader } from '@/components/page-loader'
import { StatusDot, type StatusTone } from '@/components/status-dot'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { ErrorBanner } from '@/components/ui/error-state'
import { Input } from '@/components/ui/input'
import {
  deleteQuarantineItem,
  getApiRequestConnection,
  getApiRequestProfile,
  getSecurityStatus,
  inspectQuarantineItem,
  listQuarantineItems,
  type QuarantineDetail,
  type QuarantineItem,
  restoreQuarantineItem,
  runSecurityPostureAudit,
  runSecurityScan,
  type SecurityPostureReport,
  type SecurityPostureState,
  type SecurityScanResult,
  type SecurityStatus,
  setSecurityWatch,
  updateSecurityDefinitions
} from '@/hermes'
import { useI18n } from '@/i18n'
import { cn } from '@/lib/utils'
import { confirm } from '@/store/confirm'
import { $activeGatewayRoute, $gateway, gatewayActivationEpoch } from '@/store/gateway'
import { notify, notifyError } from '@/store/notifications'
import { usePortalShell } from '@/store/shell-variant'

import type { SetStatusbarItemGroup } from '../shell/statusbar-controls'

interface SecurityViewProps extends React.ComponentProps<'section'> {
  setStatusbarItemGroup?: SetStatusbarItemGroup
}

function toneForEngine(version: string): StatusTone {
  return !version.trim() || /unavailable|error|timeout|stale/i.test(version) ? 'bad' : 'good'
}

function toneForVerdict(verdict: null | string): string {
  if (verdict === 'MALICIOUS' || verdict === 'SCAN_ERROR') {
    return 'text-destructive'
  }

  if (verdict === 'SUSPICIOUS' || verdict === 'UNKNOWN') {
    return 'text-amber-600 dark:text-amber-300'
  }

  return 'text-(--ui-text-secondary)'
}

function formatBytes(value: number): string {
  if (value < 1024) {
    return `${value} B`
  }

  if (value < 1024 * 1024) {
    return `${(value / 1024).toFixed(1)} KB`
  }

  return `${(value / (1024 * 1024)).toFixed(1)} MB`
}

function formatTime(value: string): string {
  const parsed = new Date(value)

  return Number.isNaN(parsed.valueOf()) ? value : parsed.toLocaleString()
}

function formatEvidence(serialized: string): string {
  try {
    const value: unknown = JSON.parse(serialized)

    const record =
      value && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : null

    const findings = Array.isArray(value) ? value : Array.isArray(record?.findings) ? record.findings : []

    const labels = findings.flatMap(item => {
      if (!item || typeof item !== 'object' || Array.isArray(item)) {
        return []
      }

      const finding = item as Record<string, unknown>

      return typeof finding.source === 'string' && typeof finding.name === 'string'
        ? [`${finding.source}: ${finding.name}`]
        : []
    })

    if (labels.length > 0) {
      return labels.join('; ')
    }

    return typeof record?.sha256 === 'string' ? `SHA-256: ${record.sha256}` : '—'
  } catch {
    return '—'
  }
}

function postureTone(status: SecurityPostureState): StatusTone {
  if (status === 'pass') {
    return 'good'
  }

  return status === 'fail' ? 'bad' : 'warn'
}

function formatPostureValue(value: unknown): string {
  if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
    return String(value)
  }

  try {
    return JSON.stringify(value)
  } catch {
    return '—'
  }
}

async function confirmForCurrentProfile(options: Parameters<typeof confirm>[0]) {
  const epoch = gatewayActivationEpoch()
  const connection = getApiRequestConnection()
  const profile = getApiRequestProfile()
  return (
    (await confirm(options)) &&
    epoch === gatewayActivationEpoch() &&
    connection === getApiRequestConnection() &&
    profile === getApiRequestProfile()
  )
}

function useSecurityCenter() {
  const { t } = useI18n()
  const s = t.security
  const [status, setStatus] = useState<SecurityStatus | null>(null)
  const [items, setItems] = useState<QuarantineItem[] | null>(null)
  const [detail, setDetail] = useState<QuarantineDetail | null>(null)
  const generation = useRef(0)
  const page = useRef(0)
  const [more, setMore] = useState(false)
  const [loading, setLoading] = useState(false)
  const locked = useRef(false)
  const mounted = useRef(true)
  const profile = getApiRequestProfile()
  const connection = getApiRequestConnection()
  const activation = gatewayActivationEpoch()
  const current = useCallback(
    () =>
      mounted.current &&
      profile === getApiRequestProfile() &&
      connection === getApiRequestConnection() &&
      activation === gatewayActivationEpoch(),
    [activation, connection, profile]
  )
  const [busy, setBusy] = useState<null | string>(null)
  const [error, setError] = useState<null | string>(null)
  const [customPath, setCustomPath] = useState('')
  const [posture, setPosture] = useState<SecurityPostureReport | null>(null)
  const [scanResults, setScanResults] = useState<SecurityScanResult[]>([])
  const activeRoute = useStore($activeGatewayRoute)
  const activeGateway = useStore($gateway)

  const refresh = useCallback(
    async (offset = page.current) => {
      if (!current()) {
        return
      }
      const request = ++generation.current
      const valid = () => current() && request === generation.current
      page.current = offset
      setLoading(true)
      setError(null)
      setDetail(null)
      setMore(false)
      setItems(null)
      try {
        const [summary, listing] = await Promise.allSettled([getSecurityStatus(), listQuarantineItems(offset)])
        if (!valid()) {
          return
        }
        if (summary.status === 'fulfilled') {
          setStatus(summary.value)
        }
        if (listing.status === 'rejected') {
          throw listing.reason
        }
        if (offset && listing.value.items.length === 0) {
          // A concurrent removal can invalidate even the preceding page.
          page.current = 0
          const first = await listQuarantineItems(0)
          if (!valid()) {
            return
          }
          setItems(first.items)
          setMore(Boolean(first.has_more))
        } else {
          setItems(listing.value.items)
          setMore(Boolean(listing.value.has_more))
        }
        if (summary.status === 'rejected') {
          throw summary.reason
        }
      } catch (err) {
        if (!valid()) {
          return
        }
        setError(err instanceof Error ? err.message : String(err))
        notifyError(err, s.failedLoad)
      } finally {
        if (valid()) {
          setLoading(false)
        }
      }
    },
    [current, s.failedLoad]
  )

  useLayoutEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  useEffect(() => {
    setPosture(null)
    setScanResults([])
    setStatus(null)
    setItems(null)
    setBusy(null)
    setError(null)
    void refresh(0)
  }, [refresh, activeRoute, activeGateway])

  useEffect(() => {
    if (busy !== null) {
      return
    }
    const timer = window.setInterval(() => {
      if (!locked.current && !loading && document.visibilityState === 'visible') {
        void refresh()
      }
    }, 60_000)
    return () => window.clearInterval(timer)
  }, [busy, loading, refresh, activeGateway, activeRoute])

  const run = useCallback(
    async (name: string, operation: () => Promise<unknown>) => {
      if (!current() || locked.current) {
        return
      }
      locked.current = true
      generation.current++
      setLoading(false)
      setDetail(null)
      setBusy(name)
      setError(null)
      try {
        await operation()
        // Retry is GET only: never replay a confirmed destructive operation.
        if (current()) {
          await refresh()
        }
      } catch (err) {
        if (!current()) {
          return
        }
        setError(err instanceof Error ? err.message : String(err))
        notifyError(err, s.actionFailed)
      } finally {
        locked.current = false
        if (current()) {
          setBusy(null)
        }
      }
    },
    [current, refresh, s.actionFailed]
  )

  const scan = useCallback(
    async (scope: 'custom' | 'quick') => {
      const title = scope === 'quick' ? s.confirmQuick : s.confirmCustom

      if (!(await confirmForCurrentProfile({ title, confirmLabel: scope === 'quick' ? s.quickScan : s.customScan }))) {
        return
      }

      await run(scope, async () => {
        const connection = getApiRequestConnection()
        const profile = getApiRequestProfile()
        const activationEpoch = gatewayActivationEpoch()

        const response = await runSecurityScan({
          scope,
          quarantine: true,
          ...(scope === 'custom' ? { path: customPath.trim() } : {})
        })

        if (
          activationEpoch !== gatewayActivationEpoch() ||
          connection !== getApiRequestConnection() ||
          profile !== getApiRequestProfile()
        ) {
          return
        }

        setScanResults(response.results)

        notify({
          id: 'security-scan-complete',
          kind: 'success',
          title: s.title,
          message: s.scanComplete(response.results.length)
        })
      })
    },
    [customPath, run, s]
  )

  const auditPosture = useCallback(async () => {
    await run('posture', async () => {
      const connection = getApiRequestConnection()
      const profile = getApiRequestProfile()
      const activationEpoch = gatewayActivationEpoch()
      const response = await runSecurityPostureAudit({ include_supply_chain: true })

      if (
        activationEpoch !== gatewayActivationEpoch() ||
        connection !== getApiRequestConnection() ||
        profile !== getApiRequestProfile()
      ) {
        return
      }

      setPosture(response)
    })
  }, [run])

  const updateDefinitions = useCallback(async () => {
    if (!(await confirmForCurrentProfile({ title: s.confirmUpdate, confirmLabel: s.updateDefinitions }))) {
      return
    }

    await run('update', async () => {
      const result = await updateSecurityDefinitions()

      if (!result.ok) {
        throw new Error(result.error || result.state)
      }
    })
  }, [current, run, s])

  const updateTools = useCallback(async () => {
    if (!(await confirmForCurrentProfile({ title: s.confirmTools, confirmLabel: s.updateTools }))) {
      return
    }
    await run('tools', async () => {
      const result = await updateSecurityTools()
      if (current()) {
        notify({
          id: 'security-tools',
          kind: 'success',
          title: s.updateTools,
          message: `ClamAV ${result.clamav} · YARA ${result.yara}`
        })
      }
    })
  }, [current, run, s])

  const toggleWatch = useCallback(async () => {
    if (!status) {
      return
    }

    const action = status.watch.running ? 'disable' : 'enable'
    const confirmLabel = status.watch.running ? t.common.off : t.common.on
    if (await confirmForCurrentProfile({ title: s.watcher + ' · ' + confirmLabel, confirmLabel })) {
      await run('watch', () => setSecurityWatch(action))
    }
  }, [run, status, s.watcher, t.common.off, t.common.on])

  const inspect = async (id: string) => {
    if (!current() || locked.current || loading) {
      return
    }
    const request = ++generation.current
    const valid = () => current() && request === generation.current
    setDetail(null)
    setError(null)
    if (detail?.id === id) {
      return
    }
    try {
      const value = await inspectQuarantineItem(id)
      if (valid() && value.id === id) {
        setDetail(value)
      }
    } catch (err) {
      if (valid()) {
        setError(err instanceof Error ? err.message : String(err))
      }
    }
  }

  const restore = useCallback(
    async (item: QuarantineItem) => {
      if (!current() || !(await confirmForCurrentProfile({ title: s.confirmRestore, confirmLabel: s.restore }))) {
        return
      }

      await run(`restore:${item.id}`, () => restoreQuarantineItem(item.id))
    },
    [current, run, s]
  )

  const remove = useCallback(
    async (item: QuarantineItem) => {
      if (
        !current() ||
        !(await confirmForCurrentProfile({ title: s.confirmDelete, confirmLabel: s.delete, destructive: true }))
      ) {
        return
      }

      await run(`delete:${item.id}`, () => deleteQuarantineItem(item.id))
    },
    [current, run, s]
  )

  const engines = useMemo(() => Object.entries(status?.engines ?? {}), [status?.engines])

  const scannerReady = engines.some(
    ([name, version]) => ['clamav', 'yara'].includes(name) && toneForEngine(version) === 'good'
  )

  const updates = status?.auto_update
  const protectionReady = Boolean(status?.enabled && scannerReady && status.watch.running && !updates?.due)

  return {
    auditPosture,
    busy: busy ?? (loading ? 'page' : null),
    offset: page.current,
    more,
    customPath,
    detail,
    inspect,
    items: items?.filter(item => !item.deleted_at && !item.restored_at),
    engines,
    error,
    posture,
    protectionReady,
    refresh,
    remove,
    restore,
    scan,
    scanResults,
    setCustomPath,
    status,
    toggleWatch,
    updateDefinitions,
    updateTools,
    updates
  }
}

export function SecurityView(props: SecurityViewProps) {
  const scope = useStore($apiRequestScope)
  useStore($activeGatewayRoute)
  useStore($gateway)
  return (
    <ScopedSecurityView
      key={JSON.stringify([scope.profile, scope.connectionId, gatewayActivationEpoch()])}
      {...props}
    />
  )
}

function ScopedSecurityView({ setStatusbarItemGroup: _setStatusbarItemGroup, className, ...props }: SecurityViewProps) {
  const { t } = useI18n()
  const s = t.security
  const portal = usePortalShell()
  const center = useSecurityCenter()
  const { auditPosture, busy, error, posture, refresh, remove, restore, scanResults, status } = center

  if (!status && !error) {
    return <PageLoader label={s.refresh} />
  }

  const refreshAction = (
    <Button aria-label={s.refresh} disabled={busy !== null} onClick={() => void refresh()} variant="outline">
      <Codicon name="refresh" />
      {s.refresh}
    </Button>
  )
  const heading = (title: string) =>
    portal ? (
      <PageSectionHeader title={title} />
    ) : (
      <h2 className="text-sm font-semibold text-(--ui-text-primary)">{title}</h2>
    )

  return (
    <section
      {...props}
      aria-label={s.title}
      className={cn('h-full min-h-0 min-w-0', className)}
      data-page-surface={portal ? '' : undefined}
    >
      <div
        className={cn(
          'h-full min-w-0 overflow-y-auto pb-16',
          portal ? 'page-stage pt-(--portal-page-top)' : PAGE_INSET_X
        )}
        data-scrolls=""
      >
        {portal ? (
          <PageHeader actions={refreshAction} description={s.subtitle} title={s.title} />
        ) : (
          <header className="flex flex-wrap items-start justify-between gap-5 border-b border-(--ui-stroke-secondary) py-8">
            <div className="min-w-[min(100%,16rem)] flex-1">
              <h1 className="text-2xl font-semibold tracking-tight text-(--ui-text-primary)">{s.title}</h1>
              <p className="mt-1 max-w-3xl text-sm leading-5 text-(--ui-text-secondary)">{s.subtitle}</p>
            </div>
            {refreshAction}
          </header>
        )}

        {error && <ErrorBanner className="mt-5">{error}</ErrorBanner>}

        {status && (
          <>
            <SecurityOverview center={center} heading={heading} status={status} />

            <section className="border-b border-(--ui-stroke-secondary) py-6">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  {heading(s.postureTitle)}
                  <p className="mt-1 max-w-3xl text-xs leading-5 text-(--ui-text-secondary)">{s.postureDescription}</p>
                </div>
                <Button disabled={busy !== null} onClick={() => void auditPosture()} variant="outline">
                  <Codicon name="shield" />
                  {s.runPostureAudit}
                </Button>
              </div>

              {posture ? (
                <>
                  <dl className="mt-5 flex flex-wrap gap-x-8 gap-y-3 text-xs">
                    <div>
                      <dt className="text-(--ui-text-tertiary)">{s.postureRisk}</dt>
                      <dd className="mt-1 flex items-center gap-2 font-medium text-(--ui-text-primary)">
                        <StatusDot
                          tone={posture.overall === 'pass' ? 'good' : posture.overall === 'attention' ? 'warn' : 'bad'}
                        />
                        {s.postureOverall[posture.overall]}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-(--ui-text-tertiary)">{s.postureLastRun}</dt>
                      <dd className="mt-1 text-(--ui-text-primary)">{formatTime(posture.generated_at)}</dd>
                    </div>
                  </dl>
                  <div className="mt-5 overflow-x-auto">
                    <table className="w-full min-w-3xl border-collapse text-left text-xs">
                      <thead className="text-(--ui-text-tertiary)">
                        <tr>
                          <th className="pb-2 font-medium">{s.control}</th>
                          <th className="pb-2 font-medium">{s.status}</th>
                          <th className="pb-2 font-medium">{s.evidence}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {posture.checks.map(check => (
                          <tr className="border-t border-(--ui-stroke-secondary)" key={check.id}>
                            <td className="py-2 pr-4">{s.postureChecks[check.id] ?? check.id}</td>
                            <td className="py-2 pr-4">
                              <span className="flex items-center gap-2">
                                <StatusDot tone={postureTone(check.status)} />
                                {s.postureStates[check.status]}
                              </span>
                            </td>
                            <td className="max-w-xl py-2 font-mono text-[11px] text-(--ui-text-secondary)">
                              {formatPostureValue(check.observed)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              ) : (
                <p className="mt-4 text-xs text-(--ui-text-tertiary)">{s.postureNotRun}</p>
              )}
            </section>

            {scanResults.length > 0 ? (
              <section className="border-b border-(--ui-stroke-secondary) py-6">
                {heading(s.scanResults)}
                {scanResults.map((result, index) => {
                  // Legacy/malformed responses do not prove engine health or
                  // grant execution authority. Keep any known legacy verdict.
                  const file =
                    typeof result.file_verdict === 'string' &&
                    ['CLEAN', 'MALICIOUS', 'SUSPICIOUS', 'UNKNOWN'].includes(result.file_verdict)
                      ? result.file_verdict
                      : typeof result.verdict === 'string' &&
                          ['CLEAN', 'MALICIOUS', 'SUSPICIOUS', 'UNKNOWN'].includes(result.verdict)
                        ? result.verdict
                        : 'UNKNOWN'

                  const health =
                    typeof result.engine_health === 'string' &&
                    ['HEALTHY', 'DEGRADED', 'UNAVAILABLE', 'ERROR'].includes(result.engine_health)
                      ? result.engine_health
                      : 'UNKNOWN'

                  const decision =
                    typeof result.execution_decision === 'string' &&
                    ['ALLOW', 'WARN', 'BLOCK', 'REVIEW'].includes(result.execution_decision)
                      ? result.execution_decision
                      : 'REVIEW'

                  return (
                    <div className="mt-4 text-xs" key={`${result.path}:${index}`}>
                      <p className="break-all font-mono text-(--ui-text-secondary)">{result.path}</p>
                      <dl className="mt-2 grid grid-cols-[repeat(auto-fit,minmax(min(100%,9rem),1fr))] gap-3">
                        <div>
                          <dt>{s.fileVerdict}</dt>
                          <dd className={toneForVerdict(file ?? null)}>{file}</dd>
                        </div>
                        <div>
                          <dt>{s.engineHealth}</dt>
                          <dd>{health}</dd>
                        </div>
                        <div>
                          <dt>{s.executionDecision}</dt>
                          <dd>{decision}</dd>
                        </div>
                      </dl>
                    </div>
                  )
                })}
              </section>
            ) : null}

            <section className="border-b border-(--ui-stroke-secondary) py-6">
              {heading(s.securitySummary)}
              <dl className="mt-4 grid grid-cols-[repeat(auto-fit,minmax(min(100%,9rem),1fr))] gap-x-6 gap-y-4 text-xs">
                <div>
                  <dt className="text-(--ui-text-tertiary)">{s.filesScanned}</dt>
                  <dd className="mt-1 text-lg font-medium text-(--ui-text-primary)">{status.summary.files_scanned}</dd>
                </div>
                <div>
                  <dt className="text-(--ui-text-tertiary)">{s.detections}</dt>
                  <dd className="mt-1 text-lg font-medium text-(--ui-text-primary)">{status.summary.detections}</dd>
                </div>
                <div>
                  <dt className="text-(--ui-text-tertiary)">{s.quarantineCount}</dt>
                  <dd className="mt-1 text-lg font-medium text-(--ui-text-primary)">
                    {status.summary.quarantine_count}
                  </dd>
                </div>
                <div>
                  <dt className="text-(--ui-text-tertiary)">{s.lastScan}</dt>
                  <dd className="mt-1 text-(--ui-text-primary)">
                    {status.summary.last_scan ? formatTime(status.summary.last_scan) : s.notYet}
                  </dd>
                </div>
                <div>
                  <dt className="text-(--ui-text-tertiary)">{s.lastSignatureUpdate}</dt>
                  <dd className="mt-1 text-(--ui-text-primary)">
                    {status.summary.last_signature_update ? formatTime(status.summary.last_signature_update) : s.notYet}
                  </dd>
                </div>
              </dl>
            </section>

            <section className="border-b border-(--ui-stroke-secondary) py-6">
              {heading(s.recentEvents)}
              {status.recent_events.length === 0 ? (
                <p className="mt-4 text-xs text-(--ui-text-tertiary)">{s.noEvents}</p>
              ) : (
                <div className="mt-4 overflow-x-auto">
                  <table className="w-full min-w-3xl border-collapse text-left text-xs">
                    <thead className="text-(--ui-text-tertiary)">
                      <tr>
                        <th className="pb-2 font-medium">{s.time}</th>
                        <th className="pb-2 font-medium">{s.subject}</th>
                        <th className="pb-2 font-medium">{s.verdict}</th>
                        <th className="pb-2 font-medium">{s.evidence}</th>
                        <th className="pb-2 font-medium">{s.action}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {status.recent_events.map(event => (
                        <tr className="border-t border-(--ui-stroke-secondary)" key={event.id}>
                          <td className="py-2 pr-4 whitespace-nowrap">{formatTime(event.created_at)}</td>
                          <td className="max-w-xl truncate py-2 pr-4 font-mono text-[11px]" title={event.subject}>
                            {event.subject}
                          </td>
                          <td className={cn('py-2 pr-4 font-mono text-[11px]', toneForVerdict(event.verdict))}>
                            {event.verdict || '—'}
                          </td>
                          <td
                            className="max-w-xl truncate py-2 pr-4 font-mono text-[11px]"
                            title={formatEvidence(event.details_json)}
                          >
                            {formatEvidence(event.details_json)}
                          </td>
                          <td className="py-2">{event.action}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            <section className="py-6">
              {heading(s.encryptedQuarantine)}
              {(center.offset > 0 || center.more) && (
                <div className="mt-2 flex items-center gap-2">
                  <Button disabled={busy !== null || !center.offset} onClick={() => void refresh(center.offset - 50)}>
                    ← {Math.max(1, center.offset / 50)}
                  </Button>
                  <span aria-live="polite">{1 + center.offset / 50}</span>
                  <Button disabled={busy !== null || !center.more} onClick={() => void refresh(center.offset + 50)}>
                    {2 + center.offset / 50} →
                  </Button>
                </div>
              )}
              {!center.items ? (
                <p className="mt-4 text-xs">{s.unavailable}</p>
              ) : center.items.length === 0 ? (
                <p className="mt-4 text-xs text-(--ui-text-tertiary)">{s.noQuarantine}</p>
              ) : (
                <div className="mt-4 overflow-x-auto">
                  <table className="w-full min-w-4xl border-collapse text-left text-xs">
                    <thead className="text-(--ui-text-tertiary)">
                      <tr>
                        <th className="pb-2 font-medium">{s.time}</th>
                        <th className="pb-2 font-medium">{s.originalPath}</th>
                        <th className="pb-2 font-medium">{s.verdict}</th>
                        <th className="pb-2 font-medium">{s.evidence}</th>
                        <th className="pb-2 font-medium">{s.size}</th>
                        <th className="pb-2 font-medium">{s.action}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {center.items.map(item => (
                        <tr className="border-t border-(--ui-stroke-secondary)" key={item.id}>
                          <td className="py-2 pr-4 whitespace-nowrap">{formatTime(item.created_at)}</td>
                          <td className="max-w-xl truncate py-2 pr-4 font-mono text-[11px]" title={item.original_path}>
                            {item.original_path}
                            {center.detail?.id === item.id && (
                              <div className="mt-2 whitespace-normal break-all" role="status">
                                <div>
                                  SHA-256: <code>{center.detail.sha256}</code>
                                </div>
                                <div>
                                  {s.evidence}: {formatEvidence(JSON.stringify(center.detail.findings))}
                                </div>
                                {!center.detail.blob_present && (
                                  <div>
                                    {s.encryptedQuarantine}: {s.unavailable}
                                  </div>
                                )}
                              </div>
                            )}
                          </td>
                          <td className={cn('py-2 pr-4 font-mono text-[11px]', toneForVerdict(item.verdict))}>
                            {item.verdict}
                          </td>
                          <td
                            className="max-w-xl truncate py-2 pr-4 font-mono text-[11px]"
                            title={formatEvidence(item.findings_json)}
                          >
                            {formatEvidence(item.findings_json)}
                          </td>
                          <td className="py-2 pr-4 whitespace-nowrap">{formatBytes(item.size)}</td>
                          <td className="py-2">
                            <div className="flex gap-3">
                              <Button
                                aria-expanded={center.detail?.id === item.id}
                                disabled={busy !== null}
                                onClick={() => void center.inspect(item.id)}
                                size="inline"
                                variant="text"
                              >
                                {t.notifications.details}
                              </Button>
                              <Button
                                disabled={busy !== null}
                                onClick={() => void restore(item)}
                                size="inline"
                                variant="text"
                              >
                                {s.restore}
                              </Button>
                              <Button
                                disabled={busy !== null}
                                onClick={() => void remove(item)}
                                size="inline"
                                variant="text"
                              >
                                {s.delete}
                              </Button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </>
        )}
      </div>
    </section>
  )
}

interface SecurityOverviewProps {
  center: ReturnType<typeof useSecurityCenter>
  heading: (title: string) => React.ReactNode
  status: SecurityStatus
}

function SecurityOverview({ center, heading, status }: SecurityOverviewProps) {
  const { t } = useI18n()
  const s = t.security
  const {
    busy,
    customPath,
    engines,
    protectionReady,
    scan,
    setCustomPath,
    toggleWatch,
    updateDefinitions,
    updateTools,
    updates
  } = center

  return (
    <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,18rem),1fr))] gap-x-6 gap-y-6 border-b border-(--ui-stroke-secondary) py-6">
      <section className="min-w-0">
        {heading(s.protectionStatus)}
        <dl className="mt-4 grid gap-2 text-xs">
          <div className="flex items-center justify-between gap-4">
            <dt className="text-(--ui-text-secondary)">{s.title}</dt>
            <dd className="flex items-center gap-2">
              <StatusDot tone={protectionReady ? 'good' : 'warn'} />
              {protectionReady ? s.enabled : s.needsAttention}
            </dd>
          </div>
          <div className="flex items-center justify-between gap-4">
            <dt className="text-(--ui-text-secondary)">{s.watcher}</dt>
            <dd>{status.watch.running ? s.enabled : s.needsAttention}</dd>
          </div>
          <div className="flex items-center justify-between gap-4">
            <dt className="text-(--ui-text-secondary)">{s.automaticQuarantine}</dt>
            <dd>{status.auto_quarantine ? s.enabled : s.needsAttention}</dd>
          </div>
          <div className="flex items-center justify-between gap-4">
            <dt className="text-(--ui-text-secondary)">{s.vaultProtection}</dt>
            <dd className="min-w-0 break-all text-right font-mono text-[11px]">{status.vault_key_protection}</dd>
          </div>
        </dl>
        <Button
          className="mt-4"
          disabled={busy !== null}
          onClick={() => void toggleWatch()}
          size="sm"
          variant="outline"
        >
          {status.watch.running ? t.common.off : t.common.on}
        </Button>
      </section>

      <section className="min-w-0">
        {heading(s.engineAvailability)}
        <dl className="mt-4 grid gap-2 text-xs">
          {engines.map(([name, version]) => (
            <div className="flex items-center justify-between gap-4" key={name}>
              <dt className="font-mono text-(--ui-text-secondary)">{name}</dt>
              <dd className="flex min-w-0 items-center gap-2">
                <StatusDot tone={toneForEngine(version)} />
                <span className="max-w-52 truncate font-mono text-[11px]" title={version}>
                  {version}
                </span>
              </dd>
            </div>
          ))}
        </dl>
        {updates && (
          <div className="mt-4 grid gap-1 text-xs">
            <div className="flex items-center justify-between gap-4">
              <span>{s.automaticUpdates}</span>
              <span>{updates.enabled ? [updates.interval_hours, s.updateHours].join(' ') : t.common.off}</span>
            </div>
            {updates.due && (
              <span className="text-amber-600 dark:text-amber-300">
                {updates.failed && updates.enabled ? s.retryPending : s.updateDue}
              </span>
            )}
          </div>
        )}
        <h3 className="mt-5 text-xs font-semibold text-(--ui-text-primary)">{s.activeFeeds}</h3>
        {status.feeds.length === 0 ? (
          <p className="mt-2 text-xs text-(--ui-text-tertiary)">{s.notYet}</p>
        ) : (
          <dl className="mt-2 grid gap-2 text-xs">
            {status.feeds.map(feed => (
              <div className="flex items-center justify-between gap-4" key={feed.name}>
                <dt className="min-w-0 truncate font-mono text-(--ui-text-secondary)" title={feed.name}>
                  {feed.name}
                </dt>
                <dd className="flex items-center gap-2 font-mono text-[11px]">
                  <StatusDot tone={feed.status === 'ok' ? 'good' : 'bad'} />
                  {feed.status}
                </dd>
              </div>
            ))}
          </dl>
        )}
      </section>

      <section className="min-w-0">
        {heading(s.scanActions)}
        <div className="mt-4 grid gap-2">
          <Button disabled={busy !== null} onClick={() => void scan('quick')} variant="outline">
            <Codicon name="search" />
            {s.quickScan}
          </Button>
          <div className="flex min-w-0 flex-wrap gap-2">
            <Input
              aria-label={s.pathPlaceholder}
              className="min-w-0 basis-48 flex-1"
              onChange={event => setCustomPath(event.target.value)}
              placeholder={s.pathPlaceholder}
              value={customPath}
            />
            <Button
              className="min-w-fit flex-1"
              disabled={busy !== null || !customPath.trim()}
              onClick={() => void scan('custom')}
              variant="outline"
            >
              {s.customScan}
            </Button>
          </div>
          <Button disabled={busy !== null} onClick={() => void updateDefinitions()} variant="outline">
            <Codicon name="cloud-download" />
            {s.updateDefinitions}
          </Button>
          <Button disabled={busy !== null} onClick={() => void updateTools()} variant="outline">
            <Codicon name="cloud-download" />
            {s.updateTools}
          </Button>
        </div>
      </section>
    </div>
  )
}
