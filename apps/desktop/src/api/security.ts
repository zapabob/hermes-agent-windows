import { hermesApi, profileScoped } from './client'

export type SecurityVerdict = 'CLEAN' | 'MALICIOUS' | 'SCAN_ERROR' | 'SUSPICIOUS' | 'UNKNOWN'

export interface SecurityFinding {
  details: Record<string, unknown>
  name: string
  score: number
  source: string
  state: string
}

export interface SecurityScanResult {
  file_verdict?: 'CLEAN' | 'MALICIOUS' | 'SUSPICIOUS' | 'UNKNOWN'
  engine_health?: 'DEGRADED' | 'ERROR' | 'HEALTHY' | 'UNAVAILABLE'
  execution_decision?: 'ALLOW' | 'BLOCK' | 'REVIEW' | 'WARN'
  action: string
  cached: boolean
  engine_versions: Record<string, string>
  error: null | string
  findings: SecurityFinding[]
  path: string
  quarantine_id: null | string
  score: number
  sha256: string
  size: number
  verdict: SecurityVerdict
}

export interface SecurityEvent {
  action: string
  created_at: string
  details_json: string
  event_type: string
  id: number
  subject: string
  verdict: null | SecurityVerdict
}

export interface QuarantineItem {
  blob_name: string
  created_at: string
  deleted_at: null | string
  findings_json: string
  id: string
  engine_versions_json: string
  original_filename: string
  original_path: string
  restored_at: null | string
  sha256: string
  size: number
  verdict: SecurityVerdict
}

export interface SecurityFeed {
  details_json: string
  name: string
  status: string
  updated_at: string
  version: string
}

export interface SecuritySummary {
  detections: number
  files_scanned: number
  last_scan: null | string
  last_signature_update: null | string
  quarantine_count: number
}

export interface SecurityStatus {
  auto_update?: { enabled: boolean; interval_hours: number; due: boolean; failed: boolean }
  auto_quarantine: boolean
  enabled: boolean
  engines: Record<string, string>
  feeds: SecurityFeed[]
  quarantine: QuarantineItem[]
  recent_events: SecurityEvent[]
  summary: SecuritySummary
  vault_key_protection: string
  watch: { enabled: boolean; error?: string; pid: null | number; running: boolean }
}

export type SecurityPostureState = 'fail' | 'pass' | 'review' | 'unavailable' | 'warn'
export type SecurityPostureSeverity = 'critical' | 'high' | 'info' | 'low' | 'medium'

export interface SecurityPostureCheck {
  expected: unknown
  id: string
  observed: unknown
  severity: SecurityPostureSeverity
  status: SecurityPostureState
}

export interface SecurityPostureListener {
  address: string
  exposure: 'loopback' | 'network'
  pid: null | number
  port: number
  process_name: string
}

export interface SecurityPostureReport {
  checks: SecurityPostureCheck[]
  counts: Partial<Record<SecurityPostureState, number>>
  generated_at: string
  host: {
    defender: {
      antivirus_enabled: boolean | null
      realtime_enabled: boolean | null
      signature_age_hours: null | number
      status: string
    }
    disk: { free_bytes: null | number }
    firewall: {
      profiles: Record<string, { default_inbound_action: string; enabled: boolean }>
    }
    listeners: {
      api_addresses: string[]
      api_owner_verified: boolean | null
      loopback: null | number
      network: null | number
      records: SecurityPostureListener[]
    }
    platform: string
  }
  overall: 'attention' | 'critical' | 'high_risk' | 'pass'
  schema: 'hermes-security-posture-v1'
  supply_chain: {
    finding_count: number
    findings: Array<Record<string, unknown>>
    findings_truncated: boolean
    severity_counts: Record<string, number>
    total_components_scanned: number
  }
}

export function getSecurityStatus(): Promise<SecurityStatus> {
  return hermesApi<SecurityStatus>({ ...profileScoped(), path: '/api/security/status' })
}

export function runSecurityPostureAudit(request: { include_supply_chain: boolean }): Promise<SecurityPostureReport> {
  return hermesApi<SecurityPostureReport>({
    ...profileScoped(),
    path: '/api/security/posture',
    method: 'POST',
    body: request,
    timeoutMs: 180_000
  })
}

export function runSecurityScan(request: {
  path?: string
  scope: 'custom' | 'full' | 'quick'
  quarantine: boolean
}): Promise<{ results: SecurityScanResult[] }> {
  return hermesApi<{ results: SecurityScanResult[] }>({
    ...profileScoped(),
    path: '/api/security/scan',
    method: 'POST',
    body: { ...request, confirmed: request.quarantine },
    timeoutMs: request.scope === 'full' ? 600_000 : 180_000
  })
}

export function updateSecurityTools(): Promise<{ clamav: string; yara: string }> {
  return hermesApi({
    ...profileScoped(),
    path: '/api/security/tools/update',
    method: 'POST',
    body: { confirmed: true },
    timeoutMs: 600_000
  })
}

export function updateSecurityDefinitions(): Promise<{ ok: boolean; error?: string; state: string; version?: string }> {
  return hermesApi({
    ...profileScoped(),
    path: '/api/security/update',
    method: 'POST',
    body: { confirmed: true },
    timeoutMs: 600_000
  })
}

export function setSecurityWatch(action: 'disable' | 'enable'): Promise<{ ok: boolean }> {
  return hermesApi({
    ...profileScoped(),
    path: '/api/security/watch',
    method: 'POST',
    body: { action, confirmed: true },
    timeoutMs: 60_000
  })
}

export function restoreQuarantineItem(id: string, force = false): Promise<{ ok: boolean; path: string }> {
  return hermesApi({
    ...profileScoped(),
    path: `/api/security/quarantine/${encodeURIComponent(id)}/restore`,
    method: 'POST',
    body: { confirmed: true, force }
  })
}

export function deleteQuarantineItem(id: string): Promise<{ deleted: boolean; id: string; ok: boolean }> {
  return hermesApi({
    ...profileScoped(),
    path: `/api/security/quarantine/${encodeURIComponent(id)}?confirmed=true`,
    method: 'DELETE'
  })
}

export type QuarantineDetail = Omit<QuarantineItem, 'findings_json'> & {
  findings: unknown[]
  blob_present: boolean
}

export function listQuarantineItems(offset?: number): Promise<{ items: QuarantineItem[]; has_more?: boolean }> {
  const query = offset === undefined ? '' : `?offset=${offset}&limit=50`
  return hermesApi({ ...profileScoped(), path: `/api/security/quarantine${query}` })
}

export function inspectQuarantineItem(id: string): Promise<QuarantineDetail> {
  return hermesApi({
    ...profileScoped(),
    path: `/api/security/quarantine/${encodeURIComponent(id)}`
  })
}
