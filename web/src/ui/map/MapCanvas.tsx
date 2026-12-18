import 'maplibre-gl/dist/maplibre-gl.css'
import { LngLatBounds, Map, Marker, NavigationControl, setWorkerUrl, type GeoJSONSource, type StyleSpecification } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import type { Origin } from '../../data/models'
import { Icon } from '../components'
import { ICON_PATHS } from '../iconPaths'
import type { MapMarker, MapScene } from '../stage'

setWorkerUrl(workerUrl)

const EMAP_CREDIT = '© 內政部國土測繪中心'

/**
 * 國土測繪中心的臺灣通用電子地圖。只抓到 zoom 15：更高層級是否能直接使用還沒確認
 * （docs/architecture/p1-tech-selection.md D4），再放大就拿 15 級的圖放大。
 */
const STYLE: StyleSpecification = {
  version: 8,
  sources: {
    emap: {
      type: 'raster',
      tileSize: 256,
      maxzoom: 15,
      tiles: ['https://wmts.nlsc.gov.tw/wmts/EMAP/default/GoogleMapsCompatible/{z}/{y}/{x}'],
    },
    route: { type: 'geojson', data: { type: 'FeatureCollection', features: [] } },
  },
  layers: [
    { id: 'background', type: 'background', paint: { 'background-color': '#E9EADF' } },
    { id: 'emap', type: 'raster', source: 'emap' },
    {
      id: 'route-casing',
      type: 'line',
      source: 'route',
      layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: { 'line-color': '#FFFFFF', 'line-width': 9 },
    },
    {
      id: 'route',
      type: 'line',
      source: 'route',
      layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: { 'line-color': '#17665A', 'line-width': 4.5, 'line-dasharray': [0.1, 1.8] },
    },
  ],
}

/** 點很近時不要一直放大：圖磚只到 15 級，會糊。 */
const MAX_FIT_ZOOM = 15.5

function cameraFor(map: Map, points: Origin[]) {
  const bounds = new LngLatBounds()
  for (const { lat, lon } of points) bounds.extend([lon, lat])
  return map.cameraForBounds(bounds, { padding: 48, maxZoom: MAX_FIT_ZOOM })
}

function markerElement({ title, kind, number }: MapMarker, onClick: () => void): HTMLElement {
  const element = document.createElement('button')
  element.type = 'button'
  element.className = `marker ${kind}`
  element.setAttribute('aria-label', title)
  element.title = title
  const face = document.createElement('span')
  face.className = 'marker-face t-en'
  if (kind !== 'dot') {
    if (number) face.textContent = number
    else face.innerHTML = `<svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="${ICON_PATHS.truck}"/></svg>`
  }
  element.append(face)
  element.addEventListener('click', (event) => {
    event.stopPropagation()
    onClick()
  })
  return element
}

function originElement(): HTMLElement {
  const element = document.createElement('div')
  element.className = 'origin-marker'
  element.setAttribute('role', 'img')
  element.setAttribute('aria-label', '出發位置')
  return element
}

export default function MapCanvas({ scene }: { scene: MapScene }) {
  const container = useRef<HTMLDivElement>(null)
  const [map, setMap] = useState<Map | null>(null)
  const [broken, setBroken] = useState(false)
  const navigate = useNavigate()
  const start = useRef(scene.fit)

  useEffect(() => {
    let created: Map
    try {
      const [first] = start.current
      created = new Map({
        container: container.current!,
        style: STYLE,
        center: [first.lon, first.lat],
        zoom: 14.5,
        minZoom: 9,
        maxZoom: 17,
        attributionControl: false, // 出處用畫面左下角自己的標示
        // 平面地圖，不旋轉、不傾斜：站點標記和路線比較好認。
        dragRotate: false,
        pitchWithRotate: false,
        touchPitch: false,
      })
    } catch {
      setBroken(true) // 瀏覽器沒有 WebGL；清單和文字資訊照樣能用
      return
    }
    created.touchZoomRotate.disableRotation()
    created.keyboard.disableRotation()
    created.addControl(new NavigationControl({ showCompass: false }), 'top-right')
    created.once('load', () => setMap(created))
    return () => created.remove()
  }, [])

  const fitKey = JSON.stringify(scene.fit)
  useEffect(() => {
    const camera = map && cameraFor(map, JSON.parse(fitKey))
    if (camera) map.jumpTo(camera)
  }, [map, fitKey])

  const { origin, markers, path, onPick } = scene
  useEffect(() => {
    if (!map) return
    const added = markers.map((marker) =>
      new Marker({ element: markerElement(marker, () => navigate(`/stops/${marker.id}`)) })
        .setLngLat([marker.position.lon, marker.position.lat])
        .addTo(map),
    )
    if (origin && !onPick) {
      added.unshift(new Marker({ element: originElement() }).setLngLat([origin.lon, origin.lat]).addTo(map))
    }
    return () => added.forEach((marker) => marker.remove())
  }, [map, markers, origin, onPick, navigate])

  useEffect(() => {
    map?.getSource<GeoJSONSource>('route')?.setData({
      type: 'Feature',
      properties: {},
      geometry: { type: 'LineString', coordinates: path?.map(({ lat, lon }) => [lon, lat]) ?? [] },
    })
  }, [map, path])

  useEffect(() => {
    if (!map || !onPick) return
    const report = () => {
      const { lat, lng } = map.getCenter()
      onPick({ lat, lon: lng })
    }
    map.on('moveend', report)
    return () => void map.off('moveend', report)
  }, [map, onPick])

  return (
    <div className="map">
      {broken ? (
        <p className="map-broken t-small muted">這個瀏覽器無法顯示地圖。</p>
      ) : (
        <div className="map-canvas" ref={container} />
      )}
      {onPick && (
        <span className="pick-pin">
          <Icon name="place" size={40} label="出發點圖釘" />
        </span>
      )}
      <p className="map-credit t-tag">{path ? `${EMAP_CREDIT}　© OpenStreetMap contributors` : EMAP_CREDIT}</p>
    </div>
  )
}
