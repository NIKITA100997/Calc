import { useState, useEffect, useMemo } from 'react'
import {
  Modal,
  Button,
  Tag,
  Space,
  Row,
  Col,
  Card,
  Descriptions,
  message,
} from 'antd'
import {
  FileExcelOutlined,
  PrinterOutlined,
  TagOutlined,
  ArrowLeftOutlined,
  ArrowRightOutlined,
  BuildOutlined,
  BgColorsOutlined,
  AppstoreOutlined,
  SafetyCertificateOutlined,
} from '@ant-design/icons'
import DoorBlueprint, { RAL_HEX_MAP } from './DoorBlueprint'
import { api, getPasportDictionaries } from '../api'
import GlazingPositionDialog, { hasGlazing, type GlassPositionSettings } from './GlazingPositionDialog'

export interface NaryadOrderItem {
  id: number
  order_id: number
  item_number: number
  door_description: string
  client_marking?: string
  width: number
  height: number
  panels: number
  quantity: number
  unit_price?: number
  total_price?: number
  params?: Record<string, any>
}

export interface NaryadOrder {
  id: number
  title?: string
  stage?: string
  client_name?: string
  contractor?: string
  invoice_num?: string
  contract_num?: string
  launch_date?: string
  ready_date?: string
  ship_date?: string
  starting_shield_num?: number
  items?: NaryadOrderItem[]
  total_doors?: number
}

interface Props {
  open: boolean
  onClose: () => void
  order: NaryadOrder | null
  initialItemId?: number
  initialItemIndex?: number
  onOpenLabelModal?: (orderId: number, item: NaryadOrderItem) => void
  canExportDocuments?: boolean
}

const STAGE_TITLES: Record<string, { label: string; color: string }> = {
  new: { label: 'Черновик', color: 'default' },
  kp_sent: { label: 'КП сформировано', color: 'processing' },
  approved: { label: 'Согласован (в очереди)', color: 'orange' },
  in_production: { label: 'В производстве (цех)', color: 'blue' },
  ready: { label: 'Готов к отгрузке', color: 'green' },
  shipped: { label: 'Отгружен', color: 'success' },
  cancelled: { label: 'Отменён', color: 'error' },
}

