import { useEffect, useRef, useState, useMemo } from 'react'
import { useSearchParams, useNavigate } from 'react-router-dom'
import {
  Button,
  Space,
  Spin,
  Typography,
  message,
  Card,
  Row,
  Col,
  Tag,
  Select,
  Alert,
  Empty,
  Tooltip,
} from 'antd'
import {
  ArrowLeftOutlined,
  ReloadOutlined,
  PictureOutlined,
  FireOutlined,
  ShoppingOutlined,
  AppstoreOutlined,
} from '@ant-design/icons'
import type Konva from 'konva'
import { Circle, Ellipse, Group, Layer, Rect, Stage, Text } from 'react-konva'
import { api } from '../api'

interface BlockLayout {
  cx: number
  cy: number
  width: number
  height: number
  shape?: 'rect' | 'round' | 'vent' | 'lukes'
  default_cx: number
  default_cy: number
  x_min: number
  x_max: number
  y_min: number
  y_max: number
  count?: number
}

interface LayoutResponse {
  canvas_w: number
  canvas_h: number
  scale: number
  mm: { width: number; height: number; work_leaf_width: number }
  ranges: Record<string, [number, number, number, number]>
  offsets: Record<string, { dx: number; dy: number }>
  active_blocks: { key: string; label: string }[]
  leaves: Record<string, [number, number, number, number]>
  framuga_box: [number, number, number, number] | null
  framuga_glass: BlockLayout | null
  blocks: Record<string, BlockLayout>
  bumpers: Record<string, { cx: number; cy: number; width: number; height: number }>
  hinges: Record<string, [number, number, number, number][]>
  handle: { x: number; y: number; r: number } | null
  dims: {
    width?: { x0: number; x1: number; y: number; label: string }
    height?: { x: number; y0: number; y1: number; label: string }
  }
}

interface OrderDoorItem {
  item_id: number
  order_id: number
  item_number: number
  door_description: string
  order_title: string
  client_name: string
  width: number
  height: number
  params: Record<string, any>
  has_elements: boolean
  has_glazing: boolean
  has_vent: boolean
  has_framuga: boolean
}

const TEMPLATES = [
  {
    key: 'dpmo_single_glass',
    label: 'ДПМО-1 (Однопольная с окном 300×800)',
    description: 'Стандартное полотно 2100×900 мм, окно по центру',
    badge: 'Окно 300×800',
    color: 'blue',
    params: {
      door_type: 'dpmo_ei60',
      pp_class: 'dpmo_ei60',
      panels: 1,
      opening: 'outer',
      height: 2100,
      width: 900,
      glazing_type: 'single',
      glass_width: 300,
      glass_height: 800,
      glass_bottom_offset: 900,
    },
  },
  {
    key: 'dpmo_glass_and_vent',
    label: 'ДПМО-1 (Окно + Вентрешетка)',
    description: 'Полотно 2100×950 мм, окно 300×800 сверху, решетка 300×200 снизу',
    badge: 'Окно + Решетка',
    color: 'cyan',
    params: {
      door_type: 'dpmo_ei60',
      pp_class: 'dpmo_ei60',
      panels: 1,
      opening: 'outer',
      height: 2100,
      width: 950,
      glazing_type: 'single',
      glass_width: 300,
      glass_height: 800,
      glass_bottom_offset: 1000,
      vent_grille: true,
      vent_width: 300,
      vent_height: 200,
      vent_bottom_offset: 200,
    },
  },
  {
    key: 'dpmo_double_glass',
    label: 'ДПМО-2 (Двупольная с остеклением в двух створках)',
    description: 'Две створки 2100×1300 мм (рабочая 900 мм), остекление обеих створок',
    badge: 'Остекление 2 створок',
    color: 'geekblue',
    params: {
      door_type: 'dpmo_ei60',
      pp_class: 'dpmo_ei60',
      panels: 2,
      opening: 'outer',
      height: 2100,
      width: 1300,
      working_leaf_width: 900,
      glazing_type: 'single',
      glass_width: 300,
      glass_height: 800,
      glazing2_type: 'single',
      glass2_width: 200,
      glass2_height: 800,
      _g2_same: false,
    },
  },
  {
    key: 'dpmo_framuga',
    label: 'ДПМО с фрамугой (остекление + окно фрамуги)',
    description: 'Общая высота 2400 мм (дверь 2050 + фрамуга 350 со стеклом)',
    badge: 'Фрамуга',
    color: 'purple',
    params: {
      door_type: 'dpmo_ei60',
      pp_class: 'dpmo_ei60',
      panels: 1,
      opening: 'outer',
      height: 2400,
      width: 950,
      glazing_type: 'single',
      glass_width: 300,
      glass_height: 800,
      framuga: true,
      framuga_height: 350,
      framuga_glass: true,
    },
  },
]

