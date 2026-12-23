import { useState, useEffect, useCallback, useMemo, useRef } from 'react'
import type { ColumnsType } from 'antd/es/table/interface'
import {
  Table,
  Button,
  Tag,
  Drawer,
  Modal,
  Form,
  Input,
  InputNumber,
  Select,
  Space,
  Row,
  Col,
  Card,
  Typography,
  message,
  Popconfirm,
  Tabs,
  Alert,
  Statistic,
  Tooltip,
  Dropdown,
  DatePicker,
  Timeline,
  Empty,
} from 'antd'
import {
  PlusOutlined,
  ShoppingOutlined,
  FileExcelOutlined,
  DownloadOutlined,
  CheckCircleOutlined,
  DeleteOutlined,
  InboxOutlined,
  StopOutlined,
  RollbackOutlined,
  EyeOutlined,
  RocketOutlined,
  ReloadOutlined,
  CalendarOutlined,
  EditOutlined,
  PictureOutlined,
  CalculatorOutlined,
  FileWordOutlined,
  TagOutlined,
  AppstoreOutlined,
  SyncOutlined,
  SendOutlined,
  LinkOutlined,
  MoreOutlined,
} from '@ant-design/icons' 
import LabelPrintModal from '../components/LabelPrintModal'
import MaterialsSummaryModal from '../components/MaterialsSummaryModal'
import ClonePositionModal from '../components/ClonePositionModal'
import InteractiveNaryadModal from '../components/InteractiveNaryadModal'
import GlazingPositionDialog, { hasGlazing, type GlassPositionSettings, type GlazingPositionItem } from '../components/GlazingPositionDialog'
import { CopyOutlined } from '@ant-design/icons'
import { useNavigate } from 'react-router-dom'
import { api, authApi } from '../api'

type PositionColumnKey = 'item_number' | 'door_description' | 'client_marking' | 'size' | 'quantity' | 'assembly' | 'unit_price' | 'total_price' | 'actions'
type PositionColumnWidths = Record<PositionColumnKey, number>

const POSITION_COLUMN_KEYS: PositionColumnKey[] = [
  'item_number', 'door_description', 'client_marking', 'size', 'quantity', 'assembly', 'unit_price', 'total_price', 'actions',
]
const POSITION_COLUMN_DEFAULTS: PositionColumnWidths = {
  item_number: 5,
  door_description: 24,
  client_marking: 12,
  size: 8,
  quantity: 6,
  assembly: 9,
  unit_price: 10,
  total_price: 10,
  actions: 16,
}
const POSITION_COLUMN_MIN_PX: PositionColumnWidths = {
  item_number: 38,
  door_description: 120,
  client_marking: 72,
  size: 58,
  quantity: 48,
  assembly: 96,
  unit_price: 74,
  total_price: 74,
  actions: 112,
}

// Времена упаковки и печати хранятся в БД в UTC (CURRENT_TIMESTAMP) — показываем в местном времени.
function formatUtcDateTime(value?: string | null): string | null {
  if (!value) return null
  const normalized = value.trim().replace(' ', 'T')
  const hasZone = /(Z|[+-]\d{2}:?\d{2})$/i.test(normalized)
  const date = new Date(hasZone ? normalized : normalized + 'Z')
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('ru-RU', {
    day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit',
  })
}

function loadPositionColumnWidths(): PositionColumnWidths {
  try {
    const saved = JSON.parse(localStorage.getItem('calc_order_position_column_widths_v1') || 'null')
    const values = POSITION_COLUMN_KEYS.map((key) => Number(saved?.[key]))
    const sum = values.reduce((total, value) => total + (Number.isFinite(value) && value > 0 ? value : 0), 0)
    if (sum > 0 && values.every((value) => Number.isFinite(value) && value > 0)) {
      return Object.fromEntries(POSITION_COLUMN_KEYS.map((key) => [key, Number(saved[key]) / sum * 100])) as PositionColumnWidths
    }
  } catch { /* use the default widths */ }
  return POSITION_COLUMN_DEFAULTS
}

type ResizableHeaderCellProps = React.ThHTMLAttributes<HTMLTableCellElement> & {
  columnKey?: PositionColumnKey
  onResizeColumn?: (key: PositionColumnKey, deltaPx: number) => void
}

function ResizableHeaderCell({ columnKey, onResizeColumn, children, ...thProps }: ResizableHeaderCellProps) {
  const drag = useRef<{ pointerId: number; clientX: number } | null>(null)

  return (
    <th {...thProps}>
      <div className="resizable-position-header">
        <span className="resizable-position-header-label">{children}</span>
        {columnKey && onResizeColumn && columnKey !== 'actions' && (
          <span
            className="position-column-resize-handle"
            role="separator"
            aria-orientation="vertical"
            aria-label={`Изменить ширину столбца ${String(children)}`}
            tabIndex={0}
            onPointerDown={(event) => {
              event.preventDefault()
              event.stopPropagation()
              event.currentTarget.setPointerCapture(event.pointerId)
              drag.current = { pointerId: event.pointerId, clientX: event.clientX }
            }}
            onPointerMove={(event) => {
              if (!drag.current || drag.current.pointerId !== event.pointerId) return
              const delta = event.clientX - drag.current.clientX
              drag.current.clientX = event.clientX
              onResizeColumn(columnKey, delta)
            }}
            onPointerUp={() => { drag.current = null }}
            onPointerCancel={() => { drag.current = null }}
            onKeyDown={(event) => {
              if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
                event.preventDefault()
                onResizeColumn(columnKey, event.key === 'ArrowRight' ? 10 : -10)
              }
            }}
          />
        )}
      </div>
    </th>
  )
}

const STAGE_LABELS: Record<string, { label: string; color: string }> = {
  new: { label: 'Черновик', color: 'default' },
  kp_sent: { label: 'КП сформировано', color: 'processing' },
  approved: { label: 'Согласовано', color: 'cyan' },
  in_production: { label: 'В производстве', color: 'purple' },
  ready: { label: 'Готов к отгрузке', color: 'warning' },
  shipped: { label: 'Отгружен', color: 'success' },
  cancelled: { label: 'Отменён', color: 'error' },
}

function isTechnicalDoor(params: any): boolean {
  return ['tech_insulated', 'tech_single', 'tech_double', 'dtm', 'dtm_single', 'ltm'].some(
    (type) => type === params?.door_type || type === params?.pp_class,
  )
}

function getDoorDesignation(params: any): string {
  if (!params) return ''
  const isLuke = ['lpm', 'lpm_ei60', 'ltm'].includes(params.door_type) || params.is_luke || ['lpm_ei60', 'ltm'].includes(params.pp_class)
  const hasGlazing = params.glazing_type && params.glazing_type !== 'none'
  const panels = Number(params.panels || 1)
  const opLetter = params.opening === 'inner' ? 'в' : 'н'
  const isTech = isTechnicalDoor(params)
  const prefix = isTech
    ? (isLuke ? (hasGlazing ? 'ЛТМО' : 'ЛТМ') : (hasGlazing ? 'ДТМО' : 'ДТМ'))
    : (isLuke ? (hasGlazing ? 'ЛПМО' : 'ЛПМ') : (hasGlazing ? 'ДПМО' : 'ДПМ'))
  let rating = 'EI60'
  const dt = (params.door_type || params.pp_class || '').toLowerCase()
  if (dt.includes('eiws60')) rating = 'EIWS60'
  else if (dt.includes('eis60')) rating = 'EIS60'
  else if (dt.includes('ei60')) rating = 'EI60'
  const h = params.height || 2100
  const w = params.width || 900
  let res = `${prefix}${panels}-${opLetter}${isTech ? '' : '-' + rating}-${h}х${w}`
  if (panels === 2 && params.working_leaf_width) {
    res += ` (раб. ${params.working_leaf_width})`
  }
  return res
}

function getOrderItemTitle(item: any): string {
  const desc = item.door_description || ''
  const params = item.params
  if (params?.specification_only && desc) return desc
  if (isTechnicalDoor(params)) {
    if (/^(?:ДТМ|ЛТМ)/i.test(desc)) return desc
    return getDoorDesignation({ ...params, width: params.width || item.width, height: params.height || item.height })
  }
  return /^(?:ДПМ|ЛПМ)/i.test(desc) ? desc : getDoorDesignation(params) || desc
}

