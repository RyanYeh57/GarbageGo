import { createLatest, createStore } from '../../core/mvi'
import type { Api, ApiError } from '../../data/api'
import type { ChatResponse, RecommendationResponse } from '../../data/models'
import type { SessionStore } from '../../data/session'
import { dateTimeText, shortAddress, unique } from '../../domain/text'

export const MAX_QUESTION_LENGTH = 500

export type Answer =
  | { type: 'thinking' }
  | { type: 'failed'; error: ApiError }
  | {
      type: 'ready'
      title: string | null
      reply: string
      /** AI 實際查了哪些資料；什麼都沒查時是 null，畫面要提醒。 */
      basis: string | null
      time: string
      stopId: number | null
    }

export interface ChatState {
  draft: string
  question: string
  answer: Answer | null
}

export type ChatIntent =
  | { type: 'draftChanged'; text: string }
  | { type: 'ask'; question: string }
  | { type: 'answered'; answer: Answer }
  /** 回到問答首頁：丟掉這一題，還在等的也取消。 */
  | { type: 'closed' }

const INITIAL: ChatState = { draft: '', question: '', answer: null }

export function reduceChat(state: ChatState, intent: ChatIntent): ChatState {
  switch (intent.type) {
    case 'draftChanged':
      return { ...state, draft: intent.text.slice(0, MAX_QUESTION_LENGTH) }
    case 'ask': {
      const question = intent.question.trim()
      return question ? { draft: '', question, answer: { type: 'thinking' } } : state
    }
    case 'answered':
      return { ...state, answer: intent.answer }
    case 'closed':
      return { ...state, question: '', answer: null }
  }
}

/** 每次提問都是獨立的：`/chat` 不記得上一題，網頁也不保存對話。 */
export function createChat(api: Api, session: SessionStore) {
  const latest = createLatest()
  return createStore<ChatState, ChatIntent>(INITIAL, reduceChat, async (intent, { get, send }) => {
    if (intent.type === 'closed') return latest.cancel()
    const { origin } = session.get()
    if (intent.type !== 'ask' || !intent.question.trim() || !origin) return
    const signal = latest.next()
    const result = await api.chat(get().question, origin, signal)
    if (signal.aborted) return
    send({ type: 'answered', answer: result.ok ? toAnswer(result.value) : { type: 'failed', error: result.error } })
  })
}

export type ChatStore = ReturnType<typeof createChat>

const BASIS: Record<string, string[]> = {
  recommend_stops: ['附近收運點', '步行估計', '預估到點時間'],
  nearby_stops: ['附近收運點', '今日表定班表'],
}

function toAnswer({ reply, tool_results, at }: ChatResponse): Answer {
  const used = tool_results.filter((it) => !it.error)
  const recommendation = used.findLast((it) => it.tool === 'recommend_stops')?.result as
    | Partial<RecommendationResponse>
    | undefined
  const stop = recommendation?.primary?.stop
  return {
    type: 'ready',
    title: stop ? `先去${shortAddress(stop)}` : null,
    reply,
    basis: unique(used.flatMap((it) => BASIS[it.tool] ?? [])).join('、') || null,
    time: dateTimeText(at),
    stopId: stop?.id ?? null,
  }
}
