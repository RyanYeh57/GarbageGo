import { useNavigate } from 'react-router'
import { IconTile, ScreenHeader, Scroll, TitleBlock, WideButton, type Tone } from '../../ui/components'
import type { IconName } from '../../ui/iconPaths'

/** 靜態說明頁，沒有狀態，所以沒有 store。 */
export function DataInfoScreen() {
  const navigate = useNavigate()
  return (
    <>
      <ScreenHeader title="資料說明" />
      <Scroll top={15} gap={16}>
        <TitleBlock caption="收運資訊" title="時間怎麼看？" />
        <p className="t-body">先看時間的來源，再決定要不要出發。每一站都會標出使用的依據。</p>
        <hr />
        <Item icon="myLocation" tone="mint" title="車輛 GPS 估計" text="以車輛最近回報的位置估計，畫面顯示的是可能抵達區間。" />
        <Item icon="schedule" tone="mint" title="歷史推估" text="依過往相同星期的到點紀錄估計，當下車況仍可能不同。" />
        <Item icon="calendar" tone="gold" title="僅有表定" text="只有清運班表，實際到點時間待確認。" />
        <Item icon="warning" tone="gold" title="GPS 已過期" text="車輛回報超過 15 分鐘，依剩餘資料改用歷史紀錄或班表。" />
        <hr />
        <Item icon="walk" tone="mint" title="步行路線與粗估" text="取得路網時顯示步行路線。僅有直線估算時會標明粗估。" />
        <WideButton text="回到收運資訊" icon="arrowBack" secondary onClick={() => navigate('/')} />
      </Scroll>
    </>
  )
}

const Item = ({ icon, tone, title, text }: { icon: IconName; tone: Tone; title: string; text: string }) => (
  <div className="info-item">
    <IconTile icon={icon} size={39} radius={12} iconSize={21} tone={tone} />
    <div>
      <h3 className="t-bold">{title}</h3>
      <p className="t-small muted">{text}</p>
    </div>
  </div>
)
