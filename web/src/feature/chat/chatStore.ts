import { createLatest, createStore } from '../../core/mvi'
import type { Api, ApiError } from '../../data/api'
import type { ChatResponse, ChatTurn, RecommendationResponse } from '../../data/models'
import type { SessionStore } from '../../data/session'
import { dateTimeText, shortAddress, unique } from '../../domain/text'

export const MAX_QUESTION_LENGTH = 500
export const MAX_HISTORY_TURNS = 5
/** `/chat` 的 history 每個 reply 最多 4000 字；回答本身沒上限，太長要截掉，不然之後每題都被擋（422）。 */
export const MAX_REPLY_LENGTH = 4000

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

export interface Turn {
  question: string
  answer: Answer
}

export interface ChatState {
  draft: string
  /** 這段對話，舊到新；最後一輪可能還在 thinking。 */
  turns: Turn[]
}

export type ChatIntent =
  | { type: 'draftChanged'; text: string }
  | { type: 'ask'; question: string }
  | { type: 'answered'; answer: Answer }
  /** 回到問答首頁：丟掉整段對話，還在等的也取消。 */
  | { type: 'closed' }

const INITIAL: ChatState = { draft: '', turns: [] }

export function reduceChat(state: ChatState, intent: ChatIntent): ChatState {
  switch (intent.type) {
    case 'draftChanged':
      return { ...state, draft: intent.text.slice(0, MAX_QUESTION_LENGTH) }
    case 'ask': {
      const question = intent.question.trim()
      if (!question) return state
      // 還沒答的那輪會被取消，換成這一題，不留一輪永遠在「思考中」。
      const turns = state.turns.at(-1)?.answer.type === 'thinking' ? state.turns.slice(0, -1) : state.turns
      return { draft: '', turns: [...turns, { question, answer: { type: 'thinking' } }] }
    }
    case 'answered':
      return state.turns.length
        ? { ...state, turns: [...state.turns.slice(0, -1), { ...state.turns.at(-1)!, answer: intent.answer }] }
        : state
    case 'closed':
      return { ...state, turns: [] }
  }
}

/** 送給 `/chat` 的前幾輪：只取答好的，最多最近 MAX_HISTORY_TURNS 輪。 */
export function historyOf(turns: Turn[]): ChatTurn[] {
  return turns
    .flatMap(({ question, answer }) => (answer.type === 'ready' ? [{ question, reply: answer.reply.slice(0, MAX_REPLY_LENGTH) }] : []))
    .slice(-MAX_HISTORY_TURNS)
}

/** 網頁記住這段對話，送最近 5 輪給 `/chat`；回到問答首頁就清掉，也不存在瀏覽器。 */
export function createChat(api: Api, session: SessionStore) {
  const latest = createLatest()
  return createStore<ChatState, ChatIntent>(INITIAL, reduceChat, async (intent, { get, send }) => {
    if (intent.type === 'closed') return latest.cancel()
    const { origin } = session.get()
    if (intent.type !== 'ask' || !intent.question.trim() || !origin) return
    const signal = latest.next()
    const turns = get().turns
    const result = await api.chat(turns.at(-1)!.question, origin, historyOf(turns.slice(0, -1)), signal)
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
