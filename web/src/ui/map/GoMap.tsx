import { lazy, Suspense } from 'react'
import { useStage, useStageScene, type MapScene } from '../stage'

// 地圖套件很大，用到才載入；載不到時（例如剛部署新版）只有地圖壞掉，其他照用。
const MapCanvas = lazy(() =>
  import('./MapCanvas').catch(() => ({
    default: () => <p className="map-broken t-small muted">地圖載入失敗，請重新整理。</p>,
  })),
)

export const MapView = ({ scene }: { scene: MapScene }) => (
  <Suspense fallback={<div className="map" />}>
    <MapCanvas scene={scene} />
  </Suspense>
)

/** 畫面裡的地圖：手機放在原本的位置，電腦版移到右邊。 */
export function GoMap({ scene }: { scene: MapScene }) {
  useStageScene(scene)
  return useStage().wide ? null : (
    <div className="map-inline">
      <MapView scene={scene} />
    </div>
  )
}