export default function OrdersPage() {
  const navigate = useNavigate()
  const [isMobileOrdersList, setIsMobileOrdersList] = useState(() => window.matchMedia('(max-width: 575px)').matches)
  const orderRequestId = useRef(0)
  const positionTableRef = useRef<HTMLDivElement>(null)
  const [positionTableWidth, setPositionTableWidth] = useState(0)
  const [positionColumnWidths, setPositionColumnWidths] = useState<PositionColumnWidths>(loadPositionColumnWidths)
  const [orders, setOrders] = useState<any[]>([])
  const [loading, setLoading] = useState(false)
  const [activeTab, setActiveTab] = useState('all')
  const [searchText, setSearchText] = useState('')
  const [createdRange, setCreatedRange] = useState<any>(null)
  const [stageHistory, setStageHistory] = useState<any[]>([])
  const [managerUsers, setManagerUsers] = useState<any[]>([])
  const [assignedFilter, setAssignedFilter] = useState<number | undefined>(undefined)
  const [canManageAssignments, setCanManageAssignments] = useState(false)
  const [currentRole, setCurrentRole] = useState('manager')
  const [companyPermissions, setCompanyPermissions] = useState<Record<string, boolean>>({})

  // Карточка выбранного заказа
  const [selectedOrder, setSelectedOrder] = useState<any | null>(null)
  const [orderItems, setOrderItems] = useState<any[]>([])
  const [loadingItems, setLoadingItems] = useState(false)

  // Модальные окна
  const [isCreateOpen, setIsCreateOpen] = useState(false)
  const [isApproveOpen, setIsApproveOpen] = useState(false)
  const [packageDownloading, setPackageDownloading] = useState(false)
  const [naryadsDownloading, setNaryadsDownloading] = useState(false)
  const [naryadPositionRequest, setNaryadPositionRequest] = useState<{ mode: 'single' | 'batch' | 'package'; items: GlazingPositionItem[] } | null>(null)
  const [pasportsDownloading, setPasportsDownloading] = useState(false)
  const [kpDownloading, setKpDownloading] = useState(false)
  const [bitrixSyncing, setBitrixSyncing] = useState(false)
  const [pushingToBitrix, setPushingToBitrix] = useState(false)
  const [isLinkDealModalOpen, setIsLinkDealModalOpen] = useState(false)
  const [manualDealId, setManualDealId] = useState('')
  const [recentDeals, setRecentDeals] = useState<any[]>([])
  const [loadingRecentDeals, setLoadingRecentDeals] = useState(false)
  const [isKpModalOpen, setIsKpModalOpen] = useState(false)
  const [kpItemsData, setKpItemsData] = useState<any[]>([])
  const [kpSaving, setKpSaving] = useState(false)
  const [labelModalData, setLabelModalData] = useState<{
    open: boolean
    item?: any
    isBatch?: boolean
  }>({ open: false })

  const [selectedOrderIds, setSelectedOrderIds] = useState<number[]>([])
  const [isMaterialsModalOpen, setIsMaterialsModalOpen] = useState(false)
  const [materialsModalOrderIds, setMaterialsModalOrderIds] = useState<number[]>([])
  const [cloneModalData, setCloneModalData] = useState<{ open: boolean; item: any | null }>({ open: false, item: null })
  const [naryadModalData, setNaryadModalData] = useState<{ open: boolean; item?: any; index?: number }>({ open: false })

  const [createForm] = Form.useForm()
  const [approveForm] = Form.useForm()

  useEffect(() => {
    const media = window.matchMedia('(max-width: 575px)')
    const update = () => setIsMobileOrdersList(media.matches)
    update()
    media.addEventListener('change', update)
    return () => media.removeEventListener('change', update)
  }, [])

  useEffect(() => {
    const element = positionTableRef.current
    if (!element) return
    const updateWidth = () => setPositionTableWidth(element.getBoundingClientRect().width)
    updateWidth()
    const observer = new ResizeObserver(updateWidth)
    observer.observe(element)
    return () => observer.disconnect()
  }, [selectedOrder])

  useEffect(() => {
    try {
      localStorage.setItem('calc_order_position_column_widths_v1', JSON.stringify(positionColumnWidths))
    } catch { /* saving preferences is optional */ }
  }, [positionColumnWidths])

  const resizePositionColumn = useCallback((key: PositionColumnKey, deltaPx: number) => {
    if (!positionTableWidth) return
    const index = POSITION_COLUMN_KEYS.indexOf(key)
    const nextKey = POSITION_COLUMN_KEYS[index + 1]
    if (!nextKey) return
    setPositionColumnWidths((current) => {
      const currentWidthPx = current[key] / 100 * positionTableWidth
      const nextWidthPx = current[nextKey] / 100 * positionTableWidth
      const minDelta = POSITION_COLUMN_MIN_PX[key] - currentWidthPx
      const maxDelta = nextWidthPx - POSITION_COLUMN_MIN_PX[nextKey]
      const appliedDeltaPct = Math.max(minDelta, Math.min(maxDelta, deltaPx)) / positionTableWidth * 100
      return {
        ...current,
        [key]: current[key] + appliedDeltaPct,
        [nextKey]: current[nextKey] - appliedDeltaPct,
      }
    })
  }, [positionTableWidth])

  // Загрузка списка заказов
  const loadOrders = useCallback(async () => {
    setLoading(true)
    try {
      const stageParam = ['all', 'archived'].includes(activeTab) ? undefined : activeTab
      const { data } = await api.get('/api/orders', { params: { stage: stageParam, archived: activeTab === 'archived' } })
      setOrders(data.orders || [])
    } catch (e: any) {
      message.error(`Ошибка загрузки заказов: ${e?.message || e}`)
    } finally {
      setLoading(false)
    }
  }, [activeTab])

  useEffect(() => {
    loadOrders()
  }, [loadOrders])

  useEffect(() => {
    try {
      const current = JSON.parse(localStorage.getItem('calc_dev_user') || '{}')
      const fireAccess = current.companies?.find((company: any) => company.code === 'fire_doors')
      setCurrentRole(fireAccess?.role || current.role || 'manager')
      const platformPermissions = current.platform_admin
        ? Object.fromEntries(['orders.view', 'orders.edit', 'orders.manage', 'production.view', 'production.manage', 'documents.export', 'calculator.pp.calculate', 'prices.view', 'prices.edit'].map((permission) => [permission, true]))
        : {}
      const effectivePermissions = current.platform_admin ? platformPermissions : fireAccess?.permissions || {}
      setCompanyPermissions(effectivePermissions)
      setCanManageAssignments(!!effectivePermissions['orders.manage'])
      if (effectivePermissions['orders.manage']) {
        authApi.getCompanyMembers('fire_doors').then((users) => setManagerUsers(users || [])).catch(() => {})
      }
    } catch { /* некорректный кэш пользователя не мешает открыть страницу заказов */ }
  }, [])

  // Загрузка деталей и позиций выбранного заказа
  const openOrderDrawer = async (orderId: number) => {
    const requestId = ++orderRequestId.current
    const orderSummary = orders.find((order) => order.id === orderId)
    setSelectedOrder(orderSummary || { id: orderId, title: '' })
    setOrderItems([])
    setStageHistory([])
    setLoadingItems(true)
    try {
      const { data } = await api.get(`/api/orders/${orderId}`)
      if (requestId !== orderRequestId.current) return
      setSelectedOrder(data.order)
      setOrderItems(data.items || [])
      setStageHistory(data.history || [])
    } catch (e: any) {
      if (requestId !== orderRequestId.current) return
      message.error(`Ошибка открытия заказа: ${e?.message || e}`)
      setSelectedOrder(null)
    } finally {
      if (requestId === orderRequestId.current) setLoadingItems(false)
    }
  }

  const closeOrderWorkspace = () => {
    orderRequestId.current += 1
    setSelectedOrder(null)
    setLoadingItems(false)
  }

  // Создание нового заказа
  const handleCreateOrder = async (values: any) => {
    try {
      const { data } = await api.post('/api/orders', values)
      if (data.ok) {
        message.success('Заказ успешно создан!')
        setIsCreateOpen(false)
        createForm.resetFields()
        await loadOrders()
        openOrderDrawer(data.order_id)
      }
    } catch (e: any) {
      message.error(`Ошибка создания заказа: ${e?.message || e}`)
    }
  }

  // Отмена сохраняет заказ и его документы; архивирование лишь убирает его из активного списка.
  const handleCancelOrder = async (orderId: number) => {
    try {
      await api.put(`/api/orders/${orderId}`, { stage: 'cancelled' })
      message.success('Заказ отменён; позиции и документы сохранены')
      await loadOrders()
    } catch (e: any) {
      message.error(`Не удалось отменить заказ: ${e?.message || e}`)
    }
  }

  const handleRestoreCancelledOrder = async (orderId: number) => {
    try {
      await api.put(`/api/orders/${orderId}`, { stage: 'new' })
      message.success('Заказ возвращён в черновики')
      await loadOrders()
    } catch (e: any) {
      message.error(`Не удалось вернуть заказ: ${e?.message || e}`)
    }
  }

  const handleStageTransition = async (orderId: number, stage: string) => {
    try {
      await api.put(`/api/orders/${orderId}`, { stage })
      message.success(`Этап заказа обновлён: ${STAGE_LABELS[stage]?.label || stage}`)
      await loadOrders()
      if (selectedOrder?.id === orderId) await openOrderDrawer(orderId)
    } catch (e: any) {
      message.error(e?.response?.data?.detail || `Не удалось изменить этап: ${e?.message || e}`)
    }
  }

  const handleAssignOrder = async (assignedTo: number | undefined) => {
    if (!selectedOrder) return
    try {
      await api.put(`/api/orders/${selectedOrder.id}/assignee`, { assigned_to: assignedTo ?? null })
      message.success('Ответственный менеджер обновлён')
      await openOrderDrawer(selectedOrder.id)
      await loadOrders()
    } catch (e: any) {
      message.error(e?.response?.data?.detail || `Не удалось назначить ответственного: ${e?.message || e}`)
    }
  }

  const handleArchiveOrder = async (orderId: number) => {
    try {
      await api.post(`/api/orders/${orderId}/archive`)
      message.success('Заказ перемещён в архив; его можно восстановить')
      if (selectedOrder?.id === orderId) setSelectedOrder(null)
      await loadOrders()
    } catch (e: any) {
      message.error(`Не удалось архивировать заказ: ${e?.message || e}`)
    }
  }

  const handleRestoreArchivedOrder = async (orderId: number) => {
    try {
      await api.post(`/api/orders/${orderId}/restore`)
      message.success('Заказ восстановлен из архива')
      await loadOrders()
    } catch (e: any) {
      message.error(`Не удалось восстановить заказ: ${e?.message || e}`)
    }
  }

  // Полное удаление заказа: позиции, документы и история стадий удаляются безвозвратно.
  const handleDeleteOrder = async (orderId: number) => {
    try {
      await api.delete(`/api/orders/${orderId}`)
      message.success('Заказ удалён безвозвратно')
      if (selectedOrder?.id === orderId) closeOrderWorkspace()
      await loadOrders()
    } catch (e: any) {
      message.error(e?.response?.data?.detail || `Не удалось удалить заказ: ${e?.message || e}`)
    }
  }

  // Удаление позиции
  const handleDeleteItem = async (itemId: number) => {
    if (!selectedOrder) return
    try {
      await api.delete(`/api/orders/${selectedOrder.id}/items/${itemId}`)
      message.success('Позиция удалена')
      openOrderDrawer(selectedOrder.id)
      loadOrders()
    } catch (e: any) {
      message.error(`Ошибка: ${e?.message || e}`)
    }
  }

  // Наценка/скидка по позиции и по заказу в целом
  const [itemPricing, setItemPricing] = useState<{ open: boolean; item: any | null; base: number; pct: number; rub: number; saving: boolean }>({
    open: false, item: null, base: 0, pct: 0, rub: 0, saving: false,
  })
  const [orderPricing, setOrderPricing] = useState<{ pct: number; rub: number; saving: boolean }>({ pct: 0, rub: 0, saving: false })

  useEffect(() => {
    setOrderPricing((prev) => ({
      ...prev,
      pct: Number(selectedOrder?.markup_pct || 0),
      rub: Number(selectedOrder?.markup_rub || 0),
    }))
  }, [selectedOrder?.id, selectedOrder?.markup_pct, selectedOrder?.markup_rub])

  const openItemPricing = (item: any) => {
    setItemPricing({
      open: true,
      item,
      base: Number(item.base_unit_price ?? item.unit_price ?? 0),
      pct: Number(item.markup_pct || 0),
      rub: Number(item.markup_rub || 0),
      saving: false,
    })
  }

  const handleSaveItemPricing = async () => {
    if (!selectedOrder || !itemPricing.item) return
    setItemPricing((prev) => ({ ...prev, saving: true }))
    try {
      await api.put(`/api/orders/${selectedOrder.id}/items/${itemPricing.item.id}`, {
        base_unit_price: itemPricing.base,
        markup_pct: itemPricing.pct || 0,
        markup_rub: itemPricing.rub || 0,
      })
      message.success('Цена позиции пересчитана')
      setItemPricing((prev) => ({ ...prev, open: false, saving: false }))
      await openOrderDrawer(selectedOrder.id)
      await loadOrders()
    } catch (e: any) {
      setItemPricing((prev) => ({ ...prev, saving: false }))
      message.error(`Не удалось сохранить цену позиции: ${e?.response?.data?.detail || e?.message || e}`)
    }
  }

  const handleSaveOrderPricing = async () => {
    if (!selectedOrder) return
    setOrderPricing((prev) => ({ ...prev, saving: true }))
    try {
      await api.put(`/api/orders/${selectedOrder.id}/pricing`, {
        markup_pct: orderPricing.pct || 0,
        markup_rub: orderPricing.rub || 0,
      })
      message.success('Наценка/скидка по заказу применена ко всем дверям')
      setOrderPricing((prev) => ({ ...prev, saving: false }))
      await openOrderDrawer(selectedOrder.id)
      await loadOrders()
    } catch (e: any) {
      setOrderPricing((prev) => ({ ...prev, saving: false }))
      message.error(`Не удалось применить наценку по заказу: ${e?.response?.data?.detail || e?.message || e}`)
    }
  }

  // Открытие модального окна параметров производства / утверждения
  const openApproveModal = () => {
    if (!selectedOrder) return
    approveForm.setFieldsValue({
      invoice_num: selectedOrder.invoice_num || `СЧ-${selectedOrder.id}`,
      contract_num: selectedOrder.contract_num || '',
      launch_date: selectedOrder.launch_date || new Date().toLocaleDateString('ru-RU'),
      ready_date: selectedOrder.ready_date || new Date(Date.now() + 10 * 86400000).toLocaleDateString('ru-RU'),
      ship_date: selectedOrder.ship_date || new Date(Date.now() + 12 * 86400000).toLocaleDateString('ru-RU'),
      starting_shield_num: selectedOrder.starting_shield_num || '0001',
    })
    setIsApproveOpen(true)
  }

  // Утверждение заказа в производство
  const handleApproveSubmit = async (values: any) => {
    if (!selectedOrder) return
    try {
      await api.post(`/api/orders/${selectedOrder.id}/approve`, {
        launch_date: values.launch_date,
        ready_date: values.ready_date,
        ship_date: values.ship_date,
        invoice_num: values.invoice_num,
        starting_shield_num: values.starting_shield_num,
        contract_num: values.contract_num || '',
      })
      message.success(isApproved ? 'Параметры производства обновлены' : 'Заказ утверждён и передан в производство!')
      setIsApproveOpen(false)
      openOrderDrawer(selectedOrder.id)
      loadOrders()
    } catch (e: any) {
      message.error(`Ошибка: ${e?.message || e}`)
    }
  }

  // Скачивание отдельного наряда по позиции
  const handleDownloadItemNaryad = async (item: any) => {
    if (!selectedOrder) return
    const itemId = item.id
    const itemNum = item.item_number
    if (hasGlazing(item.params || {})) {
      setNaryadPositionRequest({ mode: 'single', items: [{ id: itemId, title: `Позиция ${itemNum}`, params: item.params || {} }] })
      return
    }
    try {
      message.loading({ content: 'Формирование наряда...', key: 'naryad_dl' })
      const response = await api.get(`/api/orders/${selectedOrder.id}/items/${itemId}/naryad-excel`, { responseType: 'blob' })
      const blob = new Blob([response.data], {
        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      })
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = `Наряд_Заказ${selectedOrder.invoice_num || selectedOrder.id}_Поз${itemNum}.xlsx`
      link.click()
      URL.revokeObjectURL(link.href)
      message.success({ content: 'Наряд скачан', key: 'naryad_dl' })
    } catch (e: any) {
      message.error({ content: `Ошибка скачивания наряда: ${e?.message || e}`, key: 'naryad_dl' })
    }
  }

  // Скачивание отдельного паспорта качества по позиции
  const handleDownloadItemPasport = async (itemId: number, itemNum: number) => {
    if (!selectedOrder) return
    try {
      message.loading({ content: 'Формирование паспорта качества...', key: 'pasport_dl' })
      const response = await api.get(`/api/orders/${selectedOrder.id}/items/${itemId}/pasport-word`, { responseType: 'blob' })
      const blob = new Blob([response.data], {
        type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      })
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = `Паспорт_Заказ${selectedOrder.invoice_num || selectedOrder.id}_Поз${itemNum}.docx`
      link.click()
      URL.revokeObjectURL(link.href)
      message.success({ content: 'Паспорт качества скачан', key: 'pasport_dl' })
    } catch (e: any) {
      message.error({ content: `Ошибка скачивания паспорта: ${e?.message || e}`, key: 'pasport_dl' })
    }
  }

  // Открытие модального окна подготовки КП
  const handleOpenKpModal = () => {
    if (!orderItems.length) return
    const initial = orderItems.map((it) => {
      const defTitle = getOrderItemTitle(it) || `Дверь ${it.width}х${it.height}`
      const prm = it.params || {}
      const hasFramuga = !!prm.framuga_type && prm.framuga_type !== 'none'
        && String(prm.door_type || '').toLowerCase() !== 'framuga'
      return {
        id: it.id,
        item_number: it.item_number,
        door_description: defTitle,
        client_marking: it.client_marking || '',
        width: it.width,
        height: it.height,
        quantity: it.quantity,
        has_framuga: hasFramuga,
        framuga_qty: hasFramuga ? (prm.framuga_kp_qty ?? it.quantity) : 0,
      }
    })
    setKpItemsData(initial)
    setIsKpModalOpen(true)
  }

  const handleKpItemChange = (id: number, field: 'door_description' | 'client_marking' | 'framuga_qty', value: any) => {
    setKpItemsData((prev) =>
      prev.map((item) => (item.id === id ? { ...item, [field]: value } : item))
    )
  }

  const saveKpItemsTitles = async (): Promise<boolean> => {
    if (!selectedOrder) return false
    setKpSaving(true)
    try {
      await api.put(`/api/orders/${selectedOrder.id}/items-titles`, {
        items: kpItemsData.map((it) => ({
          item_id: it.id,
          door_description: it.door_description,
          client_marking: it.client_marking,
          ...(it.has_framuga ? { framuga_kp_qty: Math.max(0, Number(it.framuga_qty) || 0) } : {}),
        })),
      })
      await openOrderDrawer(selectedOrder.id)
      message.success('Наименования и маркировки сохранены')
      return true
    } catch (e: any) {
      message.error(`Ошибка сохранения наименований: ${e?.message || e}`)
      return false
    } finally {
      setKpSaving(false)
    }
  }

  const handleSaveAndDownloadKp = async () => {
    const ok = await saveKpItemsTitles()
    if (!ok) return
    setIsKpModalOpen(false)
    await handleDownloadKpExcel()
  }

  // Скачивание сводного КП в Excel
  const handleDownloadKpExcel = async () => {
    if (!selectedOrder) return
    setKpDownloading(true)
    try {
      const response = await api.get(`/api/orders/${selectedOrder.id}/kp-excel`, { responseType: 'blob' })
      const blob = new Blob([response.data], {
        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      })
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = `КП_Заказ_${selectedOrder.invoice_num || selectedOrder.id}.xlsx`
      link.click()
      URL.revokeObjectURL(link.href)
      message.success('Сводное КП успешно сформировано!')
    } catch (e: any) {
      message.error(`Ошибка скачивания КП: ${e?.message || e}`)
    } finally {
      setKpDownloading(false)
    }
  }

  // Скачивание единого ZIP-пакета всех документов (КП + все наряды + все паспорта)
  const handleDownloadPackageZip = async () => {
    if (!selectedOrder) return
    const glazedItems = orderItems.filter((item) => hasGlazing(item.params || {}))
    if (glazedItems.length) {
      setNaryadPositionRequest({ mode: 'package', items: glazedItems.map((item) => ({ id: item.id, title: `Позиция ${item.item_number}`, params: item.params || {} })) })
      return
    }
    setPackageDownloading(true)
    try {
      const response = await api.get(`/api/orders/${selectedOrder.id}/package-zip`, { responseType: 'blob' })
      const blob = new Blob([response.data], { type: 'application/zip' })
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = `Пакет_документов_Заказ_${selectedOrder.invoice_num || selectedOrder.id}.zip`
      link.click()
      URL.revokeObjectURL(link.href)
      message.success('Полный пакет документов (ZIP) успешно сформирован и скачан!')
    } catch (e: any) {
      message.error(`Ошибка формирования пакета документов: ${e?.message || e}`)
    } finally {
      setPackageDownloading(false)
    }
  }

  // Синхронизация заказов из Bitrix24
  const handleBitrixSync = async () => {
    setBitrixSyncing(true)
    try {
      const res = await api.post('/api/bitrix/sync')
      const data = res.data?.result || {}
      const createdCount = data.created?.length || 0
      if (createdCount > 0) {
        message.success(`Успешно импортировано ${createdCount} новых сделок из Bitrix24!`)
      } else {
        message.info(`Сделок в стадии «Просчёт» найдено: ${data.found_total || 0}. Новых для импорта нет.`)
      }
      await loadOrders()
    } catch (e: any) {
      message.error(`Ошибка синхронизации с Bitrix24: ${e.response?.data?.detail || e.message || e}`)
    } finally {
      setBitrixSyncing(false)
    }
  }

  const openLinkDealModal = async () => {
    setManualDealId(selectedOrder?.bitrix_deal_id || '')
    setIsLinkDealModalOpen(true)
    setLoadingRecentDeals(true)
    try {
      const res = await api.get('/api/bitrix/recent-deals?limit=15')
      setRecentDeals(res.data?.deals || [])
    } catch (e) {
      console.error(e)
    } finally {
      setLoadingRecentDeals(false)
    }
  }

  const handleLinkDealSubmit = async () => {
    if (!selectedOrder || !manualDealId.trim()) return
    try {
      await api.post(`/api/bitrix/orders/${selectedOrder.id}/link`, { deal_id: manualDealId.trim() })
      message.success(`Заказ #${selectedOrder.id} успешно привязан к сделке Bitrix24 #${manualDealId}`)
      setIsLinkDealModalOpen(false)
      await openOrderDrawer(selectedOrder.id)
      await loadOrders()
    } catch (e: any) {
      message.error(`Ошибка привязки сделки: ${e.response?.data?.detail || e.message || e}`)
    }
  }

  // Отправка суммы и файла КП в сделку Bitrix24
  const handlePushToBitrix = async () => {
    if (!selectedOrder) return
    if (!selectedOrder.bitrix_deal_id) {
      openLinkDealModal()
      return
    }
    setPushingToBitrix(true)
    try {
      const res = await api.post(`/api/bitrix/orders/${selectedOrder.id}/push`)
      message.success(res.data?.message || 'Сумма и файл КП успешно переданы в Bitrix24!')
    } catch (e: any) {
      message.error(`Ошибка отправки в Bitrix24: ${e.response?.data?.detail || e.message || e}`)
    } finally {
      setPushingToBitrix(false)
    }
  }

  // Скачивание единого ZIP-архива со всеми нарядами в цех (.xlsx)
  const handleDownloadNaryadsZip = async () => {
    if (!selectedOrder) return
    const glazedItems = orderItems.filter((item) => hasGlazing(item.params || {}))
    if (glazedItems.length) {
      setNaryadPositionRequest({ mode: 'batch', items: glazedItems.map((item) => ({ id: item.id, title: `Позиция ${item.item_number}`, params: item.params || {} })) })
      return
    }
    setNaryadsDownloading(true)
    try {
      const response = await api.get(`/api/orders/${selectedOrder.id}/naryads-zip`, { responseType: 'blob' })
      const blob = new Blob([response.data], { type: 'application/zip' })
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = `Наряды_Заказ_${selectedOrder.invoice_num || selectedOrder.id}.zip`
      link.click()
      URL.revokeObjectURL(link.href)
      message.success('Архив нарядов в цех (.zip) успешно скачан!')
    } catch (e: any) {
      message.error(`Ошибка скачивания нарядов: ${e?.message || e}`)
    } finally {
      setNaryadsDownloading(false)
    }
  }

  const confirmNaryadPositions = async (settingsById: Record<string, GlassPositionSettings>) => {
    if (!selectedOrder || !naryadPositionRequest) return
    const request = naryadPositionRequest
    setNaryadPositionRequest(null)
    try {
      if (request.mode === 'single') {
        const item = request.items[0]
        message.loading({ content: 'Формирование наряда...', key: 'naryad_dl' })
        const response = await api.post(`/api/orders/${selectedOrder.id}/items/${item.id}/naryad-excel`, { settings: settingsById[String(item.id)] }, { responseType: 'blob' })
        const link = document.createElement('a')
        link.href = URL.createObjectURL(new Blob([response.data], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }))
        link.download = `Наряд_Заказ${selectedOrder.invoice_num || selectedOrder.id}_Поз${item.title.replace('Позиция ', '')}.xlsx`
        link.click()
        URL.revokeObjectURL(link.href)
        message.success({ content: 'Наряд скачан', key: 'naryad_dl' })
      } else if (request.mode === 'batch') {
        setNaryadsDownloading(true)
        const response = await api.post(`/api/orders/${selectedOrder.id}/naryads-zip`, { settings_by_item_id: settingsById }, { responseType: 'blob' })
        const link = document.createElement('a')
        link.href = URL.createObjectURL(new Blob([response.data], { type: 'application/zip' }))
        link.download = `Наряды_Заказ_${selectedOrder.invoice_num || selectedOrder.id}.zip`
        link.click()
        URL.revokeObjectURL(link.href)
        message.success('Архив нарядов скачан')
      } else {
        setPackageDownloading(true)
        const response = await api.post(`/api/orders/${selectedOrder.id}/package-zip`, { settings_by_item_id: settingsById }, { responseType: 'blob' })
        const link = document.createElement('a')
        link.href = URL.createObjectURL(new Blob([response.data], { type: 'application/zip' }))
        link.download = `Пакет_документов_Заказ_${selectedOrder.invoice_num || selectedOrder.id}.zip`
        link.click()
        URL.revokeObjectURL(link.href)
        message.success('Полный пакет документов сформирован и скачан')
      }
    } catch (e: any) {
      message.error(`Ошибка скачивания наряда: ${e?.response?.data?.detail || e?.message || e}`)
    } finally {
      setNaryadsDownloading(false)
      setPackageDownloading(false)
    }
  }

  // Скачивание единого ZIP-архива со всеми паспортами качества (.docx)
  const handleDownloadPasportsZip = async () => {
    if (!selectedOrder) return
    setPasportsDownloading(true)
    try {
      const response = await api.get(`/api/orders/${selectedOrder.id}/pasports-zip`, { responseType: 'blob' })
      const blob = new Blob([response.data], { type: 'application/zip' })
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = `Паспорта_Заказ_${selectedOrder.invoice_num || selectedOrder.id}.zip`
      link.click()
      URL.revokeObjectURL(link.href)
      message.success('Архив паспортов качества (.zip) успешно скачан!')
    } catch (e: any) {
      message.error(`Ошибка скачивания паспортов: ${e?.message || e}`)
    } finally {
      setPasportsDownloading(false)
    }
  }

  const columns: ColumnsType<any> = [
    {
      title: '№',
      dataIndex: 'id',
      key: 'id',
      width: isMobileOrdersList ? 52 : 70,
      render: (id: number) => (
        <Typography.Text strong style={{ color: '#2563eb', whiteSpace: 'nowrap' }}>
          #{id}
        </Typography.Text>
      ),
    },
    {
      title: 'Номер счёта',
      dataIndex: 'invoice_num',
      key: 'invoice_num',
      width: 110,
      responsive: ['sm'],
      render: (v: string) => v ? <Tag color="blue">{v}</Tag> : <span style={{ color: '#94a3b8' }}>—</span>,
    },
    {
      title: 'Сделка Bitrix',
      dataIndex: 'bitrix_deal_id',
      key: 'bitrix_deal_id',
      width: 130,
      responsive: ['md'],
      render: (dealId: string) => dealId ? (
        <a
          href={`https://bdk31.bitrix24.ru/crm/deal/details/${dealId}/`}
          target="_blank"
          rel="noreferrer"
          onClick={(e) => e.stopPropagation()}
        >
          <Tag color="orange" style={{ cursor: 'pointer' }}>CRM #{dealId}</Tag>
        </a>
      ) : <span style={{ color: '#cbd5e1' }}>—</span>,
    },
    {
      title: 'Название заказа / Объект',
      dataIndex: 'title',
      key: 'title',
      width: isMobileOrdersList ? 145 : undefined,
      render: (text: string, r: any) => (
        <a onClick={(event) => { event.stopPropagation(); openOrderDrawer(r.id) }} style={{ fontWeight: 600, color: '#1e293b' }}>
          {text}
        </a>
      ),
    },
    {
      title: 'Контрагент',
      dataIndex: 'client_display_name',
      key: 'client_display_name',
      width: 170,
      responsive: ['md'],
    },
    {
      title: 'Ответственный', dataIndex: 'assigned_to_name', key: 'assigned_to_name', width: 150,
      responsive: ['lg'],
      render: (v: string) => v || <span style={{ color: '#94a3b8' }}>Не назначен</span>,
    },
    {
      title: 'Статус',
      dataIndex: 'stage',
      key: 'stage',
      width: isMobileOrdersList ? 100 : 140,
      render: (st: string) => {
        const info = STAGE_LABELS[st] || { label: st, color: 'default' }
        return <Tag color={info.color}>{info.label}</Tag>
      },
    },
    {
      title: 'Позиции',
      key: 'positions',
      width: 170,
      responsive: ['sm'],
      render: (_: any, r: any) => (
        <span>
          <b>{r.total_doors_count || 0}</b> шт ({r.positions_count || 0} поз.)
        </span>
      ),
    },
    {
      title: 'Сумма заказа',
      dataIndex: 'total_amount',
      key: 'total_amount',
      width: 130,
      responsive: ['md'],
      render: (v: number) => (
        <span style={{ fontWeight: 600, color: '#16a34a' }}>
          {(v || 0).toLocaleString()} ₽
        </span>
      ),
    },
    {
      title: 'Сроки',
      key: 'dates',
      width: 150,
      responsive: ['lg'],
      render: (_: any, r: any) => (
        <div style={{ fontSize: 11, color: '#64748b' }}>
          {r.launch_date ? <div>Запуск: {r.launch_date}</div> : null}
          {r.ship_date ? <div>Отгрузка: <b>{r.ship_date}</b></div> : null}
          {!r.launch_date && !r.ship_date ? <span style={{ color: '#94a3b8' }}>Даты не назначены</span> : null}
        </div>
      ),
    },
    {
      title: 'Действия',
      key: 'actions',
      width: 210,
      responsive: ['md'],
      render: (_: any, r: any) => (
        <Space size={6}>
          <Button size="small" icon={<EyeOutlined />} onClick={() => openOrderDrawer(r.id)}>Открыть</Button>
          {activeTab === 'archived' ? (
            canManageAssignments ? (
              <Popconfirm title="Восстановить заказ из архива?" onConfirm={() => handleRestoreArchivedOrder(r.id)} okText="Восстановить" cancelText="Отмена">
                <Tooltip title="Восстановить из архива"><Button size="small" icon={<RollbackOutlined />} /></Tooltip>
              </Popconfirm>
            ) : null
          ) : (
            <>
              {companyPermissions['orders.edit'] && (r.stage === 'cancelled' ? (
                <Popconfirm title="Вернуть заказ в черновики?" onConfirm={() => handleRestoreCancelledOrder(r.id)} okText="Вернуть" cancelText="Отмена">
                  <Tooltip title="Вернуть в черновики"><Button size="small" icon={<RollbackOutlined />} /></Tooltip>
                </Popconfirm>
              ) : r.stage !== 'shipped' ? (
                <Popconfirm title="Отменить заказ?" description="Позиции и документы останутся доступными." onConfirm={() => handleCancelOrder(r.id)} okText="Отменить заказ" cancelText="Назад">
                  <Tooltip title="Отменить заказ"><Button size="small" danger icon={<StopOutlined />} /></Tooltip>
                </Popconfirm>
              ) : null)}
              {canManageAssignments && (
                <Popconfirm title="Переместить заказ в архив?" description="Заказ останется в системе и будет доступен на вкладке «Архив»." onConfirm={() => handleArchiveOrder(r.id)} okText="В архив" cancelText="Назад">
                  <Tooltip title="Архивировать"><Button size="small" icon={<InboxOutlined />} /></Tooltip>
                </Popconfirm>
              )}
            </>
          )}
          {canManageAssignments && (
            <Popconfirm
              title="Удалить заказ безвозвратно?"
              description="Позиции, документы и история стадий будут удалены. Выданные номера шильд останутся в реестре."
              onConfirm={() => handleDeleteOrder(r.id)}
              okText="Удалить"
              cancelText="Назад"
              okButtonProps={{ danger: true }}
            >
              <Tooltip title="Удалить заказ"><Button size="small" danger icon={<DeleteOutlined />} /></Tooltip>
            </Popconfirm>
          )}
        </Space>
      ),
    },
  ]

  const totalDoors = orderItems.reduce((acc, it) => acc + (it.quantity || 1), 0)
  const totalAmount = orderItems.reduce((acc, it) => acc + ((it.unit_price || 0) * (it.quantity || 1)), 0)
  const totalCost = orderItems.reduce((acc, it) => acc + ((it.unit_cost || 0) * (it.quantity || 1)), 0)
  const marginRub = totalAmount - totalCost
  const marginPercent = totalAmount > 0 ? ((marginRub / totalAmount) * 100).toFixed(1) : '0.0'
  const isApproved = selectedOrder && ['in_production', 'ready', 'shipped'].includes(selectedOrder.stage)
  const nextStage: Record<string, { stage: string; label: string }> = {
    new: { stage: 'kp_sent', label: 'Отметить КП отправленным' },
    kp_sent: { stage: 'approved', label: 'Подтвердить согласование' },
    approved: { stage: 'in_production', label: 'Передать в производство' },
    in_production: { stage: 'ready', label: 'Отметить готовность' },
    ready: { stage: 'shipped', label: 'Отметить отгрузку' },
  }
  const stageAction = selectedOrder?.stage === 'kp_sent' && selectedOrder.kp_is_stale
    ? { stage: 'kp_sent', label: 'Отметить повторную отправку КП' }
    : selectedOrder?.stage === 'approved' && selectedOrder.kp_is_stale
      ? { stage: 'kp_sent', label: 'Вернуть на повторную отправку КП' }
      : (selectedOrder ? nextStage[selectedOrder.stage] : undefined)
  const visibleOrders = useMemo(() => {
    const q = searchText.trim().toLocaleLowerCase('ru-RU')
    const start = createdRange?.[0]?.startOf('day')
    const end = createdRange?.[1]?.endOf('day')
    return orders.filter((order) => {
      const textMatch = !q || [order.id, order.title, order.invoice_num, order.client_display_name, order.assigned_to_name, order.created_by_name, order.bitrix_deal_id]
        .some((v) => String(v || '').toLocaleLowerCase('ru-RU').includes(q))
      const assigneeMatch = assignedFilter === undefined || Number(order.assigned_to) === assignedFilter
      const created = order.created_at ? new Date(String(order.created_at).replace(' ', 'T')) : null
      const dateMatch = (!start || (created && created >= start.toDate())) && (!end || (created && created <= end.toDate()))
      return textMatch && assigneeMatch && dateMatch
    })
  }, [orders, searchText, createdRange, assignedFilter])
  const workspaceOrders = useMemo(() => {
    if (!selectedOrder || visibleOrders.some((order) => order.id === selectedOrder.id)) return visibleOrders
    return [selectedOrder, ...visibleOrders]
  }, [visibleOrders, selectedOrder])
  const positionColumnProps = (key: PositionColumnKey, label: string) => ({
    width: `${positionColumnWidths[key]}%`,
    onHeaderCell: () => ({ columnKey: key, onResizeColumn: resizePositionColumn } as any),
    onCell: () => ({ 'data-label': label, 'data-column-key': key, className: `position-cell-${key}` }),
  })

  return (
    <div className="orders-list-page" style={{ padding: '16px 24px', height: '100%', display: 'flex', flexDirection: 'column' }}>
      {/* Шапка раздела */}
      <div className="orders-list-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
        <div>
          <Typography.Title level={4} style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
            <ShoppingOutlined style={{ color: '#2563eb' }} />
            Заказы и производственные партии
          </Typography.Title>
          <Typography.Text type="secondary" style={{ fontSize: 13 }}>
            Формирование КП, управление партиями дверей, простановка дат и пакетная печать документов
          </Typography.Text>
        </div>

        <Space>
          {companyPermissions['orders.manage'] && <Button
            icon={<SyncOutlined />}
            onClick={handleBitrixSync}
            loading={bitrixSyncing}
            style={{ borderColor: '#f97316', color: '#c2410c' }}
          >
            🔄 Загрузить из Bitrix24
          </Button>}
          <Button icon={<ReloadOutlined />} onClick={loadOrders} loading={loading}>
            Обновить
          </Button>
          {companyPermissions['orders.edit'] && <Button type="primary" icon={<PlusOutlined />} onClick={() => setIsCreateOpen(true)}>
            Новый заказ
          </Button>}
        </Space>
      </div>

      {/* Фильтр по стадиям */}
      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        style={{ marginBottom: 12 }}
        items={[
          { key: 'all', label: `Все заказы (${orders.length})` },
          { key: 'new', label: 'Черновики' },
          { key: 'kp_sent', label: 'КП сформировано' },
          { key: 'approved', label: 'Согласовано' },
          { key: 'in_production', label: 'В производстве' },
          { key: 'ready', label: 'Готовы к отгрузке' },
          { key: 'shipped', label: 'Отгружены' },
          { key: 'cancelled', label: 'Отменены' },
          { key: 'archived', label: 'Архив' },
        ]}
      />

      <Space wrap style={{ marginBottom: 12 }}>
        <Input.Search allowClear placeholder="Поиск: заказ, клиент, счёт, ответственный, Bitrix"
          value={searchText} onChange={(e) => setSearchText(e.target.value)} style={{ width: 360, maxWidth: '100%' }} />
        <Select allowClear value={assignedFilter} placeholder="Все ответственные" style={{ width: 220 }} onChange={setAssignedFilter}
          options={managerUsers.map((u) => ({ value: u.id, label: u.full_name || u.username }))} />
        <DatePicker.RangePicker value={createdRange} onChange={(value) => setCreatedRange(value)} placeholder={['Создан с', 'Создан по']} />
        {(searchText || createdRange) && <Typography.Text type="secondary">Найдено: {visibleOrders.length}</Typography.Text>}
      </Space>

      {/* Панель массовых действий со снабжением */}
      {companyPermissions['documents.export'] && selectedOrderIds.length > 0 && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12, borderRadius: 8 }}
          message={
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span>
                Отмечено заказов: <b>{selectedOrderIds.length}</b>
              </span>
              <Space>
                <Button
                  type="primary"
                  icon={<CalculatorOutlined />}
                  onClick={() => {
                    setMaterialsModalOrderIds(selectedOrderIds)
                    setIsMaterialsModalOpen(true)
                  }}
                  style={{ background: '#7c3aed', borderColor: '#7c3aed' }}
                >
                  📊 Сводная ведомость материалов (Снабжение)
                </Button>
                <Button size="small" onClick={() => setSelectedOrderIds([])}>
                  Снять выбор
                </Button>
              </Space>
            </div>
          }
        />
      )}

      {/* Таблица заказов */}
      <div style={{ flex: 1, minHeight: 0, background: '#fff', borderRadius: 8, overflow: 'hidden' }}>
        <Table
          className="orders-table"
          rowSelection={companyPermissions['documents.export'] ? {
            selectedRowKeys: selectedOrderIds,
            onChange: (keys) => setSelectedOrderIds(keys as number[]),
          } : undefined}
          dataSource={visibleOrders}
          columns={columns}
          rowKey="id"
          onRow={(record) => ({
            tabIndex: 0,
            title: 'Открыть карточку заказа',
            onClick: (event) => {
              const target = event.target as HTMLElement
              if (target.closest('button, a, input, label, [role="button"], .ant-table-selection-column, .ant-dropdown')) return
              openOrderDrawer(record.id)
            },
            onKeyDown: (event) => {
              if ((event.key === 'Enter' || event.key === ' ') && event.target === event.currentTarget) {
                event.preventDefault()
                openOrderDrawer(record.id)
              }
            },
          })}
          loading={loading}
          pagination={{ pageSize: 12, showTotal: (total) => `Заказов: ${total}` }}
          scroll={isMobileOrdersList ? undefined : { x: 1450 }}
          size={isMobileOrdersList ? 'small' : 'middle'}
        />
      </div>

      {/* Модальное окно создания заказа */}
      <Modal
        title="Создание нового заказа"
        open={isCreateOpen}
        onCancel={() => setIsCreateOpen(false)}
        footer={null}
        destroyOnHidden
      >
        <Form form={createForm} layout="vertical" onFinish={handleCreateOrder}>
          <Form.Item
            name="title"
            label="Название заказа / Объект"
            rules={[{ required: true, message: 'Укажите название заказа или объект' }]}
          >
            <Input placeholder="Например: ЖК «Панорама», 1 очередь, ДПМ EI60" />
          </Form.Item>
          <Form.Item name="client_name" label="Контрагент / Клиент">
            <Input placeholder="ООО «СтройГрупп» или ФИО покупателя" />
          </Form.Item>
          <Form.Item name="notes" label="Примечания к заказу">
            <Input.TextArea rows={2} placeholder="Особые пожелания, адрес объекта, контактное лицо" />
          </Form.Item>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
            <Button onClick={() => setIsCreateOpen(false)}>Отмена</Button>
            <Button type="primary" htmlType="submit">
              Создать заказ
            </Button>
          </div>
        </Form>
      </Modal>

      {/* Drawer карточки заказа */}
      <Drawer
        title={
          selectedOrder ? (
            <div className="order-workspace-drawer-title">
              <span className="order-workspace-title-text">Заказ #{selectedOrder.id}: {selectedOrder.title || 'Загрузка…'}</span>
              <Tag color={STAGE_LABELS[selectedOrder.stage]?.color} style={{ fontSize: 12 }}>
                {STAGE_LABELS[selectedOrder.stage]?.label}
              </Tag>
              {selectedOrder.bitrix_deal_id ? (
                <a
                  href={`https://bdk31.bitrix24.ru/crm/deal/details/${selectedOrder.bitrix_deal_id}/`}
                  target="_blank"
                  rel="noreferrer"
                >
                  <Tag color="orange" icon={<LinkOutlined />} style={{ cursor: 'pointer' }}>
                    Сделка Bitrix #{selectedOrder.bitrix_deal_id}
                  </Tag>
                </a>
              ) : (
                <Button size="small" type="dashed" icon={<LinkOutlined />} onClick={openLinkDealModal}>
                  Привязать к сделке Bitrix
                </Button>
              )}
            </div>
          ) : 'Заказ'
        }
        extra={
          selectedOrder && canManageAssignments ? (
            <Popconfirm
              title="Удалить заказ безвозвратно?"
              description="Позиции, документы и история стадий будут удалены. Выданные номера шильд останутся в реестре."
              onConfirm={() => handleDeleteOrder(selectedOrder.id)}
              okText="Удалить"
              cancelText="Назад"
              okButtonProps={{ danger: true }}
            >
              <Tooltip title="Удалить заказ безвозвратно"><Button danger icon={<DeleteOutlined />}>Удалить заказ</Button></Tooltip>
            </Popconfirm>
          ) : null
        }
        width="100vw"
        open={!!selectedOrder}
        rootClassName="order-workspace-drawer"
        styles={{ body: { padding: 0, overflow: 'hidden' } }}
        onClose={closeOrderWorkspace}
      >
        {selectedOrder && (
          <div className="order-workspace">
            <aside className="order-workspace-sidebar" aria-label="Переключение заказов">
              <div className="order-workspace-sidebar-heading">
                <div>
                  <Typography.Text strong>Заказы</Typography.Text>
                  <Typography.Text type="secondary" className="order-workspace-count">{workspaceOrders.length}</Typography.Text>
                </div>
                <Button size="small" type="text" onClick={closeOrderWorkspace}>Закрыть</Button>
              </div>
              <div className="order-workspace-order-list">
                {workspaceOrders.map((order) => (
                  <button
                    type="button"
                    key={order.id}
                    className={`order-workspace-order${selectedOrder.id === order.id ? ' is-selected' : ''}`}
                    onClick={() => order.id !== selectedOrder.id && openOrderDrawer(order.id)}
                    aria-current={selectedOrder.id === order.id ? 'page' : undefined}
                  >
                    <span className="order-workspace-order-title">#{order.id} · {order.title || 'Без названия'}</span>
                    <span className="order-workspace-order-client">{order.client_display_name || 'Клиент не указан'}</span>
                    <Tag color={STAGE_LABELS[order.stage]?.color}>{STAGE_LABELS[order.stage]?.label || order.stage || 'Загрузка'}</Tag>
                  </button>
                ))}
                {workspaceOrders.length === 0 && <Empty description="Нет заказов для переключения" />}
              </div>
            </aside>
            <main className="order-workspace-main">
              <div className="order-workspace-content">
                <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            {/* Верхняя выделенная панель выгрузки документов и экспорта */}
            <Card
              size="small"
              style={{ background: '#f8fafc', borderColor: '#cbd5e1', borderRadius: 8, boxShadow: '0 1px 2px rgba(0,0,0,0.05)' }}
              styles={{ body: { padding: '10px 14px' } }}
            >
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center', justifyContent: 'space-between' }}>
                {companyPermissions['documents.export'] && <Space wrap size={8}>
                  <Typography.Text strong style={{ fontSize: 13, color: '#334155', marginRight: 4 }}>
                    📁 Документы заказа:
                  </Typography.Text>
                  <Button
                    icon={<EyeOutlined style={{ color: '#2563eb' }} />}
                    onClick={() => setNaryadModalData({ open: true, index: 0 })}
                    disabled={orderItems.length === 0}
                    style={{ fontWeight: 600, borderColor: '#93c5fd', background: '#eff6ff', color: '#1d4ed8' }}
                  >
                    👁️ Интерактивный наряд
                  </Button>
                  <Button
                    icon={<FileExcelOutlined style={{ color: '#16a34a' }} />}
                    loading={kpDownloading}
                    onClick={handleOpenKpModal}
                    disabled={orderItems.length === 0}
                  >
                    📄 Сводное КП (.xlsx)
                  </Button>
                  <Button
                    icon={<FileExcelOutlined style={{ color: '#2563eb' }} />}
                    loading={naryadsDownloading}
                    onClick={handleDownloadNaryadsZip}
                    disabled={orderItems.length === 0}
                  >
                    📋 Наряды в цех (.zip)
                  </Button>
                  <Button
                    icon={<FileWordOutlined style={{ color: '#2563eb' }} />}
                    loading={pasportsDownloading}
                    onClick={handleDownloadPasportsZip}
                    disabled={orderItems.length === 0}
                  >
                    📜 Паспорта (.zip)
                  </Button>
                  <Button
                    icon={<TagOutlined style={{ color: '#d97706' }} />}
                    onClick={() => setLabelModalData({ open: true, item: orderItems[0], isBatch: true })}
                    disabled={orderItems.length === 0}
                  >
                    🏷️ Этикетки Godex (100×40)
                  </Button>
                  <Button
                    type="primary"
                    icon={<DownloadOutlined />}
                    loading={packageDownloading}
                    onClick={handleDownloadPackageZip}
                    disabled={orderItems.length === 0}
                    style={{ background: '#10b981', borderColor: '#10b981' }}
                  >
                    📦 Полный пакет (ZIP)
                  </Button>
                  {companyPermissions['orders.edit'] && <Button
                    icon={<SendOutlined style={{ color: '#ea580c' }} />}
                    loading={pushingToBitrix}
                    onClick={handlePushToBitrix}
                    disabled={orderItems.length === 0}
                    style={{ borderColor: '#fdba74' }}
                  >
                    📤 Отправить КП в Bitrix
                  </Button>}
                </Space>}

                <Space size={8}>
                  <Button
                    icon={<CalculatorOutlined style={{ color: '#7c3aed' }} />}
                    onClick={() => {
                      if (selectedOrder) {
                        setMaterialsModalOrderIds([selectedOrder.id])
                        setIsMaterialsModalOpen(true)
                      }
                    }}
                    disabled={orderItems.length === 0}
                  >
                    📊 Ведомость
                  </Button>
                  <Button
                    icon={<AppstoreOutlined style={{ color: '#0ea5e9' }} />}
                    onClick={() => navigate(`/steklo?order_id=${selectedOrder.id}`)}
                  >
                    🪟 Стеклопакеты
                  </Button>
                </Space>
              </div>
            </Card>

            {/* Панель сводки и финансовые KPI заказа */}
            <Row gutter={[10, 10]}>
              <Col xs={24} sm={12} md={5}>
                <Card size="small" style={{ height: '100%' }}>
                  <Statistic
                    title="Контрагент / Счёт"
                    value={selectedOrder.client_display_name || 'Не указан'}
                    styles={{ content: { fontSize: 13, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' } }}
                    suffix={<span style={{ fontSize: 11, color: '#64748b' }}>({selectedOrder.invoice_num ? `Счёт №${selectedOrder.invoice_num}` : 'без счёта'})</span>}
                  />
                </Card>
              </Col>
              <Col xs={12} sm={6} md={4}>
                <Card size="small" style={{ height: '100%' }}>
                  <Statistic
                    title="Всего изделий"
                    value={totalDoors}
                    suffix={<span style={{ fontSize: 12, color: '#64748b' }}>шт ({orderItems.length} поз)</span>}
                    styles={{ content: { color: '#2563eb', fontWeight: 700 } }}
                  />
                </Card>
              </Col>
              <Col xs={12} sm={6} md={5}>
                <Card size="small" style={{ height: '100%' }}>
                  <Statistic
                    title="Сумма КП (продажа)"
                    value={totalAmount}
                    suffix="₽"
                    styles={{ content: { color: '#16a34a', fontWeight: 700 } }}
                  />
                </Card>
              </Col>
              <Col xs={12} sm={6} md={5}>
                <Card size="small" style={{ height: '100%' }}>
                  <Statistic
                    title="Себестоимость фабрики"
                    value={totalCost}
                    suffix="₽"
                    styles={{ content: { color: '#475569', fontWeight: 600 } }}
                  />
                </Card>
              </Col>
              <Col xs={12} sm={6} md={5}>
                <Card size="small" style={{ height: '100%', borderColor: marginRub >= 0 ? '#bbf7d0' : '#fecaca', background: marginRub >= 0 ? '#f0fdf4' : '#fef2f2' }}>
                  <Statistic
                    title="Маржинальность"
                    value={marginRub >= 0 ? `+${marginRub.toLocaleString('ru-RU')}` : marginRub.toLocaleString('ru-RU')}
                    suffix={<span style={{ fontSize: 12, fontWeight: 700, color: marginRub >= 0 ? '#15803d' : '#b91c1c' }}>₽ ({marginPercent}%)</span>}
                    styles={{ content: { color: marginRub >= 0 ? '#15803d' : '#b91c1c', fontWeight: 700 } }}
                  />
                </Card>
              </Col>
            </Row>

            {/* Наценка/скидка по заказу в целом */}
            {companyPermissions['orders.edit'] && (
              <Card size="small" title="Наценка / скидка по заказу">
                <Row gutter={[12, 8]} align="middle">
                  <Col xs={12} sm={6} md={5}>
                    <div style={{ fontSize: 12, color: '#475569', marginBottom: 2 }}>Процент на весь заказ</div>
                    <InputNumber
                      style={{ width: '100%' }}
                      value={orderPricing.pct}
                      onChange={(v) => setOrderPricing((prev) => ({ ...prev, pct: Number(v || 0) }))}
                      addonAfter="%"
                    />
                  </Col>
                  <Col xs={12} sm={6} md={5}>
                    <div style={{ fontSize: 12, color: '#475569', marginBottom: 2 }}>Рубли на весь заказ</div>
                    <InputNumber
                      style={{ width: '100%' }}
                      value={orderPricing.rub}
                      onChange={(v) => setOrderPricing((prev) => ({ ...prev, rub: Number(v || 0) }))}
                      addonAfter="₽"
                    />
                  </Col>
                  <Col xs={24} sm={12} md={8}>
                    <Button type="primary" loading={orderPricing.saving} onClick={handleSaveOrderPricing}>
                      Применить ко всем дверям
                    </Button>
                    <div style={{ fontSize: 11, color: '#94a3b8', marginTop: 4 }}>
                      Распределяется пропорционально сумме позиции (цена × количество) поверх наценок по дверям.
                      Отрицательное значение — скидка.
                    </div>
                  </Col>
                </Row>
              </Card>
            )}

            {selectedOrder.archived_at && (
              <Alert type="warning" showIcon message="Заказ находится в архиве" description={`Архивирован: ${selectedOrder.archived_at}${selectedOrder.archived_by_name ? ` · ${selectedOrder.archived_by_name}` : ''}`} />
            )}

            <Card size="small" title="Ответственный менеджер">
              {canManageAssignments ? (
                <Select
                  allowClear
                  showSearch
                  optionFilterProp="label"
                  value={selectedOrder.assigned_to ?? undefined}
                  placeholder="Назначить ответственного"
                  style={{ width: 320, maxWidth: '100%' }}
                  onChange={(value) => handleAssignOrder(value)}
                  options={managerUsers.map((u) => ({ value: u.id, label: `${u.full_name || u.username} · ${u.role}` }))}
                />
              ) : (
                <Typography.Text>{selectedOrder.assigned_to_name || 'Не назначен'}</Typography.Text>
              )}
              {selectedOrder.created_by_name && <Typography.Text type="secondary" style={{ marginLeft: 12 }}>Создал: {selectedOrder.created_by_name}</Typography.Text>}
            </Card>

            {(selectedOrder.kp_generation_stale || selectedOrder.kp_is_stale) && (
              <Alert
                type="warning"
                showIcon
                message={selectedOrder.kp_generation_stale ? 'После изменений требуется новое КП' : 'Новое КП ещё не отмечено как отправленное'}
                description={selectedOrder.kp_generation_stale ? 'Сформируйте актуальную версию, затем отправьте её клиенту или в Bitrix24.' : 'После отправки актуальной версии подтвердите повторную отправку, чтобы продолжить маршрут заказа.'}
              />
            )}
            {selectedOrder.stage === 'new' && !selectedOrder.kp_generated && (
              <Alert type="info" showIcon message="Для передачи заказа дальше сформируйте КП" description="После скачивания свежего КП появится действие для отметки его отправки клиенту." />
            )}
            {stageHistory.length > 0 && (
              <Card size="small" title="История этапов заказа">
                <Timeline items={stageHistory.slice().reverse().map((entry) => ({
                  color: STAGE_LABELS[entry.stage]?.color === 'success' ? 'green' : 'blue',
                  children: <span><b>{STAGE_LABELS[entry.stage]?.label || entry.stage}</b> · {entry.changed_at}{entry.changed_by_name ? ` · ${entry.changed_by_name}` : ''}</span>,
                }))} />
              </Card>
            )}

            {/* Блок производственного планирования */}
            {isApproved ? (
              <Alert
                type="success"
                showIcon
                icon={<CheckCircleOutlined />}
                message={
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <span>
                      Заказ утверждён в производство (Счёт: <b>{selectedOrder.invoice_num || '—'}</b>
                      {selectedOrder.contract_num ? `, Договор: ${selectedOrder.contract_num}` : ''})
                    </span>
                    <Button size="small" icon={<EditOutlined />} onClick={openApproveModal}>
                      Изменить параметры и даты
                    </Button>
                  </div>
                }
                description={
                  <div style={{ marginTop: 6, display: 'flex', flexWrap: 'wrap', gap: 20, fontSize: 13 }}>
                    <div>📅 Запуск: <b>{selectedOrder.launch_date || '—'}</b></div>
                    <div>🛠 Готовность: <b>{selectedOrder.ready_date || '—'}</b></div>
                    <div>🚚 Отгрузка: <b>{selectedOrder.ship_date || '—'}</b></div>
                    <div>🏷 Начальный номер шильды: <b>{selectedOrder.starting_shield_num || '—'}</b></div>
                    {selectedOrder.packing && (() => {
                      const packing = selectedOrder.packing
                      const total = packing.total_doors ?? 0
                      const printedAt = formatUtcDateTime(packing.last_printed_at)
                      const packedAt = formatUtcDateTime(packing.last_packed_at)
                      const fullyPacked = total > 0 && packing.packed_doors === total
                      return (
                        <div>
                          <div>
                            🖨 Напечатано <b>{packing.printed_doors ?? 0} из {total}</b>
                            {printedAt && <span> · {printedAt}{packing.last_printed_by_name ? ' · ' + packing.last_printed_by_name : ''}</span>}
                          </div>
                          <div>
                            📦 Упаковано <b>{packing.packed_doors} из {total}</b>
                            {packedAt && <span> · {packedAt}{packing.last_packed_by_name ? ' · ' + packing.last_packed_by_name : ''}</span>}
                          </div>
                          {packing.batch_count > 1 && <div>Комплектов этикеток: {packing.batch_count}</div>}
                          {selectedOrder.stage === 'in_production' && fullyPacked
                            && <div>Сверьте комплект с заказом и подтвердите готовность.</div>}
                        </div>
                      )
                    })()}
                  </div>
                }
              />
            ) : (
              <Card
                size="small"
                style={{ background: '#f8fafc', borderColor: '#cbd5e1' }}
                title={
                  <Space>
                    <RocketOutlined style={{ color: '#2563eb' }} />
                    <span>Согласование и запуск в производство</span>
                  </Space>
                }
                extra={selectedOrder.stage === 'approved' && ['manager', 'admin', 'director', 'head_sales'].includes(currentRole) && companyPermissions['orders.edit'] ? (
                  <Button
                    type="primary"
                    icon={<CalendarOutlined />}
                    disabled={orderItems.length === 0 || selectedOrder.kp_is_stale || selectedOrder.kp_generation_stale}
                    onClick={openApproveModal}
                  >
                    🚀 Указать сроки и передать в цех
                  </Button>
                ) : null}
              >
                <Typography.Text type="secondary" style={{ fontSize: 13 }}>
                  После согласования КП клиентом укажите номер счёта, номер договора, начальный номер шильды и даты производства. Система автоматически присвоит серийные шильды на каждую дверь и откроет пакетную генерацию нарядов и паспортов.
                </Typography.Text>
              </Card>
            )}

            {stageAction && companyPermissions['orders.edit'] && (selectedOrder.stage !== 'approved' || selectedOrder.kp_is_stale) &&
              (['ready', 'shipped'].includes(stageAction.stage) ? ['production', 'admin', 'director'].includes(currentRole) : ['manager', 'admin', 'director', 'head_sales'].includes(currentRole)) && (
              <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <Popconfirm
                  title={`${stageAction.label}?`}
                  description={selectedOrder.stage === 'new' ? 'Подтвердите, что актуальное КП отправлено клиенту.' : undefined}
                  onConfirm={() => handleStageTransition(selectedOrder.id, stageAction.stage)}
                  okText="Подтвердить"
                  cancelText="Назад"
                >
                  <Button type="primary" disabled={stageAction.stage === 'kp_sent' && (!selectedOrder.kp_generated || selectedOrder.kp_generation_stale)}>
                    {stageAction.label}
                  </Button>
                </Popconfirm>
              </div>
            )}

            {/* Таблица дверей (позиций заказа) */}
            <div className="position-table-heading">
              <div>
                <Typography.Title level={5} style={{ margin: 0 }}>
                  Двери в заказе ({orderItems.length} поз.)
                </Typography.Title>
                <Typography.Text type="secondary" className="position-table-hint">
                  Перетяните границу заголовка, чтобы изменить ширину столбца
                </Typography.Text>
              </div>
              <Space wrap>
                <Button size="small" onClick={() => setPositionColumnWidths(POSITION_COLUMN_DEFAULTS)}>Сбросить ширину</Button>
                {companyPermissions['orders.edit'] && companyPermissions['calculator.pp.calculate'] && (
                  <>
                    <Button
                      type="primary"
                      icon={<PlusOutlined />}
                      onClick={() => navigate(`/calculator?order_id=${selectedOrder.id}`)}
                      style={{ background: '#2563eb', borderColor: '#2563eb', fontWeight: 500 }}
                    >
                      🚪 Добавить дверь
                    </Button>
                    <Button
                      icon={<PlusOutlined />}
                      onClick={() => navigate(`/calculator?order_id=${selectedOrder.id}&variant=framuga`)}
                      style={{ borderColor: '#0284c7', color: '#0284c7', fontWeight: 500, background: '#f0f9ff' }}
                    >
                      🪟 Добавить фрамугу
                    </Button>
                  </>
                )}
              </Space>
            </div>

            <div className="position-table-wrap" ref={positionTableRef}>
              <Table
                className="order-positions-table"
                components={{ header: { cell: ResizableHeaderCell } }}
                tableLayout="fixed"
                dataSource={orderItems}
                rowKey="id"
                loading={loadingItems}
                pagination={false}
                size="small"
                columns={[
                { title: '№', dataIndex: 'item_number', ...positionColumnProps('item_number', '№') },
                {
                  title: 'Конфигурация двери',
                  dataIndex: 'door_description',
                  ...positionColumnProps('door_description', 'Конфигурация двери'),
                  render: (_: string, r: any) => {
                    const title = getOrderItemTitle(r)
                    return (
                      <div
                        onClick={() => setNaryadModalData({ open: true, item: r })}
                        title="Нажмите, чтобы открыть интерактивную карту наряда"
                        style={{ cursor: 'pointer' }}
                      >
                        <Typography.Text strong style={{ color: '#1d4ed8' }}>{title}</Typography.Text>
                        {r.params?.color_ral && (
                          <div style={{ fontSize: 11, color: '#64748b' }}>
                            RAL {r.params.color_ral} · {r.params.opening_side === 'right' ? 'Правая' : 'Левая'} · Металл: {r.params.box_metal_thickness || 1.2}/{r.params.leaf_metal_thickness || 1.2}мм
                          </div>
                        )}
                      </div>
                    );
                  },
                },
                {
                  title: 'Маркировка клиента',
                  dataIndex: 'client_marking',
                  ...positionColumnProps('client_marking', 'Маркировка клиента'),
                  render: (cm: string) => cm ? (
                    <Tag color="cyan" style={{ fontSize: 12, padding: '2px 8px' }}>
                      🏷️ {cm}
                    </Tag>
                  ) : (
                    <span style={{ color: '#cbd5e1' }}>—</span>
                  ),
                },
                {
                  title: 'Размер',
                  ...positionColumnProps('size', 'Размер'),
                  render: (_: any, r: any) => `${r.width}×${r.height} мм`,
                },
                {
                  title: 'Кол-во',
                  dataIndex: 'quantity',
                  ...positionColumnProps('quantity', 'Количество'),
                  render: (q: number) => <b>{q} шт.</b>,
                },
                {
                  title: 'Сборка',
                  key: 'assembly',
                  ...positionColumnProps('assembly', 'Сборка'),
                  render: (_: any, r: any) => {
                    const packing = r.packing
                    if (!packing) {
                      return <span style={{ color: '#cbd5e1' }} title="По этой позиции нет этикеток в комплектах заказа">—</span>
                    }
                    const printedAt = formatUtcDateTime(packing.last_printed_at)
                    const packedAt = formatUtcDateTime(packing.last_packed_at)
                    const fullyPacked = packing.total_doors > 0 && packing.packed_doors === packing.total_doors
                    return (
                      <Tooltip
                        title={
                          <div style={{ fontSize: 12 }}>
                            <div>Печать: {printedAt ? `${printedAt}${packing.last_printed_by_name ? ' · ' + packing.last_printed_by_name : ''}` : 'пока не печаталось'}</div>
                            <div>Упаковка: {packedAt ? `${packedAt}${packing.last_packed_by_name ? ' · ' + packing.last_packed_by_name : ''}` : 'пока не упаковано'}</div>
                          </div>
                        }
                      >
                        <div style={{ fontSize: 12, lineHeight: 1.5, cursor: 'help' }}>
                          <div>🖨 {packing.printed_doors} / {packing.total_doors}</div>
                          <div style={{ color: fullyPacked ? '#16a34a' : undefined, fontWeight: fullyPacked ? 600 : 400 }}>
                            📦 {packing.packed_doors} / {packing.total_doors}
                          </div>
                        </div>
                      </Tooltip>
                    )
                  },
                },
                {
                  title: 'Цена за шт.',
                  dataIndex: 'unit_price',
                  ...positionColumnProps('unit_price', 'Цена за штуку'),
                  render: (p: number, r: any) => (
                    <div>
                      <div>{(p || 0).toLocaleString()} ₽</div>
                      {Number(r.base_unit_price ?? p) !== Number(p) && (
                        <div style={{ fontSize: 10, color: '#94a3b8' }}>
                          база {(r.base_unit_price || 0).toLocaleString()} ₽
                        </div>
                      )}
                    </div>
                  ),
                },
                {
                  title: 'Итого',
                  dataIndex: 'total_price',
                  ...positionColumnProps('total_price', 'Итого'),
                  render: (tp: number) => (
                    <Typography.Text strong style={{ color: '#16a34a' }}>
                      {(tp || 0).toLocaleString()} ₽
                    </Typography.Text>
                  ),
                },
                {
                  title: 'Действия',
                  key: 'actions',
                  ...positionColumnProps('actions', 'Действия'),
                  render: (_: any, r: any) => (
                    <Space size={6}>
                      {companyPermissions['orders.edit'] && companyPermissions['calculator.pp.calculate'] && <Tooltip title="Пересчитать дверь в калькуляторе">
                        <Button
                          size="small"
                          type="primary"
                          ghost
                          icon={<CalculatorOutlined style={{ color: '#2563eb' }} />}
                          onClick={() => navigate(`/calculator?order_id=${selectedOrder.id}&item_id=${r.id}`)}
                        aria-label="Пересчитать дверь"
                        >{positionTableWidth < 1100 ? 'Расчёт' : 'Пересчитать'}</Button>
                      </Tooltip>}
                      <Dropdown
                        trigger={['click']}
                        placement="bottomRight"
                        menu={{
                          items: [
                            { key: 'interactive-naryad', icon: <EyeOutlined style={{ color: '#2563eb' }} />, label: '👁️ Интерактивный наряд' },
                            { key: 'clone', icon: <CopyOutlined />, label: 'Клонировать позицию' },
                            { key: 'scheme', icon: <PictureOutlined />, label: 'Открыть схему полотна' },
                            ...(companyPermissions['orders.edit'] ? [{ key: 'pricing', icon: <EditOutlined />, label: 'Наценка / скидка по двери' }] : []),
                            { key: 'edit-title', icon: <EditOutlined />, label: 'Изменить маркировку' },
                            { type: 'divider' },
                            { key: 'naryad', icon: <FileExcelOutlined />, label: 'Скачать наряд' },
                            { key: 'passport', icon: <FileWordOutlined />, label: 'Скачать паспорт качества' },
                            { key: 'label', icon: <TagOutlined />, label: 'Печать термоэтикетки' },
                            { type: 'divider' },
                            { key: 'delete', danger: true, icon: <DeleteOutlined />, label: 'Удалить позицию' },
                          ],
                          onClick: ({ key }) => {
                            if (key === 'interactive-naryad') setNaryadModalData({ open: true, item: r })
                            if (key === 'clone') setCloneModalData({ open: true, item: r })
                            if (key === 'scheme') navigate(`/door-scheme?context=order_item:${r.id}&params=${encodeURIComponent(JSON.stringify(r.params))}&order_id=${selectedOrder.id}`)
                            if (key === 'pricing') openItemPricing(r)
                            if (key === 'edit-title') handleOpenKpModal()
                            if (key === 'naryad') handleDownloadItemNaryad(r)
                            if (key === 'passport') handleDownloadItemPasport(r.id, r.item_number)
                            if (key === 'label') setLabelModalData({ open: true, item: r, isBatch: false })
                            if (key === 'delete') {
                              Modal.confirm({
                                title: 'Удалить позицию?',
                                content: 'Позиция будет удалена из заказа.',
                                okText: 'Удалить',
                                cancelText: 'Отмена',
                                okButtonProps: { danger: true },
                                onOk: () => handleDeleteItem(r.id),
                              })
                            }
                          },
                        }}
                      >
                        <Button size="small" aria-label="Другие действия с позицией" icon={<MoreOutlined />}>
                          {positionTableWidth < 1100 ? 'Ещё' : 'Действия'}
                        </Button>
                      </Dropdown>
                    </Space>
                  ),
                },
                ]}
              />
            </div>
          </div>
              </div>
            </main>
          </div>
        )}
      </Drawer>

      {/* Модальное окно наценки/скидки по позиции */}
      <Modal
        title={itemPricing.item ? `Цена позиции №${itemPricing.item.item_number}` : 'Цена позиции'}
        open={itemPricing.open}
        onCancel={() => setItemPricing((prev) => ({ ...prev, open: false }))}
        onOk={handleSaveItemPricing}
        confirmLoading={itemPricing.saving}
        okText="Сохранить цену"
        cancelText="Отмена"
        destroyOnHidden
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12, marginTop: 12 }}>
          <div>
            <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 4 }}>Цена до наценок, ₽ за шт.:</div>
            <InputNumber
              min={0}
              step={100}
              style={{ width: '100%' }}
              value={itemPricing.base}
              onChange={(v) => setItemPricing((prev) => ({ ...prev, base: Number(v || 0) }))}
            />
          </div>
          <Row gutter={12}>
            <Col span={12}>
              <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 4 }}>Наценка / скидка, %:</div>
              <InputNumber
                style={{ width: '100%' }}
                value={itemPricing.pct}
                onChange={(v) => setItemPricing((prev) => ({ ...prev, pct: Number(v || 0) }))}
                addonAfter="%"
              />
            </Col>
            <Col span={12}>
              <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 4 }}>Наценка / скидка, ₽ за шт.:</div>
              <InputNumber
                style={{ width: '100%' }}
                value={itemPricing.rub}
                onChange={(v) => setItemPricing((prev) => ({ ...prev, rub: Number(v || 0) }))}
                addonAfter="₽"
              />
            </Col>
          </Row>
          <Alert
            type="info"
            showIcon
            message={`Итого за шт.: ${Math.max(0, Math.round(itemPricing.base * (1 + (itemPricing.pct || 0) / 100) + (itemPricing.rub || 0))).toLocaleString()} ₽`}
            description="Сначала процент от цены, затем рубли. Отрицательное значение — скидка. Наценка/скидка заказа применяется поверх этой цены."
          />
        </div>
      </Modal>

      {/* Модальное окно привязки заказа к сделке Bitrix24 */}
      <Modal
        title="🔗 Привязка заказа к сделке Bitrix24"
        open={isLinkDealModalOpen}
        onCancel={() => setIsLinkDealModalOpen(false)}
        onOk={handleLinkDealSubmit}
        okText="Сохранить привязку"
        cancelText="Отмена"
      >
        <Typography.Paragraph type="secondary" style={{ fontSize: 13 }}>
          Укажите ID сделки из CRM Bitrix24 (например, <b>1720</b>). После привязки вы сможете в 1 клик выгружать сумму и коммерческое предложение прямо в таймлайн сделки.
        </Typography.Paragraph>
        <Form.Item label="ID сделки Bitrix24:">
          <Input
            placeholder="Например: 1720"
            value={manualDealId}
            onChange={(e) => setManualDealId(e.target.value)}
          />
        </Form.Item>
        {loadingRecentDeals ? (
          <Typography.Text type="secondary">Загрузка последних сделок из Bitrix...</Typography.Text>
        ) : recentDeals.length > 0 ? (
          <div>
            <Typography.Text strong style={{ fontSize: 12, display: 'block', marginBottom: 6 }}>
              Последние сделки из воронки Bitrix:
            </Typography.Text>
            <div style={{ maxHeight: 180, overflowY: 'auto', border: '1px solid #f1f5f9', borderRadius: 6 }}>
              {recentDeals.map((d: any) => (
                <div
                  key={d.ID}
                  onClick={() => setManualDealId(String(d.ID))}
                  style={{
                    padding: '6px 10px',
                    borderBottom: '1px solid #f1f5f9',
                    cursor: 'pointer',
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    background: manualDealId === String(d.ID) ? '#eff6ff' : 'transparent',
                  }}
                >
                  <span style={{ fontSize: 13, fontWeight: manualDealId === String(d.ID) ? 600 : 400 }}>
                    #{d.ID} · {d.TITLE}
                  </span>
                  <Tag color="blue">{d.STAGE_ID}</Tag>
                </div>
              ))}
            </div>
          </div>
        ) : null}
      </Modal>

      {/* Модальное окно утверждения КП и дат производства */}
      <Modal
        title={isApproved ? "Параметры производства заказа" : "Утверждение заказа и параметры производства"}
        open={isApproveOpen}
        onCancel={() => setIsApproveOpen(false)}
        footer={null}
        destroyOnHidden
      >
        <Form form={approveForm} layout="vertical" onFinish={handleApproveSubmit}>
          <Row gutter={12}>
            <Col span={12}>
              <Form.Item
                name="invoice_num"
                label="Номер счёта / наряда"
                rules={[{ required: true, message: 'Укажите номер счёта' }]}
              >
                <Input placeholder="СЧ-0045" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item
                name="contract_num"
                label="Номер договора (опционально)"
              >
                <Input placeholder="№ 14/26 от 02.11.2026" />
              </Form.Item>
            </Col>
          </Row>

          <Row gutter={12}>
            <Col span={12}>
              <Form.Item
                name="starting_shield_num"
                label="Начальный номер шильды"
                rules={[{ required: true, message: 'Укажите начальный номер' }]}
                help="Например, 0501. Каждой двери будет присвоен свой серийный номер."
              >
                <Input placeholder="0501" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item
                name="launch_date"
                label="Дата запуска"
                rules={[{ required: true, message: 'Укажите дату' }]}
              >
                <Input placeholder="02.11.2026" />
              </Form.Item>
            </Col>
          </Row>

          <Row gutter={12}>
            <Col span={12}>
              <Form.Item
                name="ready_date"
                label="Дата готовности"
                rules={[{ required: true, message: 'Укажите дату' }]}
              >
                <Input placeholder="12.11.2026" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item
                name="ship_date"
                label="Дата отгрузки"
                rules={[{ required: true, message: 'Укажите дату' }]}
              >
                <Input placeholder="14.11.2026" />
              </Form.Item>
            </Col>
          </Row>

          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 12 }}>
            <Button onClick={() => setIsApproveOpen(false)}>Отмена</Button>
            <Button type="primary" htmlType="submit" style={{ background: '#10b981', borderColor: '#10b981' }}>
              {isApproved ? "Сохранить параметры" : "🚀 Утвердить и запустить в производство"}
            </Button>
          </div>
        </Form>
      </Modal>
      {/* Модальное окно настройки КП перед скачиванием */}
      <Modal
        title={
          <Space>
            <FileExcelOutlined style={{ color: '#16a34a' }} />
            <span>Параметры коммерческого предложения (КП)</span>
          </Space>
        }
        open={isKpModalOpen}
        onCancel={() => setIsKpModalOpen(false)}
        width={860}
        footer={[
          <Button key="cancel" onClick={() => setIsKpModalOpen(false)}>
            Отмена
          </Button>,
          <Button key="save" loading={kpSaving} onClick={saveKpItemsTitles}>
            Сохранить названия
          </Button>,
          <Button
            key="download"
            type="primary"
            loading={kpSaving || kpDownloading}
            onClick={handleSaveAndDownloadKp}
            style={{ background: '#10b981', borderColor: '#10b981' }}
            icon={<FileExcelOutlined />}
          >
            Сформировать и скачать КП (.xlsx)
          </Button>,
        ]}
      >
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 16 }}
          message="Наименования дверей и клиентские маркировки в КП"
          description={
            <div style={{ fontSize: 13, lineHeight: '1.5' }}>
              <div>• <b>Наше наименование:</b> заводское паспортное обозначение (ГОСТ). При необходимости скорректируйте.</div>
              <div>• <b>Пометка / маркировка клиента:</b> обозначение двери по проекту или ТЗ клиента (например: <i>«ДВ-1», «Поз. 4 по проекту»</i>).</div>
              <div>• <b>Кол-во фрамуг:</b> фрамуга над дверью идёт в КП отдельной связанной позицией сразу под дверью, её цена выделена из цены двери. Количество по умолчанию равно количеству дверей — при необходимости скорректируйте.</div>
              <div style={{ marginTop: 6, color: '#d97706', fontWeight: 600 }}>
                💡 Если пометка клиента не указана ни для одной двери, столбец автоматически исключается из файла Excel КП. Если заполнена хотя бы для одной — столбец выводится в таблице КП.
              </div>
            </div>
          }
        />

        <Table
          dataSource={kpItemsData}
          rowKey="id"
          pagination={false}
          size="small"
          columns={[
            {
              title: '№',
              dataIndex: 'item_number',
              width: 45,
            },
            {
              title: 'Наше наименование двери (в КП)',
              dataIndex: 'door_description',
              render: (val: string, r: any) => (
                <Input
                  value={val}
                  onChange={(e) => handleKpItemChange(r.id, 'door_description', e.target.value)}
                  placeholder="ДПМ1-н-EI60..."
                />
              ),
            },
            {
              title: 'Пометка / маркировка клиента',
              dataIndex: 'client_marking',
              width: 260,
              render: (val: string, r: any) => (
                <Input
                  value={val}
                  onChange={(e) => handleKpItemChange(r.id, 'client_marking', e.target.value)}
                  placeholder="Например: Д-1, Поз. 3..."
                  allowClear
                />
              ),
            },
            {
              title: 'Кол-во фрамуг',
              dataIndex: 'framuga_qty',
              width: 130,
              render: (val: any, r: any) => (r.has_framuga ? (
                <InputNumber
                  min={0}
                  value={val}
                  onChange={(v) => handleKpItemChange(r.id, 'framuga_qty', v ?? 0)}
                  style={{ width: '100%' }}
                />
              ) : (
                <span style={{ color: '#94a3b8' }}>—</span>
              )),
            },
            {
              title: 'Параметры',
              width: 120,
              render: (_: any, r: any) => (
                <span style={{ fontSize: 12, color: '#64748b' }}>
                  {r.width}×{r.height} мм<br /><b>{r.quantity} шт.</b>
                </span>
              ),
            },
          ]}
        />
      </Modal>

      {/* Модальное окно термоэтикетки для Godex 500 */}
      <LabelPrintModal
        open={labelModalData.open}
        onClose={() => setLabelModalData({ open: false })}
        params={labelModalData.item?.params}
        orderNum={selectedOrder?.invoice_num || (selectedOrder ? `З-${selectedOrder.id}` : '1')}
        doorNum={
          selectedOrder?.starting_shield_num
            ? String(parseInt(selectedOrder.starting_shield_num, 10) + (labelModalData.item?.item_number || 1) - 1).padStart(4, '0')
            : String(labelModalData.item?.item_number || 1)
        }
        clientMarking={labelModalData.item?.client_marking || ''}
        doorDescription={labelModalData.item?.door_description || ''}
        orderId={selectedOrder?.id}
        isBatch={labelModalData.isBatch}
        totalDoors={totalDoors}
      />

      {/* Модальное окно сводной ведомости потребности в материалах */}
      <MaterialsSummaryModal
        open={isMaterialsModalOpen}
        onClose={() => setIsMaterialsModalOpen(false)}
        orderIds={materialsModalOrderIds}
      />

      {/* Модальное окно быстрого клонирования позиции */}
      <ClonePositionModal
        open={cloneModalData.open}
        onClose={() => setCloneModalData({ open: false, item: null })}
        item={cloneModalData.item}
        orderId={selectedOrder?.id}
        onSuccess={() => {
          if (selectedOrder) openOrderDrawer(selectedOrder.id)
        }}
      />

      {/* Интерактивная карточка наряда */}
      <InteractiveNaryadModal
        open={naryadModalData.open}
        onClose={() => setNaryadModalData({ open: false })}
        order={selectedOrder ? { ...selectedOrder, items: orderItems } : null}
        initialItemId={naryadModalData.item?.id}
        initialItemIndex={naryadModalData.index}
        canExportDocuments={!!companyPermissions['documents.export']}
        onOpenLabelModal={(_orderId, item) => {
          setLabelModalData({ open: true, item, isBatch: false })
        }}
      />

      <GlazingPositionDialog
        open={!!naryadPositionRequest}
        title={naryadPositionRequest?.mode === 'single' ? 'Положение стекла для наряда' : 'Положение стекла для документов'}
        items={naryadPositionRequest?.items || []}
        onCancel={() => setNaryadPositionRequest(null)}
        onConfirm={confirmNaryadPositions}
        confirmLoading={naryadsDownloading || packageDownloading}
      />

    </div>
  )
}
