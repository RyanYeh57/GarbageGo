import { useSyncExternalStore } from 'react'

/**
 * 單向資料流：畫面只用 send 送 Intent、只讀 state。
 * reduce 是純函式。需要呼叫 API 的 Intent 由 run 處理，結果再包成另一個 Intent 送回來。
 */
export interface Store<State, Intent> {
  get: () => State
  send: (intent: Intent) => void
  subscribe: (listener: () => void) => () => void
}

export function createStore<State, Intent>(
  initial: State,
  reduce: (state: State, intent: Intent) => State,
  run?: (intent: Intent, store: Store<State, Intent>) => void,
): Store<State, Intent> {
  let state = initial
  const listeners = new Set<() => void>()
  const store: Store<State, Intent> = {
    get: () => state,
    send(intent) {
      const next = reduce(state, intent)
      if (next !== state) {
        state = next
        listeners.forEach((listener) => listener())
      }
      run?.(intent, store)
    },
    subscribe(listener) {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
  }
  return store
}

export function useStore<State, Intent>(store: Store<State, Intent>): State {
  return useSyncExternalStore(store.subscribe, store.get)
}

/** 只留最後一次請求：開始新的時取消舊的，舊的結果就不會蓋掉新的。 */
export function createLatest() {
  let current = new AbortController()
  return {
    next(): AbortSignal {
      current.abort()
      current = new AbortController()
      return current.signal
    },
    cancel: () => current.abort(),
  }
}
