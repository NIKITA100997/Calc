import { useState, useEffect, useCallback, useMemo } from 'react'
import {
  Card,
  Tag,
  Button,
  Input,
  Space,
  Spin,
  Switch,
  message,
  Popconfirm,
  Segmented,
  Empty,
} from 'antd'
import {
  ReloadOutlined,
  FileExcelOutlined,
  TagOutlined,
} from '@ant-design/icons'
import { api } from '../api'
import LabelPrintModal from '../components/LabelPrintModal'
import InteractiveNaryadModal from '../components/InteractiveNaryadModal'
import GlazingPositionDialog, { hasGlazing, type GlassPositionSettings, type GlazingPositionItem } from '../components/GlazingPositionDialog'

const RAL_HEX: Record<string, string> = {
  '7035': '#d2d6d9',
  '7040': '#9da3a6',
  '7024': '#474a51',
  '7016': '#383e42',
  '9005': '#2c2d30',
  '8017': '#4a2f26',
  '9016': '#f4f5f5',
  '9006': '#a5a8a6',
  '5005': '#1b4f72',
  '3000': '#922b21',
}

interface MonitorOrderItem {
  id: number
  order_id: number
  item_number: number
  door_description: string
  client_marking?: string
  width: number
  height: number
  panels: number
  quantity: number
  params: Record<string, any>
}

interface MonitorOrder {
  id: number
  title: string
  stage: 'approved' | 'in_production' | 'ready' | 'shipped'
  invoice_num?: string
  contract_num?: string
  launch_date?: string
  ready_date?: string
  ship_date?: string
  starting_shield_num?: number
  client_name: string
  items: MonitorOrderItem[]
  total_doors: number
  packing_total?: number | null
  packed_doors?: number
}

const STAGE_CONFIG: Record<string, { label: string; color: string; nextLabel?: string; nextStage?: string }> = {
  approved: {
    label: 'Согласован (в очереди)',
    color: 'orange',
    nextLabel: '🚀 Запустить в работу',
    nextStage: 'in_production',
  },
  in_production: {
    label: 'В производстве (цех)',
    color: 'blue',
    nextLabel: '✅ Готово к отгрузке',
    nextStage: 'ready',
  },
  ready: {
    label: 'Готово к отгрузке',
    color: 'green',
    nextLabel: '🚚 Отгрузить заказ',
    nextStage: 'shipped',
  },
}

