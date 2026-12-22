import { memo, useEffect, useRef, useState } from 'react'
import * as Cesium from 'cesium'
import './Globe.css'
import {
  getIndiaBasins,
  type IndiaImdGridResponse,
} from '../../services/indiaHydrologyApi'

interface Location {
  latitude: number
  longitude: number
}

export interface MonitoringStation {
  stationId: string
  name: string
  river: string
  basin: string
  latitude: number
  longitude: number
  status: string
  sourceType?: 'CWC' | 'STATE_PARTNER' | 'KWD'
  measurementType?: 'WATER_LEVEL' | 'DISCHARGE'
  agency?: string
  unit?: string
}

export interface SelectedRainfallCell {
  latitude: number
  longitude: number
  rainfall_mm: number
  data_origin: 'real' | 'modelled' | 'synthetic'
  classification: 'Observed' | 'Estimated' | 'Scenario Forecast'
  label: string
  uncertainty?: string
  method?: string
}

export type MapLayer = 'Stations' | 'Rainfall' | 'Risk zones' | 'Basins'

interface EarthGlobeProps {
  onLocationSelect?: (location: Location) => void
  onStationSelect?: (station: MonitoringStation) => void
  onBasinSelect?: (basinName: string) => void
  onRainfallCellSelect?: (cell: SelectedRainfallCell) => void
  stations?: MonitoringStation[]
  selectedStationId?: string | null
  selectedLocation?: Location | null
  selectedBasinName?: string | null
  selectedBasinBounds?: {
    min_lon: number
    min_lat: number
    max_lon: number
    max_lat: number
  } | null
  rainfallGrid?: IndiaImdGridResponse | null
  flyToLocation?: Location | null
  activeLayer?: MapLayer
  showStations?: boolean
}

function getRainfallColor(
  rainfallMm: number,
  period: string,
  dayCount: number,
): Cesium.Color {
  const dailyEquivalent =
    period === 'daily' ? rainfallMm : rainfallMm / Math.max(1, dayCount)

  if (dailyEquivalent <= 0.1) {
    return Cesium.Color.fromCssColorString('#475569').withAlpha(0.55)
  }
  if (dailyEquivalent < 7.5) {
    return Cesium.Color.fromCssColorString('#38BDF8').withAlpha(0.82)
  }
  if (dailyEquivalent < 35.5) {
    return Cesium.Color.fromCssColorString('#00FF9D').withAlpha(0.88)
  }
  if (dailyEquivalent < 64.5) {
    return Cesium.Color.fromCssColorString('#FACC15').withAlpha(0.92)
  }
  return Cesium.Color.fromCssColorString('#F87171').withAlpha(0.95)
}

function getBasinPropertyName(entity: Cesium.Entity): string | null {
  const props = entity.properties
  if (!props) return null
  const now = Cesium.JulianDate.now()
  const baName = props.ba_name?.getValue(now)
  const baCode = props.ba_code?.getValue(now)
  const val = baName ?? baCode
  return typeof val === 'string' && val.trim() ? val.trim() : null
}

function buildGlowMarkerDataUrl(
  coreHex: string,
  ringHex: string,
  glowRgb: string,
  selected: boolean,
): string {
  if (typeof document === 'undefined') return ''
  const size = 64
  const c = size / 2
  const canvas = document.createElement('canvas')
  canvas.width = size
  canvas.height = size
  const ctx = canvas.getContext('2d')
  if (!ctx) return ''

  // Soft radial outer neon glow
  const halo = ctx.createRadialGradient(c, c, 3, c, c, c - 1)
  halo.addColorStop(0, `rgba(${glowRgb}, ${selected ? 0.85 : 0.7})`)
  halo.addColorStop(0.32, `rgba(${glowRgb}, ${selected ? 0.52 : 0.36})`)
  halo.addColorStop(0.65, `rgba(${glowRgb}, ${selected ? 0.18 : 0.12})`)
  halo.addColorStop(1, `rgba(${glowRgb}, 0)`)
  ctx.fillStyle = halo
  ctx.beginPath()
  ctx.arc(c, c, c - 1, 0, Math.PI * 2)
  ctx.fill()

  // Dark contrast outer border so adjacent markers remain distinct over terrain
  ctx.beginPath()
  ctx.arc(c, c, selected ? 13 : 11, 0, Math.PI * 2)
  ctx.strokeStyle = 'rgba(2, 10, 7, 0.92)'
  ctx.lineWidth = 2.6
  ctx.stroke()

  // Luminous colored outline ring
  ctx.beginPath()
  ctx.arc(c, c, selected ? 11.5 : 9.5, 0, Math.PI * 2)
  ctx.strokeStyle = selected ? '#FFFFFF' : ringHex
  ctx.lineWidth = selected ? 2.6 : 2.1
  ctx.stroke()

  // Bright radiant center dot
  const inner = ctx.createRadialGradient(c, c, 0, c, c, selected ? 10 : 8.5)
  inner.addColorStop(0, '#FFFFFF')
  inner.addColorStop(0.45, coreHex)
  inner.addColorStop(1, ringHex)
  ctx.fillStyle = inner
  ctx.beginPath()
  ctx.arc(c, c, selected ? 9.8 : 8.2, 0, Math.PI * 2)
  ctx.fill()

  return canvas.toDataURL('image/png')
}

let cachedStationSprites: {
  cwc: string
  statePartner: string
  kwd: string
  selected: string
} | null = null

const EMPTY_STATIONS: MonitoringStation[] = []

