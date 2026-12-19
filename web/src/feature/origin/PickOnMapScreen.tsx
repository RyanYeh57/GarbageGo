import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router'
import { useApp } from '../../appContext'
import { useStore } from '../../core/mvi'
import { ScreenHeader, WideButton } from '../../ui/components'
import { GoMap } from '../../ui/map/GoMap'
import type { MapScene } from '../../ui/stage'
import { useNext } from './OriginScreens'
import { createPick, TAICHUNG_STATION } from './pickStore'

const PLACE_TEXT = { looking: '查詢地點中…', outOfService: '不在服務範圍', unknown: '暫時查不到地名' }

export function PickOnMapScreen() {
  const { api, session } = useApp()
  const navigate = useNavigate()
  const next = useNext()
  // 只決定地圖一開始的位置；之後由使用者拖動，不再被拉回去。
  const [start] = useState(() => session.get().origin ?? TAICHUNG_STATION)
  const store = useMemo(() => createPick(api, start), [api, start])
  const { center, place } = useStore(store)

  useEffect(() => store.send({ type: 'moved', center: start }), [store, start])

  const scene = useMemo<MapScene>(
    () => ({ fit: [start], markers: [], onPick: (center) => store.send({ type: 'moved', center }) }),
    [start, store],
  )
  const confirm = () => {
    session.send({ type: 'originChosen', origin: center })
    navigate(next)
  }
  return (
    <>
      <ScreenHeader title="在地圖上選位置" />
      <div className="scroll">
        <GoMap scene={scene} />
        <div className="stack" style={{ paddingTop: 22, gap: 13 }}>
          <h2 className="t-hero">選擇出發點</h2>
          <p className="t-bold" aria-live="polite">
            {place.type === 'found' ? place.name : PLACE_TEXT[place.type]}
          </p>
          <p className="t-body">
            {place.type === 'outOfService'
              ? '這裡 2 公里內沒有收運點。請把圖釘移到臺中市內。'
              : '移動地圖，以圖釘所在位置搜尋附近收運點。'}
          </p>
          <WideButton text="從這裡查詢" icon="myLocation" onClick={confirm} />
        </div>
      </div>
    </>
  )
}
