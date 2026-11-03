import { useState, useEffect, useCallback } from 'react'
import {
  Table,
  Button,
  Tag,
  Drawer,
  Modal,
  Form,
  Input,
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
} from 'antd'
import {
  PlusOutlined,
  ShoppingOutlined,
  FileExcelOutlined,
  DownloadOutlined,
  CheckCircleOutlined,
  DeleteOutlined,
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
} from '@ant-design/icons' 
import LabelPrintModal from '../components/LabelPrintModal'
import MaterialsSummaryModal from '../components/MaterialsSummaryModal'
import ClonePositionModal from '../components/ClonePositionModal'
import { CopyOutlined } from '@ant-design/icons'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'

const STAGE_LABELS: Record<string, { label: string; color: string }> = {
  new: { label: 'Черновик', color: 'default' },
  kp_sent: { label: 'КП сформировано', color: 'processing' },
  approved: { label: 'Согласовано', color: 'cyan' },
  in_production: { label: 'В производстве', color: 'purple' },
  ready: { label: 'Готов к отгрузке', color: 'warning' },
  shipped: { label: 'Отгружен', color: 'success' },
  cancelled: { label: 'Отменён', color: 'error' },
}

function getDoorDesignation(params: any): string {
  if (!params) return ''
  const isLuke = ['lpm', 'lpm_ei60', 'ltm'].includes(params.door_type) || params.is_luke || ['lpm_ei60', 'ltm'].includes(params.pp_class)
  const hasGlazing = params.glazing_type && params.glazing_type !== 'none'
  const panels = Number(params.panels || 1)
  const opLetter = params.opening === 'inner' ? 'в' : 'н'
  const prefix = isLuke ? (hasGlazing ? 'ЛПМО' : 'ЛПМ') : (hasGlazing ? 'ДПМО' : 'ДПМ')
  let rating = 'EI60'
  const dt = (params.door_type || params.pp_class || '').toLowerCase()
  if (dt.includes('eiws60')) rating = 'EIWS60'
  else if (dt.includes('eis60')) rating = 'EIS60'
  else if (dt.includes('ei60')) rating = 'EI60'
  const h = params.height || 2100
  const w = params.width || 900
  let res = `${prefix}${panels}-${opLetter}-${rating}-${h}х${w}`
  if (panels === 2 && params.working_leaf_width) {
    res += ` (раб. ${params.working_leaf_width})`
  }
  return res
}

