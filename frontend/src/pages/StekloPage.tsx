import { useState, useEffect, useRef } from 'react'
import {
  Card,
  Tabs,
  Table,
  Button,
  Space,
  Typography,
  message,
  Modal,
  Input,
  InputNumber,
  Select,
  Tag,
  Divider,
  Alert,
  Row,
  Col,
  Statistic,
  Badge,
  Descriptions,
  Popconfirm,
  Checkbox,
  Radio,
  Tooltip,
} from 'antd'
import {
  FileExcelOutlined,
  PlusOutlined,
  DeleteOutlined,
  DownloadOutlined,
  SendOutlined,
  ImportOutlined,
  AppstoreOutlined,
  SettingOutlined,
  CalculatorOutlined,
  ShoppingCartOutlined,
  HistoryOutlined,
  FolderOpenOutlined,
  EyeOutlined,
  ReloadOutlined,
  CopyOutlined,
  BranchesOutlined,
} from '@ant-design/icons'
import { getCurrentUser } from '../App'
import {
  stekloApi,
  type StekloCatalog,
  type StekloRowItem,
  type CalculateStekloResponse,
  type SheetPacking,
} from '../api'
import axios from 'axios'
import { useSearchParams } from 'react-router-dom'
import './StekloPage.css'

const { Title, Text, Paragraph } = Typography