export default function ProductionMonitorPage() {
  const firePermissions = (() => {
    try {
      const user = JSON.parse(localStorage.getItem('calc_dev_user') || '{}')
      return user.companies?.find((company: any) => company.code === 'fire_doors')?.permissions || {}
    } catch { return {} }
  })()
  const isPlatformAdmin = (() => { try { return !!JSON.parse(localStorage.getItem('calc_dev_user') || '{}').platform_admin } catch { return false } })()
  const canEditOrders = isPlatformAdmin || !!firePermissions['orders.edit']
  const canExportDocuments = isPlatformAdmin || !!firePermissions['documents.export']
  const [orders, setOrders] = useState<MonitorOrder[]>([])
  const [loading, setLoading] = useState(false)
  const [searchQuery, setSearchQuery] = useState('')
  const [stageFilter, setStageFilter] = useState<string>('all')
  const [autoRefresh, setAutoRefresh] = useState(true)
  const [refreshCountdown, setRefreshCountdown] = useState(30)
  const [advancingOrderId, setAdvancingOrderId] = useState<number | null>(null)
  const [labelModalData, setLabelModalData] = useState<{ open: boolean; orderId?: number; item?: any; isBatch?: boolean }>({ open: false })
  const [naryadModalData, setNaryadModalData] = useState<{ open: boolean; order: any | null; itemId?: number }>({ open: false, order: null })
  const [naryadRequest, setNaryadRequest] = useState<{ orderId: number; items: GlazingPositionItem[] } | null>(null)

  const loadData = useCallback(async () => {
    try {
      setLoading(true)
      const { data } = await api.get('/api/planning/shop-monitor')
      if (data.ok) {
        setOrders(data.orders || [])
      }
    } catch (e: any) {
      console.error('Ошибка загрузки данных монитора цеха:', e)
      message.error(e?.response?.data?.detail || 'Не удалось обновить данные цеха')
    } finally {
      setLoading(false)
      setRefreshCountdown(30)
    }
  }, [])

  useEffect(() => {
    loadData()
  }, [loadData])

  // Автообновление каждые 30 секунд
  useEffect(() => {
    if (!autoRefresh) return
    const interval = setInterval(() => {
      setRefreshCountdown((prev) => {
        if (prev <= 1) {
          loadData()
          return 30
        }
        return prev - 1
      })
    }, 1000)
    return () => clearInterval(interval)
  }, [autoRefresh, loadData])

  const handleAdvanceStage = async (orderId: number, nextStage: string) => {
    if (!canEditOrders) return
    try {
      setAdvancingOrderId(orderId)
      await api.put(`/api/orders/${orderId}`, { stage: nextStage })
      message.success(`Заказ #${orderId} переведён на этап: «${STAGE_CONFIG[nextStage]?.label || nextStage}»`)
      await loadData()
    } catch (e: any) {
      message.error(e?.response?.data?.detail || 'Ошибка обновления этапа заказа')
    } finally {
      setAdvancingOrderId(null)
    }
  }

  const handleDownloadNaryads = async (orderId: number) => {
    if (!canExportDocuments) return
    try {
      const { data } = await api.get(`/api/orders/${orderId}`)
      const glazed = (data.items || []).filter((item: any) => hasGlazing(item.params || {}))
      if (glazed.length) {
        setNaryadRequest({ orderId, items: glazed.map((item: any) => ({ id: item.id, title: `Позиция ${item.item_number}`, params: item.params || {} })) })
        return
      }
      const res = await api.get(`/api/orders/${orderId}/naryads-zip`, { responseType: 'blob' })
      const blob = new Blob([res.data], { type: 'application/zip' })
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `naryady_order_${orderId}.zip`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      window.URL.revokeObjectURL(url)
      message.success(`Наряды заказа #${orderId} скачаны`)
    } catch (e: any) {
      message.error('Ошибка скачивания нарядов')
    }
  }

  const confirmNaryadPositions = async (settingsById: Record<string, GlassPositionSettings>) => {
    if (!naryadRequest) return
    const orderId = naryadRequest.orderId
    setNaryadRequest(null)
    try {
      const res = await api.post(`/api/orders/${orderId}/naryads-zip`, { settings_by_item_id: settingsById }, { responseType: 'blob' })
      const link = document.createElement('a')
      link.href = URL.createObjectURL(new Blob([res.data], { type: 'application/zip' }))
      link.download = `naryady_order_${orderId}.zip`
      link.click()
      URL.revokeObjectURL(link.href)
      message.success(`Наряды заказа #${orderId} скачаны`)
    } catch (e: any) {
      message.error(e?.response?.data?.detail || 'Ошибка скачивания нарядов')
    }
  }

  const filteredOrders = useMemo(() => {
    let res = orders
    if (stageFilter !== 'all') {
      res = res.filter((o) => o.stage === stageFilter)
    }
    const q = searchQuery.trim().toLowerCase()
    if (!q) return res

    return res.filter((o) => {
      if (String(o.id).includes(q)) return true
      if (o.title?.toLowerCase().includes(q)) return true
      if (o.client_name?.toLowerCase().includes(q)) return true
      if (o.invoice_num?.toLowerCase().includes(q)) return true
      return o.items.some((it) => {
        const dimStr = `${it.height}x${it.width}`
        const ral = String(it.params?.color_ral || '')
        return dimStr.includes(q) || ral.includes(q) || it.door_description?.toLowerCase().includes(q) || it.client_marking?.toLowerCase().includes(q)
      })
    })
  }, [orders, stageFilter, searchQuery])

  const totalActiveDoors = useMemo(() => {
    return filteredOrders.reduce((sum, o) => sum + (o.total_doors || 0), 0)
  }, [filteredOrders])

  return (
    <div className="production-monitor-page" style={{ padding: '16px 20px', minHeight: '100vh', background: '#f1f5f9', color: '#0f172a' }}>
      {/* Верхняя панель управления монитором цеха */}
      <div className="production-monitor-toolbar" style={{
        background: '#ffffff',
        borderRadius: 12,
        padding: '14px 20px',
        marginBottom: 16,
        border: '1px solid #cbd5e1',
        boxShadow: '0 1px 3px rgba(0, 0, 0, 0.05)',
        display: 'flex',
        flexWrap: 'wrap',
        gap: 14,
        alignItems: 'center',
        justifyContent: 'space-between',
      }}>
        <div className="production-monitor-heading" style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
          <div style={{
            background: '#2563eb',
            color: '#ffffff',
            borderRadius: 8,
            width: 42,
            height: 42,
            display: 'grid',
            placeItems: 'center',
            fontSize: 22,
          }}>
            🏭
          </div>
          <div>
            <div style={{ fontSize: 18, fontWeight: 800, color: '#0f172a', display: 'flex', alignItems: 'center', gap: 8 }}>
              <span>Цеховой монитор производства</span>
              <Tag color="cyan" style={{ margin: 0, fontWeight: 700 }}>
                {filteredOrders.length} заказов · {totalActiveDoors} дверей
              </Tag>
            </div>
            <div style={{ fontSize: 12, color: '#64748b' }}>
              Крупный сенсорный экран для мастеров цеха: габариты, цвета RAL, стеклопакеты и смена этапов в 1 клик
            </div>
          </div>
        </div>

        <div className="production-monitor-controls" style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'center' }}>
          <Input
            placeholder="🔍 Поиск: заказ, счёт, клиент, 2100x900..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            allowClear
            style={{ width: 280 }}
          />

          <Segmented
            className="production-monitor-status-filter"
            value={stageFilter}
            onChange={(v) => setStageFilter(String(v))}
            options={[
              { label: 'Все в цехе', value: 'all' },
              { label: '🏭 В производстве', value: 'in_production' },
              { label: '⏳ В очереди', value: 'approved' },
              { label: '✅ Готово', value: 'ready' },
            ]}
          />

          <div className="production-monitor-refresh-controls" style={{ display: 'flex', alignItems: 'center', gap: 8, background: '#f8fafc', padding: '4px 10px', borderRadius: 6, border: '1px solid #e2e8f0' }}>
            <span style={{ fontSize: 12, color: '#64748b', fontWeight: 600 }}>Авто {refreshCountdown}с</span>
            <Switch
              size="small"
              checked={autoRefresh}
              onChange={setAutoRefresh}
            />
          </div>

          <Button
            type="primary"
            icon={<ReloadOutlined spin={loading} />}
            onClick={loadData}
            style={{ background: '#2563eb', borderColor: '#2563eb', fontWeight: 600 }}
          >
            Обновить
          </Button>
        </div>
      </div>

      {/* Список карточек заказов цеха */}
      {loading && orders.length === 0 ? (
        <div style={{ textAlign: 'center', padding: '100px 0' }}>
          <Spin size="large" tip="Загрузка очереди производства..." />
        </div>
      ) : filteredOrders.length === 0 ? (
        <Card style={{ background: '#ffffff', borderColor: '#cbd5e1', textAlign: 'center', padding: '60px 0' }}>
          <Empty description={<span style={{ color: '#64748b' }}>Нет заказов в выбранном статусе цеха</span>} />
        </Card>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          {filteredOrders.map((order) => {
            const stageCfg = STAGE_CONFIG[order.stage] || { label: order.stage, color: 'default' }
            const isUrgent = order.ready_date && new Date(order.ready_date) <= new Date(Date.now() + 86400000 * 2)

            return (
              <div
                key={order.id}
                style={{
                  background: '#ffffff',
                  borderRadius: 12,
                  border: isUrgent ? '2px solid #ef4444' : '1px solid #cbd5e1',
                  boxShadow: '0 2px 6px rgba(0, 0, 0, 0.05)',
                  overflow: 'hidden',
                }}
              >
                {/* Шапка карточки заказа */}
                <div style={{
                  padding: '12px 18px',
                  background: '#f8fafc',
                  borderBottom: '1px solid #e2e8f0',
                  display: 'flex',
                  flexWrap: 'wrap',
                  gap: 12,
                  justifyContent: 'space-between',
                  alignItems: 'center',
                }}>
                  <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 10 }}>
                    <span style={{ fontSize: 18, fontWeight: 900, color: '#1d4ed8' }}>
                      #{order.id}
                    </span>
                    <span style={{ fontSize: 16, fontWeight: 700, color: '#0f172a' }}>
                      {order.title || 'Без названия'}
                    </span>
                    <Tag color="cyan" style={{ fontSize: 12, fontWeight: 600 }}>
                      👤 {order.client_name}
                    </Tag>
                    {order.invoice_num && (
                      <Tag color="geekblue" style={{ fontSize: 12 }}>
                        Счёт №{order.invoice_num}
                      </Tag>
                    )}
                    {order.starting_shield_num && (
                      <Tag color="gold" style={{ fontSize: 12, fontWeight: 700 }}>
                        🏷️ Шильды с № {order.starting_shield_num}
                      </Tag>
                    )}
                    <Tag color={stageCfg.color} style={{ fontSize: 12, fontWeight: 700, padding: '2px 8px' }}>
                      {stageCfg.label}
                    </Tag>
                    {order.packing_total != null && (
                      <Tag color={order.packed_doors === order.packing_total ? 'green' : 'blue'}>
                        Упаковано {order.packed_doors || 0} из {order.packing_total}
                      </Tag>
                    )}
                  </div>

                  {/* Даты и Сроки */}
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 14, fontSize: 12, color: '#64748b' }}>
                    {order.launch_date && <span>Запуск: <b style={{ color: '#0f172a' }}>{order.launch_date}</b></span>}
                    {order.ready_date && (
                      <span style={{ color: isUrgent ? '#dc2626' : '#0f172a' }}>
                        📅 Готовность: <b style={{ fontSize: 13, color: isUrgent ? '#dc2626' : '#0f172a' }}>{order.ready_date}</b> {isUrgent && '🔥 СРОЧНО!'}
                      </span>
                    )}
                    {order.ship_date && <span>Отгрузка: <b style={{ color: '#0f172a' }}>{order.ship_date}</b></span>}
                  </div>
                </div>

                {/* Таблица/Сетка дверей в этом заказе */}
                <div style={{ padding: '14px 18px', background: '#ffffff' }}>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(360px, 1fr))', gap: 12 }}>
                    {order.items.map((it) => {
                      const ral = String(it.params?.color_ral || '7035').replace(/[^\d]/g, '')
                      const hexColor = RAL_HEX[ral] || '#94a3b8'
                      const isFramuga = it.params?.pp_class === 'framuga'
                      const hasGlass = it.params?.has_glazing || (it.params?.glass_width && it.params?.glass_height)
                      const glassText = hasGlass ? `${it.params.glass_width || 300}×${it.params.glass_height || 500} мм` : 'Глухая'
                      const lockName = it.params?.lock ? String(it.params.lock).replace(/_/g, ' ') : 'Стандарт'

                      return (
                        <div
                          key={it.id}
                          onClick={() => setNaryadModalData({ open: true, order, itemId: it.id })}
                          title="Кликните на дверь, чтобы открыть интерактивную карту наряда"
                          style={{
                            background: '#f8fafc',
                            borderRadius: 8,
                            padding: '12px 14px',
                            border: '1.5px solid #e2e8f0',
                            display: 'flex',
                            flexDirection: 'column',
                            gap: 6,
                            cursor: 'pointer',
                            transition: 'all 0.15s ease-in-out',
                          }}
                          onMouseEnter={(e) => {
                            e.currentTarget.style.borderColor = '#2563eb'
                            e.currentTarget.style.background = '#eff6ff'
                            e.currentTarget.style.transform = 'translateY(-2px)'
                            e.currentTarget.style.boxShadow = '0 6px 12px rgba(37, 99, 235, 0.12)'
                          }}
                          onMouseLeave={(e) => {
                            e.currentTarget.style.borderColor = '#e2e8f0'
                            e.currentTarget.style.background = '#f8fafc'
                            e.currentTarget.style.transform = 'none'
                            e.currentTarget.style.boxShadow = 'none'
                          }}
                        >
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                              <span style={{ fontSize: 12, fontWeight: 700, color: '#64748b' }}>#{it.item_number}</span>
                              <span style={{ fontSize: 15, fontWeight: 700, color: '#0f172a' }}>
                                {isFramuga ? '🪟 Фрамуга' : (it.panels === 2 ? '🚪 2-польная' : '🚪 1-польная')}
                              </span>
                            </div>
                            <Space size={6}>
                              <Tag color="blue" style={{ fontSize: 11, fontWeight: 600, padding: '1px 6px', margin: 0 }}>
                                👁️ Наряд
                              </Tag>
                              <Tag color="magenta" style={{ fontSize: 14, fontWeight: 800, padding: '2px 8px', margin: 0 }}>
                                {it.quantity} шт.
                              </Tag>
                            </Space>
                          </div>

                          {/* Габариты крупным шрифтом */}
                          <div style={{
                            fontSize: 22,
                            fontWeight: 800,
                            color: '#1d4ed8',
                            letterSpacing: 0.5,
                            margin: '4px 0',
                          }}>
                            {it.height} × {it.width} мм
                          </div>

                          {/* Спецификация: цвет, стекло, фурнитура */}
                          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                            {/* Плашка RAL с реальным цветом */}
                            <div style={{
                              display: 'inline-flex',
                              alignItems: 'center',
                              gap: 6,
                              padding: '2px 8px',
                              borderRadius: 4,
                              background: '#ffffff',
                              border: '1px solid #cbd5e1',
                              fontSize: 11,
                              fontWeight: 600,
                              color: '#1e293b',
                            }}>
                              <span style={{ width: 12, height: 12, borderRadius: 2, background: hexColor, display: 'inline-block', border: '1px solid #94a3b8' }} />
                              <span>RAL {it.params?.color_ral || '7035'}</span>
                            </div>

                            {/* Остекление */}
                            {hasGlass ? (
                              <Tag color="cyan" style={{ fontSize: 11, fontWeight: 600, margin: 0 }}>
                                🪟 {glassText}
                              </Tag>
                            ) : (
                              <Tag style={{ fontSize: 11, color: '#64748b', margin: 0 }}>Глухая</Tag>
                            )}

                            {/* Замок */}
                            {!isFramuga && (
                              <Tag color="geekblue" style={{ fontSize: 11, margin: 0 }}>
                                🔐 {lockName}
                              </Tag>
                            )}
                          </div>

                          {/* Примечание или маркировка клиента */}
                          {it.client_marking && (
                            <div style={{ fontSize: 11, color: '#1e40af', background: '#dbeafe', border: '1px solid #bfdbfe', padding: '3px 6px', borderRadius: 4, marginTop: 4 }}>
                              🏷️ Маркировка: <b>{it.client_marking}</b>
                            </div>
                          )}
                        </div>
                      )
                    })}
                  </div>
                </div>

                {/* Нижняя панель действий цеха */}
                <div style={{
                  padding: '10px 18px',
                  background: '#f8fafc',
                  borderTop: '1px solid #e2e8f0',
                  display: 'flex',
                  flexWrap: 'wrap',
                  gap: 10,
                  alignItems: 'center',
                  justifyContent: 'space-between',
                }}>
                  <Space wrap size={8}>
                    {canExportDocuments && <Button
                      size="middle"
                      icon={<FileExcelOutlined style={{ color: '#16a34a' }} />}
                      onClick={() => handleDownloadNaryads(order.id)}
                      style={{ fontWeight: 600 }}
                    >
                      📋 Скачать наряды (.zip)
                    </Button>}
                    {canExportDocuments && <Button
                      size="middle"
                      icon={<TagOutlined style={{ color: '#d97706' }} />}
                      onClick={() => setLabelModalData({ open: true, orderId: order.id, item: order.items[0], isBatch: true })}
                      style={{ fontWeight: 600 }}
                    >
                      🏷️ Печать этикеток Godex
                    </Button>}
                  </Space>

                  {/* Кнопка продвижения стадии в 1 клик */}
                  {canEditOrders && stageCfg.nextStage && (
                    <Popconfirm
                      title={`Перевести заказ #${order.id} на этап «${STAGE_CONFIG[stageCfg.nextStage]?.label}»?`}
                      onConfirm={() => handleAdvanceStage(order.id, stageCfg.nextStage!)}
                      okText="Да, перевести"
                      cancelText="Отмена"
                    >
                      <Button
                        type="primary"
                        size="large"
                        loading={advancingOrderId === order.id}
                        style={{
                          background: stageCfg.nextStage === 'ready' ? '#16a34a' : stageCfg.nextStage === 'shipped' ? '#0284c7' : '#2563eb',
                          borderColor: 'transparent',
                          fontWeight: 700,
                          fontSize: 14,
                          height: 40,
                        }}
                      >
                        {stageCfg.nextLabel}
                      </Button>
                    </Popconfirm>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      )}

      {/* Модальное окно печати этикеток */}
      <LabelPrintModal
        open={labelModalData.open}
        onClose={() => setLabelModalData({ open: false })}
        orderId={labelModalData.orderId}
        params={labelModalData.item?.params}
        doorDescription={labelModalData.item?.door_description}
        clientMarking={labelModalData.item?.client_marking}
        isBatch={labelModalData.isBatch}
      />

      {/* Интерактивная карточка наряда (Цеховая техкарта двери) */}
      <InteractiveNaryadModal
        open={naryadModalData.open}
        onClose={() => setNaryadModalData({ open: false, order: null })}
        order={naryadModalData.order}
        initialItemId={naryadModalData.itemId}
        canExportDocuments={canExportDocuments}
        onOpenLabelModal={(orderId, item) => {
          setLabelModalData({ open: true, orderId, item, isBatch: false })
        }}
      />
      <GlazingPositionDialog
        open={!!naryadRequest}
        title="Положение стекла для нарядов"
        items={naryadRequest?.items || []}
        onCancel={() => setNaryadRequest(null)}
        onConfirm={confirmNaryadPositions}
      />
    </div>
  )
}
