import { createContext, useContext } from 'react'
import { useStore } from './core/mvi'
import { createApi, type Api } from './data/api'
import { browserLocator, type Locator } from './data/location'
import { createRememberedSession, type Session, type SessionStore } from './data/session'
import { createChat, type ChatStore } from './feature/chat/chatStore'
import { createHome, type HomeStore } from './feature/home/homeStore'

/** 整個網頁共用的東西。首頁和問答放在這裡，切到別頁再回來時結果還在，不用重查。 */
export interface AppContainer {
  api: Api
  locator: Locator
  session: SessionStore
  home: HomeStore
  chat: ChatStore
}

export function createContainer(overrides: Partial<Pick<AppContainer, 'api' | 'locator' | 'session'>> = {}): AppContainer {
  const session = overrides.session ?? createRememberedSession()
  const api = overrides.api ?? createApi(() => session.get().simulatedAt)
  return {
    api,
    session,
    locator: overrides.locator ?? browserLocator,
    home: createHome(api, session),
    chat: createChat(api, session),
  }
}

export const AppContext = createContext<AppContainer | null>(null)

export function useApp(): AppContainer {
  const app = useContext(AppContext)
  if (!app) throw new Error('AppContext is missing')
  return app
}

export const useSession = (): Session => useStore(useApp().session)
