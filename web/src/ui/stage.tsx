import { createContext, useContext, useEffect, useMemo, useState, useSyncExternalStore, type ReactNode } from 'react'
import type { Origin, Stop } from '../data/models'
import { roleOf, stationNumber, type Session, type StopRole } from '../data/session'
import { shortAddress } from '../domain/text'

export interface MapMarker {
  id: number
  position: Origin
  title: string
  /** 有站號的大標記，或密集時用的小圓點。 */
  kind: 'filled' | 'outlined' | 'dot'
  number: string | null
}

/** 地圖上要畫什麼。 */
export interface MapScene {
  /** 一開始要全部看得到的點；換了內容才會重新對準。 */
  fit: Origin[]
  origin?: Origin
  markers: MapMarker[]
  /** 步行路線，沿街的點。 */
  path?: Origin[]
  /** 選點模式：中央有圖釘，地圖停下來時回報中心點。 */
  onPick?: (center: Origin) => void
}

const WIDE = '(min-width: 960px)'

function useIsWide() {
  return useSyncExternalStore(
    (listener) => {
      const query = matchMedia(WIDE)
      query.addEventListener('change', listener)
      return () => query.removeEventListener('change', listener)
    },
    () => matchMedia(WIDE).matches,
  )
}

interface Stage {
  /** 電腦版：地圖固定在右邊，所有畫面共用一張。 */
  wide: boolean
  scene: MapScene | null
  show: (scene: MapScene | null) => void
}

const StageContext = createContext<Stage>({ wide: false, scene: null, show: () => {} })

export const useStage = () => useContext(StageContext)

export function StageProvider({ children }: { children: ReactNode }) {
  const wide = useIsWide()
  const [scene, show] = useState<MapScene | null>(null)
  const stage = useMemo(() => ({ wide, scene, show }), [wide, scene])
  return <StageContext value={stage}>{children}</StageContext>
}

/** 電腦版把畫面的地圖內容放到右邊；離開畫面後保留，換頁時地圖才不會閃。手機版什麼都不做。 */
export function useStageScene(scene: MapScene | null) {
  const { wide, show } = useStage()
  useEffect(() => {
    if (!wide || !scene) return
    show(scene)
    // 選點的圖釘只屬於那一頁，離開就要拿掉。
    if (scene.onPick) return () => show({ ...scene, onPick: undefined })
  }, [wide, show, scene])
}

const ORDER: Record<StopRole, number> = { other: 0, alternative: 1, primary: 2 }

/** 市區最多有 50 站，全部標站號會疊在一起，所以只標推薦和備選。首選最後畫，才不會被蓋住。 */
export function nearbyMarkers({ nearby, recommendation }: Session): MapMarker[] {
  return nearby
    .map((stop) => ({ stop, role: roleOf(recommendation, stop.id) }))
    .toSorted((a, b) => ORDER[a.role] - ORDER[b.role])
    .map(({ stop, role }) => ({
      id: stop.id,
      position: { lat: stop.lat, lon: stop.lon },
      title: `${stationNumber(nearby, stop.id)}，${shortAddress(stop)}`,
      number: stationNumber(nearby, stop.id),
      kind: role === 'primary' ? 'filled' : role === 'alternative' ? 'outlined' : 'dot',
    }))
}

/** 正在看的那一站，一定是有站號（或卡車圖示）的大標記。 */
export function stopMarker(stop: Stop, session: Session): MapMarker {
  return {
    id: stop.id,
    position: { lat: stop.lat, lon: stop.lon },
    title: shortAddress(stop),
    number: stationNumber(session.nearby, stop.id),
    kind: roleOf(session.recommendation, stop.id) === 'alternative' ? 'outlined' : 'filled',
  }
}
