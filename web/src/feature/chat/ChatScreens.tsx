import { Fragment, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { Link, Navigate, useNavigate } from 'react-router'
import { useApp, useSession } from '../../appContext'
import { useStore } from '../../core/mvi'
import type { ApiError } from '../../data/api'
import { placeText, SERVICE_RADIUS_M } from '../../domain/text'
import {
  BottomBar, BrandHeader, CircleLink, errorText, Icon, IconText, IconTile, Notice, ScreenHeader, Scroll, SectionTitle,
  Spinner, WideButton,
} from '../../ui/components'
import type { IconName } from '../../ui/iconPaths'
import { MAX_QUESTION_LENGTH, type Answer } from './chatStore'

const InfoLink = () => <CircleLink icon="info" label="資料說明" to="/info" />

/** 出發位置附近的地名，讓使用者知道 AI 會用哪裡查；查不到就不顯示。 */
function usePlace(): string | null {
  const { api } = useApp()
  const { origin, nearby } = useSession()
  const [place, setPlace] = useState<string | null>(null)
  useEffect(() => {
    if (!origin || nearby.length) return
    const controller = new AbortController()
    api.nearby(origin, SERVICE_RADIUS_M, controller.signal).then((result) => {
      if (!controller.signal.aborted) setPlace(result.ok && result.value[0] ? placeText(result.value[0]) : null)
    })
    return () => controller.abort()
  }, [api, origin, nearby])
  return nearby.length ? placeText(nearby[0]) : place
}

/** 送出問題並換到回答頁；還沒有出發位置時先去選。 */
function useAsk() {
  const { chat, session } = useApp()
  const navigate = useNavigate()
  return (question: string) => {
    if (!question.trim()) return
    if (!session.get().origin) return navigate('/origin')
    chat.send({ type: 'ask', question })
    navigate('/chat/answer')
  }
}

export function ChatHomeScreen() {
  const { chat } = useApp()
  const { origin } = useSession()
  const place = usePlace()
  const ask = useAsk()
  useEffect(() => chat.send({ type: 'closed' }), [chat])
  // 沒有出發位置就問不了：先去選，選好回來這裡。用 replace，在選位置頁按返回不會又被彈回來。
  if (!origin) return <Navigate to="/origin?next=%2Fchat" replace />
  return (
    <>
      <BrandHeader>
        <InfoLink />
      </BrandHeader>
      <Scroll top={23} gap={13}>
        <IconTile icon="chat" size={60} radius={19} iconSize={31} tone="ink" />
        <h1 className="t-hero">想問什麼清運問題？</h1>
        <p className="t-body muted">用自己的話問附近站點、班表，或現在出發還來不來得及。</p>
        {place && <IconText icon="place" className="t-medium teal" text={place} />}
        <SectionTitle text="可以這樣問" />
        <Suggestion icon="walk" text="現在出門，去哪一站比較來得及？" onAsk={ask} />
        <Suggestion icon="calendar" text="附近今天哪些站收資源回收？" onAsk={ask} />
      </Scroll>
      <AskBar placeholder="輸入清運問題…" />
      <BottomBar />
    </>
  )
}

const Suggestion = ({ icon, text, onAsk }: { icon: IconName; text: string; onAsk: (question: string) => void }) => (
  <button className="suggestion t-medium" type="button" onClick={() => onAsk(text)}>
    <Icon name={icon} size={19} />
    <span>{text}</span>
    <Icon name="arrowForward" size={17} />
  </button>
)

/** 問答首頁底部的輸入列；點了進到「撰寫問題」。 */
const AskBar = ({ placeholder }: { placeholder: string }) => (
  <Link className="ask-bar" to="/chat/new" aria-label="撰寫問題">
    <span className="ask-field t-small muted">{placeholder}</span>
    <span className="ask-send">
      <Icon name="send" size={22} />
    </span>
  </Link>
)

/** Enter 送出、Shift+Enter 換行；注音選字也是按 Enter，組字中不能送出（Safari 的 isComposing 不準，要另外看 keyCode 229）。 */
const isSendKey = (event: KeyboardEvent) =>
  event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229

/** 回答頁底部的輸入框：直接在這頁接著問。AI 還在想的時候可以先打字，但不能送出（送出會取消還沒答完的那題）。 */
function FollowUpBar({ busy }: { busy: boolean }) {
  const { chat } = useApp()
  const { draft } = useStore(chat)
  const send = (event: FormEvent) => {
    event.preventDefault()
    if (!busy) chat.send({ type: 'ask', question: draft })
  }
  return (
    <form className="ask-bar" onSubmit={send}>
      <textarea
        className="ask-field ask-input t-body"
        aria-label="接著問"
        placeholder="再問一個清運問題…"
        rows={1}
        value={draft}
        maxLength={MAX_QUESTION_LENGTH}
        enterKeyHint="send"
        onKeyDown={(event) => isSendKey(event) && send(event)}
        onChange={(event) => chat.send({ type: 'draftChanged', text: event.target.value })}
      />
      <button className="ask-send" type="submit" aria-label="送出" disabled={busy}>
        <Icon name="send" size={22} />
      </button>
    </form>
  )
}

export function ChatDraftScreen() {
  const { chat } = useApp()
  const { draft } = useStore(chat)
  const place = usePlace()
  const ask = useAsk()
  const field = useRef<HTMLTextAreaElement>(null)

  useEffect(() => field.current?.focus(), [])
  useEffect(() => {
    // 內容變多時輸入框跟著長高。
    field.current!.style.height = 'auto'
    field.current!.style.height = `${field.current!.scrollHeight}px`
  }, [draft])

  const submit = (event: FormEvent) => {
    event.preventDefault()
    ask(draft)
  }
  const onKeyDown = (event: KeyboardEvent) => {
    if (isSendKey(event)) submit(event)
  }
  return (
    <>
      <ScreenHeader title="清運問答" />
      <form className="form" onSubmit={submit}>
        <Scroll top={24} gap={17}>
          <h2 className="t-hero">撰寫問題</h2>
          {place && <IconText icon="place" className="t-medium teal" text={`以${place.replace(' · ', '')}查詢`} />}
          <div className="draft-box">
            <label className="t-tag teal" htmlFor="question">
              你的問題
            </label>
            <textarea
              id="question"
              ref={field}
              className="t-body"
              rows={1}
              value={draft}
              maxLength={MAX_QUESTION_LENGTH}
              enterKeyHint="send"
              onKeyDown={onKeyDown}
              onChange={(event) => chat.send({ type: 'draftChanged', text: event.target.value })}
            />
            <span className="t-small muted">
              {draft.length} / {MAX_QUESTION_LENGTH}
            </span>
          </div>
          <WideButton text="送出問題" icon="send" onClick={() => ask(draft)} />
          <p className="t-small muted">
            AI 會參考這段對話最近 5 輪，回到問答首頁就會清掉。問題會送到後端的 AI 服務，請不要輸入個人資料。
          </p>
        </Scroll>
      </form>
    </>
  )
}

export function ChatAnswerScreen() {
  const { turns } = useStore(useApp().chat)
  const latest = useRef<HTMLParagraphElement>(null)
  // 新的一輪出現時捲到它的問題；回答很長時才看得到開頭（jsdom 沒有 scrollIntoView）。
  // Block body on purpose: newer Chrome returns a Promise, and React would call it as the cleanup.
  useEffect(() => {
    latest.current?.scrollIntoView?.({ block: 'start' })
  }, [turns.length])
  if (!turns.length) return <Navigate to="/chat" replace />
  const last = turns.at(-1)!
  return (
    <>
      <ScreenHeader title="清運問答" trailing={<InfoLink />} />
      <Scroll top={17} gap={17}>
        {turns.map(({ question, answer }, index) => {
          const isLast = index === turns.length - 1
          return (
            <Fragment key={index}>
              <p className="question t-medium" ref={isLast ? latest : undefined}>
                {question}
              </p>
              <IconText icon="truck" size={18} className="t-en teal" text="GarbageGo" />
              <div className="answer" aria-live={isLast ? 'polite' : undefined}>
                {answer.type === 'thinking' && (
                  <p className="thinking t-body muted">
                    <Spinner size={20} />
                    思考中…
                  </p>
                )}
                {answer.type === 'failed' && <FailedAnswer error={answer.error} />}
                {answer.type === 'ready' && <ReadyAnswer answer={answer} />}
              </div>
            </Fragment>
          )
        })}
      </Scroll>
      <FollowUpBar busy={last.answer.type === 'thinking'} />
      <BottomBar />
    </>
  )
}

const ReadyAnswer = ({ answer }: { answer: Extract<Answer, { type: 'ready' }> }) => (
  <>
    {answer.title && <h2 className="t-title">{answer.title}</h2>}
    <p className="reply t-body">{answer.reply}</p>
    {answer.basis ? (
      <div className="basis">
        <p className="t-tag teal">回答依據</p>
        <p className="t-medium">{answer.basis}</p>
        <p className="t-small muted">{answer.time} 查詢</p>
      </div>
    ) : (
      <Notice text="這則回答沒有查詢站點資料，請以班表和推薦結果為準。" />
    )}
    {answer.stopId !== null && (
      <>
        <WideButton text="查看步行路線" icon="walk" to={`/stops/${answer.stopId}/walk`} />
        <WideButton text="查看站點與時間" icon="chevronRight" to={`/stops/${answer.stopId}`} secondary />
      </>
    )}
  </>
)

/** 不論 503 或其他錯誤，都退回按鈕推薦（app-integration.md §6）。 */
function FailedAnswer({ error }: { error: ApiError }) {
  const { title, body } =
    error.kind === 'rateLimited'
      ? errorText(error)
      : { title: 'AI 助理暫時不能用', body: '可以直接看推薦站點，一樣會比對步行時間和車輛位置。' }
  return (
    <>
      <h2 className="t-title">{title}</h2>
      <p className="t-body">{body}</p>
      <WideButton text="改看推薦站點" icon="dashboard" to="/" />
    </>
  )
}
