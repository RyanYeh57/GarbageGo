import { useMemo } from 'react'
import { useNavigate } from 'react-router'
import { useApp } from '../../appContext'
import map from '../../assets/map.svg'
import { useStore } from '../../core/mvi'
import { CircleLink, Icon, IconText, IconTile, Notice, ScreenHeader, Scroll, TitleBlock, WideButton } from '../../ui/components'
import { createOrigin } from './originStore'

function useOrigin() {
  const { locator, session } = useApp()
  const navigate = useNavigate()
  const store = useMemo(
    () =>
      createOrigin(locator, (origin) => {
        session.send({ type: 'originChosen', origin })
        navigate('/')
      }),
    [locator, session, navigate],
  )
  return { ...useStore(store), locate: () => store.send({ type: 'locate' }) }
}

export function OriginScreen() {
  const { locator } = useApp()
  const { locating, message, locate } = useOrigin()
  const navigate = useNavigate()
  const useCurrent = async () => {
    if (await locator.hasPermission()) locate()
    else navigate('/origin/permission')
  }
  return (
    <>
      <ScreenHeader
        title="出發位置"
        trailing={import.meta.env.DEV && <CircleLink icon="settings" label="開發設定" to="/settings" />}
      />
      <Scroll top={22} gap={16}>
        <TitleBlock caption="臺中市清運查詢" title="你從哪裡出發？" />
        <p className="t-body">用出發位置估算步行時間，才能找出比較有機會趕上的收運點。</p>
        {/* 裝飾用的街廓圖，不是真的地圖。 */}
        <div className="map-preview" style={{ backgroundImage: `url("${map}")` }}>
          <span className="t-medium">
            <Icon name="myLocation" size={21} />
            出發位置
          </span>
        </div>
        {message && <Notice text={message} />}
        <WideButton
          text={locating ? '正在定位…' : '使用目前位置'}
          icon="myLocation"
          loading={locating}
          onClick={useCurrent}
        />
        <WideButton text="在地圖上選位置" icon="map" to="/origin/map" secondary />
        <hr />
        <IconText icon="info" className="t-small muted" text="僅在查詢附近收運點時使用位置，不會儲存。" />
      </Scroll>
    </>
  )
}

export function PermissionScreen() {
  const { locating, message, locate } = useOrigin()
  return (
    <>
      <ScreenHeader title="定位授權" />
      <Scroll top={46} gap={18}>
        <IconTile icon="myLocation" size={60} radius={20} iconSize={32} tone="mint" />
        <h2 className="t-hero">允許使用位置？</h2>
        <p className="t-body">GarbageGo 會依目前位置估算到站步行時間。你也可以自行在地圖上選出發點。</p>
        {message && <Notice text={message} />}
        <WideButton text={locating ? '正在定位…' : '允許使用位置'} icon="check" loading={locating} onClick={locate} />
        <WideButton text="略過，手動選點" icon="map" to="/origin/map" secondary />
      </Scroll>
    </>
  )
}
