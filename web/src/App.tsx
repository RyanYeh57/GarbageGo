import { Route, Routes } from 'react-router'
import { ChatAnswerScreen, ChatDraftScreen, ChatHomeScreen } from './feature/chat/ChatScreens'
import { HomeScreen } from './feature/home/HomeScreen'
import { DataInfoScreen } from './feature/info/DataInfoScreen'
import { NearbyScreen } from './feature/nearby/NearbyScreen'
import { OriginScreen, PermissionScreen } from './feature/origin/OriginScreens'
import { PickOnMapScreen } from './feature/origin/PickOnMapScreen'
import { TAICHUNG_STATION } from './feature/origin/pickStore'
import { SettingsScreen } from './feature/settings/SettingsScreen'
import { StopScreen } from './feature/stop/StopScreen'
import { WalkScreen } from './feature/walk/WalkScreen'
import { IconTile, Problem, ScreenHeader, Tabs, WideButton } from './ui/components'
import { MapView } from './ui/map/GoMap'
import { useStage, type MapScene } from './ui/stage'

/** 還沒選出發位置時，電腦版右邊先顯示臺中車站。 */
const DEFAULT_SCENE: MapScene = { fit: [TAICHUNG_STATION], markers: [] }

const NotFound = () => (
  <>
    <ScreenHeader title="GarbageGo" />
    <Problem icon="warning" title="找不到這一頁" body="網址可能打錯了，或這一頁已經移走。">
      <WideButton text="回到推薦" icon="dashboard" to="/" />
    </Problem>
  </>
)

export function App() {
  const { wide, scene } = useStage()
  return (
    <div className={wide ? 'shell wide' : 'shell'}>
      {wide && (
        <div className="rail">
          <IconTile icon="truck" size={44} radius={13} iconSize={26} tone="brand" />
          <Tabs className="rail-tabs" />
        </div>
      )}
      <main className="panel">
        <Routes>
          <Route path="/" element={<HomeScreen />} />
          <Route path="/map" element={<NearbyScreen />} />
          <Route path="/stops/:stopId" element={<StopScreen />} />
          <Route path="/stops/:stopId/walk" element={<WalkScreen />} />
          <Route path="/chat" element={<ChatHomeScreen />} />
          <Route path="/chat/new" element={<ChatDraftScreen />} />
          <Route path="/chat/answer" element={<ChatAnswerScreen />} />
          <Route path="/origin" element={<OriginScreen />} />
          <Route path="/origin/permission" element={<PermissionScreen />} />
          <Route path="/origin/map" element={<PickOnMapScreen />} />
          <Route path="/info" element={<DataInfoScreen />} />
          {import.meta.env.DEV && <Route path="/settings" element={<SettingsScreen />} />}
          <Route path="*" element={<NotFound />} />
        </Routes>
      </main>
      {wide && (
        <aside className="stage" aria-label="地圖">
          <MapView scene={scene ?? DEFAULT_SCENE} />
        </aside>
      )}
    </div>
  )
}
