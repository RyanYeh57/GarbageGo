import { useEffect, useMemo } from 'react'
import { Link, useNavigate } from 'react-router'
import { useApp, useSession } from '../../appContext'
import truck from '../../assets/truck.svg'
import { useStore } from '../../core/mvi'
import type { RecommendationItem, Risk } from '../../data/models'
import { stationNumber, type Session } from '../../data/session'
import { etaDisplay, etaRowText } from '../../domain/eta'
import {
  areaText, clock, currentTime, dateText, dateTimeText, nearbyCountText, shortAddress, slackText, walkMinutes,
} from '../../domain/text'
import {
  AreaLink, Badge, BottomBar, BrandHeader, ErrorProblem, Icon, IconText, IconTile, Loading, NeedsOrigin, Scroll,
  SectionTitle, Spinner, StopRow, TitleBlock, WideButton,
} from '../../ui/components'
import { nearbyMarkers, useStageScene, type MapScene } from '../../ui/stage'
import type { HomeContent, HomeIntent, HomeState } from './homeStore'

export function HomeScreen() {
  const { home } = useApp()
  const session = useSession()
  const state = useStore(home)
  const navigate = useNavigate()
  const { origin, simulatedAt } = session

  useEffect(() => {
    if (!origin) {
      if (home.get().askedForOrigin) return
      home.send({ type: 'askedForOrigin' })
      navigate('/origin')
      return
    }
    const onShown = () => {
      if (document.visibilityState === 'visible') home.send({ type: 'shown' })
    }
    onShown()
    document.addEventListener('visibilitychange', onShown)
    return () => document.removeEventListener('visibilitychange', onShown)
  }, [home, navigate, origin, simulatedAt])

  useStageScene(useMemo(() => homeScene(session), [session]))

  return (
    <>
      <BrandHeader>
        <AreaLink area={origin && state.area} />
      </BrandHeader>
      {origin ? <Content state={state} session={session} send={home.send} /> : <NeedsOrigin />}
      {/* 設計稿 20：查詢失敗時沒有底部導覽，其他分頁一樣連不上。 */}
      {!(origin && state.content.type === 'failed') && <BottomBar />}
    </>
  )
}

/** 電腦版右邊的地圖：先對準推薦和備選，其他附近站也看得到。 */
function homeScene(session: Session): MapScene | null {
  const { origin, recommendation } = session
  if (!origin) return null
  const items = [recommendation?.primary, ...(recommendation?.alternatives ?? [])].filter((item) => !!item)
  return {
    fit: [origin, ...items.map(({ stop }) => ({ lat: stop.lat, lon: stop.lon }))],
    origin,
    markers: nearbyMarkers(session),
  }
}

interface ContentProps<T = HomeContent> {
  state: HomeState
  session: Session
  send: (intent: HomeIntent) => void
  content: T
}

function Content(props: Omit<ContentProps, 'content'>) {
  const { content } = props.state
  switch (content.type) {
    case 'loading':
      return <Loading text="正在比對附近站點和車輛…" />
    case 'failed':
      return <ErrorProblem error={content.error} onRetry={() => props.send({ type: 'refresh' })} />
    case 'nothing':
      return <Nothing {...props} content={content} />
    case 'recommended':
      return <Recommended {...props} content={content} />
  }
}

const SimulatedBadge = ({ simulatedAt }: { simulatedAt: string | null }) =>
  simulatedAt && (
    <div>
      <Badge text={`模擬時間 ${dateTimeText(currentTime(simulatedAt))}`} tone="gold" icon="schedule" />
    </div>
  )

const RefreshButton = ({ state, send }: Pick<ContentProps, 'state' | 'send'>) => (
  <button className="refresh t-small" type="button" disabled={state.refreshing} onClick={() => send({ type: 'refresh' })}>
    {state.refreshing ? <Spinner size={14} /> : <Icon name="refresh" size={16} />}
    {state.refreshing ? '查詢中' : '重新整理'}
  </button>
)

type Recommended = Extract<HomeContent, { type: 'recommended' }>

