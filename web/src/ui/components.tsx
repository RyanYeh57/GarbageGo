import { useId, type ReactNode } from 'react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router'
import type { ApiError } from '../data/api'
import { ICON_PATHS, type IconName } from './iconPaths'
import { useStage } from './stage'

export type Tone = 'mint' | 'gold' | 'pale'

export function Icon({ name, size, label }: { name: IconName; size: number; label?: string }) {
  return (
    <svg
      className="icon"
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="currentColor"
      role={label ? 'img' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      <path d={ICON_PATHS[name]} />
    </svg>
  )
}

export const Spinner = ({ size = 22 }: { size?: number }) => (
  <span className="spinner" style={{ width: size, height: size }} aria-hidden />
)

type Action = { text: string; icon: IconName; secondary?: boolean } & (
  | { to: string; onClick?: never; loading?: never }
  | { to?: never; onClick: () => void; loading?: boolean }
)

/** 整行寬的按鈕。有 to 就是連結，可以另開分頁。 */
export function WideButton({ text, icon, secondary, to, onClick, loading }: Action) {
  const className = `wide-button ${secondary ? 'secondary' : 'primary'}`
  const content = (
    <>
      <span>{text}</span>
      {loading ? <Spinner /> : <Icon name={icon} size={22} />}
    </>
  )
  return to ? (
    <Link className={className} to={to}>
      {content}
    </Link>
  ) : (
    <button className={className} type="button" onClick={onClick} disabled={loading}>
      {content}
    </button>
  )
}

export const CircleLink = ({ icon, label, to }: { icon: IconName; label: string; to: string }) => (
  <Link className="circle-button" to={to} aria-label={label} title={label}>
    <Icon name={icon} size={21} />
  </Link>
)

/** 左邊返回、中間標題、右邊最多一個按鈕。 */
export function ScreenHeader({ title, trailing }: { title: string; trailing?: ReactNode }) {
  const navigate = useNavigate()
  const isFirstPage = useLocation().key === 'default' // 直接開網址進來，沒有上一頁可以退
  return (
    <header className="screen-header">
      <button
        className="circle-button"
        type="button"
        aria-label="返回"
        title="返回"
        onClick={() => (isFirstPage ? navigate('/', { replace: true }) : navigate(-1))}
      >
        <Icon name="arrowBack" size={21} />
      </button>
      <h1 className="t-bold">{title}</h1>
      <div className="trailing">{trailing}</div>
    </header>
  )
}

export const BrandHeader = ({ children }: { children: ReactNode }) => (
  <header className="brand-header">
    <Link className="brand" to="/">
      <IconTile icon="truck" size={36} radius={11} iconSize={22} tone="brand" />
      <span className="t-word">GarbageGo</span>
    </Link>
    {children}
  </header>
)

/** 頁首右側的出發地區，點了可以換。 */
export const AreaLink = ({ area }: { area: string | null }) => (
  <Link className="area-link t-bold" to="/origin" title="更換出發位置">
    <Icon name="place" size={17} />
    <span>{area ?? '出發位置'}</span>
    <Icon name="expandMore" size={17} />
  </Link>
)

const TABS: { to: string; text: string; icon: IconName }[] = [
  { to: '/', text: '推薦', icon: 'dashboard' },
  { to: '/map', text: '地圖', icon: 'map' },
  { to: '/chat', text: '問清運', icon: 'chat' },
]

export const Tabs = ({ className }: { className: string }) => (
  <nav className={className} aria-label="主要功能">
    {TABS.map(({ to, text, icon }) => (
      <NavLink key={to} to={to} end={to === '/'} className="tab t-medium">
        <Icon name={icon} size={20} />
        <span>{text}</span>
      </NavLink>
    ))}
  </nav>
)

/** 手機的底部導覽。電腦版由左側導覽列取代（App.tsx）。 */
export const BottomBar = () => (useStage().wide ? null : <Tabs className="bottom-bar" />)

/** 頁首下方可捲動的內容。top、gap 是設計稿的間距。 */
export const Scroll = ({ top, gap, children }: { top: number; gap: number; children: ReactNode }) => (
  <div className="scroll">
    <div className="stack" style={{ paddingTop: top, gap }}>
      {children}
    </div>
  </div>
)

/** 小字說明＋大標題。 */
export const TitleBlock = ({ caption, title, gap = 0 }: { caption: string; title: string; gap?: number }) => (
  <div className="stack" style={{ gap }}>
    <p className="t-small muted">{caption}</p>
    <h2 className="t-hero">{title}</h2>
  </div>
)

export const SectionTitle = ({ text, children }: { text: string; children?: ReactNode }) => (
  <div className="section-title">
    <h3 className="t-sub">{text}</h3>
    {children}
  </div>
)

export const Badge = ({ text, tone, icon }: { text: string; tone: Tone; icon?: IconName }) => (
  <span className={`badge t-tag ${tone}`}>
    {icon && <Icon name={icon} size={14} />}
    {text}
  </span>
)

export const Notice = ({ text, tone = 'gold' }: { text: string; tone?: Tone }) => (
  <p className={`notice t-small ${tone}`}>
    <Icon name="info" size={19} />
    <span>{text}</span>
  </p>
)

export const IconText = ({ icon, text, size = 17, className = 't-medium' }: {
  icon: IconName
  text: string
  size?: number
  className?: string
}) => (
  <p className={`icon-text ${className}`}>
    <Icon name={icon} size={size} />
    <span>{text}</span>
  </p>
)

export const KeyValueRow = ({ name, value }: { name: string; value: string }) => (
  <div className="key-value">
    <dt className="t-medium muted">{name}</dt>
    <dd className="t-bold">{value}</dd>
  </div>
)

export const IconTile = ({ icon, size, radius, iconSize, tone }: {
  icon: IconName
  size: number
  radius: number
  iconSize: number
  tone: Tone | 'brand' | 'ink'
}) => (
  <span className={`icon-tile ${tone}`} style={{ width: size, height: size, borderRadius: radius }}>
    <Icon name={icon} size={iconSize} />
  </span>
)

/** 站點清單的一列：站號、地址、一行說明。沒有站號時改放卡車圖示。 */
export const StopRow = ({ id, number, title, meta }: {
  id: number
  number: string | null
  title: string
  meta: string
}) => (
  <Link className="stop-row" to={`/stops/${id}`}>
    <span className="icon-tile pale t-en">{number ?? <Icon name="truck" size={18} />}</span>
    <span className="stop-row-text">
      <span className="t-bold">{title}</span>
      <span className="t-small muted">{meta}</span>
    </span>
    <Icon name="chevronRight" size={21} />
  </Link>
)

export const Loading = ({ text = '查詢中…' }: { text?: string }) => (
  <div className="loading" role="status">
    <Spinner size={32} />
    <p className="t-small muted">{text}</p>
  </div>
)

/** 整頁的錯誤或空狀態（設計稿 20）。 */
export const Problem = ({ icon, title, body, children }: {
  icon: IconName
  title: string
  body: string
  children?: ReactNode
}) => (
  <Scroll top={36} gap={17}>
    <IconTile icon={icon} size={58} radius={18} iconSize={30} tone="gold" />
    <h2 className="t-title">{title}</h2>
    <p className="t-body">{body}</p>
    {children}
  </Scroll>
)

export function errorText(error: ApiError): { title: string; body: string } {
  switch (error.kind) {
    case 'unreachable':
      return {
        title: '暫時查不到收運資訊',
        body: '目前無法連到服務。確認網路後再試一次，即可重新查詢附近的站點。',
      }
    case 'timeout':
      return { title: '暫時查不到收運資訊', body: '服務太久沒有回應。請稍等一下，再重新查詢。' }
    case 'notFound':
      return { title: '找不到這個收運點', body: '這一站可能已經調整，請從附近站點重新選擇。' }
    case 'rateLimited':
      return { title: '太多人在問了', body: '請等一下再試。' }
    case 'server':
      return { title: '伺服器出錯', body: `服務暫時有問題（錯誤 ${error.status}）。請稍後再試一次。` }
    case 'badResponse':
      return { title: '連到的服務不對', body: '收到的內容不是 GarbageGo 的格式。請稍後再試一次。' }
  }
}

export const ErrorProblem = ({ error, onRetry, children }: {
  error: ApiError
  onRetry: () => void
  children?: ReactNode
}) => (
  <Problem icon={error.kind === 'unreachable' || error.kind === 'timeout' ? 'wifi' : 'warning'} {...errorText(error)}>
    {error.kind !== 'notFound' && <WideButton text="重新查詢" icon="refresh" onClick={onRetry} />}
    {children}
  </Problem>
)

export const NeedsOrigin = () => (
  <Problem icon="place" title="先選出發位置" body="用出發位置估算步行時間，才能找出比較有機會趕上的收運點。">
    <WideButton text="選擇出發位置" icon="myLocation" to="/origin" />
  </Problem>
)

export function TextField({ label, value, placeholder, invalid, icon, onChange }: {
  label: string
  value: string
  placeholder: string
  invalid: boolean
  icon: IconName
  onChange: (text: string) => void
}) {
  const id = useId()
  return (
    <div className="field">
      <label className="t-bold" htmlFor={id}>
        {label}
      </label>
      <div className="field-box">
        <Icon name={icon} size={18} />
        <input
          id={id}
          className="t-medium"
          value={value}
          placeholder={placeholder}
          aria-invalid={invalid}
          autoComplete="off"
          onChange={(event) => onChange(event.target.value)}
        />
      </div>
    </div>
  )
}