export default function OrdersPage() {
  const navigate = useNavigate()
  const [orders, setOrders] = useState<any[]>([])
  const [loading, setLoading] = useState(false)
  const [activeTab, setActiveTab] = useState('all')

  // Карточка выбранного заказа
  const [selectedOrder, setSelectedOrder] = useState<any | null>(null)
  const [orderItems, setOrderItems] = useState<any[]>([])
  const [loadingItems, setLoadingItems] = useState(false)

  // Модальные окна
  const [isCreateOpen, setIsCreateOpen] = useState(false)
  const [isApproveOpen, setIsApproveOpen] = useState(false)
  const [packageDownloading, setPackageDownloading] = useState(false)
  const [naryadsDownloading, setNaryadsDownloading] = useState(false)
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

  const [createForm] = Form.useForm()
  const [approveForm] = Form.useForm()

  // Загрузка списка заказов
  const loadOrders = useCallback(async () => {
    setLoading(true)
    try {
      const stageParam = activeTab === 'all' ? undefined : activeTab
      const { data } = await api.get('/api/orders', { params: { stage: stageParam } })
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

  // Загрузка деталей и позиций выбранного заказа
  const openOrderDrawer = async (orderId: number) => {
    setLoadingItems(true)
    try {
      const { data } = await api.get(`/api/orders/${orderId}`)
      setSelectedOrder(data.order)
      setOrderItems(data.items || [])
    } catch (e: any) {
      message.error(`Ошибка открытия заказа: ${e?.message || e}`)
    } finally {
      setLoadingItems(false)
    }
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

  // Удаление заказа
  const handleDeleteOrder = async (orderId: number) => {
    try {
      await api.delete(`/api/orders/${orderId}`)
      message.success('Заказ удален')
      if (selectedOrder?.id === orderId) {
        setSelectedOrder(null)
      }
      loadOrders()
    } catch (e: any) {
      message.error(`Ошибка удаления: ${e?.message || e}`)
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
  const handleDownloadItemNaryad = async (itemId: number, itemNum: number) => {
    if (!selectedOrder) return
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
      const defTitle = (it.door_description && (it.door_description.startsWith('ДПМ') || it.door_description.startsWith('ЛПМ')))
        ? it.door_description
        : (getDoorDesignation(it.params) || it.door_description || `Дверь ${it.width}х${it.height}`)
      return {
        id: it.id,
        item_number: it.item_number,
        door_description: defTitle,
        client_marking: it.client_marking || '',
        width: it.width,
        height: it.height,
        quantity: it.quantity,
      }
    })
    setKpItemsData(initial)
    setIsKpModalOpen(true)
  }

  const handleKpItemChange = (id: number, field: 'door_description' | 'client_marking', value: string) => {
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

  const columns = [
    {
      title: '№',
      dataIndex: 'id',
      key: 'id',
      width: 70,
      render: (id: number) => (
        <Typography.Text strong style={{ color: '#2563eb' }}>
          #{id}
        </Typography.Text>
      ),
    },
    {
      title: 'Номер счёта',
      dataIndex: 'invoice_num',
      key: 'invoice_num',
      width: 110,
      render: (v: string) => v ? <Tag color="blue">{v}</Tag> : <span style={{ color: '#94a3b8' }}>—</span>,
    },
    {
      title: 'Сделка Bitrix',
      dataIndex: 'bitrix_deal_id',
      key: 'bitrix_deal_id',
      width: 130,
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
      render: (text: string, r: any) => (
        <a onClick={() => openOrderDrawer(r.id)} style={{ fontWeight: 600, color: '#1e293b' }}>
          {text}
        </a>
      ),
    },
    {
      title: 'Контрагент',
      dataIndex: 'client_display_name',
      key: 'client_display_name',
      width: 170,
    },
    {
      title: 'Статус',
      dataIndex: 'stage',
      key: 'stage',
      width: 140,
      render: (st: string) => {
        const info = STAGE_LABELS[st] || { label: st, color: 'default' }
        return <Tag color={info.color}>{info.label}</Tag>
      },
    },
    {
      title: 'Позиции',
      key: 'positions',
      width: 120,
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
      width: 120,
      render: (_: any, r: any) => (
        <Space size={6}>
          <Tooltip title="Открыть карточку заказа">
            <Button size="small" icon={<EyeOutlined />} onClick={() => openOrderDrawer(r.id)} />
          </Tooltip>
          <Popconfirm
            title="Удалить заказ?"
            description="Все привязанные позиции будут удалены."
            onConfirm={() => handleDeleteOrder(r.id)}
            okText="Да"
            cancelText="Нет"
          >
            <Button size="small" danger icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      ),
    },
  ]

  const totalDoors = orderItems.reduce((acc, it) => acc + (it.quantity || 1), 0)
  const totalAmount = orderItems.reduce((acc, it) => acc + ((it.unit_price || 0) * (it.quantity || 1)), 0)
  const isApproved = selectedOrder && ['approved', 'in_production', 'ready', 'shipped'].includes(selectedOrder.stage)

  return (
    <div style={{ padding: '16px 24px', height: '100%', display: 'flex', flexDirection: 'column' }}>
      {/* Шапка раздела */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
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
          <Button
            icon={<SyncOutlined />}
            onClick={handleBitrixSync}
            loading={bitrixSyncing}
            style={{ borderColor: '#f97316', color: '#c2410c' }}
          >
            🔄 Загрузить из Bitrix24
          </Button>
          <Button icon={<ReloadOutlined />} onClick={loadOrders} loading={loading}>
            Обновить
          </Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setIsCreateOpen(true)}>
            Новый заказ
          </Button>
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
          { key: 'in_production', label: 'В производстве' },
          { key: 'ready', label: 'Готовы к отгрузке' },
          { key: 'shipped', label: 'Отгружены' },
        ]}
      />

      {/* Панель массовых действий со снабжением */}
      {selectedOrderIds.length > 0 && (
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
          rowSelection={{
            selectedRowKeys: selectedOrderIds,
            onChange: (keys) => setSelectedOrderIds(keys as number[]),
          }}
          dataSource={orders}
          columns={columns}
          rowKey="id"
          loading={loading}
          pagination={{ pageSize: 12 }}
          size="middle"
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
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
              <span style={{ fontSize: 16, fontWeight: 700 }}>Заказ #{selectedOrder.id}: {selectedOrder.title}</span>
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
        width={1120}
        open={!!selectedOrder}
        onClose={() => setSelectedOrder(null)}
      >
        {selectedOrder && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            {/* Верхняя выделенная панель выгрузки документов и экспорта */}
            <Card
              size="small"
              style={{ background: '#f8fafc', borderColor: '#cbd5e1', borderRadius: 8, boxShadow: '0 1px 2px rgba(0,0,0,0.05)' }}
              styles={{ body: { padding: '10px 14px' } }}
            >
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center', justifyContent: 'space-between' }}>
                <Space wrap size={8}>
                  <Typography.Text strong style={{ fontSize: 13, color: '#334155', marginRight: 4 }}>
                    📁 Документы заказа:
                  </Typography.Text>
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
                  <Button
                    icon={<SendOutlined style={{ color: '#ea580c' }} />}
                    loading={pushingToBitrix}
                    onClick={handlePushToBitrix}
                    disabled={orderItems.length === 0}
                    style={{ borderColor: '#fdba74' }}
                  >
                    📤 Отправить КП в Bitrix
                  </Button>
                </Space>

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

            {/* Панель сводки */}
            <Row gutter={12}>
              <Col span={6}>
                <Card size="small">
                  <Statistic title="Контрагент" value={selectedOrder.client_display_name || 'Не указан'} styles={{ content: { fontSize: 14 } }} />
                </Card>
              </Col>
              <Col span={6}>
                <Card size="small">
                  <Statistic title="Всего дверей" value={totalDoors} suffix="шт" styles={{ content: { color: '#2563eb' } }} />
                </Card>
              </Col>
              <Col span={6}>
                <Card size="small">
                  <Statistic title="Сумма КП" value={totalAmount} suffix="₽" styles={{ content: { color: '#16a34a' } }} />
                </Card>
              </Col>
              <Col span={6}>
                <Card size="small">
                  <Statistic title="Номер счёта" value={selectedOrder.invoice_num || 'Не присвоен'} styles={{ content: { fontSize: 15 } }} />
                </Card>
              </Col>
            </Row>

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
                extra={
                  <Button
                    type="primary"
                    icon={<CalendarOutlined />}
                    disabled={orderItems.length === 0}
                    onClick={openApproveModal}
                  >
                    🚀 Утвердить КП и передать в цех
                  </Button>
                }
              >
                <Typography.Text type="secondary" style={{ fontSize: 13 }}>
                  После согласования КП клиентом укажите номер счёта, номер договора, начальный номер шильды и даты производства. Система автоматически присвоит серийные шильды на каждую дверь и откроет пакетную генерацию нарядов и паспортов.
                </Typography.Text>
              </Card>
            )}

            {/* Таблица дверей (позиций заказа) */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <Typography.Title level={5} style={{ margin: 0 }}>
                Двери в заказе ({orderItems.length} поз.)
              </Typography.Title>
              <Button
                type="dashed"
                icon={<PlusOutlined />}
                onClick={() => navigate(`/calculator?order_id=${selectedOrder.id}`)}
              >
                ➕ Рассчитать и добавить дверь
              </Button>
            </div>

            <Table
              dataSource={orderItems}
              rowKey="id"
              loading={loadingItems}
              pagination={false}
              size="small"
              scroll={{ x: 1020 }}
              columns={[
                { title: '№', dataIndex: 'item_number', width: 45 },
                {
                  title: 'Конфигурация двери',
                  dataIndex: 'door_description',
                  render: (desc: string, r: any) => {
                    const title = (desc && (desc.startsWith('ДПМ') || desc.startsWith('ЛПМ'))) ? desc : (getDoorDesignation(r.params) || desc);
                    return (
                      <div>
                        <Typography.Text strong>{title}</Typography.Text>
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
                  width: 150,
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
                  width: 100,
                  render: (_: any, r: any) => `${r.width}×${r.height} мм`,
                },
                {
                  title: 'Кол-во',
                  dataIndex: 'quantity',
                  width: 75,
                  render: (q: number) => <b>{q} шт.</b>,
                },
                {
                  title: 'Цена за шт.',
                  dataIndex: 'unit_price',
                  width: 110,
                  render: (p: number) => `${(p || 0).toLocaleString()} ₽`,
                },
                {
                  title: 'Итого',
                  dataIndex: 'total_price',
                  width: 120,
                  render: (tp: number) => (
                    <Typography.Text strong style={{ color: '#16a34a' }}>
                      {(tp || 0).toLocaleString()} ₽
                    </Typography.Text>
                  ),
                },
                {
                  title: 'Действия',
                  key: 'actions',
                  width: 270,
                  fixed: 'right',
                  render: (_: any, r: any) => (
                    <Space size={3}>
                      <Tooltip title="Пересчитать дверь в калькуляторе">
                        <Button
                          size="small"
                          type="primary"
                          ghost
                          icon={<CalculatorOutlined style={{ color: '#2563eb' }} />}
                          onClick={() => navigate(`/calculator?order_id=${selectedOrder.id}&item_id=${r.id}`)}
                        />
                      </Tooltip>
                      <Tooltip title="Быстро клонировать позицию (сменить размер/сторону)">
                        <Button
                          size="small"
                          icon={<CopyOutlined style={{ color: '#1890ff' }} />}
                          onClick={() => setCloneModalData({ open: true, item: r })}
                        />
                      </Tooltip>
                      <Tooltip title="Интерактивная схема полотна (сдвиг окна / решеток мышью)">
                        <Button
                          size="small"
                          icon={<PictureOutlined style={{ color: '#10b981' }} />}
                          onClick={() => navigate(`/door-scheme?context=order_item:${r.id}&params=${encodeURIComponent(JSON.stringify(r.params))}&order_id=${selectedOrder.id}`)}
                        />
                      </Tooltip>
                      <Tooltip title="Изменить наименование / маркировку клиента">
                        <Button
                          size="small"
                          icon={<EditOutlined style={{ color: '#475569' }} />}
                          onClick={handleOpenKpModal}
                        />
                      </Tooltip>
                      <Tooltip title="Скачать наряд на производство этой двери (.xlsx)">
                        <Button
                          size="small"
                          icon={<FileExcelOutlined style={{ color: '#16a34a' }} />}
                          onClick={() => handleDownloadItemNaryad(r.id, r.item_number)}
                        />
                      </Tooltip>
                      <Tooltip title="Скачать паспорт качества этой двери (.docx)">
                        <Button
                          size="small"
                          icon={<FileWordOutlined style={{ color: '#2563eb' }} />}
                          onClick={() => handleDownloadItemPasport(r.id, r.item_number)}
                        />
                      </Tooltip>
                      <Tooltip title="Термоэтикетка 100х40 (Godex 500)">
                        <Button
                          size="small"
                          icon={<TagOutlined style={{ color: '#d97706' }} />}
                          onClick={() => setLabelModalData({ open: true, item: r, isBatch: false })}
                        />
                      </Tooltip>
                      <Popconfirm
                        title="Удалить позицию?"
                        onConfirm={() => handleDeleteItem(r.id)}
                        okText="Да"
                        cancelText="Нет"
                      >
                        <Button size="small" danger icon={<DeleteOutlined />} />
                      </Popconfirm>
                    </Space>
                  ),
                },
              ]}
            />
          </div>
        )}
      </Drawer>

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

    </div>
  )
}