export default function DoorSchemeEditorPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const navigate = useNavigate()
  const currentUser = (() => {
    try { return JSON.parse(localStorage.getItem('calc_dev_user') || '{}') }
    catch { return {} }
  })()
  const firePermissions = currentUser.companies?.find((company: any) => company.code === 'fire_doors')?.permissions || {}
  const canEditOffsets = !!currentUser.platform_admin || !!firePermissions['settings.edit']

  const context = searchParams.get('context') || ''
  const orderIdParam = searchParams.get('order_id')

  const doorParams: Record<string, any> = useMemo(() => {
    try {
      const p = searchParams.get('params')
      return p ? JSON.parse(p) : {}
    } catch {
      return {}
    }
  }, [searchParams])

  const [layout, setLayout] = useState<LayoutResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const offsetsRef = useRef<Record<string, { dx: number; dy: number }>>({})
  const [currentOffsets, setCurrentOffsets] = useState<Record<string, { dx: number; dy: number }>>({})

  // Список доступных дверей из заказов для выбора
  const [availableItems, setAvailableItems] = useState<OrderDoorItem[]>([])
  const [loadingItems, setLoadingItems] = useState(false)

  // Загружаем список доступных дверей из заказов
  useEffect(() => {
    const fetchAvailable = async () => {
      setLoadingItems(true)
      try {
        const { data } = await api.get('/api/door-scheme/door-items')
        setAvailableItems(data.items || [])
      } catch (err) {
        console.error('Ошибка загрузки дверей:', err)
      } finally {
        setLoadingItems(false)
      }
    }
    fetchAvailable()
  }, [])

  // Загрузка раскладки полотна
  const refresh = async (ctx = context, p = doorParams) => {
    if (!ctx) return
    setLoading(true)
    try {
      const { data } = await api.post<LayoutResponse>('/api/door-scheme/layout', {
        params: p,
        context: ctx,
      })
      setLayout(data)
      offsetsRef.current = data.offsets || {}
      setCurrentOffsets(data.offsets || {})
    } catch {
      message.error('Не удалось рассчитать раскладку схемы полотна')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (context && Object.keys(doorParams).length > 0) {
      refresh(context, doorParams)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [context, searchParams])

  const saveOffset = async (key: string, dx: number, dy: number) => {
    if (!canEditOffsets) return
    const next = { ...offsetsRef.current, [key]: { dx, dy } }
    offsetsRef.current = next
    setCurrentOffsets(next)
    try {
      await api.put('/api/door-scheme/offsets', { context, offsets: next })
      message.success(`Смещение «${key}»: ${dx >= 0 ? '+' : ''}${dx} мм по X, ${dy >= 0 ? '+' : ''}${dy} мм по Y`, 1.5)
    } catch {
      message.error('Ошибка сохранения смещения')
    }
  }

  const handleReset = async () => {
    if (!canEditOffsets) return
    await api.put('/api/door-scheme/offsets', { context, offsets: {} })
    offsetsRef.current = {}
    setCurrentOffsets({})
    message.success('Смещения сброшены к стандартным')
    refresh()
  }

  // Выбор двери из заказа
  const handleSelectOrderItem = (item: OrderDoorItem) => {
    setSearchParams({
      context: `order_item:${item.item_id}`,
      params: JSON.stringify(item.params),
      order_id: String(item.order_id),
    })
  }

  // Выбор типового шаблона
  const handleSelectTemplate = (tpl: typeof TEMPLATES[0]) => {
    setSearchParams({
      context: `template:${tpl.key}`,
      params: JSON.stringify(tpl.params),
    })
  }

  // Загрузка последнего расчета из калькулятора
  const handleLoadFromCalculator = () => {
    try {
      const saved = localStorage.getItem('calc_last_params')
      if (saved) {
        const p = JSON.parse(saved)
        setSearchParams({
          context: 'calc_preview',
          params: JSON.stringify(p),
        })
        return
      }
    } catch {
      // fallback
    }
    message.info('В калькуляторе пока нет сохранённого расчета, открываем типовую дверь с остеклением')
    handleSelectTemplate(TEMPLATES[0])
  }

  // Если context не передан — отображаем удобный интерфейс выбора двери
  if (!context || Object.keys(doorParams).length === 0) {
    return (
      <div style={{ padding: '24px 32px', maxWidth: 1200, margin: '0 auto', overflowY: 'auto', height: '100%' }}>
        <div style={{ marginBottom: 20 }}>
          <Typography.Title level={3} style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 10 }}>
            <PictureOutlined style={{ color: '#2563eb' }} />
            Интерактивный редактор схемы полотна
          </Typography.Title>
          <Typography.Text type="secondary" style={{ fontSize: 14 }}>
            Визуальная настройка положения остекления, вентрешеток и фрамуг на полотне двери перетаскиванием мышью
          </Typography.Text>
        </div>

        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 24 }}
          message="Выберите дверь для редактирования"
          description="Вы можете открыть любую позицию из существующих заказов, использовать текущий расчет из калькулятора или выбрать готовую типовую конфигурацию двери с остеклением."
        />

        {/* Быстрые действия */}
        <div className="door-scheme-quick-actions" style={{ marginBottom: 24 }}>
            <Button
              type="primary"
              icon={<FireOutlined />}
              onClick={handleLoadFromCalculator}
              style={{ background: '#f97316', borderColor: '#f97316' }}
            >
              Загрузить текущий расчет из калькулятора
            </Button>
            <Button icon={<ShoppingOutlined />} onClick={() => navigate('/orders')}>
              Перейти к списку заказов
            </Button>
        </div>

        {/* Секция 1: Двери из заказов */}
        <Card
          title={
            <Space>
              <ShoppingOutlined style={{ color: '#2563eb' }} />
              <span>Позиции дверей из ваших заказов</span>
              <Tag color="blue">{availableItems.length} поз.</Tag>
            </Space>
          }
          style={{ marginBottom: 24 }}
          size="small"
        >
          {loadingItems ? (
            <div style={{ textAlign: 'center', padding: 30 }}>
              <Spin tip="Загрузка позиций..." />
            </div>
          ) : availableItems.length === 0 ? (
            <Empty description="В заказах пока нет созданных дверей. Вы можете создать заказ или выбрать типовую конфигурацию ниже." />
          ) : (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))', gap: 12 }}>
              {availableItems.map((it) => (
                <Card
                  key={it.item_id}
                  hoverable
                  size="small"
                  style={{
                    borderRadius: 6,
                    border: it.has_elements ? '1px solid #bfdbfe' : '1px solid #e2e8f0',
                    background: it.has_elements ? '#f8fafc' : '#ffffff',
                  }}
                  onClick={() => handleSelectOrderItem(it)}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                    <div>
                      <Typography.Text strong style={{ fontSize: 14 }}>
                        {it.door_description}
                      </Typography.Text>
                      <div style={{ fontSize: 12, color: '#64748b', marginTop: 2 }}>
                        {it.order_title} {it.client_name ? `· ${it.client_name}` : ''}
                      </div>
                    </div>
                    <Button type="primary" size="small" ghost>
                      Редактировать →
                    </Button>
                  </div>

                  <div style={{ marginTop: 8, display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    <Tag color="default">{it.width}×{it.height} мм</Tag>
                    {it.has_glazing && <Tag color="blue">🪟 Остекление</Tag>}
                    {it.has_vent && <Tag color="cyan">💨 Вентрешетка</Tag>}
                    {it.has_framuga && <Tag color="purple">🚪 Фрамуга</Tag>}
                    {!it.has_elements && <Tag color="default">Глухая дверь</Tag>}
                  </div>
                </Card>
              ))}
            </div>
          )}
        </Card>

        {/* Секция 2: Готовые типовые конфигурации */}
        <Card
          title={
            <Space>
              <AppstoreOutlined style={{ color: '#16a34a' }} />
              <span>Типовые конфигурации дверей (готовые шаблоны)</span>
            </Space>
          }
          size="small"
        >
          <Row gutter={[16, 16]}>
            {TEMPLATES.map((tpl) => (
              <Col span={12} key={tpl.key}>
                <Card
                  hoverable
                  style={{ height: '100%', borderColor: '#cbd5e1' }}
                  onClick={() => handleSelectTemplate(tpl)}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                    <Typography.Text strong style={{ fontSize: 14 }}>
                      {tpl.label}
                    </Typography.Text>
                    <Tag color={tpl.color}>{tpl.badge}</Tag>
                  </div>
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    {tpl.description}
                  </Typography.Text>
                  <div style={{ marginTop: 12, textAlign: 'right' }}>
                    <Button size="small" type="link">
                      Открыть макет и подвигать блоки →
                    </Button>
                  </div>
                </Card>
              </Col>
            ))}
          </Row>
        </Card>
      </div>
    )
  }

  // Если context передан, но layout ещё грузится
  if (loading || !layout) {
    return (
      <div style={{ height: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center' }}>
        <Spin size="large" />
        <div style={{ marginTop: 16, color: '#64748b' }}>Загрузка схемы полотна двери...</div>
      </div>
    )
  }

  const scale = layout.scale

  const draggableEntries: { key: string; label: string; block: BlockLayout }[] = []
  for (const ab of layout.active_blocks) {
    const block = ab.key === 'framuga' ? layout.framuga_glass : layout.blocks[ab.key]
    if (block) draggableEntries.push({ key: ab.key, label: ab.label, block })
  }

  const currentTitle = context.startsWith('template:')
    ? (TEMPLATES.find((t) => `template:${t.key}` === context)?.label || 'Типовой шаблон')
    : context === 'calc_preview'
    ? 'Расчет из калькулятора'
    : (availableItems.find((it) => `order_item:${it.item_id}` === context)?.door_description || `Позиция (${context})`)

  return (
    <div style={{ height: '100vh', display: 'flex', flexDirection: 'column', background: '#f1f5f9' }}>
      {/* Верхний тулбар */}
      <div
        style={{
          padding: '8px 20px',
          background: '#ffffff',
          borderBottom: '1px solid #e2e8f0',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexShrink: 0,
        }}
      >
        <Space size={14} align="center">
          <Button
            icon={<ArrowLeftOutlined />}
            onClick={() => {
              if (orderIdParam) navigate('/orders')
              else setSearchParams({})
            }}
          >
            {orderIdParam ? 'К заказу' : 'Выбрать другую дверь'}
          </Button>

          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <Typography.Title level={5} style={{ margin: 0 }}>
                {currentTitle}
              </Typography.Title>
              <Tag color="blue">{layout.mm.width}×{layout.mm.height} мм</Tag>
              {layout.mm.work_leaf_width > 0 && (
                <Tag color="cyan">раб. створка {layout.mm.work_leaf_width} мм</Tag>
              )}
            </div>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {canEditOffsets
                ? 'Перетаскивайте блоки мышью. Коррекции автоматически сохраняются для наряда и паспорта.'
                : 'Режим просмотра. Для перемещения элементов запросите право «Настройки: редактирование». '}
            </Typography.Text>
          </div>
        </Space>

        <Space size={10}>
          {/* Быстрое переключение двери */}
          <Select
            placeholder="Сменить дверь..."
            style={{ width: 260 }}
            value={context}
            onChange={(val) => {
              if (val.startsWith('template:')) {
                const t = TEMPLATES.find((x) => `template:${x.key}` === val)
                if (t) handleSelectTemplate(t)
              } else if (val.startsWith('order_item:')) {
                const it = availableItems.find((x) => `order_item:${x.item_id}` === val)
                if (it) handleSelectOrderItem(it)
              }
            }}
            options={[
              {
                label: 'Двери из заказов',
                options: availableItems.map((it) => ({
                  value: `order_item:${it.item_id}`,
                  label: `${it.door_description} (${it.width}×${it.height})`,
                })),
              },
              {
                label: 'Типовые шаблоны',
                options: TEMPLATES.map((t) => ({
                  value: `template:${t.key}`,
                  label: t.label,
                })),
              },
            ]}
          />

          {canEditOffsets && <Tooltip title="Сбросить все смещения в стандартное заводское положение">
            <Button icon={<ReloadOutlined />} onClick={handleReset}>
              Сбросить
            </Button>
          </Tooltip>}
        </Space>
      </div>

      {/* Информационная плашка смещений */}
      <div style={{ padding: '8px 20px', background: '#fafafa', borderBottom: '1px solid #e2e8f0', display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: 12 }}>
        <Space size={12}>
          <span style={{ color: '#64748b' }}>Подвижные элементы:</span>
          {draggableEntries.length === 0 ? (
            <span style={{ color: '#94a3b8' }}>Нет перемещаемых элементов (глухая дверь)</span>
          ) : (
            draggableEntries.map((e) => {
              const off = currentOffsets[e.key] || { dx: 0, dy: 0 }
              return (
                <Tag key={e.key} color={off.dx !== 0 || off.dy !== 0 ? 'orange' : 'default'}>
                  {e.label}: dx {off.dx > 0 ? `+${off.dx}` : off.dx} мм, dy {off.dy > 0 ? `+${off.dy}` : off.dy} мм
                </Tag>
              )
            })
          )}
        </Space>

        <span style={{ color: '#94a3b8', fontSize: 11 }}>
          Масштаб: {(scale).toFixed(2)} px/мм
        </span>
      </div>

      {/* Холст схемы двери (Konva) */}
      <div style={{ flex: 1, overflow: 'auto', display: 'flex', justifyContent: 'center', alignItems: 'center', padding: 24 }}>
        <div style={{ boxShadow: '0 4px 16px rgba(0,0,0,0.08)', borderRadius: 4, overflow: 'hidden', background: '#fff' }}>
          <Stage
            width={layout.canvas_w}
            height={layout.canvas_h}
            style={{ background: '#fff' }}
          >
            <Layer>
              {/* Створки двери */}
              {Object.entries(layout.leaves).map(([key, box]) => (
                <Rect
                  key={key}
                  x={box[0]}
                  y={box[1]}
                  width={box[2] - box[0]}
                  height={box[3] - box[1]}
                  stroke="#3c3c3c"
                  strokeWidth={2}
                  fill="#fafafa"
                />
              ))}

              {/* Фрамуга */}
              {layout.framuga_box && (
                <Rect
                  x={layout.framuga_box[0]}
                  y={layout.framuga_box[1]}
                  width={layout.framuga_box[2] - layout.framuga_box[0]}
                  height={layout.framuga_box[3] - layout.framuga_box[1]}
                  stroke="#3c3c3c"
                  strokeWidth={2}
                  fill="#f4f4f5"
                />
              )}

              {/* Отбойники */}
              {Object.entries(layout.bumpers).map(([key, b]) => (
                <Rect
                  key={key}
                  x={b.cx - b.width / 2}
                  y={b.cy - b.height / 2}
                  width={b.width}
                  height={b.height}
                  fill="#e1dacd"
                  stroke="#3c3c3c"
                />
              ))}

              {/* Петли */}
              {Object.entries(layout.hinges).map(([leafKey, rects]) =>
                rects.map((r, i) => (
                  <Rect
                    key={`${leafKey}-${i}`}
                    x={r[0]}
                    y={r[1]}
                    width={r[2] - r[0]}
                    height={r[3] - r[1]}
                    fill="#b4b4b4"
                    stroke="#3c3c3c"
                  />
                )),
              )}

              {/* Ручка / замок */}
              {layout.handle && (
                <Circle
                  x={layout.handle.x}
                  y={layout.handle.y}
                  radius={layout.handle.r + 2}
                  stroke="#3c3c3c"
                  strokeWidth={2}
                  fill="#cbd5e1"
                />
              )}

              {/* Перетаскиваемые элементы (остекление, вентрешетка, фрамуга) */}
              {draggableEntries.map(({ key, label, block }) => {
                const dragBoundFunc = (pos: { x: number; y: number }) => ({
                  x: Math.max(block.x_min, Math.min(block.x_max, pos.x)),
                  y: Math.max(block.y_min, Math.min(block.y_max, pos.y)),
                })
                const onDragEnd = (e: Konva.KonvaEventObject<DragEvent>) => {
                  const pos = e.target.position()
                  const dx = Math.round((pos.x - block.default_cx) / scale)
                  const dy = Math.round((pos.y - block.default_cy) / scale)
                  saveOffset(key, dx, dy)
                }
                return (
                  <Group
                    key={key}
                    x={block.cx}
                    y={block.cy}
                    draggable={canEditOffsets}
                    dragBoundFunc={dragBoundFunc}
                    onDragEnd={onDragEnd}
                  >
                    {block.shape === 'round' ? (
                      <Ellipse
                        radiusX={block.width / 2}
                        radiusY={block.height / 2}
                        fill="#d6e2e8"
                        stroke="#2563eb"
                        strokeWidth={2}
                      />
                    ) : (
                      <Rect
                        x={-block.width / 2}
                        y={-block.height / 2}
                        width={block.width}
                        height={block.height}
                        fill="#d6e2e8"
                        stroke="#2563eb"
                        strokeWidth={2}
                      />
                    )}
                    <Text
                      text={`✥ ${label}`}
                      x={-block.width / 2 - 20}
                      y={-block.height / 2 - 18}
                      width={block.width + 40}
                      align="center"
                      fontSize={11}
                      fill="#1e40af"
                    />
                  </Group>
                )
              })}

              {/* Размеры полотна */}
              {layout.dims.width && (
                <Text
                  text={layout.dims.width.label}
                  x={layout.dims.width.x0}
                  y={layout.dims.width.y + 8}
                  width={layout.dims.width.x1 - layout.dims.width.x0}
                  align="center"
                  fontSize={13}
                  fill="#963c2d"
                />
              )}
            </Layer>
          </Stage>
        </div>
      </div>
    </div>
  )
}