function Recommended({ state, session, send, content }: ContentProps<Recommended>) {
  const { primary, alternatives, nearbyCount, queriedAt } = content
  const eta = etaDisplay(primary.eta)
  return (
    <Scroll top={15} gap={11}>
      <TitleBlock
        caption={`${dateText(currentTime(session.simulatedAt))}　／　${areaText(primary.stop.area)}`}
        title="現在去哪倒垃圾？"
      />
      <SimulatedBadge simulatedAt={session.simulatedAt} />
      <PrimaryCard item={primary} />
      <IconText icon="schedule" size={18} className="t-medium teal-icon" text={slackText(primary.slack_s) ?? primary.reason} />
      <div className="query-line">
        <p className="t-small muted">
          {[eta.gps, `${clock(queriedAt)} 查詢`].filter(Boolean).join('　·　')}
        </p>
        <RefreshButton state={state} send={send} />
      </div>
      <RiskBadges risks={primary.risks} />
      <WideButton text="查看步行路線" icon="walk" to={`/stops/${primary.stop.id}/walk`} />
      <section>
        <SectionTitle text="其他選擇">
          {nearbyCount !== null && (
            <Link className="section-link t-medium" to="/map">
              {nearbyCountText(nearbyCount, '站')}
              <Icon name="chevronRight" size={18} />
            </Link>
          )}
        </SectionTitle>
        <hr />
        {alternatives.length === 0 && <p className="empty t-small muted">附近沒有其他來得及的站點。</p>}
        {alternatives.map(({ stop, eta }) => (
          <StopRow
            key={stop.id}
            id={stop.id}
            number={stationNumber(session.nearby, stop.id)}
            title={shortAddress(stop)}
            meta={etaRowText(etaDisplay(eta))}
          />
        ))}
      </section>
    </Scroll>
  )
}

const RISK_LABELS: Partial<Record<Risk, string>> = {
  approx_location: '位置是大概的',
  walk_fallback: '步行時間是粗估',
}

/** ETA 的來源已經寫在 GPS 那一行，這裡只標位置和步行時間的風險。 */
function RiskBadges({ risks }: { risks: Risk[] }) {
  const labels = risks.map((risk) => RISK_LABELS[risk]).filter((label) => !!label)
  return labels.length > 0 && (
    <div className="badges">
      {labels.map((label) => (
        <Badge key={label} text={label!} tone="gold" />
      ))}
    </div>
  )
}

/** 字寬估計（以字級為 1）：漢字是全形，其他約半形。 */
const widthInEm = (text: string) => [...text].reduce((sum, char) => sum + (/\p{Script=Han}/u.test(char) ? 1 : 0.55), 0)

function PrimaryCard({ item }: { item: RecommendationItem }) {
  const address = shortAddress(item.stop)
  const width = widthInEm(address)
  const eta = etaDisplay(item.eta)
  // 設計稿的地址很短，和插畫並排。真實地址放不下時，插畫往下移，地址用整行並縮小字級。
  const besideTruck = width * 25 <= 140
  return (
    <Link className={`primary-card ${besideTruck ? '' : 'long-address'}`} to={`/stops/${item.stop.id}`}>
      <img src={truck} alt="" width={176} height={126} />
      <span className="open-mark">
        <Icon name="chevronRight" size={18} />
      </span>
      <span className="card-tag t-tag">建議前往</span>
      <strong className="t-title" style={{ fontSize: Math.min(25, Math.max(16, 300 / width)) }}>
        {address}
      </strong>
      <span className="card-walk">
        <span className="t-num">{walkMinutes(item.walk.duration_s)}</span>
        <span className="t-medium">分鐘步行</span>
      </span>
      <span className="card-eta">
        <span className="t-small">{eta.shortLabel}</span>
        <span className="t-time">{eta.time ?? '—'}</span>
      </span>
    </Link>
  )
}

type Nothing = Extract<HomeContent, { type: 'nothing' }>

function Nothing({ state, session, send, content }: ContentProps<Nothing>) {
  const place = content.outOfService || !state.area ? '臺中市清運查詢' : areaText(state.area)
  return (
    <Scroll top={20} gap={15}>
      <TitleBlock caption={`${place}　／　查詢結果`} title="附近還有機會嗎？" />
      <SimulatedBadge simulatedAt={session.simulatedAt} />
      <div className="card">
        <IconTile icon="schedule" size={46} radius={14} iconSize={26} tone="gold" />
        <h3 className="t-title">暫時沒有合適的站點</h3>
        <p className="t-body muted">{content.message}</p>
      </div>
      <div className="query-line">
        <p className="t-small muted">{clock(new Date(state.loadedAt))} 查詢</p>
        <RefreshButton state={state} send={send} />
      </div>
      {!content.outOfService && <WideButton text="查看附近站點與班表" icon="calendar" to="/map" />}
      <WideButton text="換個出發地點" icon="place" to="/origin" secondary />
    </Scroll>
  )
}
