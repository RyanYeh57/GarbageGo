import { useEffect, useMemo } from 'react'
import { useParams } from 'react-router'
import { useApp, useSession } from '../../appContext'
import { useStore } from '../../core/mvi'
import { roleOf, type Session, type StopRole } from '../../data/session'
import { areaText, shortAddress } from '../../domain/text'
import {
  Badge, ErrorProblem, IconText, KeyValueRow, Loading, NeedsOrigin, Notice, ScreenHeader, Scroll, TitleBlock,
  WideButton, type Tone,
} from '../../ui/components'
import { GoMap } from '../../ui/map/GoMap'
import { stopMarker, useStageScene, type MapScene } from '../../ui/stage'
import { createWalk, type WalkState } from './walkStore'

export function WalkScreen() {
  const stopId = Number(useParams().stopId)
  const { api, session: sessionStore } = useApp()
  const session = useSession()
  const store = useMemo(() => createWalk(api, sessionStore, stopId), [api, sessionStore, stopId])
  const state = useStore(store)
  const { origin } = session

  useEffect(() => store.send({ type: 'load' }), [store, origin])

  const body = () => {
    if (!origin) return <NeedsOrigin />
    switch (state.type) {
      case 'loading':
        return <Loading text="正在找步行路線…" />
      case 'failed':
        return (
          <ErrorProblem error={state.error} onRetry={() => store.send({ type: 'load' })}>
            <WideButton text="查看其他附近站點" icon="map" to="/map" secondary />
          </ErrorProblem>
        )
      case 'ready':
        return <Ready state={state} session={session} />
    }
  }
  const isFallback = state.type === 'ready' && !state.path
  return (
    <>
      <ScreenHeader title={isFallback ? '步行資訊' : '步行路線'} />
      {body()}
    </>
  )
}

type Ready = Extract<WalkState, { type: 'ready' }>

function Ready({ state, session }: { state: Ready; session: Session }) {
  const { stop, path } = state
  const scene = useMemo<MapScene>(() => {
    const origin = session.origin!
    return {
      fit: [...(path ?? []), origin, { lat: stop.lat, lon: stop.lon }],
      origin,
      path: path ?? undefined,
      markers: [stopMarker(stop, session)],
    }
  }, [stop, path, session])
  return path ? (
    <Route state={state} session={session} scene={scene} />
  ) : (
    <Fallback state={state} scene={scene} />
  )
}

const ROLE_BADGES: Record<StopRole, { text: string; tone: Tone }> = {
  primary: { text: '推薦站點', tone: 'mint' },
  alternative: { text: '備選站點', tone: 'gold' },
  other: { text: '附近站點', tone: 'pale' },
}

const Route = ({ state, session, scene }: { state: Ready; session: Session; scene: MapScene }) => {
  const { stop, eta, minutes, distance } = state
  return (
    <div className="scroll">
      <GoMap scene={scene} />
      <div className="stack" style={{ paddingTop: 18, gap: 10 }}>
        <div className="badges">
          <Badge {...ROLE_BADGES[roleOf(session.recommendation, stop.id)]} />
          <span className="t-small muted">{areaText(stop.area)}</span>
        </div>
        <h2 className="t-title">{shortAddress(stop)}</h2>
        <dl className="metrics">
          <div>
            <dt className="t-small muted">步行時間</dt>
            <dd className="t-time">約 {minutes} 分鐘</dd>
          </div>
          <div>
            <dt className="t-small muted">路線長度</dt>
            <dd className="t-time">{distance}</dd>
          </div>
        </dl>
        <IconText icon="schedule" text={[eta.shortLabel, eta.time].filter(Boolean).join(' ')} />
        <p className="t-small muted">{eta.gps ?? eta.notice}</p>
        <WideButton text="查看站點與每週時段" icon="calendar" to={`/stops/${stop.id}`} />
      </div>
    </div>
  )
}

/** 設計稿 21：只有直線粗估時不畫路線，免得看起來像真的路。電腦版右邊的地圖只標兩端。 */
function Fallback({ state: { stop, minutes }, scene }: { state: Ready; scene: MapScene }) {
  useStageScene(scene)
  return (
    <Scroll top={23} gap={13}>
      <TitleBlock caption={areaText(stop.area) + stop.village} title={shortAddress(stop)} />
      <div className="card">
        <div>
          <Badge text="直線粗估" tone="gold" icon="info" />
        </div>
        <h3 className="t-sub">步行路線暫時無法取得</h3>
        <p className="t-body muted">目前只能依兩點的直線距離粗估。街廓、路口與可通行路段都可能增加步行時間。</p>
      </div>
      <dl className="weekly">
        <KeyValueRow name="步行粗估" value={`約 ${minutes} 分鐘`} />
      </dl>
      <Notice text="無法確認可通行的路徑，這裡暫停顯示路線。" />
      <WideButton text="查看其他附近站點" icon="map" to="/map" />
      <WideButton text="查看站點與每週時段" icon="calendar" to={`/stops/${stop.id}`} secondary />
    </Scroll>
  )
}