function getStationSprites() {
  if (!cachedStationSprites) {
    cachedStationSprites = {
      cwc: buildGlowMarkerDataUrl('#FEF08A', '#FACC15', '250, 204, 21', false),
      statePartner: buildGlowMarkerDataUrl('#FED7AA', '#FB923C', '251, 146, 60', false),
      kwd: buildGlowMarkerDataUrl('#A7F3D0', '#00FF9D', '0, 255, 157', false),
      selected: buildGlowMarkerDataUrl('#BAE6FD', '#69BAFF', '105, 186, 255', true),
    }
  }
  return cachedStationSprites
}

function EarthGlobe({
  onLocationSelect,
  onStationSelect,
  onBasinSelect,
  onRainfallCellSelect,
  flyToLocation,
  activeLayer = 'Stations',
  showStations = true,
  stations = EMPTY_STATIONS,
  selectedStationId = null,
  selectedLocation = null,
  selectedBasinName = null,
  selectedBasinBounds = null,
  rainfallGrid = null,
}: EarthGlobeProps) {
  const globeRef = useRef<HTMLDivElement>(null)
  const viewerRef = useRef<Cesium.Viewer | null>(null)
  const [viewerReady, setViewerReady] = useState(false)
  const [basinsStatus, setBasinsStatus] = useState<'idle' | 'loading' | 'ready' | 'error'>('idle')
  const [globeNotice, setGlobeNotice] = useState<string | null>(null)
  const [renderedCounts, setRenderedCounts] = useState({ total: 0, cwc: 0, kwd: 0 })

  const selectedMarkerRef = useRef<Cesium.Entity | null>(null)
  const stationBillboardsRef = useRef<Cesium.BillboardCollection | null>(null)
  const stationBillboardMapRef = useRef<Map<string, { billboard: Cesium.Billboard; station: MonitoringStation }>>(new Map())
  const stationLabelsRef = useRef<Cesium.LabelCollection | null>(null)
  const rainfallPointsRef = useRef<Cesium.PointPrimitiveCollection | null>(null)
  const rainfallCellLookupRef = useRef<Map<string, SelectedRainfallCell>>(new Map())
  const imdGridEntityRef = useRef<Cesium.Entity | null>(null)
  const stationsRef = useRef<MonitoringStation[]>(stations)
  const selectedStationIdRef = useRef<string | null>(selectedStationId)
  const basinDataSourceRef = useRef<Cesium.GeoJsonDataSource | null>(null)

  const locationCallbackRef = useRef(onLocationSelect)
  const stationCallbackRef = useRef(onStationSelect)
  const basinCallbackRef = useRef(onBasinSelect)
  const rainfallCellCallbackRef = useRef(onRainfallCellSelect)
  const showStationsRef = useRef(showStations)
  const activeLayerRef = useRef(activeLayer)

  useEffect(() => {
    locationCallbackRef.current = onLocationSelect
    stationCallbackRef.current = onStationSelect
    basinCallbackRef.current = onBasinSelect
    rainfallCellCallbackRef.current = onRainfallCellSelect
    showStationsRef.current = showStations
    stationsRef.current = stations
    selectedStationIdRef.current = selectedStationId
    activeLayerRef.current = activeLayer
  }, [
    onLocationSelect,
    onStationSelect,
    onBasinSelect,
    onRainfallCellSelect,
    showStations,
    activeLayer,
    stations,
    selectedStationId,
  ])

  // Sync blue selected-location marker without triggering unwanted camera flyTo.
  useEffect(() => {
    const viewer = viewerRef.current
    const marker = selectedMarkerRef.current
    if (!viewer || viewer.isDestroyed() || !marker || !selectedLocation) return

    marker.position = new Cesium.ConstantPositionProperty(
      Cesium.Cartesian3.fromDegrees(
        selectedLocation.longitude,
        selectedLocation.latitude,
      ),
    )
    viewer.scene.requestRender()
  }, [selectedLocation, viewerReady])

  // Fly to searched or selected location.
  useEffect(() => {
    const viewer = viewerRef.current
    const marker = selectedMarkerRef.current

    if (!viewer || viewer.isDestroyed() || !flyToLocation) {
      return
    }

    if (marker) {
      marker.position = new Cesium.ConstantPositionProperty(
        Cesium.Cartesian3.fromDegrees(
          flyToLocation.longitude,
          flyToLocation.latitude,
        ),
      )
    }

    viewer.camera.flyTo({
      destination: Cesium.Cartesian3.fromDegrees(
        flyToLocation.longitude,
        flyToLocation.latitude,
        1500000,
      ),
      duration: 1.6,
    })
    viewer.scene.requestRender()
  }, [flyToLocation, viewerReady])

  // Fly to selected basin bounds when changed.
  useEffect(() => {
    const viewer = viewerRef.current
    if (!viewer || viewer.isDestroyed() || !selectedBasinBounds) return

    viewer.camera.flyTo({
      destination: Cesium.Rectangle.fromDegrees(
        selectedBasinBounds.min_lon - 1.0,
        selectedBasinBounds.min_lat - 1.0,
        selectedBasinBounds.max_lon + 1.0,
        selectedBasinBounds.max_lat + 1.0,
      ),
      duration: 1.4,
    })
    viewer.scene.requestRender()
  }, [selectedBasinBounds, viewerReady])

  // Show and hide map layers cleanly via GPU collections & cached dataSources.
  useEffect(() => {
    const viewer = viewerRef.current
    if (!viewer || viewer.isDestroyed()) return

    if (stationBillboardsRef.current) {
      stationBillboardsRef.current.show = showStations && activeLayer === 'Stations'
    }
    if (stationLabelsRef.current) {
      stationLabelsRef.current.show = showStations && activeLayer === 'Stations'
    }
    if (rainfallPointsRef.current) {
      rainfallPointsRef.current.show = activeLayer === 'Rainfall'
    }
    if (imdGridEntityRef.current) {
      imdGridEntityRef.current.show = activeLayer === 'Rainfall'
    }
    if (basinDataSourceRef.current) {
      basinDataSourceRef.current.show =
        activeLayer === 'Basins' || Boolean(selectedBasinName)
    }

    viewer.scene.requestRender()
  }, [activeLayer, showStations, selectedBasinName, viewerReady])

  // Style basin polygons cleanly when activeLayer or selectedBasinName changes.
  useEffect(() => {
    const viewer = viewerRef.current
    const dataSource = basinDataSourceRef.current
    if (!dataSource || !viewer || viewer.isDestroyed()) return

    const normalizedSelected = selectedBasinName?.trim().toLowerCase() ?? null
    const showBasinFill = activeLayer === 'Basins' || Boolean(normalizedSelected)
    dataSource.entities.values.forEach((entity) => {
      if (!entity.polygon) return
      const name = getBasinPropertyName(entity)?.toLowerCase() ?? null
      const isSelected = Boolean(normalizedSelected && name === normalizedSelected)
      entity.polygon.material = new Cesium.ColorMaterialProperty(
        isSelected
          ? Cesium.Color.fromCssColorString('#00FF9D').withAlpha(0.24)
          : showBasinFill
            ? Cesium.Color.fromCssColorString('#00FF9D').withAlpha(
                normalizedSelected ? 0.04 : 0.1,
              )
            : Cesium.Color.fromCssColorString('#00FF9D').withAlpha(0.02),
      )
      entity.polygon.outlineColor = new Cesium.ConstantProperty(
        isSelected
          ? Cesium.Color.fromCssColorString('#00FF9D')
          : showBasinFill
            ? Cesium.Color.fromCssColorString('#38D996').withAlpha(
                normalizedSelected ? 0.35 : 0.72,
              )
            : Cesium.Color.fromCssColorString('#00FF9D').withAlpha(0.22),
      )
    })
    viewer.scene.requestRender()
  }, [selectedBasinName, activeLayer, basinsStatus, viewerReady])

  // Lazy-load 12.7 MB CWC basin GeoJSON only when Basins layer or a basin filter is used.
  useEffect(() => {
    const viewer = viewerRef.current
    if (!viewerReady || !viewer || viewer.isDestroyed()) return
    if (basinDataSourceRef.current) return
    if (activeLayer !== 'Basins' && !selectedBasinName) return

    let cancelled = false

    const loadBasins = async () => {
      setBasinsStatus('loading')
      try {
        const response = await getIndiaBasins()

        const dataSource = await Cesium.GeoJsonDataSource.load(
          {
            type: 'FeatureCollection',
            features: response.basins,
          },
          {
            stroke: Cesium.Color.fromCssColorString('#38D996'),
            fill: Cesium.Color.fromCssColorString('#00FF9D').withAlpha(0.1),
            strokeWidth: 2,
            clampToGround: false,
          },
        )

        if (cancelled || viewer.isDestroyed()) return

        dataSource.show =
          activeLayerRef.current === 'Basins' || Boolean(selectedBasinName)

        await viewer.dataSources.add(dataSource)
        basinDataSourceRef.current = dataSource
        setBasinsStatus('ready')
        viewer.scene.requestRender()
      } catch (error) {
        console.error('Unable to load CWC basin boundaries:', error)
        if (!cancelled) {
          setBasinsStatus('error')
        }
      }
    }

    void loadBasins()

    return () => {
      cancelled = true
    }
  }, [viewerReady, activeLayer, selectedBasinName])

  // Render all valid stations using one GPU BillboardCollection with 3 shared radial-glow textures.
  useEffect(() => {
    const viewer = viewerRef.current
    const billboards = stationBillboardsRef.current
    if (!viewerReady || !viewer || viewer.isDestroyed() || !billboards) {
      return
    }

    billboards.removeAll()
    const map = new Map<string, { billboard: Cesium.Billboard; station: MonitoringStation }>()
    const selectedId = selectedStationIdRef.current
    const sprites = getStationSprites()
    const baseScale = new Cesium.NearFarScalar(500000, 0.72, 14800000, 0.28)
    const selectedScale = new Cesium.NearFarScalar(500000, 0.96, 14800000, 0.44)
    let cwcCount = 0
    let kwdCount = 0

    stations.forEach((station) => {
      const isKwd = station.stationId.startsWith('KWD:') || station.sourceType === 'KWD'
      const isStatePartner = station.sourceType === 'STATE_PARTNER'
      const isSelected = station.stationId === selectedId
      if (isKwd) kwdCount += 1
      else cwcCount += 1

      const spriteImage = isSelected
        ? sprites.selected
        : isKwd
          ? sprites.kwd
          : isStatePartner
            ? sprites.statePartner
            : sprites.cwc

      const billboard = billboards.add({
        id: `floodcast-station-${station.stationId}`,
        position: Cesium.Cartesian3.fromDegrees(station.longitude, station.latitude),
        image: spriteImage,
        scale: 1.0,
        scaleByDistance: isSelected ? selectedScale : baseScale,
        eyeOffset: isSelected ? new Cesium.Cartesian3(0, 0, -50000) : Cesium.Cartesian3.ZERO,
        disableDepthTestDistance: Number.POSITIVE_INFINITY,
      })
      map.set(station.stationId, { billboard, station })
    })

    stationBillboardMapRef.current = map
    setRenderedCounts((prev) =>
      prev.total === billboards.length && prev.cwc === cwcCount && prev.kwd === kwdCount
        ? prev
        : { total: billboards.length, cwc: cwcCount, kwd: kwdCount },
    )
    viewer.scene.requestRender()

    return () => {
      if (!viewer.isDestroyed() && stationBillboardsRef.current) {
        stationBillboardsRef.current.removeAll()
      }
      stationBillboardMapRef.current = new Map()
    }
  }, [stations, viewerReady])

  // Update selected glow & zoom/viewport-dependent labels in O(1) without rebuilding sprites.
  useEffect(() => {
    const viewer = viewerRef.current
    const labels = stationLabelsRef.current
    if (!viewerReady || !viewer || viewer.isDestroyed()) return

    const sprites = getStationSprites()
    const baseScale = new Cesium.NearFarScalar(500000, 0.72, 14800000, 0.28)
    const selectedScale = new Cesium.NearFarScalar(500000, 0.96, 14800000, 0.44)

    stationBillboardMapRef.current.forEach(({ billboard, station }, stationId) => {
      const isKwd = stationId.startsWith('KWD:') || station.sourceType === 'KWD'
      const isStatePartner = station.sourceType === 'STATE_PARTNER'
      const isSelected = stationId === selectedStationId
      billboard.image = isSelected
        ? sprites.selected
        : isKwd
          ? sprites.kwd
          : isStatePartner
            ? sprites.statePartner
            : sprites.cwc
      billboard.scaleByDistance = isSelected ? selectedScale : baseScale
      billboard.eyeOffset = isSelected
        ? new Cesium.Cartesian3(0, 0, -50000)
        : Cesium.Cartesian3.ZERO
    })

    const refreshVisibleLabels = () => {
      if (!labels || viewer.isDestroyed()) return
      labels.removeAll()
      if (!showStationsRef.current || activeLayerRef.current !== 'Stations') return

      const camHeight = viewer.camera.positionCartographic.height
      const showNearbyLabels = camHeight < 1400000
      const viewRect = showNearbyLabels
        ? viewer.camera.computeViewRectangle(viewer.scene.globe.ellipsoid)
        : undefined
      let addedCount = 0

      stationsRef.current.forEach((station) => {
        const isSelected = station.stationId === selectedStationIdRef.current
        if (!isSelected) {
          if (!showNearbyLabels || addedCount >= 35) return
          if (
            viewRect &&
            !Cesium.Rectangle.contains(
              viewRect,
              Cesium.Cartographic.fromDegrees(station.longitude, station.latitude),
            )
          ) {
            return
          }
        }
        const isKwd = station.stationId.startsWith('KWD:') || station.sourceType === 'KWD'
        const isStatePartner = station.sourceType === 'STATE_PARTNER'
        const mSuffix = station.measurementType === 'DISCHARGE' ? ' [Q]' : ''
        labels.add({
          text: `${station.name}${mSuffix}`,
          position: Cesium.Cartesian3.fromDegrees(station.longitude, station.latitude),
          font: isSelected ? '600 12px DM Sans' : '11px DM Sans',
          fillColor: Cesium.Color.fromCssColorString(
            isSelected ? '#FFFFFF' : isKwd ? '#A7F3D0' : isStatePartner ? '#FED7AA' : '#FDE047',
          ),
          outlineColor: Cesium.Color.fromCssColorString('#020806'),
          outlineWidth: 3,
          style: Cesium.LabelStyle.FILL_AND_OUTLINE,
          pixelOffset: new Cesium.Cartesian2(0, -18),
          disableDepthTestDistance: Number.POSITIVE_INFINITY,
        })
        addedCount += 1
      })
      viewer.scene.requestRender()
    }

    refreshVisibleLabels()
    const removeMoveEnd = viewer.camera.moveEnd.addEventListener(refreshVisibleLabels)

    return () => {
      removeMoveEnd()
      if (!viewer.isDestroyed() && stationLabelsRef.current) {
        stationLabelsRef.current.removeAll()
      }
    }
  }, [stations, selectedStationId, activeLayer, showStations, viewerReady])

  // Render India-wide IMD 2024 gridded rainfall using GPU PointPrimitiveCollection only on Rainfall layer.
  useEffect(() => {
    const viewer = viewerRef.current
    const rainfallPoints = rainfallPointsRef.current
    if (!viewerReady || !viewer || viewer.isDestroyed() || !rainfallPoints) return

    rainfallPoints.removeAll()
    const lookup = new Map<string, SelectedRainfallCell>()

    if (
      activeLayer === 'Rainfall' &&
      rainfallGrid &&
      (rainfallGrid.status === 'available' || rainfallGrid.status === 'estimated')
    ) {
      const dayCount = rainfallGrid.day_count ?? 1

      rainfallGrid.cells.forEach((cell, idx) => {
        const entityId = `floodcast-imd-cell-${idx}`
        lookup.set(entityId, {
          latitude: cell.latitude,
          longitude: cell.longitude,
          rainfall_mm: cell.rainfall_mm,
          data_origin: 'real',
          classification: 'Observed',
          label: `Observed IMD 0.25° Grid (${rainfallGrid.period_label ?? rainfallGrid.period})`,
        })

        rainfallPoints.add({
          id: entityId,
          position: Cesium.Cartesian3.fromDegrees(cell.longitude, cell.latitude),
          pixelSize: 6,
          color: getRainfallColor(cell.rainfall_mm, rainfallGrid.period, dayCount),
          outlineWidth: 0,
          disableDepthTestDistance: Number.POSITIVE_INFINITY,
        })
      })

      ;(rainfallGrid.estimated_cells ?? []).forEach((cell, idx) => {
        const entityId = `floodcast-est-cell-${idx}`
        lookup.set(entityId, {
          latitude: cell.latitude,
          longitude: cell.longitude,
          rainfall_mm: cell.rainfall_mm,
          data_origin: 'modelled',
          classification: 'Estimated',
          label: `Estimated Grid Cell (${rainfallGrid.period_label ?? rainfallGrid.period})`,
          uncertainty: cell.uncertainty,
          method: cell.generation_method,
        })

        rainfallPoints.add({
          id: entityId,
          position: Cesium.Cartesian3.fromDegrees(cell.longitude, cell.latitude),
          pixelSize: 5,
          color: getRainfallColor(cell.rainfall_mm, rainfallGrid.period, dayCount),
          outlineColor: Cesium.Color.fromCssColorString('#E6BD75').withAlpha(0.8),
          outlineWidth: 1,
          disableDepthTestDistance: Number.POSITIVE_INFINITY,
        })
      })

      if (rainfallGrid.scenario_overlay) {
        rainfallGrid.scenario_overlay.cells.forEach((cell, idx) => {
          const entityId = `floodcast-scenario-cell-${idx}`
          lookup.set(entityId, {
            latitude: cell.latitude,
            longitude: cell.longitude,
            rainfall_mm: cell.rainfall_mm,
            data_origin: 'synthetic',
            classification: 'Scenario Forecast',
            label: 'Scenario Forecast Overlay (Illustrative Regional Envelope)',
          })

          rainfallPoints.add({
            id: entityId,
            position: Cesium.Cartesian3.fromDegrees(cell.longitude, cell.latitude),
            pixelSize: 5,
            color: Cesium.Color.fromCssColorString('#C084FC').withAlpha(0.75),
            outlineColor: Cesium.Color.fromCssColorString('#F3E8FF'),
            outlineWidth: 1,
            disableDepthTestDistance: Number.POSITIVE_INFINITY,
          })
        })
      }
    }

    if (rainfallGrid?.pachegaon_nearest_grid) {
      const pachOrigin = rainfallGrid.pachegaon_nearest_grid.data_origin === 'modelled' ? 'modelled' : 'real'
      lookup.set('floodcast-imd-grid-pachegaon', {
        latitude: rainfallGrid.pachegaon_nearest_grid.latitude,
        longitude: rainfallGrid.pachegaon_nearest_grid.longitude,
        rainfall_mm: rainfallGrid.pachegaon_nearest_grid.rainfall_mm ?? 0,
        data_origin: pachOrigin,
        classification: pachOrigin === 'modelled' ? 'Estimated' : 'Observed',
        label: 'Pachegaon Nearest IMD 0.25° Grid (Not a Rain Gauge)',
      })
    }

    rainfallCellLookupRef.current = lookup
    viewer.scene.requestRender()

    return () => {
      if (!viewer.isDestroyed() && rainfallPointsRef.current) {
        rainfallPointsRef.current.removeAll()
      }
      rainfallCellLookupRef.current = new Map()
    }
  }, [rainfallGrid, viewerReady, activeLayer])

  // Initialize Cesium viewer once container has non-zero layout bounds.
  useEffect(() => {
    const container = globeRef.current
    if (!container) return

    let cancelled = false
    let viewer: Cesium.Viewer | null = null
    let handler: Cesium.ScreenSpaceEventHandler | null = null
    let canvas: HTMLCanvasElement | null = null
    let removeRenderError: (() => void) | undefined

    const initializeViewer = () => {
      if (cancelled || viewer) return
      if (viewerRef.current && !viewerRef.current.isDestroyed()) return
      const rect = container.getBoundingClientRect()
      if (rect.width <= 0 || rect.height <= 0) return

      const token = import.meta.env.VITE_CESIUM_ION_TOKEN
      if (token) {
        Cesium.Ion.defaultAccessToken = token
      }

      try {
        viewer = new Cesium.Viewer(container, {
          animation: false,
          timeline: false,
          baseLayer: false,
          baseLayerPicker: false,
          geocoder: false,
          homeButton: false,
          sceneModePicker: false,
          navigationHelpButton: false,
          fullscreenButton: false,
          infoBox: false,
          selectionIndicator: false,
          showRenderLoopErrors: false,
          shouldAnimate: false,
          requestRenderMode: true,
          maximumRenderTimeChange: Number.POSITIVE_INFINITY,
        })

        const stationBillboards = viewer.scene.primitives.add(
          new Cesium.BillboardCollection({ scene: viewer.scene }),
        ) as Cesium.BillboardCollection
        stationBillboards.show = showStationsRef.current && activeLayerRef.current === 'Stations'
        stationBillboardsRef.current = stationBillboards

        const stationLabels = viewer.scene.primitives.add(
          new Cesium.LabelCollection(),
        ) as Cesium.LabelCollection
        stationLabels.show = showStationsRef.current && activeLayerRef.current === 'Stations'
        stationLabelsRef.current = stationLabels

        const rainfallPoints = viewer.scene.primitives.add(
          new Cesium.PointPrimitiveCollection(),
        ) as Cesium.PointPrimitiveCollection
        rainfallPoints.show = activeLayerRef.current === 'Rainfall'
        rainfallPointsRef.current = rainfallPoints

        viewerRef.current = viewer
        setViewerReady(true)
        setGlobeNotice(null)
        canvas = viewer.scene.canvas

        const handleKeyDown = (event: KeyboardEvent) => {
          const activeEl = document.activeElement
          const mapHasFocus =
            activeEl === container ||
            (activeEl instanceof Node && container.contains(activeEl))
          if (!mapHasFocus) return

          if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) {
            event.preventDefault()
          }
          switch (event.key) {
            case 'ArrowLeft':
              viewer?.camera.rotateLeft(0.08)
              break
            case 'ArrowRight':
              viewer?.camera.rotateRight(0.08)
              break
            case 'ArrowUp':
              viewer?.camera.rotateUp(0.08)
              break
            case 'ArrowDown':
              viewer?.camera.rotateDown(0.08)
              break
            case '+':
            case '=':
              viewer?.camera.zoomIn(500000)
              break
            case '-':
              viewer?.camera.zoomOut(500000)
              break
          }
        }

        window.addEventListener('keydown', handleKeyDown)

        viewer.scene.backgroundColor = Cesium.Color.fromCssColorString('#020806')
        viewer.scene.globe.baseColor = Cesium.Color.fromCssColorString('#031522')
        viewer.scene.globe.enableLighting = true
        viewer.scene.globe.showGroundAtmosphere = true
        if (viewer.scene.skyAtmosphere) {
          viewer.scene.skyAtmosphere.show = true
        }
        // Keep India illuminated at midday solar angle so satellite terrain & ocean colors remain vivid.
        viewer.clock.currentTime = Cesium.JulianDate.fromIso8601('2024-07-15T06:30:00Z')

        const handleContextLost = (event: Event) => {
          event.preventDefault()
          setGlobeNotice('Restoring 3D WebGL map context...')
        }
        const handleContextRestored = () => {
          setGlobeNotice(null)
          if (!cancelled && viewer && !viewer.isDestroyed()) {
            viewer.useDefaultRenderLoop = true
            viewer.resize()
            viewer.scene.requestRender()
          }
        }
        canvas.addEventListener('webglcontextlost', handleContextLost)
        canvas.addEventListener('webglcontextrestored', handleContextRestored)

        removeRenderError = viewer.scene.renderError.addEventListener((_scene, error) => {
          console.warn('Recoverable Cesium scene render warning:', error)
          if (!cancelled && viewer && !viewer.isDestroyed()) {
            viewer.useDefaultRenderLoop = true
            window.requestAnimationFrame(() => {
              if (!cancelled && viewer && !viewer.isDestroyed()) {
                viewer.resize()
                viewer.scene.requestRender()
              }
            })
          }
        })

        const applyLayerTuning = (layer: Cesium.ImageryLayer, brightness = 1.04) => {
          layer.brightness = brightness
          layer.contrast = 1.14
          layer.saturation = 1.24
          layer.gamma = 0.95
        }

        const applyBundledFallbackBase = async () => {
          if (cancelled || !viewer || viewer.isDestroyed()) return
          try {
            const naturalEarth = await Cesium.TileMapServiceImageryProvider.fromUrl(
              Cesium.buildModuleUrl('Assets/Textures/NaturalEarthII'),
            )
            if (cancelled || !viewer || viewer.isDestroyed()) return
            naturalEarth.errorEvent.addEventListener(() => {
              // Keep baseColor active on individual tile failures.
            })
            viewer.imageryLayers.removeAll()
            const baseLayer = viewer.imageryLayers.addImageryProvider(naturalEarth)
            applyLayerTuning(baseLayer, 1.0)
            setGlobeNotice('Fallback Earth imagery active (NaturalEarthII) — satellite tile server unreachable')
            viewer.scene.requestRender()
          } catch {
            setGlobeNotice('Satellite imagery unavailable — vector globe active')
          }
        }

        const loadEsriSatellite = async () => {
          if (cancelled || !viewer || viewer.isDestroyed()) return false
          try {
            const esri = await Cesium.ArcGisMapServerImageryProvider.fromUrl(
              'https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer',
              { enablePickFeatures: false },
            )
            if (cancelled || !viewer || viewer.isDestroyed()) return false
            let tileFailures = 0
            esri.errorEvent.addEventListener(() => {
              tileFailures += 1
              if (tileFailures === 6 && viewer && !viewer.isDestroyed() && viewer.imageryLayers.length <= 1) {
                void applyBundledFallbackBase()
              }
            })
            viewer.imageryLayers.removeAll()
            const layer = viewer.imageryLayers.addImageryProvider(esri)
            applyLayerTuning(layer, 1.04)
            setGlobeNotice(null)
            viewer.scene.requestRender()
            return true
          } catch {
            return false
          }
        }

        const loadEarth = async () => {
          if (token) {
            try {
              const imagery = await Cesium.IonImageryProvider.fromAssetId(3845)
              if (!cancelled && viewer && !viewer.isDestroyed()) {
                imagery.errorEvent.addEventListener(() => {
                  // Single Ion tile hiccup does not crash map.
                })
                viewer.imageryLayers.removeAll()
                const layer = viewer.imageryLayers.addImageryProvider(imagery)
                layer.brightness = 1.08
                layer.contrast = 1.12
                layer.saturation = 1.25
                layer.gamma = 0.95
                setGlobeNotice(null)
                viewer.scene.requestRender()
                return
              }
            } catch (error) {
              console.warn('Ion Earth imagery unavailable; loading Esri satellite imagery:', error)
            }
          }

          const esriLoaded = await loadEsriSatellite()
          if (!esriLoaded && !cancelled) {
            console.warn('Remote satellite imagery unavailable; applying NaturalEarthII fallback.')
            await applyBundledFallbackBase()
          }
        }
        void loadEarth()

        // Allow smooth 3D zoom from full Earth in outer space down to India basins and stations.
        viewer.scene.screenSpaceCameraController.enableZoom = true
        viewer.scene.screenSpaceCameraController.enableRotate = true
        viewer.scene.screenSpaceCameraController.enableTilt = true
        viewer.scene.screenSpaceCameraController.minimumZoomDistance = 15000
        viewer.scene.screenSpaceCameraController.maximumZoomDistance = 35000000

        // Initial camera shows the full 3D globe in outer space with India centered.
        viewer.camera.setView({
          destination: Cesium.Cartesian3.fromDegrees(78.96, 20.59, 14800000),
        })

        const selectedMarker = viewer.entities.add({
          name: 'Selected location',
          billboard: {
            image: getStationSprites().selected,
            scaleByDistance: new Cesium.NearFarScalar(500000, 0.96, 14800000, 0.44),
            eyeOffset: new Cesium.Cartesian3(0, 0, -60000),
            disableDepthTestDistance: Number.POSITIVE_INFINITY,
          },
        })
        selectedMarkerRef.current = selectedMarker

        const imdGridEntity = viewer.entities.add({
          id: 'floodcast-imd-grid-pachegaon',
          name: 'Pachegaon Nearest IMD 0.25° Grid (Not a Rain Gauge)',
          position: Cesium.Cartesian3.fromDegrees(74.75, 19.5),
          show: activeLayerRef.current === 'Rainfall',
          point: {
            pixelSize: 16,
            color: Cesium.Color.fromCssColorString('#38BDF8'),
            outlineColor: Cesium.Color.WHITE,
            outlineWidth: 3,
            disableDepthTestDistance: Number.POSITIVE_INFINITY,
          },
          label: {
            text: 'Pachegaon Nearest IMD Grid (19.5°N, 74.75°E · Not Gauge)',
            font: '11px DM Sans',
            fillColor: Cesium.Color.fromCssColorString('#BAE6FD'),
            outlineColor: Cesium.Color.fromCssColorString('#020806'),
            outlineWidth: 3,
            style: Cesium.LabelStyle.FILL_AND_OUTLINE,
            pixelOffset: new Cesium.Cartesian2(0, -24),
            disableDepthTestDistance: Number.POSITIVE_INFINITY,
          },
        })
        imdGridEntityRef.current = imdGridEntity

        const getPickedId = (value: unknown): string | undefined => {
          if (typeof value === 'string') return value
          if (
            value !== null &&
            typeof value === 'object' &&
            'id' in value &&
            typeof value.id === 'string'
          ) {
            return value.id
          }
          return undefined
        }

        handler = new Cesium.ScreenSpaceEventHandler(canvas)

        handler.setInputAction(
          (movement: { position: Cesium.Cartesian2 }) => {
            if (!viewer || viewer.isDestroyed()) return

            const pickedObjects = viewer.scene.drillPick(
              movement.position,
            ) as Array<{
              id?: unknown
              primitive?: { id?: unknown }
            }>

            // 1. Check monitoring stations on Stations layer.
            if (showStationsRef.current && activeLayerRef.current === 'Stations') {
              for (const picked of pickedObjects) {
                const entityId =
                  getPickedId(picked.id) ?? getPickedId(picked.primitive?.id)
                if (!entityId || !entityId.startsWith('floodcast-station-')) continue

                const stationId = entityId.replace('floodcast-station-', '')
                const clickedStation = stationsRef.current.find(
                  (station) => station.stationId === stationId,
                )
                if (clickedStation) {
                  selectedMarker.position = new Cesium.ConstantPositionProperty(
                    Cesium.Cartesian3.fromDegrees(
                      clickedStation.longitude,
                      clickedStation.latitude,
                    ),
                  )
                  stationCallbackRef.current?.(clickedStation)
                  return
                }
              }
            }

            // 2. Check rainfall grid cells on Rainfall layer.
            if (activeLayerRef.current === 'Rainfall') {
              for (const picked of pickedObjects) {
                const entityId =
                  getPickedId(picked.id) ?? getPickedId(picked.primitive?.id)
                if (!entityId) continue
                const cell = rainfallCellLookupRef.current.get(entityId)
                if (cell) {
                  selectedMarker.position = new Cesium.ConstantPositionProperty(
                    Cesium.Cartesian3.fromDegrees(cell.longitude, cell.latitude),
                  )
                  rainfallCellCallbackRef.current?.(cell)
                  locationCallbackRef.current?.({
                    latitude: cell.latitude,
                    longitude: cell.longitude,
                  })
                  return
                }
              }
            }

            // 3. Check CWC basin polygons when Basins layer is active.
            if (activeLayerRef.current === 'Basins') {
              for (const picked of pickedObjects) {
                const candidate = picked.id
                if (candidate instanceof Cesium.Entity) {
                  const basinName = getBasinPropertyName(candidate)
                  if (basinName) {
                    basinCallbackRef.current?.(basinName)
                    return
                  }
                }
              }
            }

            // 4. Fallback: pick globe coordinates.
            const position = viewer.camera.pickEllipsoid(
              movement.position,
              viewer.scene.globe.ellipsoid,
            )
            if (!position) return

            const coordinates = Cesium.Cartographic.fromCartesian(position)
            const latitude = Cesium.Math.toDegrees(coordinates.latitude)
            const longitude = Cesium.Math.toDegrees(coordinates.longitude)

            selectedMarker.position = new Cesium.ConstantPositionProperty(position)
            locationCallbackRef.current?.({ latitude, longitude })
          },
          Cesium.ScreenSpaceEventType.LEFT_CLICK,
        )

        cleanupListeners = () => {
          window.removeEventListener('keydown', handleKeyDown)
          canvas?.removeEventListener('webglcontextlost', handleContextLost)
          canvas?.removeEventListener('webglcontextrestored', handleContextRestored)
        }

        viewer.resize()
        viewer.scene.requestRender()
      } catch (error) {
        console.error('Cesium viewer initialization failed:', error)
        setGlobeNotice('3D WebGL map unavailable in this browser session.')
        if (viewer && !viewer.isDestroyed()) {
          viewer.destroy()
        }
        viewer = null
        viewerRef.current = null
      }
    }

    let cleanupListeners = () => {}

    const syncViewportRender = () => {
      const rect = container.getBoundingClientRect()
      if (rect.width <= 0 || rect.height <= 0) return
      if (!viewer) {
        initializeViewer()
        return
      }
      if (!viewer.isDestroyed()) {
        viewer.useDefaultRenderLoop = true
        viewer.resize()
        viewer.scene.requestRender()
      }
    }

    const resizeObserver = new ResizeObserver(() => {
      syncViewportRender()
    })
    resizeObserver.observe(container)

    const intersectionObserver =
      typeof IntersectionObserver !== 'undefined'
        ? new IntersectionObserver(
            (entries) => {
              if (entries.some((entry) => entry.isIntersecting)) {
                syncViewportRender()
              }
            },
            { threshold: 0.05 },
          )
        : null
    intersectionObserver?.observe(container)

    const handleVisibilityChange = () => {
      if (document.visibilityState === 'visible') {
        syncViewportRender()
      }
    }
    document.addEventListener('visibilitychange', handleVisibilityChange)

    initializeViewer()

    return () => {
      cancelled = true
      resizeObserver.disconnect()
      intersectionObserver?.disconnect()
      document.removeEventListener('visibilitychange', handleVisibilityChange)
      cleanupListeners()
      removeRenderError?.()
      if (handler && !handler.isDestroyed()) {
        handler.destroy()
      }
      if (viewer && !viewer.isDestroyed()) {
        viewer.destroy()
      }
      if (viewerRef.current === viewer) {
        viewerRef.current = null
        selectedMarkerRef.current = null
        stationBillboardsRef.current = null
        stationBillboardMapRef.current = new Map()
        stationLabelsRef.current = null
        rainfallPointsRef.current = null
        rainfallCellLookupRef.current = new Map()
        imdGridEntityRef.current = null
        basinDataSourceRef.current = null
        setViewerReady(false)
      }
    }
  }, [])

  const layerMessage =
    activeLayer === 'Rainfall'
      ? rainfallGrid?.status === 'available'
        ? `IMD 0.25° GRID (${rainfallGrid.period_label ?? rainfallGrid.period}) · ${rainfallGrid.observed_cell_count ?? rainfallGrid.cell_count ?? 0} OBSERVED · ${rainfallGrid.estimated_cell_count ?? 0} ESTIMATED`
        : rainfallGrid?.status === 'estimated'
          ? `SEASONAL ESTIMATED GRID (${rainfallGrid.period_label ?? rainfallGrid.period}) · ${rainfallGrid.estimated_cell_count ?? 0} ESTIMATED CELLS`
          : rainfallGrid?.status === 'unavailable'
            ? `NO IMD OBSERVATION FOR SELECTED DATE · ${rainfallGrid.coverage ?? '2024-01-01 to 2024-12-31'}`
            : 'LOADING INDIA RAINFALL GRID...'
      : activeLayer === 'Basins'
        ? basinsStatus === 'loading'
          ? 'LOADING CWC RIVER BASIN BOUNDARIES...'
          : basinsStatus === 'error'
            ? 'CWC BASIN BOUNDARIES UNAVAILABLE'
            : selectedBasinName
              ? `SELECTED BASIN: ${selectedBasinName.toUpperCase()} · CLICK ANY BASIN POLYGON TO INSPECT`
              : 'CWC RIVER BASINS · CLICK ANY BASIN POLYGON TO EXPLORE'
        : selectedBasinName
          ? `FILTERED TO BASIN: ${selectedBasinName.toUpperCase()}`
          : null

  return (
    <div className="globe-stage">
      <div className="orbit orbit-one">
        <span className="orbit-dot" />
      </div>

      <div className="orbit orbit-two">
        <span className="orbit-dot" />
      </div>

      <div
        className="earth-globe"
        ref={globeRef}
        tabIndex={0}
        aria-label="Interactive India hydrological 3D map"
        data-rendered-stations={renderedCounts.total}
        data-rendered-cwc={renderedCounts.cwc}
        data-rendered-kwd={renderedCounts.kwd}
      />

      {globeNotice && (
        <div
          style={{
            position: 'absolute',
            bottom: 18,
            left: '50%',
            transform: 'translateX(-50%)',
            zIndex: 6,
            padding: '7px 12px',
            borderRadius: 8,
            border: '1px solid rgba(230,189,117,0.35)',
            background: 'rgba(10,18,14,0.92)',
            color: '#e6bd75',
            fontSize: 10,
            letterSpacing: '0.6px',
            pointerEvents: 'none',
          }}
        >
          {globeNotice}
        </div>
      )}

      {layerMessage && (
        <div
          style={{
            position: 'absolute',
            top: 18,
            left: '50%',
            transform: 'translateX(-50%)',
            zIndex: 5,
            padding: '9px 14px',
            borderRadius: 8,
            border: '1px solid rgba(0,255,157,0.25)',
            background: 'rgba(2,12,8,0.88)',
            color: '#A8C7B7',
            fontSize: 10,
            letterSpacing: '1.1px',
            whiteSpace: 'nowrap',
            maxWidth: '92%',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            pointerEvents: 'none',
          }}
        >
          {layerMessage}
        </div>
      )}
    </div>
  )
}

export default memo(EarthGlobe)