export default function StekloPage() {
  const [searchParams] = useSearchParams()
  const [activeTab, setActiveTab] = useState(() => {
    const access = getCurrentUser()?.companies?.find((company: any) => company.code === 'fire_doors')
    const permissions = access?.permissions || {}
    return permissions['glass.request'] ? 'sales'
      : permissions['production.view'] ? 'production'
        : permissions['history.view'] ? 'history'
          : 'settings'
  })
  const [loading, setLoading] = useState(false)
  const [catalog, setCatalog] = useState<StekloCatalog | null>(null)

  // --- Состояние вкладки «Заказ стеклопакетов (Продажи)» ---
  const [salesOrderNo, setSalesOrderNo] = useState('')
  const [salesNote, setSalesNote] = useState('')
  const [salesRows, setSalesRows] = useState<StekloRowItem[]>([])

  // Модалка импорта остекления из заказа дверей
  const [isImportDoorModalOpen, setIsImportDoorModalOpen] = useState(false)
  const [doorOrdersList, setDoorOrdersList] = useState<any[]>([])
  const [selectedDoorOrderId, setSelectedDoorOrderId] = useState<number | null>(null)
  const [extractedGlazingPreview, setExtractedGlazingPreview] = useState<any>(null)
  const [extractingGlazing, setExtractingGlazing] = useState(false)

  const isFacetEligible = (g: string) => {
    if (!g) return false
    const s = g.trim().toLowerCase().replace('grey', 'gray')
    if (s === '5m1' || s === '5м1') return true
    return s === '6 comfort gray' || s === '6cg'
  }

  // Конструктор новой позиции
  const [packetType, setPacketType] = useState('Противопожарный')
  const [constructorTarget, setConstructorTarget] = useState<'request' | 'production'>(() => {
    const user = getCurrentUser()
    const fireAccess = user?.companies?.find((company: any) => company.code === 'fire_doors')
    return user?.platform_admin || fireAccess?.permissions?.['glass.request'] ? 'request' : 'production'
  })
  const [cGlasses, setCGlasses] = useState<string[]>(['4М1', '4М1'])
  const [cSpacers, setCSpacers] = useState<string[]>(['16'])
  const [cTempers, setCTempers] = useState<string[]>(['', ''])
  const [cFacets, setCFacets] = useState<boolean[]>([false, false])
  const [cGelType, setCGelType] = useState<string>('refra01')
  const [cWidth, setCWidth] = useState<number>(330)
  const [cHeight, setCHeight] = useState<number>(1430)
  const [cQty, setCQty] = useState<number>(1)
  const [currentFormula, setCurrentFormula] = useState('4М1-16-4М1')
  const [standaloneResult, setStandaloneResult] = useState<CalculateStekloResponse | null>(null)
  const [standaloneCalculating, setStandaloneCalculating] = useState(false)

  // Текущий пользователь и права доступа
  const [currentUser] = useState<any>(getCurrentUser())
  const stekloCompany = currentUser?.companies?.find((company: any) => company.code === 'fire_doors')
  const hasStekloPermission = (permission: string) => !!currentUser?.platform_admin || !!stekloCompany?.permissions?.[permission]
  const canRequestGlass = hasStekloPermission('glass.request')
  const canViewProdCalc = hasStekloPermission('production.view')
  const canViewHistory = hasStekloPermission('history.view')
  const canViewSettings = hasStekloPermission('settings.view')
  const canEditSettings = hasStekloPermission('settings.edit')
  const canManageProduction = hasStekloPermission('production.manage')
  const canViewDoorOrders = hasStekloPermission('orders.view')
  const canExportDocuments = hasStekloPermission('documents.export')

  // --- Состояние вкладки «Калькулятор (Производство)» ---
  const [pendingOrders, setPendingOrders] = useState<any[]>([])
  const [importingOrderId, setImportingOrderId] = useState<number | null>(null)
  const [prodRows, setProdRows] = useState<StekloRowItem[]>([])
  const [prodMarkupPct, setProdMarkupPct] = useState<number>(0)
  const [combinedBatchMode, setCombinedBatchMode] = useState(false)
  const [calcResult, setCalcResult] = useState<CalculateStekloResponse | null>(null)
  const [calculating, setCalculating] = useState(false)
  const [calcError, setCalcError] = useState('')
  const calculationRequestId = useRef(0)

  // Мультиселект и объединение заказов в сводную партию
  const [selectedPendingOrderIds, setSelectedPendingOrderIds] = useState<number[]>([])
  const [expandedPendingOrderIds, setExpandedPendingOrderIds] = useState<number[]>([])
  const [isMergeBatchModalOpen, setIsMergeBatchModalOpen] = useState(false)
  const [mergeBatchName, setMergeBatchName] = useState('')
  const [mergeMode, setMergeMode] = useState<'replace' | 'append'>('replace')
  const [mergingBatch, setMergingBatch] = useState(false)

  // --- Состояние вкладки «Справочник цен и нормативов» ---
  const [settingsCatalog, setSettingsCatalog] = useState<any[]>([])
  const [settingsOverrides, setSettingsOverrides] = useState<Record<string, any>>({})
  const [savingSettings, setSavingSettings] = useState(false)
  const [settingsDirty, setSettingsDirty] = useState(false)
  const [settingsSearchQuery, setSettingsSearchQuery] = useState('')

  // --- Состояние вкладки «Раскрой» ---
  const [selectedSheetIndex, setSelectedSheetIndex] = useState(0)

  // --- Состояние вкладки «История и архив» ---
  const [reportsHistory, setReportsHistory] = useState<any[]>([])
  const [loadingReportsHistory, setLoadingReportsHistory] = useState(false)
  const [ordersArchive, setOrdersArchive] = useState<any[]>([])
  const [loadingOrdersArchive, setLoadingOrdersArchive] = useState(false)
  const [archiveSearchQuery, setArchiveSearchQuery] = useState('')
  const [viewOrderModal, setViewOrderModal] = useState<any | null>(null)

  // Загрузка начальных данных
  const loadInitialData = async () => {
    setLoading(true)
    try {
      if (canRequestGlass || canViewProdCalc) {
        const cat = await stekloApi.getCatalog()
        setCatalog(cat)
      }
      if (canViewProdCalc) await loadPendingOrders()
      if (canViewSettings) await loadSettings()
      if (canViewHistory) {
        await loadReportsHistory()
        await loadOrdersArchive()
      }
    } catch (err: any) {
      message.error('Ошибка загрузки данных стеклопакетов: ' + (err.response?.data?.detail || err.message))
    } finally {
      setLoading(false)
    }
  }

  const loadReportsHistory = async () => {
    setLoadingReportsHistory(true)
    try {
      const data = await stekloApi.getReportsHistory()
      setReportsHistory(data || [])
    } catch (err) {
      console.error(err)
    } finally {
      setLoadingReportsHistory(false)
    }
  }

  const loadOrdersArchive = async (query?: string) => {
    setLoadingOrdersArchive(true)
    try {
      const data = await stekloApi.getOrdersArchive(query)
      setOrdersArchive(data || [])
    } catch (err) {
      console.error(err)
    } finally {
      setLoadingOrdersArchive(false)
    }
  }

  const loadPendingOrders = async () => {
    try {
      const orders = await stekloApi.getPendingOrders()
      setPendingOrders(orders || [])
    } catch (err) {
      console.error(err)
    }
  }

  const loadSettings = async () => {
    try {
      const res = await stekloApi.getSettings()
      setSettingsCatalog(res.catalog || [])
      setSettingsOverrides(res.overrides || {})
      setSettingsDirty(false)
    } catch (err) {
      console.error(err)
    }
  }

  useEffect(() => {
    if (!canRequestGlass || !hasStekloPermission('orders.view')) return
    const doorOrderId = searchParams.get('order_id')
    if (doorOrderId) {
      const oid = Number(doorOrderId)
      if (!isNaN(oid) && oid > 0) {
        axios.get('/api/orders').then((res) => {
          setDoorOrdersList(res.data?.orders || res.data || [])
          handleSelectDoorOrder(oid)
          setIsImportDoorModalOpen(true)
        }).catch(console.error)
      }
    }
  }, [searchParams])

  useEffect(() => {
    loadInitialData()
    // Восстановление рабочего расчёта при перезагрузке страницы
    const saved = localStorage.getItem('steklo_prod_rows')
    if (canViewProdCalc && saved) {
      try {
        const parsed = JSON.parse(saved)
        if (Array.isArray(parsed) && parsed.length > 0) {
          setProdRows(parsed)
          runCalculation(parsed, prodMarkupPct)
        }
      } catch (e) {
        console.error(e)
      }
    }
  }, [])

  // При переключении на вкладку истории подгружаем свежие данные
  useEffect(() => {
    if (activeTab === 'history') {
      loadReportsHistory()
      loadOrdersArchive(archiveSearchQuery)
    }
  }, [activeTab])

  // Обновление формулы при изменении параметров конструктора
  useEffect(() => {
    if (!catalog || (!canRequestGlass && !canViewProdCalc)) return
    const updateFormula = async () => {
      try {
        const res = await stekloApi.buildFilling({
          packet_type: packetType,
          glasses: cGlasses,
          spacers: cSpacers,
          tempers: cTempers,
          facets: cFacets,
        })
        setCurrentFormula(res.formula || '')
      } catch (e) {
        console.error(e)
      }
    }
    updateFormula()
  }, [packetType, cGlasses, cSpacers, cTempers, cFacets])

  useEffect(() => {
    setStandaloneResult(null)
  }, [packetType, cGlasses, cSpacers, cTempers, cFacets, cGelType, cWidth, cHeight, cQty])

  // Переключение типа стеклопакета в конструкторе
  const handlePacketTypeChange = (newType: string) => {
    setPacketType(newType)
    if (newType === 'Противопожарный') {
      setCGlasses(['4М1', '4М1'])
      setCSpacers(['16'])
      setCTempers(['', ''])
      setCFacets([false, false])
    } else if (newType === 'Триплекс (отдельно)') {
      setCGlasses(['3.1.3'])
      setCSpacers([])
      setCTempers([''])
      setCFacets([false])
    } else if (newType === 'Стекло (отдельно)') {
      setCGlasses(['4М1'])
      setCSpacers([])
      setCTempers([''])
      setCFacets([false])
    } else {
      setCGlasses(['4М1', '4М1'])
      setCSpacers(['16 алюм'])
      setCTempers(['', ''])
      setCFacets([false, false])
    }
  }

  // Добавление камеры в стеклопакет
  const handleAddCamera = () => {
    const defaultGlass = packetType === 'Противопожарный' ? '4М1' : '4М1'
    const defaultSpacer = packetType === 'Противопожарный' ? '16' : '16 алюм'
    setCGlasses([...cGlasses, defaultGlass])
    setCSpacers([...cSpacers, defaultSpacer])
    setCTempers([...cTempers, ''])
    setCFacets([...cFacets, false])
  }

  // Добавление строки в список заказа продажника
  const handleAddSalesRow = () => {
    if (cWidth <= 0 || cHeight <= 0 || cQty <= 0) {
      message.warning('Укажите корректные размеры и количество')
      return
    }

    const newRow: StekloRowItem = {
      poz: salesRows.length + 1,
    order_no: salesOrderNo.trim() || (canRequestGlass ? 'Заказ' : 'Отдельная позиция'),
      filling: currentFormula,
      width_mm: cWidth,
      height_mm: cHeight,
      qty: cQty,
      packet_type: packetType,
      glasses: [...cGlasses],
      spacers: [...cSpacers],
      tempers: [...cTempers],
      facets: [...cFacets],
      gel_type: packetType === 'Противопожарный' ? cGelType : undefined,
      nonstd: packetType === 'Противопожарный' || cTempers.some(Boolean) || cFacets.some(Boolean),
      note: 'Вручную из конструктора',
    }
    setStandaloneResult(null)
    if (canRequestGlass && constructorTarget === 'request') {
      setSalesRows([...salesRows, newRow])
      message.success(`Позиция «${currentFormula}» (${cWidth}×${cHeight} мм) добавлена в заявку`)
    } else {
      const updated = [...prodRows, { ...newRow, poz: prodRows.length + 1, order_no: newRow.order_no || 'Разовая позиция' }]
      setProdRows(updated)
      runCalculation(updated, prodMarkupPct)
      message.success(`Позиция «${currentFormula}» добавлена в рабочий расчёт производства`)
    }
  }

  const handleCalculateStandalone = async () => {
    if (cWidth <= 0 || cHeight <= 0 || cQty <= 0) {
      message.warning('Укажите корректные размеры и количество')
      return
    }
    const row: StekloRowItem = {
      poz: 1,
      order_no: salesOrderNo.trim() || 'Разовый расчёт',
      filling: currentFormula,
      width_mm: cWidth,
      height_mm: cHeight,
      qty: cQty,
      packet_type: packetType,
      glasses: [...cGlasses],
      spacers: [...cSpacers],
      tempers: [...cTempers],
      facets: [...cFacets],
      gel_type: packetType === 'Противопожарный' ? cGelType : undefined,
      nonstd: packetType === 'Противопожарный' || cTempers.some(Boolean) || cFacets.some(Boolean),
      note: 'Отдельный расчёт',
    }
    setStandaloneCalculating(true)
    try {
      const result = await stekloApi.calculate([row], prodMarkupPct, false)
      setStandaloneResult(result)
    } catch (err: any) {
      message.error('Не удалось рассчитать позицию: ' + (err.response?.data?.detail || err.message))
    } finally {
      setStandaloneCalculating(false)
    }
  }

  const handleAddStandaloneToProduction = () => {
    const calculated = standaloneResult?.rows?.[0]
    if (!calculated) return
    const updated = [...prodRows, { ...calculated, poz: prodRows.length + 1 }]
    setProdRows(updated)
    runCalculation(updated, prodMarkupPct)
    setStandaloneResult(null)
    setActiveTab('production')
    message.success('Рассчитанная позиция добавлена в рабочий расчёт производства')
  }

  // Открытие модалки загрузки дверей
  const handleOpenDoorImportModal = async () => {
    if (!canRequestGlass || !canViewDoorOrders) return
    try {
      const res = await axios.get('/api/orders')
      setDoorOrdersList(res.data?.orders || res.data || [])
      setIsImportDoorModalOpen(true)
    } catch (err: any) {
      message.error('Ошибка загрузки списка заказов дверей')
    }
  }

  // Извлечение остекления из выбранного заказа дверей
  const handleSelectDoorOrder = async (orderId: number) => {
    setSelectedDoorOrderId(orderId)
    setExtractingGlazing(true)
    try {
      const data = await stekloApi.extractFromDoorOrder(orderId)
      setExtractedGlazingPreview(data)
    } catch (err: any) {
      message.error('Ошибка извлечения остекления: ' + (err.response?.data?.detail || err.message))
      setExtractedGlazingPreview(null)
    } finally {
      setExtractingGlazing(false)
    }
  }

  // Подтверждение переноса остекления дверей в заказ стеклопакетов
  const handleConfirmDoorGlazingImport = () => {
    if (!canRequestGlass || !canViewDoorOrders) return
    if (!extractedGlazingPreview || !extractedGlazingPreview.items?.length) {
      message.warning('В этом заказе дверей нет остеклённых позиций')
      return
    }

    const itemsToImport: StekloRowItem[] = extractedGlazingPreview.items.map((it: any, idx: number) => ({
      poz: salesRows.length + idx + 1,
      order_no: extractedGlazingPreview.order_number || `Заказ-${extractedGlazingPreview.order_id}`,
      filling: it.filling,
      width_mm: it.width_mm,
      height_mm: it.height_mm,
      qty: it.qty,
      packet_type: it.packet_type,
      glasses: it.glasses,
      spacers: it.spacers,
      tempers: it.tempers,
      nonstd: true,
      note: it.note,
    }))

    setSalesRows([...salesRows, ...itemsToImport])
    if (!salesOrderNo) {
      setSalesOrderNo(extractedGlazingPreview.order_number || `Двери-${extractedGlazingPreview.order_id}`)
    }
    setIsImportDoorModalOpen(false)
    message.success(`Импортировано ${itemsToImport.length} стеклопакетов из заказа дверей (с прибавкой +30 мм техзазора)!`)
  }

  // Отправка заказа продажником на производство
  const handleSendSalesOrder = async () => {
    if (!canRequestGlass) return
    if (!salesRows.length) {
      message.warning('Список позиций заказа пуст')
      return
    }
    setLoading(true)
    try {
      const orderNo = salesOrderNo.trim() || `СП-${new Date().toLocaleDateString('ru-RU')}`
      await stekloApi.createSalesOrder(orderNo, salesRows, salesNote)
      message.success(`Заказ № ${orderNo} успешно отправлен в производственную очередь!`)
      setSalesRows([])
      setSalesOrderNo('')
      setSalesNote('')
      await loadPendingOrders()
    } catch (err: any) {
      message.error('Ошибка отправки заказа: ' + (err.response?.data?.detail || err.message))
    } finally {
      setLoading(false)
    }
  }

  // Импорт заказа из очереди продажников в рабочий расчет производства
  const handleImportPendingOrderToProd = async (order: any) => {
    if (!canManageProduction || importingOrderId !== null) return
    setImportingOrderId(order.id)
    try {
      const items = (order.items || []).map((it: any, idx: number) => ({
        ...it,
        poz: prodRows.length + idx + 1,
        order_no: order.order_no || 'Заказ',
      }))
      await stekloApi.markOrderImported(order.id)
      const newProdRows = [...prodRows, ...items]
      setProdRows(newProdRows)
      runCalculation(newProdRows, prodMarkupPct)
      await loadPendingOrders()
      message.success(`Заказ № ${order.order_no} добавлен в рабочий расчёт (${items.length} поз.)`)
    } catch (err: any) {
      message.error('Ошибка импорта: ' + (err.response?.data?.detail || err.message))
      // Обновляем очередь: запрос мог завершиться на сервере, даже если ответ оборвался.
      await loadPendingOrders()
    } finally {
      setImportingOrderId(null)
    }
  }

  // Запуск расчета себестоимости партии
  const runCalculation = async (rows: StekloRowItem[], markupPct: number, useCombinedBatch = combinedBatchMode) => {
    const requestId = ++calculationRequestId.current
    if (!rows.length) {
      setCalcResult(null)
      setCalcError('')
      setCalculating(false)
      return
    }
    setCalculating(true)
    setCalcResult(null)
    setCalcError('')
    try {
      try {
        localStorage.setItem('steklo_prod_rows', JSON.stringify(rows))
      } catch (e) {
        console.error(e)
      }
      const res = await stekloApi.calculate(rows, markupPct, useCombinedBatch && rows.length > 1)
      if (requestId === calculationRequestId.current) setCalcResult(res)
    } catch (err: any) {
      if (requestId === calculationRequestId.current) {
        const detail = err.response?.data?.detail || err.message
        setCalcError(detail)
        message.error('Ошибка расчёта: ' + detail)
      }
    } finally {
      if (requestId === calculationRequestId.current) setCalculating(false)
    }
  }

  // Скачивание Excel-файлов
  const handleDownloadExcel = async (type: 'report' | 'materials' | 'cost_check') => {
    if (!canExportDocuments) return
    if (!prodRows.length) {
      message.warning('Сначала добавьте позиции для формирования документа')
      return
    }
    setLoading(true)
    try {
      let blob: Blob
      let filename = 'document.xlsx'
      if (type === 'report') {
        blob = await stekloApi.downloadReportXlsx(prodRows, prodMarkupPct, combinedBatchMode && prodRows.length > 1)
        filename = `Отчёт_по_заполнениям_${prodRows[0]?.order_no || 'пакеты'}.xlsx`
        // Фоново обновляем историю сформированных документов
        loadReportsHistory()
      } else if (type === 'materials') {
        blob = await stekloApi.downloadMaterialsXlsx(prodRows, prodMarkupPct)
        filename = `Ведомость_материалов_${prodRows[0]?.order_no || 'пакеты'}.xlsx`
      } else {
        blob = await stekloApi.downloadCostCheckXlsx(prodRows, prodMarkupPct)
        filename = `Проверка_себестоимости_${prodRows[0]?.order_no || 'пакеты'}.xlsx`
      }

      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = filename
      document.body.appendChild(a)
      a.click()
      a.remove()
      message.success(`Файл «${filename}» успешно сформирован, скачан и сохранён в архиве!`)
    } catch (err: any) {
      message.error('Ошибка выгрузки: ' + (err.response?.data?.detail || err.message))
    } finally {
      setLoading(false)
    }
  }

  // Скачивание ранее сформированного отчёта из архива
  const handleDownloadPastReport = async (doc: any) => {
    if (!canExportDocuments) return
    try {
      const blob = await stekloApi.downloadPastReport(doc.id)
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = doc.filename || 'Отчёт.xlsx'
      document.body.appendChild(a)
      a.click()
      a.remove()
      message.success(`Файл «${doc.filename}» скачан!`)
    } catch (err: any) {
      message.error('Не удалось скачать файл: ' + (err.response?.data?.detail || err.message))
    }
  }

  // Восстановление позиций из отчёта Excel обратно в рабочий калькулятор
  const handleRestorePastReport = async (doc: any) => {
    if (!canViewHistory) return
    setLoading(true)
    try {
      const res = await stekloApi.restorePastReport(doc.id)
      if (res.items && res.items.length > 0) {
        setProdRows(res.items)
        try {
          localStorage.setItem('steklo_prod_rows', JSON.stringify(res.items))
        } catch (e) {
          console.error(e)
        }
        setActiveTab('production')
        runCalculation(res.items, prodMarkupPct)
        message.success(`Из отчёта «${doc.filename}» успешно восстановлено ${res.items.length} позиций в рабочий расчёт!`)
      } else {
        message.warning('В отчёте не найдено позиций')
      }
    } catch (err: any) {
      message.error('Ошибка восстановления отчёта: ' + (err.response?.data?.detail || err.message))
    } finally {
      setLoading(false)
    }
  }

  // Перенос заказа из архива в рабочий расчёт производства
  const handleImportArchiveOrderToProd = (ord: any) => {
    const items = (ord.items || []).map((it: any, idx: number) => ({
      ...it,
      poz: prodRows.length + idx + 1,
      order_no: ord.order_no || 'Заказ',
    }))
    const updated = [...prodRows, ...items]
    setProdRows(updated)
    try {
      localStorage.setItem('steklo_prod_rows', JSON.stringify(updated))
    } catch (e) {
      console.error(e)
    }
    setActiveTab('production')
    runCalculation(updated, prodMarkupPct)
    message.success(`Позиции заказа № ${ord.order_no} (${items.length} шт.) добавлены в расчёт производства!`)
  }

  // Очистка рабочего расчёта производства
  const handleClearProdRows = () => {
    calculationRequestId.current += 1
    setProdRows([])
    setCalcResult(null)
    setCalcError('')
    setCalculating(false)
    setCombinedBatchMode(false)
    try {
      localStorage.removeItem('steklo_prod_rows')
    } catch (e) {
      console.error(e)
    }
    message.info('Рабочий расчёт стеклопакетов очищен')
  }

  // Дублирование выбранной позиции в расчёте
  const handleDuplicateProdRow = (idx: number) => {
    const target = prodRows[idx]
    if (!target) return
    const cloned: StekloRowItem = {
      ...target,
      poz: prodRows.length + 1,
      note: target.note ? `${target.note} (копия)` : 'Копия позиции',
    }
    const updated = [...prodRows, cloned]
    setProdRows(updated)
    try {
      localStorage.setItem('steklo_prod_rows', JSON.stringify(updated))
    } catch (e) {
      console.error(e)
    }
    runCalculation(updated, prodMarkupPct)
    message.success(`Позиция № ${target.poz || idx + 1} скопирована!`)
  }

  // Открытие модалки объединения заказов в сводную партию
  const handleOpenMergeModal = () => {
    if (!canManageProduction) return
    if (!selectedPendingOrderIds.length) {
      message.warning('Выберите чекбоксами хотя бы один заказ для объединения')
      return
    }
    const selectedOrders = pendingOrders.filter((o) => selectedPendingOrderIds.includes(o.id))
    const orderNos = selectedOrders.map((o) => o.order_no).filter(Boolean).join(', ')
    const dateStr = new Date().toLocaleDateString('ru-RU')
    setMergeBatchName(`Партия от ${dateStr} (${orderNos || 'сводная'})`)
    setIsMergeBatchModalOpen(true)
  }

  // Подтверждение объединения заказов в сводную партию
  const handleConfirmMergeBatch = async () => {
    if (!canManageProduction || !selectedPendingOrderIds.length) return
    setMergingBatch(true)
    try {
      const res = await stekloApi.mergeSalesOrdersBatch(
        selectedPendingOrderIds,
        mergeBatchName.trim() || 'Сводная партия'
      )
      const newItems = res.items || []
      const merged = mergeMode === 'replace' ? newItems : [...prodRows, ...newItems]
      merged.forEach((it, i) => {
        it.poz = i + 1
      })
      setProdRows(merged)
      try {
        localStorage.setItem('steklo_prod_rows', JSON.stringify(merged))
      } catch (e) {
        console.error(e)
      }
      setSelectedPendingOrderIds([])
      setIsMergeBatchModalOpen(false)
      message.success(`Сводная партия «${res.batch_name}» создана! Объединено заказов: ${res.orders_count}, стеклопакетов: ${res.items_count} шт.`)
      await loadPendingOrders()
      runCalculation(merged, prodMarkupPct)
    } catch (err: any) {
      message.error('Ошибка объединения партии: ' + (err.response?.data?.detail || err.message))
    } finally {
      setMergingBatch(false)
    }
  }

  // Сохранение настроек справочника цен
  const handleSaveSettings = async () => {
    setSavingSettings(true)
    try {
      await stekloApi.saveSettings(settingsOverrides)
      message.success('Справочник цен и нормативов успешно сохранён!')
      setSettingsDirty(false)
      await loadSettings()
      if (prodRows.length) {
        runCalculation(prodRows, prodMarkupPct)
      }
    } catch (err: any) {
      message.error('Ошибка сохранения: ' + (err.response?.data?.detail || err.message))
    } finally {
      setSavingSettings(false)
    }
  }

  // --- Рендер Вкладки 1: Заказ продажника ---
  const renderSalesTab = () => {
    const totalArea = salesRows.reduce(
      (sum, r) => sum + (r.width_mm / 1000) * (r.height_mm / 1000) * r.qty,
      0
    )
    const totalQty = salesRows.reduce((sum, r) => sum + r.qty, 0)
    const currentGlassOptions = packetType === 'Противопожарный'
      ? catalog?.fire_glasses
      : packetType === 'Триплекс (отдельно)'
        ? catalog?.simple_glass_groups?.['Триплекс'] || ['3.1.3', '4.1.4']
        : packetType === 'Стекло (отдельно)'
          ? catalog?.simple_glasses?.filter(g => !['3.1.3', '4.1.4', '4.1.4-зерк'].includes(g))
          : catalog?.simple_glasses
    const currentSpacerOptions = packetType === 'Противопожарный'
      ? catalog?.fire_spacers
      : catalog?.simple_spacers

    const columns = [
      {
        title: '№',
        dataIndex: 'poz',
        key: 'poz',
        width: 50,
      },
      {
        title: 'Тип и формула',
        dataIndex: 'filling',
        key: 'filling',
        render: (f: string, r: StekloRowItem) => (
          <div>
            <Text strong>{f}</Text>
            <div>
              <Tag color={r.packet_type === 'Противопожарный' ? 'red' : 'blue'}>
                {r.packet_type}
              </Tag>
              {r.nonstd && <Tag color="orange">Нестандарт</Tag>}
            </div>
          </div>
        ),
      },
      {
        title: 'Габарит под заказ (Ш×В), мм',
        key: 'dims',
        width: 170,
        render: (_: any, r: StekloRowItem) => (
          <Text strong>
            {r.width_mm} × {r.height_mm} мм
          </Text>
        ),
      },
      {
        title: 'Кол-во',
        dataIndex: 'qty',
        key: 'qty',
        width: 90,
        render: (q: number) => <Tag color="cyan">{q} шт</Tag>,
      },
      {
        title: 'Площадь, м²',
        key: 'area',
        width: 110,
        responsive: ['xl'] as ('lg' | 'xl' | 'xxl')[],
        render: (_: any, r: StekloRowItem) => (
          <Text>{(((r.width_mm * r.height_mm) / 1e6) * r.qty).toFixed(3)} м²</Text>
        ),
      },
      {
        title: 'Примечание / Привязка к двери',
        dataIndex: 'note',
        key: 'note',
        responsive: ['xl'] as ('lg' | 'xl' | 'xxl')[],
        render: (note: string) => <Text type="secondary">{note || '—'}</Text>,
      },
      {
        title: '',
        key: 'del',
        width: 60,
        render: (_: any, __: any, idx: number) => (
          <Button
            type="text"
            danger
            icon={<DeleteOutlined />}
            onClick={() => setSalesRows(salesRows.filter((_, i) => i !== idx))}
          />
        ),
      },
    ]

    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        {!canViewProdCalc && (
          <Alert
            message="💼 Режим менеджера по продажам"
            description="Соберите позиции в конструкторе или загрузите остекление из заказа дверей, затем отправьте заявку в производство."
            type="info"
            showIcon
          />
        )}
        {/* Верхняя плашка действий */}
        {canRequestGlass && <Card
          className="steklo-request-card"
          style={{ background: '#fafafa' }}
          title={
            <Space>
              <ShoppingCartOutlined style={{ color: '#1677ff' }} />
              <span>Создание заявки на стеклопакеты от менеджера</span>
            </Space>
          }
          extra={canViewDoorOrders ? <Button
              type="primary"
              icon={<ImportOutlined />}
              onClick={handleOpenDoorImportModal}
              style={{ background: '#52c41a', borderColor: '#52c41a' }}
            >
              📥 Загрузить остекление из заказа дверей
            </Button> : null}
        >
          <Row gutter={16}>
            <Col xs={24} md={9}>
              <Text strong>№ Заказа / Счёта:</Text>
              <Input
                placeholder="Например: Заказ-8 (Каменев)"
                value={salesOrderNo}
                onChange={(e) => setSalesOrderNo(e.target.value)}
                style={{ marginTop: 4 }}
              />
            </Col>
            <Col xs={24} md={15}>
              <Text strong>Примечание для производства:</Text>
              <Input
                placeholder="Срочность, требования по доставке, согласование"
                value={salesNote}
                onChange={(e) => setSalesNote(e.target.value)}
                style={{ marginTop: 4 }}
              />
            </Col>
          </Row>
        </Card>}

        {/* Конструктор новой позиции */}
        <Card
          className="steklo-constructor-card"
          title={constructorTarget === 'production' ? 'Собрать позицию для производства' : 'Собрать стеклопакет'}
          extra={
            <Text type="secondary">
              {constructorTarget === 'production' ? 'Состав → размеры → расчёт → в рабочую партию' : 'Состав → размеры → добавить в заявку'}
            </Text>
          }
        >
          <Row gutter={[16, 16]} align="top">
            <Col xs={24} md={10} lg={7}>
              <Text strong>Тип изделия</Text>
              <Select
                value={packetType}
                onChange={handlePacketTypeChange}
                style={{ width: '100%', marginTop: 6 }}
              >
                {catalog?.packet_types.map((t) => (
                  <Select.Option key={t} value={t}>
                    {t}
                  </Select.Option>
                ))}
              </Select>
              <Text className="steklo-field-hint">Для списка доступны составы этого типа.</Text>
            </Col>
            <Col xs={24} md={14} lg={17}>
              <div className="steklo-formula-preview">
                <Text type="secondary">Состав</Text>
                <Tag color="geekblue">{currentFormula || 'Соберите состав'}</Tag>
              </div>
            </Col>
          </Row>

          <div className="steklo-composition-flow" aria-label="Состав стеклопакета">
            {cGlasses.map((g, idx) => (
              <div className="steklo-composition-step" key={`glass-step-${idx}`}>
                <Card size="small" className="steklo-layer-card" title={`Стекло ${idx + 1}`}>
                  <div className="steklo-field-stack">
                    <div className="steklo-field-group">
                      <label>Марка стекла</label>
                      <Select
                      value={g}
                      onChange={(val) => {
                        const copy = [...cGlasses]
                        copy[idx] = val
                        setCGlasses(copy)
                        if (!isFacetEligible(val)) {
                          const fCopy = [...cFacets]
                          fCopy[idx] = false
                          setCFacets(fCopy)
                        }
                      }}
                      >
                        {currentGlassOptions?.map((opt) => <Select.Option key={opt} value={opt}>{opt}</Select.Option>)}
                      </Select>
                    </div>
                    <div className="steklo-field-group">
                      <label>Обработка</label>
                      <Select
                      value={cTempers[idx] || ''}
                      onChange={(val) => {
                        const copy = [...cTempers]
                        copy[idx] = val
                        setCTempers(copy)
                      }}
                      >
                        <Select.Option value="">Без закалки</Select.Option>
                        <Select.Option value="regular">Закалка</Select.Option>
                        <Select.Option value="energy">Энергозакалка</Select.Option>
                      </Select>
                    </div>
                    <Checkbox
                      checked={cFacets[idx] || false}
                      disabled={!isFacetEligible(g)}
                      onChange={(e) => {
                        const copy = [...cFacets]
                        copy[idx] = e.target.checked
                        setCFacets(copy)
                      }}
                    >
                      Фацет {isFacetEligible(g) ? '' : '(доступен для отдельных марок)'}
                    </Checkbox>
                  </div>
                </Card>
                {idx < cSpacers.length && (
                  <Card size="small" className="steklo-spacer-card" title={`Камера ${idx + 1}`}>
                    <div className="steklo-field-stack">
                      <div className="steklo-field-group">
                      <label>Дистанционная рамка, мм / тип</label>
                      <Select
                        value={cSpacers[idx]}
                        onChange={(val) => {
                          const copy = [...cSpacers]
                          copy[idx] = val
                          setCSpacers(copy)
                        }}
                      >
                        {currentSpacerOptions?.map((opt) => <Select.Option key={opt} value={opt}>{opt}</Select.Option>)}
                      </Select>
                      </div>
                    </div>
                  </Card>
                )}
              </div>
            ))}
          </div>

          {!['Триплекс (отдельно)', 'Стекло (отдельно)'].includes(packetType) && (
            <Space wrap className="steklo-composition-actions">
              <Button type="dashed" onClick={handleAddCamera} icon={<PlusOutlined />}>Добавить камеру</Button>
              {cGlasses.length > 2 && (
                <Button onClick={() => {
                  setCGlasses(cGlasses.slice(0, -1))
                  setCSpacers(cSpacers.slice(0, -1))
                  setCTempers(cTempers.slice(0, -1))
                  setCFacets(cFacets.slice(0, -1))
                }}>Убрать последнюю камеру</Button>
              )}
            </Space>
          )}

          {packetType === 'Противопожарный' && cSpacers.length !== 1 && (
            <Alert
              style={{ marginTop: 12 }}
              type="warning"
              showIcon
              message="Для этой конструкции пока нет нормы себестоимости"
              description="Состав можно добавить в заказ и передать в производство. Себестоимость рассчитать нельзя: для противопожарных пакетов поддержана только одна камера."
            />
          )}

          {packetType === 'Простой' && cSpacers.length > 2 && (
            <Alert
              style={{ marginTop: 12 }}
              type="info"
              showIcon
              message="Расчёт для стеклопакета 3+ камер"
              description="Материальные нормы берутся как для двухкамерного пакета и применяются к каждой рамке; норма труда уменьшается вдвое за каждую дополнительную камеру."
            />
          )}

          {packetType === 'Противопожарный' && (
            <Row gutter={16} style={{ marginTop: 12 }}>
              <Col xs={24} sm={12} md={8}>
                <Text strong>Марка противопожарного геля:</Text>
                <Select
                  value={cGelType}
                  onChange={setCGelType}
                  style={{ width: '100%', marginTop: 4 }}
                >
                  {catalog?.fire_gels
                    ? Object.entries(catalog.fire_gels).map(([k, v]) => (
                        <Select.Option key={k} value={k}>
                          {v.label} ({v.price} ₽/кг)
                        </Select.Option>
                      ))
                    : [
                        <Select.Option key="refra01" value="refra01">Гель Рефра-01</Select.Option>,
                        <Select.Option key="dvr" value="dvr">Гель ДВР (158 ₽/кг)</Select.Option>,
                      ]}
                </Select>
              </Col>
            </Row>
          )}

          <Divider style={{ margin: '14px 0' }} />

          <Row gutter={[16, 12]} align="bottom" className="steklo-size-row">
            <Col xs={12} sm={8} lg={4}>
              <Text strong>Ширина под заказ, мм:</Text>
              <InputNumber
                value={cWidth}
                min={100}
                max={3000}
                step={10}
                onChange={(v) => setCWidth(v || 0)}
                style={{ width: '100%', marginTop: 4 }}
              />
            </Col>
            <Col xs={12} sm={8} lg={4}>
              <Text strong>Высота под заказ, мм:</Text>
              <InputNumber
                value={cHeight}
                min={100}
                max={3000}
                step={10}
                onChange={(v) => setCHeight(v || 0)}
                style={{ width: '100%', marginTop: 4 }}
              />
            </Col>
            <Col xs={12} sm={8} lg={3}>
              <Text strong>Количество, шт:</Text>
              <InputNumber
                value={cQty}
                min={1}
                max={100}
                onChange={(v) => setCQty(v || 1)}
                style={{ width: '100%', marginTop: 4 }}
              />
            </Col>
            <Col xs={12} sm={8} lg={5}>
              <Text type="secondary" className="steklo-area-preview">
                Площадь: {((cWidth * cHeight) / 1e6).toFixed(3)} м² / шт.
              </Text>
            </Col>
            <Col xs={24} sm={16} lg={8}>
              <Space direction="vertical" style={{ width: '100%' }}>
                {canViewProdCalc && constructorTarget === 'production' && (
                  <Button
                    icon={<CalculatorOutlined />}
                    onClick={handleCalculateStandalone}
                    loading={standaloneCalculating}
                    block
                  >
                    Рассчитать отдельно
                  </Button>
                )}
                <Button type="primary" icon={<PlusOutlined />} onClick={handleAddSalesRow} block>
                  {canRequestGlass && constructorTarget === 'request' ? 'Добавить в заявку' : 'Добавить в рабочий расчёт'}
                </Button>
              </Space>
            </Col>
          </Row>

          {standaloneResult && constructorTarget === 'production' && (
            <Card size="small" style={{ marginTop: 16, background: '#f6ffed' }}>
              {standaloneResult.missing?.length ? (
                <Alert
                  type="warning"
                  showIcon
                  message="Состав рассчитан не полностью"
                  description={standaloneResult.missing.map((item) => item.cost_note).join('; ')}
                />
              ) : (
                <Row align="middle" gutter={[16, 8]}>
                  <Col flex="auto">
                    <Statistic
                      title={`Себестоимость позиции · ${cQty} шт`}
                      value={standaloneResult.cost_total}
                      precision={2}
                      suffix="₽"
                    />
                    <Text type="secondary">
                      Размер {cWidth} × {cHeight} мм · {standaloneResult.total_area_m2} м² · расчёт по действующим нормам производства
                    </Text>
                  </Col>
                  <Col>
                    <Button type="primary" icon={<PlusOutlined />} onClick={handleAddStandaloneToProduction}>
                      Добавить рассчитанное в заказ
                    </Button>
                  </Col>
                </Row>
              )}
            </Card>
          )}
        </Card>

        {canRequestGlass && <>
        {/* Список набранных позиций */}
        <Card
          className="steklo-sales-order-card"
          title={
            <Space>
              <span>Позиции текущего заказа</span>
              <Tag color="blue">{salesRows.length} шт</Tag>
            </Space>
          }
          extra={
            <Space size={16}>
              <Statistic
                title="Всего площадь"
                value={totalArea.toFixed(3)}
                suffix="м²"
                styles={{ content: { fontSize: 16 } }}
              />
              <Statistic
                title="Всего изделий"
                value={totalQty}
                suffix="шт"
                styles={{ content: { fontSize: 16 } }}
              />
              <Button
                type="primary"
                size="large"
                icon={<SendOutlined />}
                disabled={!salesRows.length}
                onClick={handleSendSalesOrder}
              >
                Отправить заказ на производство
              </Button>
            </Space>
          }
        >
          <Table
            dataSource={salesRows}
            columns={columns}
            rowKey="poz"
            pagination={false}
            locale={{ emptyText: 'Заказ пуст. Добавьте позиции из конструктора или загрузите из заказа дверей.' }}
          />
        </Card>
        </>}
      </div>
    )
  }

  // --- Рендер Вкладки 2: Калькулятор производства ---
  const renderProdTab = () => {
    const calculationIsFresh = Boolean(calcResult && !calculating)
    const pendingColumns = [
      {
        title: 'Заявка',
        dataIndex: 'order_no',
        key: 'order_no',
        render: (no: string, order: any) => (
          <Space direction="vertical" size={0}>
            <Text strong>№ {no || 'Без номера'}</Text>
            <Text type="secondary" style={{ fontSize: 12 }}>
              {order.created_at?.slice(0, 16)} · {order.created_by_name || 'Менеджер'}
            </Text>
            <Button
              type="link"
              size="small"
              style={{ paddingInline: 0, height: 24, alignSelf: 'flex-start' }}
              aria-expanded={expandedPendingOrderIds.includes(order.id)}
              onClick={() => setExpandedPendingOrderIds((current) => current.includes(order.id)
                ? current.filter((id) => id !== order.id)
                : [...current, order.id])}
            >
              {expandedPendingOrderIds.includes(order.id) ? 'Скрыть состав' : 'Посмотреть состав'}
            </Button>
          </Space>
        ),
      },
      {
        title: 'Позиций',
        key: 'items_count',
        width: 100,
        render: (_: any, order: any) => `${order.items?.length || 0}`,
      },
      {
        title: 'Стеклопакетов',
        key: 'quantity',
        width: 130,
        render: (_: any, order: any) => `${order.items?.reduce((sum: number, item: any) => sum + (item.qty || 1), 0) || 0} шт`,
      },
      {
        title: 'Примечание',
        dataIndex: 'note',
        key: 'note',
        responsive: ['xxl'] as ('xxl')[],
        render: (note: string) => note || '—',
      },
      {
        title: '',
        key: 'action',
        width: 190,
        render: (_: any, order: any) => canManageProduction ? (
          <Tooltip title="Добавит все позиции заявки в рабочую партию и уберёт её из очереди новых заявок">
          <Button
            type="primary"
            size="small"
            icon={<ImportOutlined />}
            loading={importingOrderId === order.id}
            disabled={importingOrderId !== null && importingOrderId !== order.id}
            onClick={() => handleImportPendingOrderToProd(order)}
          >
            Добавить в расчёт
          </Button>
          </Tooltip>
        ) : null,
      },
    ]
    const columns = [
      {
        title: '№',
        dataIndex: 'poz',
        key: 'poz',
        width: 50,
      },
      {
        title: 'Заказ / Партия',
        dataIndex: 'order_no',
        key: 'order_no',
        width: 140,
        responsive: ['xl', 'xxl'] as ('xl' | 'xxl')[],
        render: (no: string) => <Tag>{no || '—'}</Tag>,
      },
      {
        title: 'Заполнение (формула)',
        dataIndex: 'filling',
        key: 'filling',
        render: (f: string, r: StekloRowItem) => (
          <div>
            <Text strong>{f}</Text>
            <div>
              <Tag color={r.packet_type === 'Противопожарный' ? 'red' : 'blue'}>
                {r.packet_type}
              </Tag>
              {r.nonstd && <Tag color="orange">Нестандарт</Tag>}
            </div>
          </div>
        ),
      },
      {
        title: 'Габарит, мм',
        key: 'dims',
        width: 130,
        responsive: ['sm', 'md', 'lg', 'xl', 'xxl'] as ('sm' | 'md' | 'lg' | 'xl' | 'xxl')[],
        render: (_: any, r: StekloRowItem) => (
          <Text strong>{r.width_mm} × {r.height_mm}</Text>
        ),
      },
      {
        title: 'Кол-во',
        dataIndex: 'qty',
        key: 'qty',
        width: 80,
        render: (q: number) => <Tag color="cyan">{q} шт</Tag>,
      },
      {
        title: 'Себестоимость 1 шт, ₽',
        key: 'unit_cost',
        width: 160,
        responsive: ['lg', 'xl', 'xxl'] as ('lg' | 'xl' | 'xxl')[],
        render: (_: any, r: StekloRowItem) => {
          if (!calculationIsFresh) return <Text type="secondary">{calculating ? 'Пересчёт…' : '—'}</Text>
          const bd = r.cost_bd || {}
          const unitCost = r.cost_unit !== undefined ? r.cost_unit : bd.unit_cost
          return unitCost !== null && unitCost !== undefined ? (
            <Text strong style={{ color: '#cf1322' }}>
              {Math.round(unitCost).toLocaleString('ru-RU')} ₽
            </Text>
          ) : (
            <Tag color="warning">неполно</Tag>
          )
        },
      },
      {
        title: 'Сумма себест., ₽',
        key: 'total_cost',
        width: 140,
        responsive: ['xxl'] as ('xxl')[],
        render: (_: any, r: StekloRowItem) => {
          if (!calculationIsFresh) return <Text type="secondary">{calculating ? 'Пересчёт…' : '—'}</Text>
          const bd = r.cost_bd || {}
          const totalCost = r.cost_sum !== undefined
            ? r.cost_sum
            : (bd.unit_cost !== null && bd.unit_cost !== undefined ? bd.unit_cost * r.qty : null)
          return totalCost !== null ? (
            <Text strong>
              {Math.round(totalCost).toLocaleString('ru-RU')} ₽
            </Text>
          ) : (
            <Text type="secondary">—</Text>
          )
        },
      },
      {
        title: 'Цена с наценкой, ₽',
        key: 'selling_price',
        width: 150,
        responsive: ['xxl'] as ('xxl')[],
        render: (_: any, r: StekloRowItem) => (
          calculationIsFresh
            ? <Text strong style={{ color: '#389e0d' }}>{r.price_with_markup != null ? `${Math.round(r.price_with_markup).toLocaleString('ru-RU')} ₽` : r.cost_price != null ? `${Math.round(r.cost_price * r.qty).toLocaleString('ru-RU')} ₽` : '—'}</Text>
            : <Text type="secondary">{calculating ? 'Пересчёт…' : '—'}</Text>
        ),
      },
      {
        title: '',
        key: 'del',
        width: 80,
        render: (_: any, __: any, idx: number) => (
          <Space size={4}>
            <Tooltip title="Дублировать позицию">
              <Button
                type="text"
                icon={<CopyOutlined style={{ color: '#1677ff' }} />}
                onClick={() => handleDuplicateProdRow(idx)}
              />
            </Tooltip>
            <Tooltip title="Удалить позицию">
              <Button
                type="text"
                danger
                icon={<DeleteOutlined />}
                onClick={() => {
                  const updated = prodRows.filter((_, i) => i !== idx)
                  setProdRows(updated)
                  try {
                    localStorage.setItem('steklo_prod_rows', JSON.stringify(updated))
                  } catch (e) {
                    console.error(e)
                  }
                  runCalculation(updated, prodMarkupPct)
                }}
              />
            </Tooltip>
          </Space>
        ),
      },
    ]

    return (
      <div className="steklo-production-layout">
        {/* Очередь заказов от продажников */}
        <Card
          className="steklo-queue-card"
          title={
            <Space>
              <span>Заявки на производство</span>
              <Badge count={pendingOrders.length} showZero color={pendingOrders.length ? '#1677ff' : '#94a3b8'} />
            </Space>
          }
          extra={
            canManageProduction && pendingOrders.length > 0 && (
              <Space wrap>
                <Button
                  type="primary"
                  size="small"
                  icon={<BranchesOutlined />}
                  disabled={selectedPendingOrderIds.length === 0}
                  onClick={handleOpenMergeModal}
                >
                  Собрать партию ({selectedPendingOrderIds.length})
                </Button>
              </Space>
            )
          }
        >
          {pendingOrders.length === 0 ? (
            <Alert
              type="success"
              showIcon
              message="Новых заявок нет"
              description="Переданные менеджерами позиции появятся здесь. Собственные позиции можно собрать кнопкой «Собрать позицию» в рабочем расчёте."
            />
          ) : (
            <Table
              rowKey="id"
              size="middle"
              dataSource={pendingOrders}
              columns={pendingColumns}
              expandable={{
                expandedRowKeys: expandedPendingOrderIds,
                onExpand: (expanded, order) => setExpandedPendingOrderIds((current) => expanded
                  ? [...new Set([...current, order.id])]
                  : current.filter((id) => id !== order.id)),
                expandedRowRender: (order: any) => (
                  <div className="steklo-queue-order-preview">
                    {(order.items || []).map((item: StekloRowItem, index: number) => (
                      <div className="steklo-queue-order-item" key={`${order.id}-${item.poz ?? index}`}>
                        <div className="steklo-queue-order-item-heading">
                          <Text strong>Поз. {item.position_number || item.poz || index + 1} · {item.filling}</Text>
                          <Tag color={item.packet_type === 'Противопожарный' ? 'red' : 'blue'}>{item.packet_type || 'Стекло'}</Tag>
                        </div>
                        <div className="steklo-queue-order-item-meta">
                          <Text>Размер: <b>{item.width_mm} × {item.height_mm} мм</b></Text>
                          <Text>Количество: <b>{item.qty} шт</b></Text>
                          {item.note && <Text type="secondary">{item.note}</Text>}
                        </div>
                      </div>
                    ))}
                    {!(order.items || []).length && <Text type="secondary">В заявке нет позиций.</Text>}
                  </div>
                ),
              }}
              rowSelection={{
                selectedRowKeys: selectedPendingOrderIds,
                onChange: (keys) => setSelectedPendingOrderIds(keys.map((key) => Number(key))),
              }}
              pagination={{ pageSize: 8, hideOnSinglePage: true }}
            />
          )}
        </Card>

        {prodRows.length > 1 && (
          <Card size="small" className="steklo-batch-mode-card">
            <Checkbox
              checked={combinedBatchMode}
              onChange={(event) => {
                const enabled = event.target.checked
                setCombinedBatchMode(enabled)
                runCalculation(prodRows, prodMarkupPct, enabled)
              }}
            >
              Рабочая партия производится вместе — пересчитать раскрой и печь по всей партии
            </Checkbox>
            <Text type="secondary" className="steklo-batch-mode-hint">
              Объединяются только операции раскроя и загрузки триплекса в печь. Стекло, плёнка и остальные материалы считаются по действующим нормам; совместный расчёт раскроя является площадной оценкой, а не точной картой реза.
            </Text>
          </Card>
        )}

        {/* Сводные показатели себестоимости и действия */}
        {calcResult && prodRows.length > 0 && (
          <Card className="steklo-production-summary" title="Результат рабочей партии">
            {calcResult.batch_summary && (
              <Alert
                type={calcResult.batch_summary.savings > 0 ? 'success' : calcResult.batch_summary.savings < 0 ? 'error' : 'info'}
                showIcon
                message={calcResult.batch_summary.savings > 0
                  ? `Партийный пересчёт: ${calcResult.batch_summary.cost_before.toLocaleString('ru-RU')} ₽ → ${calcResult.batch_summary.cost_after.toLocaleString('ru-RU')} ₽ · экономия ${calcResult.batch_summary.savings.toLocaleString('ru-RU')} ₽`
                  : calcResult.batch_summary.savings < 0
                    ? `Партийный пересчёт увеличил стоимость на ${Math.abs(calcResult.batch_summary.savings).toLocaleString('ru-RU')} ₽ — проверьте состав партии и нормы.`
                    : 'Партийный пересчёт не изменил себестоимость рассчитанных позиций'}
                description={calcResult.missing?.length
                  ? 'Сравнение приведено только для позиций с полными нормами себестоимости.'
                  : 'Итог рассчитан по объединённому раскрою и загрузке печи для всей рабочей партии.'}
                style={{ marginBottom: 16 }}
              />
            )}
            {!!calcResult.missing?.length && (
              <Alert
                type="warning"
                showIcon
                message={`Нормы себестоимости найдены не для всех позиций (${calcResult.missing.length})`}
                description={calcResult.missing.map((item) => `Поз. ${item.poz} · ${item.filling}: ${item.cost_note}`).join(' · ')}
                style={{ marginBottom: 16 }}
              />
            )}
            <Row gutter={[20, 16]} align="middle">
              <Col xs={12} md={6}>
                <Statistic title={calcResult.missing?.length ? 'Себестоимость рассчитанных позиций' : 'Себестоимость партии'} value={calcResult.cost_total} precision={0} suffix="₽" />
              </Col>
              <Col xs={12} md={6}>
                <Statistic title={calcResult.missing?.length ? 'Цена рассчитанных позиций' : 'Цена с наценкой'} value={calcResult.price_total} precision={0} suffix="₽" />
              </Col>
              <Col xs={24} md={5}>
                <Text strong>Наценка, %</Text>
                <InputNumber
                  aria-label="Наценка на партию, процентов"
                  value={prodMarkupPct}
                  min={0}
                  max={200}
                  step={5}
                  onChange={(v) => {
                    const val = v || 0
                    setProdMarkupPct(val)
                    runCalculation(prodRows, val)
                  }}
                  style={{ width: '100%', marginTop: 6 }}
                />
              </Col>
              <Col xs={24} md={7}>
                <div className="steklo-production-actions">
                  {canExportDocuments && <Button type="primary" icon={<FileExcelOutlined />} loading={loading} onClick={() => handleDownloadExcel('report')}>
                    Отчёт по заполнениям
                  </Button>}
                  {canExportDocuments && <Button icon={<DownloadOutlined />} loading={loading} onClick={() => handleDownloadExcel('materials')}>
                    Ведомость материалов
                  </Button>}
                  {canExportDocuments && <Button onClick={() => handleDownloadExcel('cost_check')}>Проверить себестоимость</Button>}
                </div>
              </Col>
            </Row>
          </Card>
        )}
        {prodRows.length > 0 && !calcResult && (
          <Alert
            type={calcError ? 'error' : 'info'}
            showIcon
            message={calculating ? 'Пересчитываю рабочую партию…' : calcError ? 'Не удалось обновить расчёт партии' : 'Расчёт партии ещё не готов'}
            description={calculating
              ? 'Итоги и себестоимость временно скрыты, чтобы не показывать значения от предыдущего состава.'
              : calcError || 'Дождитесь завершения расчёта, чтобы увидеть итоги и сформировать документы.'}
            action={!calculating ? <Button size="small" onClick={() => runCalculation(prodRows, prodMarkupPct)}>Рассчитать снова</Button> : undefined}
          />
        )}

        {/* Таблица текущих позиций с раскрывающейся покомпонентной расшифровкой */}
        <Card
          className="steklo-batch-card"
          title={
            <Space>
              <span>Рабочий расчёт стеклопакетов производства</span>
              <Tag color="geekblue">{prodRows.length} поз.</Tag>
              {calculating && <Text type="secondary">(пересчёт себестоимости...)</Text>}
            </Space>
          }
          extra={
            <Space>
              <Button
                type="primary"
                icon={<PlusOutlined />}
                onClick={() => {
                  setConstructorTarget('production')
                  setActiveTab('sales')
                }}
              >
                Собрать позицию
              </Button>
              {prodRows.length > 0 && (
                <Popconfirm
                  title="Очистить рабочий расчёт?"
                  description="Текущие позиции будут удалены из рабочей таблицы. Все ранее сформированные отчёты сохранены в архиве."
                  onConfirm={handleClearProdRows}
                  okText="Очистить"
                  cancelText="Отмена"
                >
                  <Button danger icon={<DeleteOutlined />}>
                    Очистить список
                  </Button>
                </Popconfirm>
              )}
            </Space>
          }
        >
          <Table
            dataSource={calcResult?.rows || prodRows}
            columns={columns}
            rowKey="poz"
            pagination={false}
            expandable={{
              rowExpandable: () => calculationIsFresh,
              expandedRowRender: (record: StekloRowItem) => {
                const bd = record.cost_bd || {}
                const lines = bd.lines || []
                return (
                  <div style={{ padding: '8px 16px', background: '#fafafa', borderRadius: 6 }}>
                    <Text strong style={{ color: '#1677ff' }}>
                      🧮 {record.batch_adjusted ? 'Построчная расшифровка до перерасчёта партии' : 'Покомпонентная расшифровка себестоимости'} ({record.filling} · {record.width_mm}×{record.height_mm} мм):
                    </Text>
                    {record.batch_adjusted && (
                      <Text type="secondary" style={{ display: 'block', marginTop: 4 }}>
                        Стоимость раскроя и печи распределена между позициями рабочей партии; таблица ниже показывает исходные построчные нормы.
                      </Text>
                    )}
                    <Table
                      dataSource={lines}
                      rowKey="name"
                      pagination={false}
                      size="small"
                      columns={[
                        { title: 'Статья затрат', dataIndex: 'name', key: 'name' },
                        {
                          title: 'Норма расхода',
                          dataIndex: 'qty',
                          key: 'qty',
                          width: 140,
                          render: (q: number) => (q !== null && q !== undefined ? q.toFixed(3) : '—'),
                        },
                        { title: 'Ед.', dataIndex: 'unit', key: 'unit', width: 90 },
                        {
                          title: 'Цена за ед., ₽',
                          dataIndex: 'price',
                          key: 'price',
                          width: 140,
                          render: (p: number) => (p !== null && p !== undefined ? `${p.toLocaleString('ru-RU')} ₽` : 'нет цены'),
                        },
                        {
                          title: 'Сумма на 1 шт, ₽',
                          dataIndex: 'sum',
                          key: 'sum',
                          width: 160,
                          render: (s: number) => (s !== null && s !== undefined ? `${s.toFixed(1)} ₽` : '—'),
                        },
                      ]}
                      style={{ marginTop: 8 }}
                    />
                    <div style={{ marginTop: 8, display: 'flex', justifyContent: 'space-between' }}>
                      <Text type="secondary">
                        Стекло/герметики/гель Рефра — от площади; рамка — от периметра; ФОТ ППЖ = 8 000 ₽/день (норма 15 м²/день).
                      </Text>
                      <Text strong>
                        Итого себестоимость 1 шт: {record.cost_unit !== null && record.cost_unit !== undefined ? `${Math.round(record.cost_unit).toLocaleString('ru-RU')} ₽` : '—'}
                      </Text>
                    </div>
                  </div>
                )
              },
            }}
            locale={{
              emptyText: (
                <div className="steklo-empty-batch">
                  <Text type="secondary">Добавьте заявку из очереди или соберите отдельную позицию.</Text>
                  <Button type="primary" icon={<PlusOutlined />} onClick={() => {
                    setConstructorTarget('production')
                    setActiveTab('sales')
                  }}>Собрать позицию</Button>
                </div>
              ),
            }}
          />
        </Card>
      </div>
    )
  }

  // --- Рендер Вкладки 3: Интерактивный раскрой и площади ---
  const renderLayoutTab = () => {
    const sheets = calcResult?.sheets_packing || []
    const triplexBatches = calcResult?.triplex_batches || []
    const film = calcResult?.film_summary

    if (!sheets.length && !triplexBatches.length) {
      return (
        <Card>
          <Alert
            message="Для отображения раскроя необходимо рассчитать партию стеклопакетов во вкладке «Калькулятор (Производство)»"
            type="info"
            showIcon
          />
        </Card>
      )
    }

    const currentSheet: SheetPacking | undefined = sheets[selectedSheetIndex]

    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
        {/* Интерактивный раскрой листа 3210х2250 мм */}
        <Card
          title={
            <Space>
              <AppstoreOutlined style={{ color: '#1677ff' }} />
              <span>Схема раскроя стандартного листа стекла (3 210 × 2 250 мм)</span>
            </Space>
          }
          extra={
            <Space>
              <Text strong>Лист:</Text>
              {sheets.map((s, idx) => (
                <Button
                  key={idx}
                  type={selectedSheetIndex === idx ? 'primary' : 'default'}
                  onClick={() => setSelectedSheetIndex(idx)}
                >
                  Лист {idx + 1} ({s.efficiency_pct}%)
                </Button>
              ))}
            </Space>
          }
        >
          {currentSheet && (
            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 12 }}>
                <Space size={20}>
                  <Text>Всего листов стекла: <Text strong>{sheets.length} шт</Text></Text>
                  <Text>Площадь листа: <Text strong>{currentSheet.total_area} м²</Text></Text>
                  <Text>Полезная площадь: <Text strong style={{ color: '#389e0d' }}>{currentSheet.used_area} м²</Text></Text>
                  <Text>Площадь обрезков: <Text strong style={{ color: '#cf1322' }}>{currentSheet.waste_area} м²</Text></Text>
                  <Tag color={currentSheet.efficiency_pct > 70 ? 'green' : 'orange'} style={{ fontSize: 13, padding: '2px 8px' }}>
                    КИМ (эффективность): {currentSheet.efficiency_pct}%
                  </Tag>
                </Space>
              </div>

              {/* Интерактивный SVG чертеж листа */}
              <div
                style={{
                  width: '100%',
                  background: '#f0f5ff',
                  border: '2px solid #1677ff',
                  borderRadius: 6,
                  overflow: 'hidden',
                  padding: 10,
                }}
              >
                <svg
                  viewBox={`0 0 ${currentSheet.sheet_w} ${currentSheet.sheet_h}`}
                  style={{ width: '100%', maxHeight: 480, display: 'block' }}
                >
                  {/* Фоновая сетка и контур листа */}
                  <rect
                    x="0"
                    y="0"
                    width={currentSheet.sheet_w}
                    height={currentSheet.sheet_h}
                    fill="#e6f7ff"
                    stroke="#1677ff"
                    strokeWidth="4"
                  />

                  {/* Размещённые прямоугольники заготовок */}
                  {currentSheet.placements.map((p, pIdx) => {
                    const colors = ['#69b1ff', '#5cdbd3', '#b7eb8f', '#ffd666', '#ff85c0']
                    const fillColor = colors[pIdx % colors.length]

                    return (
                      <g key={pIdx}>
                        <rect
                          x={p.x}
                          y={p.y}
                          width={p.w}
                          height={p.h}
                          fill={fillColor}
                          stroke="#002766"
                          strokeWidth="3"
                          rx="4"
                        />
                        {p.w > 200 && p.h > 150 && (
                          <text
                            x={p.x + p.w / 2}
                            y={p.y + p.h / 2 - 8}
                            textAnchor="middle"
                            dominantBaseline="middle"
                            fill="#001529"
                            fontSize="48"
                            fontWeight="bold"
                          >
                            {p.label || `Поз.${p.poz}`}
                          </text>
                        )}
                        {p.w > 200 && p.h > 150 && (
                          <text
                            x={p.x + p.w / 2}
                            y={p.y + p.h / 2 + 48}
                            textAnchor="middle"
                            dominantBaseline="middle"
                            fill="#595959"
                            fontSize="40"
                          >
                            {p.w} × {p.h} мм {p.rotated ? '(90°)' : ''}
                          </text>
                        )}
                      </g>
                    )
                  })}
                </svg>
              </div>
            </div>
          )}
        </Card>

        {/* Стол запекания триплекса и расход пленки */}
        {triplexBatches.length > 0 && (
          <Row gutter={16}>
            <Col xs={24} lg={14}>
              <Card title="🔥 Столы запекания триплекса (2 200 × 3 700 мм, 2 стола в закладке)">
                {triplexBatches.map((b, idx) => (
                  <div key={idx} style={{ marginBottom: 16 }}>
                    <Text strong>Закладка № {b.batch_index} ({b.total_items} изделий):</Text>
                    <div style={{ display: 'flex', gap: 12, marginTop: 8 }}>
                      {/* Стол 1 */}
                      <div style={{ flex: 1, border: '1px solid #d9d9d9', padding: 8, borderRadius: 4, background: '#fffbe6' }}>
                        <Text strong style={{ fontSize: 12 }}>Стол 1 (заполнено {b.table_1_efficiency}%):</Text>
                        <svg viewBox={`0 0 ${b.table_w} ${b.table_h}`} style={{ width: '100%', height: 180, display: 'block', marginTop: 4 }}>
                          <rect x="0" y="0" width={b.table_w} height={b.table_h} fill="#fff1b8" stroke="#faad14" strokeWidth="4" />
                          {b.table_1.map((p, pi) => (
                            <rect key={pi} x={p.x} y={p.y} width={p.w} height={p.h} fill="#fa8c16" stroke="#873800" strokeWidth="4" />
                          ))}
                        </svg>
                      </div>
                      {/* Стол 2 */}
                      <div style={{ flex: 1, border: '1px solid #d9d9d9', padding: 8, borderRadius: 4, background: '#fffbe6' }}>
                        <Text strong style={{ fontSize: 12 }}>Стол 2 (заполнено {b.table_2_efficiency}%):</Text>
                        <svg viewBox={`0 0 ${b.table_w} ${b.table_h}`} style={{ width: '100%', height: 180, display: 'block', marginTop: 4 }}>
                          <rect x="0" y="0" width={b.table_w} height={b.table_h} fill="#fff1b8" stroke="#faad14" strokeWidth="4" />
                          {b.table_2.map((p, pi) => (
                            <rect key={pi} x={p.x} y={p.y} width={p.w} height={p.h} fill="#fa8c16" stroke="#873800" strokeWidth="4" />
                          ))}
                        </svg>
                      </div>
                    </div>
                  </div>
                ))}
              </Card>
            </Col>

            <Col xs={24} lg={10}>
              <Card title="📜 Рулон плёнки для триплекса (ширина 1 800 мм)">
                {film && (
                  <div>
                    <Descriptions column={1} bordered size="small">
                      <Descriptions.Item label="Ширина рулона">{film.roll_width_mm} мм</Descriptions.Item>
                      <Descriptions.Item label="Расход длины рулона">
                        <Text strong style={{ color: '#1677ff', fontSize: 15 }}>{film.total_run_m} пог. м</Text>
                      </Descriptions.Item>
                      <Descriptions.Item label="Площадь плёнки с отходом">
                        <Text strong>{film.total_sqm} м²</Text>
                      </Descriptions.Item>
                    </Descriptions>
                    <Paragraph type="secondary" style={{ marginTop: 12, fontSize: 12 }}>
                      Учитывается припуск +20 мм на раскрой каждой полосы вдоль рулона и оптимальная укладка поперёк полотна.
                    </Paragraph>
                  </div>
                )}
              </Card>
            </Col>
          </Row>
        )}
      </div>
    )
  }

  // --- Рендер Вкладки 4: Справочник цен и нормативов ---
  const renderSettingsTab = () => {
    const normalizedSearch = settingsSearchQuery.trim().toLocaleLowerCase('ru-RU')
    const visibleSettings = settingsCatalog
      .map((cat: any) => ({
        ...cat,
        rows: (cat.rows || []).filter((row: any) => !normalizedSearch ||
          Object.values(row).join(' ').toLocaleLowerCase('ru-RU').includes(normalizedSearch)),
      }))
      .filter((cat: any) => cat.rows.length > 0)
    return (
      <div className="steklo-settings-layout">
        <div className="steklo-settings-toolbar">
          <div>
            <Title level={4} style={{ margin: 0 }}><SettingOutlined /> Цены и производственные нормы</Title>
            <Text type="secondary">
              {canEditSettings ? 'Изменения применятся к следующим расчётам после сохранения.' : 'Только просмотр. Для изменения цен и норм запросите право «Настройки: редактирование». '}
            </Text>
          </div>
          <div className="steklo-settings-actions">
            <Input.Search
              allowClear
              placeholder="Найти цену или норму"
              value={settingsSearchQuery}
              onChange={(e) => setSettingsSearchQuery(e.target.value)}
              style={{ width: 260 }}
            />
            {settingsDirty && <Tag color="gold">Есть несохранённые изменения</Tag>}
            {canEditSettings && <Button
              type="primary"
              icon={<DownloadOutlined />}
              loading={savingSettings}
              disabled={!settingsDirty}
              onClick={handleSaveSettings}
            >
              Сохранить
            </Button>}
          </div>
        </div>

        {visibleSettings.map((cat: any, cIdx: number) => (
          <Card key={cIdx} title={cat.title} size="small">
            <Table
              dataSource={cat.rows}
              rowKey="key"
              pagination={false}
              size="small"
              columns={[
                { title: 'Элемент / Статья затрат', dataIndex: 'Элемент', key: 'Элемент' },
                { title: 'Ед. изм.', dataIndex: 'Ед.', key: 'Ед.', width: 110, responsive: ['md', 'lg', 'xl', 'xxl'] as ('md' | 'lg' | 'xl' | 'xxl')[], render: (u: string) => <Tag>{u}</Tag> },
                {
                  title: 'Значение в расчёте',
                  dataIndex: 'Значение',
                  key: 'Значение',
                  width: 180,
                  render: (_: any, rec: any) => {
                    const currentVal = settingsOverrides[rec.key] ?? rec['Значение']
                    if (rec['Значение'] === null && !rec.key) return null
                    return (
                      <InputNumber
                        disabled={!canEditSettings}
                        value={currentVal}
                        step={0.5}
                        onChange={(v) => {
                          setSettingsOverrides({
                            ...settingsOverrides,
                            [rec.key]: v,
                          })
                          setSettingsDirty(true)
                        }}
                        style={{ width: 140 }}
                      />
                    )
                  },
                },
                { title: 'Примечание', dataIndex: 'Примечание', key: 'Примечание', responsive: ['lg', 'xl', 'xxl'] as ('lg' | 'xl' | 'xxl')[], render: (n: string) => <Text type="secondary">{n}</Text> },
              ]}
            />
          </Card>
        ))}
        {visibleSettings.length === 0 && (
          <Alert type="info" showIcon message="Параметры не найдены" description="Измените запрос поиска или очистите строку." />
        )}
      </div>
    )
  }

  // --- Рендер Вкладки 4: История и архив ---
  const renderHistoryTab = () => {
    const reportColumns = [
      {
        title: 'ID',
        dataIndex: 'id',
        key: 'id',
        width: 60,
        responsive: ['lg', 'xl', 'xxl'] as ('lg' | 'xl' | 'xxl')[],
      },
      {
        title: 'Файл отчёта',
        dataIndex: 'filename',
        key: 'filename',
        render: (fn: string) => (
          <Space>
            <FileExcelOutlined style={{ color: '#52c41a', fontSize: 16 }} />
            <Text strong>{fn}</Text>
          </Space>
        ),
      },
      {
        title: 'Дата выгрузки',
        dataIndex: 'created_at',
        key: 'created_at',
        width: 170,
        responsive: ['md', 'lg', 'xl', 'xxl'] as ('md' | 'lg' | 'xl' | 'xxl')[],
        render: (dt: string) => (dt ? new Date(dt).toLocaleString('ru-RU') : '—'),
      },
      {
        title: 'Кто выгрузил',
        dataIndex: 'created_by_name',
        key: 'created_by_name',
        width: 150,
        responsive: ['xl', 'xxl'] as ('xl' | 'xxl')[],
        render: (n: string) => <Tag color="blue">{n || 'Пользователь'}</Tag>,
      },
      {
        title: 'Статус',
        dataIndex: 'exists',
        key: 'exists',
        width: 110,
        responsive: ['md', 'lg', 'xl', 'xxl'] as ('md' | 'lg' | 'xl' | 'xxl')[],
        render: (ex: boolean) =>
          ex ? <Tag color="success">В архиве</Tag> : <Tag color="error">Не найден</Tag>,
      },
      {
        title: 'Действия',
        key: 'actions',
        width: 190,
        render: (_: any, record: any) => (
          <Space>
            <Button
              type="primary"
              size="small"
              icon={<DownloadOutlined />}
              disabled={!record.exists || !canExportDocuments}
              onClick={() => handleDownloadPastReport(record)}
            >
              Скачать
            </Button>
            <Button
              size="small"
              icon={<ReloadOutlined />}
              disabled={!record.exists}
              onClick={() => handleRestorePastReport(record)}
            >
              Восстановить
            </Button>
          </Space>
        ),
      },
    ]

    const orderArchiveColumns = [
      {
        title: 'ID',
        dataIndex: 'id',
        key: 'id',
        width: 60,
        responsive: ['lg', 'xl', 'xxl'] as ('lg' | 'xl' | 'xxl')[],
      },
      {
        title: '№ Заказа',
        dataIndex: 'order_no',
        key: 'order_no',
        width: 130,
        render: (no: string) => <Text strong>{no || '—'}</Text>,
      },
      {
        title: 'Дата создания',
        dataIndex: 'created_at',
        key: 'created_at',
        width: 160,
        responsive: ['lg', 'xl', 'xxl'] as ('lg' | 'xl' | 'xxl')[],
        render: (dt: string) => (dt ? new Date(dt).toLocaleString('ru-RU') : '—'),
      },
      {
        title: 'Менеджер',
        dataIndex: 'created_by_name',
        key: 'created_by_name',
        width: 140,
        responsive: ['xl', 'xxl'] as ('xl' | 'xxl')[],
        render: (n: string) => <Tag>{n || 'Менеджер'}</Tag>,
      },
      {
        title: 'Позиций',
        key: 'items_count',
        width: 90,
        render: (_: any, r: any) => <Tag color="purple">{(r.items || []).length} шт</Tag>,
      },
      {
        title: 'Статус',
        dataIndex: 'status',
        key: 'status',
        width: 160,
        responsive: ['md', 'lg', 'xl', 'xxl'] as ('md' | 'lg' | 'xl' | 'xxl')[],
        render: (st: string) => {
          if (st === 'imported') {
            return <Tag color="green">✅ В производстве</Tag>
          }
          return <Tag color="gold">🟢 В очереди</Tag>
        },
      },
      {
        title: 'Примечание',
        dataIndex: 'note',
        key: 'note',
        responsive: ['xl', 'xxl'] as ('xl' | 'xxl')[],
        render: (note: string) => <Text italic type="secondary">{note || '—'}</Text>,
      },
      {
        title: 'Действия',
        key: 'actions',
        width: 180,
        render: (_: any, record: any) => (
          <Space>
            <Button
              size="small"
              icon={<EyeOutlined />}
              onClick={() => setViewOrderModal(record)}
            >
              Состав
            </Button>
            {canViewProdCalc && <Button
              type="dashed"
              size="small"
              icon={<ImportOutlined />}
              onClick={() => handleImportArchiveOrderToProd(record)}
            >
              В цех
            </Button>}
          </Space>
        ),
      },
    ]

    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
        {/* Карточка 1: Сформированные отчёты (Excel) */}
        <Card
          title={
            <Space>
              <FileExcelOutlined style={{ color: '#52c41a' }} />
              <span>Сформированные файлы отчётов по заполнениям (Excel)</span>
              <Tag color="green">{reportsHistory.length} файлов</Tag>
            </Space>
          }
          extra={
            <Button
              icon={<ReloadOutlined />}
              onClick={loadReportsHistory}
              loading={loadingReportsHistory}
            >
              Обновить
            </Button>
          }
        >
          <Paragraph type="secondary">
            Здесь хранятся все когда-либо сформированные и выгруженные ведомости по стеклопакетам. Вы можете в любой момент скачать ранее выгруженный файл Excel или нажать <b>«Восстановить в расчёт»</b>, чтобы автоматически вернуть все позиции в калькулятор производства.
          </Paragraph>
          <Table
            dataSource={reportsHistory}
            columns={reportColumns}
            rowKey="id"
            loading={loadingReportsHistory}
            pagination={{ pageSize: 10, showSizeChanger: true }}
            locale={{ emptyText: 'Нет сформированных отчётов' }}
          />
        </Card>

        {/* Карточка 2: Архив заказов от менеджеров */}
        <Card
          title={
            <Space>
              <FolderOpenOutlined style={{ color: '#1677ff' }} />
              <span>Архив заказов на стеклопакеты от продажников</span>
              <Tag color="blue">{ordersArchive.length} заказов</Tag>
            </Space>
          }
          extra={
            <Space>
              <Input.Search
                placeholder="Поиск по номеру заказа..."
                allowClear
                className="steklo-history-search"
                style={{ width: 260 }}
                value={archiveSearchQuery}
                onChange={(e) => setArchiveSearchQuery(e.target.value)}
                onSearch={(v) => loadOrdersArchive(v)}
              />
              <Button
                icon={<ReloadOutlined />}
                onClick={() => loadOrdersArchive(archiveSearchQuery)}
                loading={loadingOrdersArchive}
              >
                Обновить
              </Button>
            </Space>
          }
        >
          <Paragraph type="secondary">
            История всех заявок, созданных менеджерами или импортированных из заказов противопожарных дверей. Позволяет отследить статус каждого заказа, открыть его состав или повторно передать в калькулятор.
          </Paragraph>
          <Table
            dataSource={ordersArchive}
            columns={orderArchiveColumns}
            rowKey="id"
            loading={loadingOrdersArchive}
            pagination={{ pageSize: 10, showSizeChanger: true }}
            locale={{ emptyText: 'Заказов не найдено' }}
          />
        </Card>

        {/* Модальное окно просмотра состава архивного заказа */}
        <Modal
          title={`📋 Состав заказа № ${viewOrderModal?.order_no || '—'}`}
          open={!!viewOrderModal}
          onCancel={() => setViewOrderModal(null)}
          destroyOnHidden
          width={800}
          footer={[
            <Button key="close" onClick={() => setViewOrderModal(null)}>
              Закрыть
            </Button>,
            canViewProdCalc ? <Button
              key="load"
              type="primary"
              icon={<ImportOutlined />}
              onClick={() => {
                if (viewOrderModal) {
                  handleImportArchiveOrderToProd(viewOrderModal)
                  setViewOrderModal(null)
                }
              }}
            >
              Загрузить в рабочий расчёт
            </Button> : null,
          ]}
        >
          {viewOrderModal && (
            <div>
              <div style={{ marginBottom: 12 }}>
                <Text type="secondary">
                  Создан: {viewOrderModal.created_at?.slice(0, 16)} · Менеджер: {viewOrderModal.created_by_name || 'Менеджер'}
                </Text>
                {viewOrderModal.note && (
                  <div style={{ marginTop: 4 }}>
                    <Text italic>«{viewOrderModal.note}»</Text>
                  </div>
                )}
              </div>
              <Table
                dataSource={viewOrderModal.items || []}
                rowKey="poz"
                size="small"
                pagination={false}
                scroll={{ x: 'max-content' }}
                columns={[
                  { title: '№', dataIndex: 'poz', key: 'poz', width: 50 },
                  { title: 'Формула / Заполнение', dataIndex: 'filling', key: 'filling', render: (f: string) => <Text strong>{f}</Text> },
                  { title: 'Ш×В, мм', key: 'dims', render: (_: any, r: any) => `${r.width_mm} × ${r.height_mm}` },
                  { title: 'Кол-во', dataIndex: 'qty', key: 'qty', width: 80, render: (q: number) => <Tag color="cyan">{q} шт</Tag> },
                  { title: 'Тип', dataIndex: 'packet_type', key: 'type', render: (t: string) => <Tag>{t || 'Противопожарный'}</Tag> },
                  { title: 'Примечание', dataIndex: 'note', key: 'note' },
                ]}
              />
            </div>
          )}
        </Modal>
      </div>
    )
  }

  const tabItems = [
    ...(canRequestGlass || canViewProdCalc ? [{
      key: 'sales',
          label: (
        <span>
          {canRequestGlass ? <><ShoppingCartOutlined /> Новая заявка</> : <><CalculatorOutlined /> Конструктор</>}
        </span>
      ),
      children: renderSalesTab(),
    }] : []),
    ...(canViewProdCalc
      ? [
          {
            key: 'production',
            label: (
              <span>
                <CalculatorOutlined /> Производство
                {pendingOrders.length > 0 && <Badge count={pendingOrders.length} style={{ marginLeft: 6 }} />}
              </span>
            ),
            children: renderProdTab(),
          },
          {
            key: 'layout',
            label: (
              <span>
                <AppstoreOutlined /> Раскрой
              </span>
            ),
            children: renderLayoutTab(),
          },
        ]
      : []),
    ...(canViewHistory
      ? [
          {
            key: 'history',
            label: (
              <span>
                <HistoryOutlined /> История
              </span>
            ),
            children: renderHistoryTab(),
          },
        ]
      : []),
    ...(canViewSettings
      ? [
          {
            key: 'settings',
            label: (
              <span>
                <SettingOutlined /> Цены и нормы
              </span>
            ),
            children: renderSettingsTab(),
          },
        ]
      : []),
  ]

  return (
    <div className="steklo-page" style={{ padding: '16px 20px', width: '100%', margin: '0 auto' }}>
      <div style={{ marginBottom: 16 }}>
        <Title level={3} style={{ margin: 0 }}>
          🪟 Стеклопакеты
        </Title>
        <Text type="secondary">
          {canViewProdCalc
            ? 'Очередь заявок, рабочая партия, себестоимость и документы цеха.'
            : 'Соберите состав, укажите размеры и количество — затем отправьте заявку в производство.'}
        </Text>
      </div>

      <Tabs
        items={tabItems}
        activeKey={activeTab}
        onChange={(key) => {
          if (key === 'sales') {
            setConstructorTarget(canRequestGlass ? 'request' : 'production')
            setStandaloneResult(null)
          }
          setActiveTab(key)
        }}
        type="line"
      />

      {/* Модальное окно импорта остекления из заказа дверей */}
      <Modal
        title="📥 Загрузка остекления из подтверждённого заказа дверей"
        open={isImportDoorModalOpen}
        onCancel={() => setIsImportDoorModalOpen(false)}
        width={850}
        footer={[
          <Button key="cancel" onClick={() => setIsImportDoorModalOpen(false)}>
            Отмена
          </Button>,
          <Button
            key="import"
            type="primary"
            disabled={!extractedGlazingPreview?.items?.length}
            onClick={handleConfirmDoorGlazingImport}
          >
            Перенести остекление в заказ (+30 мм)
          </Button>,
        ]}
      >
        <Paragraph>
          Выберите подтверждённый заказ дверей. Система автоматически найдёт все остеклённые двери (включая вторую створку для двупольных дверей), сопоставит типы стеклопакетов и добавит <b>+30 мм</b> технологического зазора под прижимную рамку.
        </Paragraph>

        <div style={{ marginBottom: 16 }}>
          <Text strong>Выберите заказ дверей:</Text>
          <Select
            placeholder="Выберите заказ из списка..."
            style={{ width: '100%', marginTop: 6 }}
            value={selectedDoorOrderId}
            onChange={handleSelectDoorOrder}
          >
            {doorOrdersList.map((ord: any) => (
              <Select.Option key={ord.id} value={ord.id}>
                № {ord.invoice_num || ord.title || `Заказ-${ord.id}`} · Клиент: {ord.client_name || ord.client_display_name || '—'} · Дверей: {ord.total_doors_count || ord.positions_count || 0}
              </Select.Option>
            ))}
          </Select>
        </div>

        {extractingGlazing && <Alert message="Извлечение остекления из заказа..." type="info" showIcon />}

        {extractedGlazingPreview && (
          <div>
            <div style={{ marginBottom: 12 }}>
              <Tag color="green">Найдено стеклопакетов: {extractedGlazingPreview.items?.length || 0} шт</Tag>
              <Text type="secondary">Заказ: {extractedGlazingPreview.order_number} ({extractedGlazingPreview.customer_name})</Text>
            </div>

            <Table
              dataSource={extractedGlazingPreview.items}
              rowKey="poz"
              pagination={false}
              size="small"
              columns={[
                { title: 'Поз.', dataIndex: 'position_number', key: 'pos', width: 60 },
                { title: 'Формула', dataIndex: 'filling', key: 'filling', render: (f: string) => <Text strong>{f}</Text> },
                {
                  title: 'Видимый размер двери',
                  key: 'vis',
                  render: (_: any, r: any) => `${r.visible_width_mm} × ${r.visible_height_mm} мм`,
                },
                {
                  title: 'Габарит под заказ (+30мм)',
                  key: 'ord',
                  render: (_: any, r: any) => (
                    <Text strong style={{ color: '#1677ff' }}>
                      {r.width_mm} × {r.height_mm} мм
                    </Text>
                  ),
                },
                { title: 'Кол-во', dataIndex: 'qty', key: 'qty', width: 80, render: (q: number) => <Tag color="cyan">{q} шт</Tag> },
                { title: 'Створка', dataIndex: 'note', key: 'note', render: (n: string) => <Text type="secondary" style={{ fontSize: 12 }}>{n}</Text> },
              ]}
              locale={{ emptyText: 'В выбранном заказе нет дверей с остеклением.' }}
            />
          </div>
        )}
      </Modal>

      {/* Модальное окно объединения заказов в сводную партию */}
      <Modal
        title="⚡ Объединение заказов в сводную производственную партию"
        open={isMergeBatchModalOpen}
        onCancel={() => setIsMergeBatchModalOpen(false)}
        destroyOnHidden
        width={720}
        footer={[
          <Button key="cancel" onClick={() => setIsMergeBatchModalOpen(false)}>
            Отмена
          </Button>,
          <Button
            key="submit"
            type="primary"
            icon={<BranchesOutlined />}
            loading={mergingBatch}
            onClick={handleConfirmMergeBatch}
            style={{ background: '#722ed1', borderColor: '#722ed1' }}
          >
            ⚡ Объединить и рассчитать партию
          </Button>,
        ]}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <Alert
            message={`Выбрано заказов для объединения в цеховую партию: ${selectedPendingOrderIds.length} шт.`}
            description="Все стеклопакеты из выбранных заказов будут скомпонованы на общие листы раскроя 3210×2250 мм и столы триплекса для минимизации отходов и экономии пленки."
            type="success"
            showIcon
          />

          <div>
            <Text strong>Выбранные заказы:</Text>
            <div style={{ marginTop: 6, display: 'flex', flexWrap: 'wrap', gap: 8 }}>
              {pendingOrders
                .filter((o) => selectedPendingOrderIds.includes(o.id))
                .map((ord) => (
                  <Tag key={ord.id} color="purple" style={{ padding: '4px 10px', fontSize: 13 }}>
                    № {ord.order_no || '—'} ({ord.items?.length || 0} поз. /{' '}
                    {ord.items?.reduce((s: number, it: any) => s + (it.qty || 1), 0)} шт)
                  </Tag>
                ))}
            </div>
          </div>

          <div>
            <Text strong>Название / Номер сводной производственной партии:</Text>
            <Input
              value={mergeBatchName}
              onChange={(e) => setMergeBatchName(e.target.value)}
              placeholder="Например: Партия от 02.11.2026 (Заказы 110+112)"
              style={{ marginTop: 6 }}
            />
          </div>

          <div>
            <Text strong>Режим загрузки в калькулятор цеха:</Text>
            <div style={{ marginTop: 6 }}>
              <Radio.Group
                value={mergeMode}
                onChange={(e) => setMergeMode(e.target.value)}
              >
                <Space direction="vertical">
                  <Radio value="replace">
                    <b>Заменить текущий рабочий расчёт</b> (рекомендуется — формирует чистую партию)
                  </Radio>
                  <Radio value="append">
                    <b>Добавить к уже набранным позициям</b> в калькуляторе
                  </Radio>
                </Space>
              </Radio.Group>
            </div>
          </div>
        </div>
      </Modal>
    </div>
  )
}