export default function InteractiveNaryadModal({
  open,
  onClose,
  order,
  initialItemId,
  initialItemIndex = 0,
  onOpenLabelModal,
  canExportDocuments = true,
}: Props) {
  const [items, setItems] = useState<NaryadOrderItem[]>([])
  const [selectedIndex, setSelectedIndex] = useState<number>(0)
  const [downloading, setDownloading] = useState(false)
  const [glazingDialogOpen, setGlazingDialogOpen] = useState(false)
  const [glazingLabels, setGlazingLabels] = useState<Record<string, string>>({})
  // Значения наряда для текущей позиции. Считает backend тем же кодом, что и
  // бумажный наряд (naryad_generator.get_auto_params), поэтому карточка и наряд
  // не расходятся: фурнитура — справочными названиями, петли — по формуле.
  const [naryadValues, setNaryadValues] = useState<any>(null)

  // Подписи остекления — из единого справочника калькулятора (backend)
  useEffect(() => {
    if (!open) return
    let cancelled = false
    getPasportDictionaries()
      .then((d) => { if (!cancelled) setGlazingLabels(d.glazing_labels || {}) })
      .catch(() => {})
    return () => { cancelled = true }
  }, [open])

  // Инициализация позиций
  useEffect(() => {
    if (!order) return
    const orderItems = order.items || []
    setItems(orderItems)

    if (initialItemId) {
      const idx = orderItems.findIndex((it) => it.id === initialItemId)
      setSelectedIndex(idx >= 0 ? idx : 0)
    } else if (initialItemIndex >= 0 && initialItemIndex < orderItems.length) {
      setSelectedIndex(initialItemIndex)
    } else {
      setSelectedIndex(0)
    }
  }, [order, initialItemId, initialItemIndex, open])

  // Текущая позиция
  const currentItem: NaryadOrderItem | undefined = items[selectedIndex]
  const p = currentItem?.params || {}

  // Значения наряда для текущей позиции — те же, что попадают в бумажный наряд.
  useEffect(() => {
    const params = currentItem?.params
    if (!params || !Object.keys(params).length) {
      setNaryadValues(null)
      return
    }
    let cancelled = false
    api.post('/api/naryad/values', { params })
      .then((d) => { if (!cancelled) setNaryadValues(d.data) })
      .catch(() => { if (!cancelled) setNaryadValues(null) })
    return () => { cancelled = true }
  }, [currentItem?.id])

  // Расчёт серийных номеров шильд для каждой позиции
  const shieldRanges = useMemo(() => {
    if (!order?.starting_shield_num || !items.length) return []
    let currentStart = Number(order.starting_shield_num)
    return items.map((it) => {
      const qty = Math.max(1, Number(it.quantity || 1))
      const range = {
        from: currentStart,
        to: currentStart + qty - 1,
        qty,
      }
      currentStart += qty
      return range
    })
  }, [order?.starting_shield_num, items])

  const currentShield = shieldRanges[selectedIndex]

  // Скачивание наряда
  const handleDownloadNaryad = async () => {
    if (!canExportDocuments || !order || !currentItem) return
    if (items.some((item) => hasGlazing(item.params || {}))) {
      setGlazingDialogOpen(true)
      return
    }
    await downloadNaryadZip({})
  }

  const downloadNaryadZip = async (settingsById: Record<string, GlassPositionSettings>) => {
    if (!canExportDocuments || !order || !currentItem) return
    try {
      setDownloading(true)
      const glazed = items.filter((item) => hasGlazing(item.params || {}))
      const res = glazed.length
        ? await api.post(`/api/orders/${order.id}/naryads-zip`, { settings_by_item_id: settingsById }, { responseType: 'blob' })
        : await api.get(`/api/orders/${order.id}/naryads-zip`, { responseType: 'blob' })
      const blob = new Blob([res.data], { type: 'application/zip' })
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `naryad_order_${order.id}.zip`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      window.URL.revokeObjectURL(url)
      message.success(`Наряды заказа #${order.id} успешно скачаны`)
    } catch (e: any) {
      message.error('Ошибка скачивания наряда')
    } finally {
      setDownloading(false)
    }
  }

  const confirmGlazingPositions = async (settingsById: Record<string, GlassPositionSettings>) => {
    setGlazingDialogOpen(false)
    await downloadNaryadZip(settingsById)
  }

  // Печать карточки
  const handlePrint = () => {
    window.print()
  }

  if (!order || !currentItem) {
    return null
  }

  // Значения из backend — тот же расчёт, что и в бумажном наряде
  const nv = naryadValues
  const nvHardware = nv?.hardware || {}
  const nvHinges = nv?.hinges || {}
  const nvRivets = nv?.rivets || {}
  const nvGlass = nv?.glass || {}
  const nvNalichnik = nv?.nalichnik || {}
  const nvAntisjem = nv?.antisjem || {}
  const nvMinplita = nv?.minplita || {}
  const nvSeals = nv?.seals || {}

  const isFramuga = p.pp_class === 'framuga' || p.door_type === 'framuga' || String(p.pp_variant || '').startsWith('framuga_')
  // Технические изделия (ДТМ/ЛТМ): не противопожарные — сертификаты и ТУ на них не распространяются
  const isTechDoor = ['tech_insulated', 'tech_single', 'tech_double', 'dtm', 'dtm_single', 'ltm'].some(
    (t) => t === p.door_type || t === p.pp_class,
  )
  const glazingLabel = glazingLabels[String(p.glazing_type || '')] || ''
  const hasInsulation = p.door_type !== 'tech_single' && p.base_items?.uteplitel !== false
  const isDouble = !isFramuga && (currentItem.panels || 1) === 2
  const drawingHasGlass = isFramuga
    ? p.pp_variant === 'framuga_glazed' || (!p.pp_variant && (p.framuga_type === 'with_glass' || !!(p.glazing_type && p.glazing_type !== 'none')))
    : !!(p.has_glazing || (p.glazing_type && p.glazing_type !== 'none'))
  // Строка «Стеклопакет» в карточке: размер печатается только при реальном остеклении.
  // У глухих дверей в параметрах остаются размеры по умолчанию (300×500), поэтому
  // само наличие размеров признаком остекления не является.
  const hasGlassForCard = isFramuga
    ? !!(p.has_glazing || (p.glass_width && p.glass_height))
    : !!(p.has_glazing || (p.glazing_type && p.glazing_type !== 'none'))
  const ralCode = String(p.color_ral || '7035').replace(/[^\d]/g, '')
  const hexColor = RAL_HEX_MAP[ralCode] || '#94a3b8'
  const stageInfo = STAGE_TITLES[order.stage || ''] || { label: order.stage || 'В работе', color: 'default' }

  // Технологические размеры
  const h = currentItem.height || 2100
  const w = currentItem.width || 900
  const leafW = w - 60
  const leafH = h - 50
  const workLeafW = isDouble ? (p.working_leaf_width || Math.round(w * 0.6)) : leafW
  const secLeafW = isDouble ? (leafW - workLeafW) : 0

  return (
    <>
    <Modal
      open={open}
      onCancel={onClose}
      width={1180}
      style={{ top: 20 }}
      footer={null}
      destroyOnClose
      title={null}
    >
      <div className="interactive-naryad-container" style={{ padding: '4px 0' }}>
        {/* ВЕРХНЯЯ ШАПКА: Заказ и Контекст объекта */}
        <div style={{
          background: '#f8fafc',
          color: '#0f172a',
          padding: '16px 20px',
          borderRadius: 10,
          marginBottom: 16,
          border: '1.5px solid #e2e8f0',
        }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                <span style={{ fontSize: 22, fontWeight: 900, color: '#1d4ed8' }}>
                  НАРЯД В ЦЕХ #{order.id}
                </span>
                <span style={{ fontSize: 18, fontWeight: 700, color: '#0f172a' }}>
                  «{order.title || 'Без названия'}»
                </span>
                <Tag color={stageInfo.color} style={{ fontSize: 13, fontWeight: 700, padding: '2px 10px' }}>
                  {stageInfo.label}
                </Tag>
              </div>
              <div style={{ fontSize: 13, color: '#64748b', marginTop: 4, display: 'flex', gap: 14, flexWrap: 'wrap' }}>
                <span>Заказчик: <b style={{ color: '#0f172a' }}>{order.client_name || order.contractor || 'Частный заказчик'}</b></span>
                {order.invoice_num && <span>Счёт: <b style={{ color: '#0f172a' }}>№ {order.invoice_num}</b></span>}
                {order.contract_num && <span>Договор: <b style={{ color: '#0f172a' }}>№ {order.contract_num}</b></span>}
              </div>
            </div>

            {/* Даты производства */}
            <div style={{ display: 'flex', gap: 16, background: '#ffffff', padding: '8px 14px', borderRadius: 8, border: '1px solid #cbd5e1' }}>
              <div>
                <div style={{ fontSize: 11, color: '#64748b' }}>Запуск</div>
                <div style={{ fontSize: 13, fontWeight: 700, color: '#0f172a' }}>{order.launch_date || '—'}</div>
              </div>
              <div style={{ borderLeft: '1px solid #e2e8f0', paddingLeft: 14 }}>
                <div style={{ fontSize: 11, color: '#2563eb' }}>Готовность (цех)</div>
                <div style={{ fontSize: 14, fontWeight: 800, color: '#1d4ed8' }}>{order.ready_date || '—'}</div>
              </div>
              <div style={{ borderLeft: '1px solid #e2e8f0', paddingLeft: 14 }}>
                <div style={{ fontSize: 11, color: '#64748b' }}>Отгрузка</div>
                <div style={{ fontSize: 13, fontWeight: 700, color: '#16a34a' }}>{order.ship_date || '—'}</div>
              </div>
            </div>
          </div>

          {/* НАВИГАЦИЯ ПО ПОЗИЦИЯМ ЗАКАЗА */}
          {items.length > 1 && (
            <div style={{ marginTop: 14, paddingTop: 12, borderTop: '1px solid #e2e8f0', display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                <span style={{ fontSize: 12, color: '#64748b', marginRight: 4 }}>Позиции заказа:</span>
                {items.map((it, idx) => {
                  const isSelected = idx === selectedIndex
                  return (
                    <Button
                      key={it.id}
                      size="small"
                      type={isSelected ? 'primary' : 'default'}
                      onClick={() => setSelectedIndex(idx)}
                      style={{
                        borderRadius: 6,
                        fontWeight: isSelected ? 700 : 500,
                        background: isSelected ? '#2563eb' : '#ffffff',
                        borderColor: isSelected ? '#2563eb' : '#cbd5e1',
                        color: isSelected ? '#ffffff' : '#334155',
                      }}
                    >
                      Поз. #{it.item_number} ({it.quantity} шт)
                    </Button>
                  )
                })}
              </div>

              <Space size={6}>
                <Button
                  size="small"
                  icon={<ArrowLeftOutlined />}
                  disabled={selectedIndex === 0}
                  onClick={() => setSelectedIndex((prev) => Math.max(0, prev - 1))}
                  style={{ background: '#ffffff', borderColor: '#cbd5e1', color: '#334155' }}
                >
                  Пред.
                </Button>
                <span style={{ fontSize: 12, color: '#64748b', padding: '0 4px' }}>
                  {selectedIndex + 1} из {items.length}
                </span>
                <Button
                  size="small"
                  icon={<ArrowRightOutlined />}
                  disabled={selectedIndex === items.length - 1}
                  onClick={() => setSelectedIndex((prev) => Math.min(items.length - 1, prev + 1))}
                  style={{ background: '#ffffff', borderColor: '#cbd5e1', color: '#334155' }}
                >
                  След.
                </Button>
              </Space>
            </div>
          )}
        </div>

        {/* ТЕЛО НАРЯДА: 2 КОЛОНКИ (СЛЕВА ЧЕРТЕЖ И ШИЛЬДЫ, СПРАВА ТЕХКАРТА ПО УЧАСТКАМ) */}
        <Row gutter={[16, 16]}>
          {/* ЛЕВАЯ КОЛОНКА: ЧЕРТЕЖ, ШИЛЬДЫ, МАРКИРОВКА */}
          <Col xs={24} lg={9}>
            {/* Карточка эскиза */}
            <Card
              bordered
              style={{
                borderRadius: 10,
                borderColor: '#e2e8f0',
                background: '#ffffff',
                boxShadow: '0 1px 3px rgba(0,0,0,0.05)',
              }}
              styles={{ body: { padding: 14 } }}
            >
              <DoorBlueprint
                width={currentItem.width}
                height={currentItem.height}
                panels={currentItem.panels}
                workingLeafWidth={p.working_leaf_width}
                opening={p.opening}
                openingSide={p.opening_side}
                colorRal={p.color_ral}
                hasGlazing={drawingHasGlass}
                glazingType={p.glazing_type}
                glassWidth={p.glass_width}
                glassHeight={p.glass_height}
                extraHinges={p.extra_hinges}
                ventGrilles={isFramuga && (p.pp_variant === 'framuga_vent' || p.framuga_type === 'with_vent') ? 1 : p.vent_grilles}
                ventWidth={p.vent_width_mm ?? p.vent_width}
                ventHeight={p.vent_height_mm ?? p.vent_height}
                ventPosBottom={p.vent_pos_bottom}
                ventAnchor={p.vent_anchor}
                bumper={p.bumper}
                isFramuga={isFramuga}
                framugaType={p.framuga_type}
                framugaHeight={p.framuga_height_mm ?? p.framuga_height}
                framugaGlassWidth={p.framuga_glass_width_mm}
                framugaGlassHeight={p.framuga_glass_height_mm}
                withNalichnik={p.with_nalichnik}
                hasNizhnik={p.has_nizhnik}
                showSectionSelector={false}
                displayScale={1.75}
              />

              {/* Крупные бейджи: Количество и Серийные шильды */}
              <div style={{ marginTop: 12, display: 'flex', flexDirection: 'column', gap: 8 }}>
                <div style={{
                  background: '#f0fdf4',
                  border: '1.5px solid #86efac',
                  borderRadius: 8,
                  padding: '10px 14px',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                }}>
                  <div>
                    <div style={{ fontSize: 11, fontWeight: 700, color: '#166534', textTransform: 'uppercase' }}>
                      Партия позиции
                    </div>
                    <div style={{ fontSize: 24, fontWeight: 900, color: '#15803d' }}>
                      {currentItem.quantity} шт.
                    </div>
                  </div>
                  <Tag color="success" style={{ fontSize: 13, fontWeight: 700, padding: '4px 10px', margin: 0 }}>
                    {isDouble ? '2-польная' : (isFramuga ? 'Фрамуга' : '1-польная')}
                  </Tag>
                </div>

                {/* Серийные номера шильд */}
                <div style={{
                  background: '#fefce8',
                  border: '1.5px solid #fde047',
                  borderRadius: 8,
                  padding: '10px 14px',
                }}>
                  <div style={{ fontSize: 11, fontWeight: 700, color: '#854d0e', textTransform: 'uppercase', display: 'flex', alignItems: 'center', gap: 6 }}>
                    <TagOutlined style={{ color: '#d97706' }} /> Серийные номера шильд (ОТК)
                  </div>
                  <div style={{ fontSize: 18, fontWeight: 900, color: '#b45309', marginTop: 3 }}>
                    {currentShield ? (
                      currentShield.qty === 1 ? (
                        `№ ${currentShield.from}`
                      ) : (
                        `№ ${currentShield.from} — № ${currentShield.to}`
                      )
                    ) : (
                      <span style={{ fontSize: 13, color: '#a16207', fontWeight: 500 }}>
                        {order.starting_shield_num ? `Начиная с № ${order.starting_shield_num}` : 'Не задан стартовый номер шильды'}
                      </span>
                    )}
                  </div>
                </div>

                {/* Маркировка клиента */}
                {currentItem.client_marking && (
                  <div style={{
                    background: '#eff6ff',
                    border: '1.5px solid #bfdbfe',
                    borderRadius: 8,
                    padding: '8px 12px',
                  }}>
                    <div style={{ fontSize: 11, fontWeight: 700, color: '#1e40af' }}>
                      🏷️ Маркировка заказчика на объекте:
                    </div>
                    <div style={{ fontSize: 14, fontWeight: 800, color: '#1d4ed8', marginTop: 2 }}>
                      {currentItem.client_marking}
                    </div>
                  </div>
                )}
              </div>
            </Card>
          </Col>

          {/* ПРАВАЯ КОЛОНКА: ТЕХНОЛОГИЧЕСКАЯ КАРТА ПО УЧАСТКАМ */}
          <Col xs={24} lg={15}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              {/* 1. УЧАСТОК МЕТАЛЛА И ГИБКИ */}
              <Card
                size="small"
                title={
                  <span style={{ display: 'flex', alignItems: 'center', gap: 8, color: '#1e293b' }}>
                    <BuildOutlined style={{ color: '#2563eb' }} />
                    <b>1. Участок металлообработки, лазера и гибки</b>
                  </span>
                }
                style={{ borderRadius: 8, borderColor: '#cbd5e1' }}
              >
                <Descriptions size="small" bordered column={{ xs: 1, sm: 2, md: 3 }}>
                  <Descriptions.Item label="Проём (габарит рамы)">
                    <b style={{ fontSize: 15, color: '#0f172a' }}>{currentItem.width} × {currentItem.height} мм</b>
                  </Descriptions.Item>
                  {!isFramuga && <Descriptions.Item label="Рабочая створка">
                    <b style={{ color: '#2563eb' }}>{workLeafW} × {leafH} мм</b>
                  </Descriptions.Item>}
                  {!isFramuga && <Descriptions.Item label="Вторая створка">
                    {isDouble ? <b>{secLeafW} × {leafH} мм</b> : <span style={{ color: '#94a3b8' }}>—</span>}
                  </Descriptions.Item>}
                  <Descriptions.Item label="Металл короба">
                    <b>{nv?.metal?.box ?? (p.box_metal_thickness || '1.2')} мм</b> (гнутый профиль)
                  </Descriptions.Item>
                  <Descriptions.Item label="Металл полотна">
                    <b>{nv?.metal?.leaf ?? (p.leaf_metal_thickness || '1.2')} мм</b> (х/к сталь)
                  </Descriptions.Item>
                  {!isFramuga && <Descriptions.Item label="Открывание">
                    <Tag color="blue">{p.opening_side === 'right' ? 'Правое' : 'Левое'}</Tag>
                    <Tag>{p.opening === 'inner' ? 'Внутрь' : 'Наружу'}</Tag>
                  </Descriptions.Item>}
                  <Descriptions.Item label="Наличник">
                    {nvNalichnik.type
                      ? `${nvNalichnik.type}${nvNalichnik.widths?.[0] ? ` — ${nvNalichnik.widths.join('/')} мм` : ''}`
                      : (p.with_nalichnik !== false ? 'С наличником' : 'Без наличника (в проём)')}
                  </Descriptions.Item>
                  {!isFramuga && <Descriptions.Item label="Порог">
                    {nv?.threshold || (p.has_nizhnik ? 'Стандартный профильный' : (p.drop_threshold ? 'Выпадающий порог' : 'Без порога'))}
                  </Descriptions.Item>}
                  <Descriptions.Item label="Анкерные отверстия">
                    {nv?.anchors
                      ? `${nv.anchors.text}${nv.anchors.zaglushki_qty ? ` (заглушки ${nv.anchors.zaglushki_qty} шт)` : ''}`
                      : (p.anchor_caps || '—')}
                  </Descriptions.Item>
                </Descriptions>
              </Card>

              {/* 2. УЧАСТОК ПОЛИМЕРНО-ПОРОШКОВОЙ ОКРАСКИ */}
              <Card
                size="small"
                title={
                  <span style={{ display: 'flex', alignItems: 'center', gap: 8, color: '#1e293b' }}>
                    <BgColorsOutlined style={{ color: '#d97706' }} />
                    <b>2. Участок полимерно-порошковой окраски</b>
                  </span>
                }
                style={{ borderRadius: 8, borderColor: '#cbd5e1' }}
              >
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 12 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                    <div style={{
                      width: 44,
                      height: 44,
                      borderRadius: 8,
                      background: hexColor,
                      border: '2px solid #334155',
                      boxShadow: '0 2px 4px rgba(0,0,0,0.1)',
                    }} />
                    <div>
                      <div style={{ fontSize: 16, fontWeight: 800, color: '#0f172a' }}>
                        RAL {p.color_ral || '7035'}
                      </div>
                      <div style={{ fontSize: 12, color: '#64748b' }}>
                        Тип: {p.paint_type || 'Шагрень матовая (стойкая полимерка)'}
                      </div>
                    </div>
                  </div>

                  <Descriptions size="small" bordered column={2} style={{ flex: 1, minWidth: 260 }}>
                    <Descriptions.Item label="Коробка">В цвет полотна (RAL {p.color_ral || '7035'})</Descriptions.Item>
                  </Descriptions>
                </div>
              </Card>

              {/* 3. УЧАСТОК ОСТЕКЛЕНИЯ И ИЗОЛЯЦИИ */}
              <Card
                size="small"
                title={
                  <span style={{ display: 'flex', alignItems: 'center', gap: 8, color: '#1e293b' }}>
                    <AppstoreOutlined style={{ color: '#0284c7' }} />
                    <b>3. Остекление, вентиляция и {isTechDoor ? 'изоляция' : 'противопожарная изоляция'}</b>
                  </span>
                }
                style={{ borderRadius: 8, borderColor: '#cbd5e1' }}
              >
                <Descriptions size="small" bordered column={{ xs: 1, sm: 2 }}>
                  <Descriptions.Item label="Стеклопакет">
                    {hasGlassForCard ? (
                      <Tag color="cyan" style={{ fontSize: 13, fontWeight: 700, padding: '2px 8px' }}>
                        🪟 {nvGlass.order_width || p.glass_width || 300} × {nvGlass.order_height || p.glass_height || 500} мм
                        {nvGlass.formula ? ` · ${nvGlass.formula}` : (glazingLabel ? ` (${glazingLabel})` : '')}
                      </Tag>
                    ) : (
                      <span style={{ color: '#64748b' }}>Глухое полотно (без остекления)</span>
                    )}
                  </Descriptions.Item>
                  <Descriptions.Item label="Вентрешётка">
                    {p.vent_grilles > 0 ? (
                      <Tag color="geekblue" style={{ fontSize: 12, fontWeight: 700 }}>
                        🌬 {p.vent_width || 300} × {p.vent_height || 150} мм (от низа {p.vent_pos_bottom || 150} мм)
                      </Tag>
                    ) : (
                      <span style={{ color: '#64748b' }}>Без вентрешётки</span>
                    )}
                  </Descriptions.Item>
                  <Descriptions.Item label="Наполнение">
                    {hasInsulation
                      ? (nvMinplita.density
                        ? `Высота ${nvMinplita.height} мм, плотность ${nvMinplita.density} кг/м³${isTechDoor ? ' (НГ ГОСТ)' : ' (огнестойкая базальтовая)'}`
                        : (isTechDoor ? 'Минераловатная плита 125 кг/м³ (НГ ГОСТ)' : 'Огнестойкая базальтовая минераловатная плита 125 кг/м³'))
                      : 'Без наполнителя'}
                  </Descriptions.Item>
                  <Descriptions.Item label="Уплотнители">
                    {nvSeals.termo_lenta === undefined
                      ? (isTechDoor ? 'D-профиль резиновый' : 'Термолента 15×2 мм (вспучивающаяся) + D-профиль резиновый')
                      : (nvSeals.termo_lenta
                        ? 'Термолента 15×2 мм (вспучивающаяся) + D-профиль резиновый'
                        : 'D-профиль резиновый')}
                  </Descriptions.Item>
                </Descriptions>
              </Card>

              {/* 4. ФУРНИТУРА И СБОРКА */}
              <Card
                size="small"
                title={
                  <span style={{ display: 'flex', alignItems: 'center', gap: 8, color: '#1e293b' }}>
                    <SafetyCertificateOutlined style={{ color: '#16a34a' }} />
                    <b>4. Фурнитура, замки и навеска</b>
                  </span>
                }
                style={{ borderRadius: 8, borderColor: '#cbd5e1' }}
              >
                <Descriptions size="small" bordered column={{ xs: 1, sm: 2, md: 3 }}>
                  {!isFramuga && (
                    <Descriptions.Item label="Замок">
                      <b style={{ color: '#0f172a' }}>{nvHardware.lock || (isTechDoor ? 'Врезной с защелкой' : 'Врезной противопожарный с защелкой')}</b>
                    </Descriptions.Item>
                  )}
                  {!isFramuga && (
                    <Descriptions.Item label="Ручка">
                      {nvHardware.handle || (isTechDoor ? 'Нажимной гарнитур' : 'Нажимной гарнитур (огнестойкий)')}
                    </Descriptions.Item>
                  )}
                  {!isFramuga && (
                    <Descriptions.Item label="Цилиндр">
                      {nvHardware.cylinder || 'Ключ / Вертушка (хром)'}
                    </Descriptions.Item>
                  )}
                  {!isFramuga && (
                    <Descriptions.Item label="Доводчик">
                      {nvHardware.closer || 'Без доводчика (или по проекту)'}
                    </Descriptions.Item>
                  )}
                  {!isFramuga && (
                    <Descriptions.Item label="Петли">
                      {nvHinges.text || `${2 + (p.extra_hinges || 0)} шт`} (каплевидные с упорным подшипником)
                    </Descriptions.Item>
                  )}
                  {!isFramuga && (
                    <Descriptions.Item label="Противосъёмные шипы">
                      {nvAntisjem.on === undefined ? (p.anti_detachable_bolts || '—') : (nvAntisjem.on ? nvAntisjem.text : 'нет')}
                    </Descriptions.Item>
                  )}
                  <Descriptions.Item label="Заклёпки (маляр)">
                    {nvRivets.painter ? `${nvRivets.painter} шт` : '—'}
                  </Descriptions.Item>
                  <Descriptions.Item label="Заклёпки (сборщик)">
                    {nvRivets.assembler ? `${nvRivets.assembler} шт` : '—'}
                  </Descriptions.Item>
                  <Descriptions.Item label="Упаковка">
                    {nv?.packaging || 'стандарт'}
                  </Descriptions.Item>
                </Descriptions>
              </Card>
            </div>
          </Col>
        </Row>

        {/* НИЖНЯЯ ПАНЕЛЬ ДЕЙСТВИЙ */}
        <div style={{
          marginTop: 18,
          paddingTop: 14,
          borderTop: '1px solid #e2e8f0',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: 10,
        }}>
          <Space wrap>
            {canExportDocuments && <Button
              type="primary"
              icon={<FileExcelOutlined />}
              onClick={handleDownloadNaryad}
              loading={downloading}
              style={{ background: '#16a34a', borderColor: '#16a34a', fontWeight: 600 }}
            >
              📋 Скачать наряд (.zip)
            </Button>}

            {canExportDocuments && onOpenLabelModal && (
              <Button
                icon={<TagOutlined style={{ color: '#d97706' }} />}
                onClick={() => onOpenLabelModal(order.id, currentItem)}
                style={{ fontWeight: 600 }}
              >
                🏷️ Печать этикеток Godex
              </Button>
            )}

            <Button
              icon={<PrinterOutlined />}
              onClick={handlePrint}
            >
              🖨️ Распечатать карточку (A4)
            </Button>
          </Space>

          <Button onClick={onClose} size="middle" style={{ minWidth: 100 }}>
            Закрыть
          </Button>
        </div>
      </div>
    </Modal>
      <GlazingPositionDialog
        open={glazingDialogOpen}
        title="Положение стекла для нарядов"
        items={items.filter((item) => hasGlazing(item.params || {})).map((item) => ({ id: item.id, title: `Позиция ${item.item_number}`, params: item.params || {} }))}
        onCancel={() => setGlazingDialogOpen(false)}
        onConfirm={confirmGlazingPositions}
        confirmLoading={downloading}
      />
    </>
  )
}
