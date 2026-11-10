import { useMemo, useRef, useState } from 'react'
import { Button, Card, Select, Space, Typography } from 'antd'

export type DoorPanelSection = {
  points?: [number, number][]
  area_m2?: number
  film_name: string
  is_remainder?: boolean
}

type FilmOption = { value: string; label: string; price: number }

type Props = {
  value?: DoorPanelSection[]
  onChange?: (layout: DoorPanelSection[]) => void
  width: number
  height: number
  filmOptions: FilmOption[]
}

type Point = [number, number]
type DrawMode = 'polygon' | 'rect'

const PALETTE = ['#1677ff', '#13a8a8', '#9254de', '#fa8c16', '#eb2f96', '#389e0d']
const clamp = (value: number) => Math.max(0, Math.min(1, value))

function polygonArea(points: Point[]) {
  if (points.length < 3) return 0
  let twiceArea = 0
  for (let index = 0; index < points.length; index += 1) {
    const [x1, y1] = points[index]
    const [x2, y2] = points[(index + 1) % points.length]
    twiceArea += x1 * y2 - x2 * y1
  }
  return Math.abs(twiceArea) / 2
}

export default function DoorPanelLayoutEditor({ value = [], onChange, width, height, filmOptions }: Props) {
  const svgRef = useRef<SVGSVGElement>(null)
  const [drawMode, setDrawMode] = useState<DrawMode>('polygon')
  const [pendingPoints, setPendingPoints] = useState<Point[]>([])
  const [rectangleStart, setRectangleStart] = useState<Point | null>(null)
  const [rectangleEnd, setRectangleEnd] = useState<Point | null>(null)
  const viewHeight = 1000 * Math.max(0.1, height) / Math.max(1, width)
  const doorArea = Math.max(0, width * height / 1_000_000)
  const sections = value.filter((section) => !section.is_remainder && section.points?.length)
  const drawnArea = sections.reduce((sum, section) => sum + polygonArea(section.points || []) * doorArea, 0)
  const remainderArea = Math.max(0, doorArea - drawnArea)
  const remainder = value.find((section) => section.is_remainder)
  const areaWarning = drawnArea > doorArea * 1.02
  const filmChoices = useMemo(() => filmOptions.map((film) => ({ value: film.value, label: film.label })), [filmOptions])

  const pointFromEvent = (event: { clientX: number; clientY: number; currentTarget: SVGSVGElement }): Point => {
    const bounds = event.currentTarget.getBoundingClientRect()
    return [clamp((event.clientX - bounds.left) / bounds.width), clamp((event.clientY - bounds.top) / bounds.height)]
  }

  const commit = (nextSections: DoorPanelSection[], remainderFilm = remainder?.film_name || '') => {
    const nextLayout = [...nextSections]
    if (remainderArea > 0.01 && remainderFilm) {
      nextLayout.push({ area_m2: remainderArea, film_name: remainderFilm, is_remainder: true })
    }
    onChange?.(nextLayout)
  }

  const finishPolygon = () => {
    if (pendingPoints.length < 3) return
    commit([...sections, { points: pendingPoints, film_name: filmOptions[0]?.value || '' }])
    setPendingPoints([])
  }

  const handlePointerDown = (event: React.PointerEvent<SVGSVGElement>) => {
    if (drawMode !== 'rect' || event.button !== 0) return
    const point = pointFromEvent(event)
    setRectangleStart(point)
    setRectangleEnd(point)
    event.currentTarget.setPointerCapture(event.pointerId)
  }

  const handlePointerMove = (event: React.PointerEvent<SVGSVGElement>) => {
    if (!rectangleStart || drawMode !== 'rect') return
    setRectangleEnd(pointFromEvent(event))
  }

  const handlePointerUp = (event: React.PointerEvent<SVGSVGElement>) => {
    if (!rectangleStart || drawMode !== 'rect') return
    const end = pointFromEvent(event)
    const [x1, y1] = rectangleStart
    const [x2, y2] = end
    if (Math.abs(x2 - x1) > 0.005 && Math.abs(y2 - y1) > 0.005) {
      commit([...sections, {
        points: [[Math.min(x1, x2), Math.min(y1, y2)], [Math.max(x1, x2), Math.min(y1, y2)],
          [Math.max(x1, x2), Math.max(y1, y2)], [Math.min(x1, x2), Math.max(y1, y2)]],
        film_name: filmOptions[0]?.value || '',
      }])
    }
    setRectangleStart(null)
    setRectangleEnd(null)
  }

  const updateFilm = (index: number, filmName: string) => {
    const next = sections.map((section, current) => current === index ? { ...section, film_name: filmName } : section)
    commit(next)
  }

  const removeSection = (index: number) => commit(sections.filter((_, current) => current !== index))
  const updateRemainderFilm = (filmName: string) => commit(sections, filmName)
  const previewRect = rectangleStart && rectangleEnd
    ? {
        x: Math.min(rectangleStart[0], rectangleEnd[0]),
        y: Math.min(rectangleStart[1], rectangleEnd[1]),
        width: Math.abs(rectangleStart[0] - rectangleEnd[0]),
        height: Math.abs(rectangleStart[1] - rectangleEnd[1]),
      }
    : null

  return (
    <div className="door-panel-layout-editor">
      <Space wrap style={{ marginBottom: 12 }}>
        <Button size="small" type={drawMode === 'polygon' ? 'primary' : 'default'} onClick={() => { setDrawMode('polygon'); setRectangleStart(null); setRectangleEnd(null) }}>
          Многоугольник
        </Button>
        <Button size="small" type={drawMode === 'rect' ? 'primary' : 'default'} onClick={() => { setDrawMode('rect'); setPendingPoints([]) }}>
          Прямоугольник
        </Button>
        {drawMode === 'polygon' && <>
          <Button size="small" disabled={pendingPoints.length < 3} onClick={finishPolygon}>Завершить секцию</Button>
          <Button size="small" disabled={!pendingPoints.length} onClick={() => setPendingPoints([])}>Отменить контур</Button>
        </>}
        <Button size="small" danger disabled={!sections.length && !remainder} onClick={() => { commit([], ''); setPendingPoints([]) }}>Очистить раскладку</Button>
      </Space>
      <Typography.Paragraph type="secondary" style={{ marginBottom: 8 }}>
        {drawMode === 'polygon'
          ? 'Нажимайте на схему, чтобы поставить точки секции, затем завершите её кнопкой. Можно нарисовать несколько секций.'
          : 'Потяните мышью или пальцем от одного угла секции к другому.'}
      </Typography.Paragraph>

      <svg
        ref={svgRef}
        viewBox={`0 0 1000 ${viewHeight}`}
        role="img"
        aria-label={`Схема наружной панели двери ${width} на ${height} миллиметров`}
        style={{ width: '100%', aspectRatio: `${Math.max(1, width)} / ${Math.max(1, height)}`, display: 'block', border: '1px solid #b8c4d1', borderRadius: 8, background: '#f3f6f9', touchAction: 'none', cursor: drawMode === 'rect' ? 'crosshair' : 'cell' }}
        onClick={(event) => {
          if (drawMode !== 'polygon' || event.detail > 1) return
          setPendingPoints((points) => [...points, pointFromEvent(event)])
        }}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
      >
        <rect x="0" y="0" width="1000" height={viewHeight} fill="#fff" stroke="#334155" strokeWidth="8" />
        {sections.map((section, index) => {
          const points = section.points || []
          const color = PALETTE[index % PALETTE.length]
          return <g key={`section-${index}`}>
            <polygon points={points.map(([x, y]) => `${x * 1000},${y * viewHeight}`).join(' ')} fill={`${color}40`} stroke={color} strokeWidth="5" />
            {points.map(([x, y], pointIndex) => <circle key={pointIndex} cx={x * 1000} cy={y * viewHeight} r="12" fill={color} />)}
            {points.length >= 3 && <text x={points.reduce((sum, [x]) => sum + x, 0) / points.length * 1000} y={points.reduce((sum, [, y]) => sum + y, 0) / points.length * viewHeight} textAnchor="middle" dominantBaseline="middle" fontSize="40" fontWeight="700" fill="#1e293b">{index + 1}</text>}
          </g>
        })}
        {pendingPoints.length > 0 && <>
          <polyline points={pendingPoints.map(([x, y]) => `${x * 1000},${y * viewHeight}`).join(' ')} fill="none" stroke="#1677ff" strokeDasharray="14 10" strokeWidth="5" />
          {pendingPoints.map(([x, y], index) => <circle key={index} cx={x * 1000} cy={y * viewHeight} r="12" fill="#1677ff" />)}
        </>}
        {previewRect && <rect x={previewRect.x * 1000} y={previewRect.y * viewHeight} width={previewRect.width * 1000} height={previewRect.height * viewHeight} fill="#1677ff35" stroke="#1677ff" strokeDasharray="12 8" strokeWidth="5" />}
      </svg>

      <div className="door-panel-layout-sections">
        {sections.map((section, index) => {
          const area = polygonArea(section.points || []) * doorArea
          return <Card key={`film-${index}`} size="small" title={`Секция ${index + 1} · ${area.toFixed(2)} м²`} extra={<Button size="small" danger onClick={() => removeSection(index)}>Удалить</Button>}>
            <Select
              allowClear
              placeholder="Без плёнки"
              aria-label={`Плёнка секции ${index + 1}`}
              style={{ width: '100%' }}
              options={filmChoices}
              value={section.film_name || undefined}
              onChange={(filmName) => updateFilm(index, filmName || '')}
            />
          </Card>
        })}
        {remainderArea > 0.01 && <Card size="small" title={`Остаток панели · ${remainderArea.toFixed(2)} м²`}>
          <Select
            allowClear
            placeholder="Без плёнки"
            aria-label="Плёнка остатка наружной панели"
            style={{ width: '100%' }}
            options={filmChoices}
            value={remainder?.film_name || undefined}
            onChange={updateRemainderFilm}
          />
        </Card>}
      </div>
      {areaWarning
        ? <Typography.Text type="danger">Суммарная площадь секций больше площади полотна. Проверьте перекрытия и размеры.</Typography.Text>
        : <Typography.Text type="secondary">Полотно: {width}×{height} мм · площадь {doorArea.toFixed(2)} м² · нанесено секций {drawnArea.toFixed(2)} м²</Typography.Text>}
    </div>
  )
}
