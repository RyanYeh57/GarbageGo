import type { Origin } from './models'

export interface Locator {
  /** 已經允許過就不用再解釋一次。 */
  hasPermission: () => Promise<boolean>
  current: () => Promise<Origin | 'denied' | 'unavailable'>
}

export const browserLocator: Locator = {
  async hasPermission() {
    try {
      return (await navigator.permissions.query({ name: 'geolocation' })).state === 'granted'
    } catch {
      return false
    }
  },
  current: () =>
    new Promise((resolve) => {
      if (!navigator.geolocation) return resolve('unavailable')
      navigator.geolocation.getCurrentPosition(
        ({ coords }) => resolve({ lat: coords.latitude, lon: coords.longitude }),
        (error) => resolve(error.code === error.PERMISSION_DENIED ? 'denied' : 'unavailable'),
        { enableHighAccuracy: true, timeout: 15_000, maximumAge: 60_000 },
      )
    }),
}
