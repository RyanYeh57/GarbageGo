import type {
  ChatResponse, ChatTurn, EtaEstimate, Health, Origin, RecommendationResponse, StopCandidate, StopDetail, WalkRoute,
} from './models'

export type ApiError =
  /** 沒網路，或代理伺服器連不到後端。 */
  | { kind: 'unreachable' }
  | { kind: 'timeout' }
  | { kind: 'notFound' }
  | { kind: 'rateLimited' }
  | { kind: 'server'; status: number }
  /** 有回應，但不是約定的格式。 */
  | { kind: 'badResponse' }

export type Result<T> = { ok: true; value: T } | { ok: false; error: ApiError }

const failed = (error: ApiError): Result<never> => ({ ok: false, error })

function statusError(status: number): ApiError {
  if (status === 404) return { kind: 'notFound' }
  if (status === 429) return { kind: 'rateLimited' }
  // 502、504 來自 Caddy，52x 來自 Cloudflare：都是後端沒有回應。
  if (status === 502 || status === 504 || status >= 520) return { kind: 'unreachable' }
  return { kind: 'server', status }
}

/**
 * 後端 API 的唯一入口。逾時照 docs/architecture/app-integration.md §5.2；不自動重試（`/chat` 重試會多花費用）。
 * simulatedAt 是開發版的模擬時間，沒設定時是 null。
 */
export function createApi(simulatedAt: () => string | null = () => null, baseUrl = '/api') {
  async function call<T>(
    path: string,
    seconds: number,
    hasShape: (body: any) => boolean,
    { query = {}, body, signal }: { query?: Record<string, unknown>; body?: object; signal?: AbortSignal } = {},
  ): Promise<Result<T>> {
    const params = new URLSearchParams()
    for (const [key, value] of Object.entries(query)) if (value != null) params.set(key, String(value))
    const timeout = AbortSignal.timeout(seconds * 1000)
    try {
      const response = await fetch(`${baseUrl}${path}${params.size ? `?${params}` : ''}`, {
        signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
        ...(body && {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        }),
      })
      if (!response.ok) return failed(statusError(response.status))
      const value = await response.json()
      return hasShape(value) ? { ok: true, value } : failed({ kind: 'badResponse' })
    } catch (error) {
      if (timeout.aborted) return failed({ kind: 'timeout' })
      return failed({ kind: error instanceof SyntaxError ? 'badResponse' : 'unreachable' })
    }
  }

  const at = () => simulatedAt() ?? undefined

  return {
    health: () => call<Health>('/health', 10, (it) => typeof it?.db === 'string'),
    nearby: (origin: Origin, radius: number, signal?: AbortSignal) =>
      call<StopCandidate[]>('/stops/nearby', 10, Array.isArray, { query: { ...origin, radius, at: at() }, signal }),
    stop: (id: number, signal?: AbortSignal) =>
      call<StopDetail>(`/stops/${id}`, 10, (it) => Array.isArray(it?.weekly), { signal }),
    eta: (id: number, signal?: AbortSignal) =>
      call<EtaEstimate>(`/stops/${id}/eta`, 10, (it) => typeof it?.status === 'string', { query: { at: at() }, signal }),
    walk: (from: Origin, to: Origin, signal?: AbortSignal) =>
      call<WalkRoute>('/routes/walk', 15, (it) => Array.isArray(it?.coordinates), {
        query: { from_lat: from.lat, from_lon: from.lon, to_lat: to.lat, to_lon: to.lon },
        signal,
      }),
    recommend: (origin: Origin, signal?: AbortSignal) =>
      call<RecommendationResponse>('/recommendations', 20, (it) => Array.isArray(it?.alternatives), {
        body: { ...origin, at: at() },
        signal,
      }),
    chat: (message: string, origin: Origin, history: ChatTurn[], signal?: AbortSignal) =>
      call<ChatResponse>('/chat', 60, (it) => typeof it?.reply === 'string' && Array.isArray(it.tool_results), {
        body: { message, ...origin, at: at(), ...(history.length ? { history } : {}) },
        signal,
      }),
  }
}

export type Api = ReturnType<typeof createApi>
