import { useEffect, useMemo } from 'react'
import { useApp, useSession } from '../../appContext'
import { useStore } from '../../core/mvi'
import type { Session } from '../../data/session'
import { nearbyCountText, nearbyRangeText } from '../../domain/text'
import {
  AreaLink, BottomBar, ErrorProblem, Loading, NeedsOrigin, Problem, SectionTitle, StopRow, WideButton,
} from '../../ui/components'
import { GoMap } from '../../ui/map/GoMap'
import { nearbyMarkers, type MapScene } from '../../ui/stage'
import { createNearby, nearbyRows } from './nearbyStore'

export function NearbyScreen() {
  const { api, session: sessionStore } = useApp()
  const session = useSession()
  const store = useMemo(() => createNearby(api, sessionStore), [api, sessionStore])
  const { area, content } = useStore(store)
  const { origin } = session

  useEffect(() => store.send({ type: 'load' }), [store, origin])

  const body = () => {
    if (!origin) return <NeedsOrigin />
    switch (content.type) {
      case 'loading':
        return <Loading />
      case 'failed':
        return <ErrorProblem error={content.error} onRetry={() => store.send({ type: 'load' })} />
      case 'outOfService':
        return (
          <Problem icon="place" title="不在服務範圍" body="這個位置 2 公里內沒有收運點。目前只提供臺中市的清運資料。">
            <WideButton text="換個出發地點" icon="place" to="/origin" />
          </Problem>
        )
      case 'ready':
        return <Ready session={session} />
    }
  }
  return (
    <>
      <header className="brand-header">
        <h1 className="t-title">附近收運點</h1>
        <AreaLink area={origin && area} />
      </header>
      {body()}
      <BottomBar />
    </>
  )
}

function Ready({ session }: { session: Session }) {
  const rows = nearbyRows(session)
  const scene = useMemo<MapScene>(() => {
    const origin = session.origin!
    const markers = nearbyMarkers(session)
    return { fit: [origin, ...markers.map((marker) => marker.position)], origin, markers }
  }, [session])
  return (
    <div className="scroll">
      <GoMap scene={scene} />
      <section className="nearby-list">
        <SectionTitle text={nearbyCountText(rows.length, '個收運點')} />
        <p className="t-small muted">{nearbyRangeText(rows.length)}　·　由近到遠</p>
        <hr />
        {rows.length === 0 && <p className="empty t-small muted">500 公尺內沒有收運點，換個出發地點再試試。</p>}
        <ul>
          {rows.map((row) => (
            <li key={row.id}>
              <StopRow {...row} />
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
