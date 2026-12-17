import { useMemo } from 'react'
import { useApp } from '../../appContext'
import { useStore } from '../../core/mvi'
import { Badge, errorText, Notice, ScreenHeader, Scroll, TextField, TitleBlock, WideButton } from '../../ui/components'
import { createSettings, type ConnectionCheck } from './settingsStore'

/** 只有開發版（npm run dev）有這一頁。 */
export function SettingsScreen() {
  const { api, session } = useApp()
  const store = useMemo(() => createSettings(api, session), [api, session])
  const { simulatedAt, applying, error, applied } = useStore(store)
  return (
    <>
      <ScreenHeader title="開發設定" />
      {applied ? (
        <Applied check={applied} onEdit={() => store.send({ type: 'editAgain' })} />
      ) : (
        <form
          className="form"
          onSubmit={(event) => {
            event.preventDefault()
            store.send({ type: 'apply' })
          }}
        >
          <Scroll top={19} gap={15}>
            <TitleBlock caption="開發設定" title="測試連線" />
            <p className="t-body">設定模擬時間可以重播歷史資料。套用後會馬上測試後端能不能連線。</p>
            <hr />
            <TextField
              label="模擬時間（選填）"
              icon="schedule"
              value={simulatedAt}
              placeholder="2026-11-23 18:49"
              invalid={error !== null}
              onChange={(text) => store.send({ type: 'simulatedAtChanged', text })}
            />
            <Notice text="後端網址在 web/.env.local 的 API_TARGET，改了要重開 npm run dev。" tone="pale" />
            {error && <Notice text={error} />}
            <WideButton
              text={applying ? '正在測試連線…' : '套用並測試'}
              icon="check"
              loading={applying}
              onClick={() => store.send({ type: 'apply' })}
            />
          </Scroll>
        </form>
      )}
    </>
  )
}

function describe(check: ConnectionCheck): { title: string; body: string } {
  switch (check.type) {
    case 'connected':
      return {
        title: '連線正常',
        body: check.latestGps ? `資料庫最新一筆車輛 GPS 是 ${check.latestGps}。` : '資料庫還沒有車輛 GPS。',
      }
    case 'databaseDown':
      return { title: '資料庫沒有連上', body: '後端有回應，但資料庫連不上，暫時查不到站點。' }
    case 'failed':
      return errorText(check.error)
  }
}

function Applied({ check, onEdit }: { check: ConnectionCheck; onEdit: () => void }) {
  const { title, body } = describe(check)
  const ok = check.type === 'connected'
  return (
    <Scroll top={33} gap={14}>
      <div>
        <Badge text={ok ? '已套用' : '已套用，但有問題'} tone={ok ? 'mint' : 'gold'} icon={ok ? 'check' : 'warning'} />
      </div>
      <h2 className="t-title">{title}</h2>
      <p className="t-small muted">{body}</p>
      <WideButton text="返回推薦" icon="dashboard" to="/" />
      <WideButton text="修改設定" icon="edit" secondary onClick={onEdit} />
    </Scroll>
  )
}
