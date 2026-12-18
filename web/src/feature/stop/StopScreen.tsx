import { useEffect, useMemo } from 'react'
import { useParams } from 'react-router'
import { useApp, useSession } from '../../appContext'
import { useStore } from '../../core/mvi'
import { roleOf, type Session, type StopRole } from '../../data/session'
import type { EtaTone } from '../../domain/eta'
import { areaText, shortAddress } from '../../domain/text'
import {
  Badge, CircleLink, ErrorProblem, KeyValueRow, Loading, Notice, ScreenHeader, Scroll, SectionTitle, TitleBlock,
  WideButton, type Tone,
} from '../../ui/components'
import { nearbyMarkers, stopMarker, useStageScene, type MapScene } from '../../ui/stage'
import { createStop, type StopState } from './stopStore'

export function StopScreen() {
  const stopId = Number(useParams().stopId)
  const { api, session: sessionStore } = useApp()
  const session = useSession()
  const store = useMemo(() => createStop(api, sessionStore, stopId), [api, sessionStore, stopId])
  const state = useStore(store)

  useEffect(() => store.send({ type: 'load' }), [store])

  useStageScene(useMemo(() => (state.type === 'ready' ? stopScene(state, session) : null), [state, session]))

  return (
    <>
      <ScreenHeader title="收運點詳情" trailing={<CircleLink icon="info" label="資料說明" to="/info" />} />
      {state.type === 'loading' && <Loading />}
      {state.type === 'failed' && (
        <ErrorProblem error={state.error} onRetry={() => store.send({ type: 'load' })}>
          <WideButton text="查看附近站點" icon="map" to="/map" secondary />
        </ErrorProblem>
      )}
      {state.type === 'ready' && <Ready state={state} session={session} />}
    </>
  )
}

type Ready = Extract<StopState, { type: 'ready' }>

function stopScene({ stop }: Ready, session: Session): MapScene {
  const { origin } = session
  return {
    fit: [{ lat: stop.lat, lon: stop.lon }, ...(origin ? [origin] : [])],
    origin: origin ?? undefined,
    markers: [...nearbyMarkers(session).filter((marker) => marker.id !== stop.id), stopMarker(stop, session)],
  }
}

const ROLE_TEXT: Record<StopRole, string | null> = { primary: '推薦收運點', alternative: '備選收運點', other: null }

function Ready({ state, session }: { state: Ready; session: Session }) {
  const { stop, eta, today, mainAction, canWalk } = state
  const caption = [
    areaText(stop.area) + stop.village,
    ROLE_TEXT[roleOf(session.recommendation, stop.id)],
    stop.geocode_level === 'approx_nearby_number' && '位置是大概的',
  ]
  const walkTo = `/stops/${stop.id}/walk`
  return (
    <Scroll top={16} gap={12}>
      <TitleBlock caption={caption.filter(Boolean).join('　·　')} title={shortAddress(stop)} gap={12} />
      <TimeCard state={state} />
      {eta.notice && <Notice text={eta.notice} />}
      {today && <p className="t-small muted">今日表定 {today}</p>}
      <WeeklyTable state={state} />
      {mainAction === 'walk' ? (
        <WideButton text="查看步行路線" icon="walk" to={walkTo} />
      ) : (
        <>
          <WideButton text="查看其他附近站點" icon="map" to="/map" />
          {canWalk && <WideButton text="查看步行路線" icon="walk" to={walkTo} secondary />}
        </>
      )}
    </Scroll>
  )
}

const BADGE_TONES: Record<EtaTone, Tone> = { live: 'mint', history: 'pale', caution: 'gold', gone: 'gold' }

/** 推估時間用深底，表定時段用淺底：一眼分得出是不是預估。 */
function TimeCard({ state: { eta } }: { state: Ready }) {
  const source = eta.source ?? (eta.time && '一般垃圾')
  return (
    <div className={`time-card ${eta.isEstimate ? 'dark' : ''}`}>
      <Badge text={eta.badge} tone={BADGE_TONES[eta.tone]} icon={eta.tone === 'history' ? 'schedule' : undefined} />
      {eta.time && (
        <>
          <p className="time-label t-medium">{eta.label}</p>
          <p className="t-time">{eta.time}</p>
        </>
      )}
      {source && <p className="time-source t-small">{source}</p>}
    </div>
  )
}

const WeeklyTable = ({ state: { weekly, stop } }: { state: Ready }) => (
  <section>
    <SectionTitle text="每週收運時段" />
    <hr />
    {weekly.rows.length === 0 && <p className="empty t-small muted">這一站沒有班表資料。</p>}
    <dl className="weekly">
      {weekly.rows.map((row) => (
        <KeyValueRow key={row.days} name={row.days} value={row.text} />
      ))}
    </dl>
    {weekly.footnote && <p className="t-small muted">{weekly.footnote}</p>}
    <p className="t-small muted">清運車號 {stop.car_licence || '未提供'}</p>
  </section>
)
