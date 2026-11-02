import { useState, useEffect } from 'react'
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
} from '@ant-design/icons'
import {
  stekloApi,
  type StekloCatalog,
  type StekloRowItem,
  type CalculateStekloResponse,
  type SheetPacking,
} from '../api'
import axios from 'axios'

const { Title, Text, Paragraph } = Typography

export default function StekloPage() {
  const [activeTab, setActiveTab] = useState('sales')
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

  // Конструктор новой позиции
  const [packetType, setPacketType] = useState('Противопожарный')
  const [cGlasses, setCGlasses] = useState<string[]>(['4М1', '4М1'])
  const [cSpacers, setCSpacers] = useState<string[]>(['16'])
  const [cTempers, setCTempers] = useState<string[]>(['', ''])
  const [cWidth, setCWidth] = useState<number>(330)
  const [cHeight, setCHeight] = useState<number>(1430)
  const [cQty, setCQty] = useState<number>(1)
  const [currentFormula, setCurrentFormula] = useState('4М1-16-4М1')

  // --- Состояние вкладки «Калькулятор (Производство)» ---
  const [pendingOrders, setPendingOrders] = useState<any[]>([])
  const [prodRows, setProdRows] = useState<StekloRowItem[]>([])
  const [prodMarkupPct, setProdMarkupPct] = useState<number>(0)
  const [calcResult, setCalcResult] = useState<CalculateStekloResponse | null>(null)
  const [calculating, setCalculating] = useState(false)

  // --- Состояние вкладки «Справочник цен и нормативов» ---
  const [settingsCatalog, setSettingsCatalog] = useState<any[]>([])
  const [settingsOverrides, setSettingsOverrides] = useState<Record<string, any>>({})
  const [savingSettings, setSavingSettings] = useState(false)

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
      const cat = await stekloApi.getCatalog()
      setCatalog(cat)
      await loadPendingOrders()
      await loadSettings()
      await loadReportsHistory()
      await loadOrdersArchive()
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
    } catch (err) {
      console.error(err)
    }
  }

  useEffect(() => {
    loadInitialData()
    // Восстановление рабочего расчёта при перезагрузке страницы
    const saved = localStorage.getItem('steklo_prod_rows')
    if (saved) {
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
    if (!catalog) return
    const updateFormula = async () => {
      try {
        const res = await stekloApi.buildFilling({
          packet_type: packetType,
          glasses: cGlasses,
          spacers: cSpacers,
          tempers: cTempers,
        })
        setCurrentFormula(res.formula || '')
      } catch (e) {
        console.error(e)
      }
    }
    updateFormula()
  }, [packetType, cGlasses, cSpacers, cTempers])

  // Переключение типа стеклопакета в конструкторе
  const handlePacketTypeChange = (newType: string) => {
    setPacketType(newType)
    if (newType === 'Противопожарный') {
      setCGlasses(['4М1', '4М1'])
      setCSpacers(['16'])
      setCTempers(['', ''])
    } else if (newType === 'Триплекс (отдельно)') {
      setCGlasses(['3.1.3'])
      setCSpacers([])
      setCTempers([''])
    } else {
      setCGlasses(['4М1', '4М1'])
      setCSpacers(['16 алюм'])
      setCTempers(['', ''])
    }
  }

  // Добавление камеры в стеклопакет
  const handleAddCamera = () => {
    const defaultGlass = packetType === 'Противопожарный' ? '4М1' : '4М1'
    const defaultSpacer = packetType === 'Противопожарный' ? '16' : '16 алюм'
    setCGlasses([...cGlasses, defaultGlass])
    setCSpacers([...cSpacers, defaultSpacer])
    setCTempers([...cTempers, ''])
  }

  // Добавление строки в список заказа продажника
  const handleAddSalesRow = () => {
    if (cWidth <= 0 || cHeight <= 0 || cQty <= 0) {
      message.warning('Укажите корректные размеры и количество')
      return
    }

    const newRow: StekloRowItem = {
      poz: salesRows.length + 1,
      order_no: salesOrderNo.trim() || 'Заказ',
      filling: currentFormula,
      width_mm: cWidth,
      height_mm: cHeight,
      qty: cQty,
      packet_type: packetType,
      glasses: [...cGlasses],
      spacers: [...cSpacers],
      tempers: [...cTempers],
      nonstd: packetType === 'Противопожарный' || cTempers.some(Boolean),
      note: 'Вручную из конструктора',
    }

    setSalesRows([...salesRows, newRow])
    message.success(`Позиция «${currentFormula}» (${cWidth}×${cHeight} мм) добавлена в заказ`)
  }

  // Открытие модалки загрузки дверей
  const handleOpenDoorImportModal = async () => {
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
    try {
      const items = (order.items || []).map((it: any, idx: number) => ({
        ...it,
        poz: prodRows.length + idx + 1,
        order_no: order.order_no || 'Заказ',
      }))
      const newProdRows = [...prodRows, ...items]
      setProdRows(newProdRows)
      await stekloApi.markOrderImported(order.id)
      message.success(`Заказ № ${order.order_no} импортирован в расчёт производства (${items.length} поз.)`)
      await loadPendingOrders()
      runCalculation(newProdRows, prodMarkupPct)
    } catch (err: any) {
      message.error('Ошибка импорта: ' + (err.response?.data?.detail || err.message))
    }
  }

  // Запуск расчета себестоимости партии
  const runCalculation = async (rows: StekloRowItem[], markupPct: number) => {
    if (!rows.length) {
      setCalcResult(null)
      return
    }
    setCalculating(true)
    try {
      try {
        localStorage.setItem('steklo_prod_rows', JSON.stringify(rows))
      } catch (e) {
        console.error(e)
      }
      const res = await stekloApi.calculate(rows, markupPct)
      setCalcResult(res)
    } catch (err: any) {
      message.error('Ошибка расчёта: ' + (err.response?.data?.detail || err.message))
    } finally {
      setCalculating(false)
    }
  }

  // Скачивание Excel-файлов
  const handleDownloadExcel = async (type: 'report' | 'materials' | 'cost_check') => {
    if (!prodRows.length) {
      message.warning('Сначала добавьте позиции для формирования документа')
      return
    }
    setLoading(true)
    try {
      let blob: Blob
      let filename = 'document.xlsx'
      if (type === 'report') {
        blob = await stekloApi.downloadReportXlsx(prodRows, prodMarkupPct)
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
    setProdRows([])
    setCalcResult(null)
    try {
      localStorage.removeItem('steklo_prod_rows')
    } catch (e) {
      console.error(e)
    }
    message.info('Рабочий расчёт стеклопакетов очищен')
  }

  // Сохранение настроек справочника цен
  const handleSaveSettings = async () => {
    setSavingSettings(true)
    try {
      await stekloApi.saveSettings(settingsOverrides)
      message.success('Справочник цен и нормативов успешно сохранён!')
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
        render: (_: any, r: StekloRowItem) => (
          <Text>{(((r.width_mm * r.height_mm) / 1e6) * r.qty).toFixed(3)} м²</Text>
        ),
      },
      {
        title: 'Примечание / Привязка к двери',
        dataIndex: 'note',
        key: 'note',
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
      <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
        {/* Верхняя плашка действий */}
        <Card
          style={{ background: '#fafafa' }}
          title={
            <Space>
              <ShoppingCartOutlined style={{ color: '#1677ff' }} />
              <span>Создание заявки на стеклопакеты от менеджера</span>
            </Space>
          }
          extra={
            <Button
              type="primary"
              icon={<ImportOutlined />}
              onClick={handleOpenDoorImportModal}
              style={{ background: '#52c41a', borderColor: '#52c41a' }}
            >
              📥 Загрузить остекление из заказа дверей
            </Button>
          }
        >
          <Row gutter={16}>
            <Col span={8}>
              <Text strong>№ Заказа / Счёта:</Text>
              <Input
                placeholder="Например: Заказ-8 (Каменев)"
                value={salesOrderNo}
                onChange={(e) => setSalesOrderNo(e.target.value)}
                style={{ marginTop: 4 }}
              />
            </Col>
            <Col span={16}>
              <Text strong>Примечание для производства:</Text>
              <Input
                placeholder="Срочность, требования по доставке, согласование"
                value={salesNote}
                onChange={(e) => setSalesNote(e.target.value)}
                style={{ marginTop: 4 }}
              />
            </Col>
          </Row>
        </Card>

        {/* Конструктор новой позиции */}
        <Card title="🧩 Конструктор стеклопакета (ручной набор)">
          <Row gutter={16} align="middle">
            <Col span={6}>
              <Text strong>Тип стеклопакета:</Text>
              <Select
                value={packetType}
                onChange={handlePacketTypeChange}
                style={{ width: '100%', marginTop: 4 }}
              >
                {catalog?.packet_types.map((t) => (
                  <Select.Option key={t} value={t}>
                    {t}
                  </Select.Option>
                ))}
              </Select>
            </Col>

            <Col span={10}>
              <Text strong>Слои стекла и рамок:</Text>
              <div style={{ marginTop: 4, display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {cGlasses.map((g, idx) => (
                  <Space key={idx} size={4}>
                    <Select
                      size="small"
                      value={g}
                      style={{ width: 90 }}
                      onChange={(val) => {
                        const copy = [...cGlasses]
                        copy[idx] = val
                        setCGlasses(copy)
                      }}
                    >
                      {(packetType === 'Противопожарный'
                        ? catalog?.fire_glasses
                        : catalog?.simple_glasses
                      )?.map((opt) => (
                        <Select.Option key={opt} value={opt}>
                          {opt}
                        </Select.Option>
                      ))}
                    </Select>
                    {idx < cSpacers.length && (
                      <Select
                        size="small"
                        value={cSpacers[idx]}
                        style={{ width: 90 }}
                        onChange={(val) => {
                          const copy = [...cSpacers]
                          copy[idx] = val
                          setCSpacers(copy)
                        }}
                      >
                        {(packetType === 'Противопожарный'
                          ? catalog?.fire_spacers
                          : catalog?.simple_spacers
                        )?.map((opt) => (
                          <Select.Option key={opt} value={opt}>
                            {opt}
                          </Select.Option>
                        ))}
                      </Select>
                    )}
                  </Space>
                ))}
                {packetType !== 'Триплекс (отдельно)' && cGlasses.length < 3 && (
                  <Button size="small" type="dashed" onClick={handleAddCamera}>
                    + Камера
                  </Button>
                )}
              </div>
            </Col>

            <Col span={8}>
              <Text strong>Текущая формула:</Text>
              <div style={{ marginTop: 4 }}>
                <Tag color="geekblue" style={{ fontSize: 14, padding: '4px 10px' }}>
                  {currentFormula || '4М1-16-4М1'}
                </Tag>
              </div>
            </Col>
          </Row>

          <Divider style={{ margin: '14px 0' }} />

          <Row gutter={16} align="bottom">
            <Col span={5}>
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
            <Col span={5}>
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
            <Col span={4}>
              <Text strong>Количество, шт:</Text>
              <InputNumber
                value={cQty}
                min={1}
                max={100}
                onChange={(v) => setCQty(v || 1)}
                style={{ width: '100%', marginTop: 4 }}
              />
            </Col>
            <Col span={5}>
              <Text type="secondary" style={{ fontSize: 12 }}>
                Площадь 1 шт: {((cWidth * cHeight) / 1e6).toFixed(3)} м²
              </Text>
            </Col>
            <Col span={5} style={{ textAlign: 'right' }}>
              <Button
                type="primary"
                icon={<PlusOutlined />}
                onClick={handleAddSalesRow}
                block
              >
                Добавить позицию
              </Button>
            </Col>
          </Row>
        </Card>

        {/* Список набранных позиций */}
        <Card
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
            scroll={{ x: 'max-content' }}
            locale={{ emptyText: 'Заказ пуст. Добавьте позиции из конструктора или загрузите из заказа дверей.' }}
          />
        </Card>
      </div>
    )
  }

  // --- Рендер Вкладки 2: Калькулятор производства ---
  const renderProdTab = () => {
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
        render: (_: any, r: StekloRowItem) => {
          const bd = r.cost_bd || {}
          return bd.unit_cost !== null && bd.unit_cost !== undefined ? (
            <Text strong style={{ color: '#cf1322' }}>
              {Math.round(bd.unit_cost).toLocaleString('ru-RU')} ₽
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
        render: (_: any, r: StekloRowItem) => {
          const bd = r.cost_bd || {}
          return bd.unit_cost !== null && bd.unit_cost !== undefined ? (
            <Text strong>
              {Math.round(bd.unit_cost * r.qty).toLocaleString('ru-RU')} ₽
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
        render: (_: any, r: StekloRowItem) => (
          <Text strong style={{ color: '#389e0d' }}>
            {r.cost_price ? `${Math.round(r.cost_price * r.qty).toLocaleString('ru-RU')} ₽` : '—'}
          </Text>
        ),
      },
      {
        title: '',
        key: 'del',
        width: 50,
        render: (_: any, __: any, idx: number) => (
          <Button
            type="text"
            danger
            icon={<DeleteOutlined />}
            onClick={() => {
              const updated = prodRows.filter((_, i) => i !== idx)
              setProdRows(updated)
              runCalculation(updated, prodMarkupPct)
            }}
          />
        ),
      },
    ]

    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
        {/* Очередь заказов от продажников */}
        <Card
          title={
            <Space>
              <Badge count={pendingOrders.length} offset={[10, 0]}>
                <span>📥 Заказы от менеджеров, ожидающие импорта в цех</span>
              </Badge>
            </Space>
          }
        >
          {pendingOrders.length === 0 ? (
            <Paragraph type="secondary" style={{ margin: 0 }}>
              Нет новых заказов в очереди. Все переданные заказы уже импортированы в расчёт.
            </Paragraph>
          ) : (
            <Row gutter={[16, 16]}>
              {pendingOrders.map((ord: any) => (
                <Col key={ord.id} span={8}>
                  <Card
                    size="small"
                    title={`Заказ № ${ord.order_no || '—'}`}
                    extra={
                      <Button
                        type="primary"
                        size="small"
                        icon={<ImportOutlined />}
                        onClick={() => handleImportPendingOrderToProd(ord)}
                      >
                        Импортировать
                      </Button>
                    }
                  >
                    <Text type="secondary">
                      Дата: {ord.created_at?.slice(0, 16)} · Создал: {ord.created_by_name || 'Менеджер'}
                    </Text>
                    {ord.note && <div><Text italic>«{ord.note}»</Text></div>}
                    <div style={{ marginTop: 8 }}>
                      <Tag color="blue">{ord.items?.length || 0} позиций</Tag>
                    </div>
                  </Card>
                </Col>
              ))}
            </Row>
          )}
        </Card>

        {/* Сводные показатели себестоимости и действия */}
        <Card>
          <Row gutter={24} align="middle">
            <Col span={6}>
              <Statistic
                title="Итого себестоимость партии"
                value={calcResult?.cost_total || 0}
                precision={0}
                suffix="₽"
                styles={{ content: { color: '#cf1322', fontWeight: 'bold' } }}
              />
            </Col>
            <Col span={6}>
              <Statistic
                title="Итого цена с наценкой"
                value={calcResult?.price_total || 0}
                precision={0}
                suffix="₽"
                styles={{ content: { color: '#389e0d', fontWeight: 'bold' } }}
              />
            </Col>
            <Col span={6}>
              <Text strong>Наценка на партию, %:</Text>
              <div style={{ marginTop: 4 }}>
                <Space.Compact style={{ width: '100%' }}>
                  <InputNumber
                    value={prodMarkupPct}
                    min={0}
                    max={200}
                    step={5}
                    onChange={(v) => {
                      const val = v || 0
                      setProdMarkupPct(val)
                      runCalculation(prodRows, val)
                    }}
                    style={{ width: 'calc(100% - 36px)' }}
                  />
                  <Button disabled style={{ width: 36, padding: 0 }}>%</Button>
                </Space.Compact>
              </div>
            </Col>
            <Col span={6} style={{ textAlign: 'right' }}>
              <Space style={{ display: 'flex', flexDirection: 'column', width: '100%' }}>
                <Button
                  type="primary"
                  icon={<FileExcelOutlined />}
                  block
                  loading={loading}
                  onClick={() => handleDownloadExcel('report')}
                >
                  📥 Отчёт по заполнениям (Excel)
                </Button>
                <Button
                  icon={<DownloadOutlined />}
                  block
                  loading={loading}
                  onClick={() => handleDownloadExcel('materials')}
                >
                  📦 Ведомость материалов (Excel)
                </Button>
                <Button
                  type="dashed"
                  size="small"
                  block
                  onClick={() => handleDownloadExcel('cost_check')}
                >
                  🧮 Проверка формул себестоимости
                </Button>
              </Space>
            </Col>
          </Row>
        </Card>

        {/* Таблица текущих позиций с раскрывающейся покомпонентной расшифровкой */}
        <Card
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
                icon={<HistoryOutlined />}
                onClick={() => setActiveTab('history')}
              >
                Открыть архив и историю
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
            scroll={{ x: 'max-content' }}
            expandable={{
              expandedRowRender: (record: StekloRowItem) => {
                const bd = record.cost_bd || {}
                const lines = bd.lines || []
                return (
                  <div style={{ padding: '8px 16px', background: '#fafafa', borderRadius: 6 }}>
                    <Text strong style={{ color: '#1677ff' }}>
                      🧮 Покомпонентная расшифровка себестоимости ({record.filling} · {record.width_mm}×{record.height_mm} мм):
                    </Text>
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
                        Итого себестоимость 1 шт: {bd.unit_cost ? `${Math.round(bd.unit_cost).toLocaleString('ru-RU')} ₽` : '—'}
                      </Text>
                    </div>
                  </div>
                )
              },
            }}
            locale={{ emptyText: 'Нет позиций в расчёте. Импортируйте заказ из очереди выше.' }}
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
            <Col span={14}>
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

            <Col span={10}>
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
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <Title level={4} style={{ margin: 0 }}>
              <SettingOutlined /> Справочник цен себестоимости и нормативов стеклопакетов
            </Title>
            <Text type="secondary">
              Правка цен на стёкла, дистанционные рамки, герметики, гель Рефра-01, нормативы ФОТ и производительности.
              Значения сохраняются в steklo_price_overrides.json и применяются мгновенно.
            </Text>
          </div>
          <Button
            type="primary"
            icon={<DownloadOutlined />}
            loading={savingSettings}
            onClick={handleSaveSettings}
          >
            💾 Сохранить изменения в себестоимость
          </Button>
        </div>

        {settingsCatalog.map((cat: any, cIdx: number) => (
          <Card key={cIdx} title={cat.title} size="small">
            <Table
              dataSource={cat.rows}
              rowKey="key"
              pagination={false}
              size="small"
              columns={[
                { title: 'Элемент / Статья затрат', dataIndex: 'Элемент', key: 'Элемент' },
                { title: 'Ед. изм.', dataIndex: 'Ед.', key: 'Ед.', width: 110, render: (u: string) => <Tag>{u}</Tag> },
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
                        value={currentVal}
                        step={0.5}
                        onChange={(v) => {
                          setSettingsOverrides({
                            ...settingsOverrides,
                            [rec.key]: v,
                          })
                        }}
                        style={{ width: 140 }}
                      />
                    )
                  },
                },
                { title: 'Примечание', dataIndex: 'Примечание', key: 'Примечание', render: (n: string) => <Text type="secondary">{n}</Text> },
              ]}
            />
          </Card>
        ))}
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
        render: (dt: string) => (dt ? new Date(dt).toLocaleString('ru-RU') : '—'),
      },
      {
        title: 'Кто выгрузил',
        dataIndex: 'created_by_name',
        key: 'created_by_name',
        width: 150,
        render: (n: string) => <Tag color="blue">{n || 'Пользователь'}</Tag>,
      },
      {
        title: 'Статус',
        dataIndex: 'exists',
        key: 'exists',
        width: 110,
        render: (ex: boolean) =>
          ex ? <Tag color="success">В архиве</Tag> : <Tag color="error">Не найден</Tag>,
      },
      {
        title: 'Действия',
        key: 'actions',
        width: 280,
        render: (_: any, record: any) => (
          <Space>
            <Button
              type="primary"
              size="small"
              icon={<DownloadOutlined />}
              disabled={!record.exists}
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
              Восстановить в расчёт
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
      },
      {
        title: '№ Заказа',
        dataIndex: 'order_no',
        key: 'order_no',
        width: 150,
        render: (no: string) => <Text strong>{no || '—'}</Text>,
      },
      {
        title: 'Дата создания',
        dataIndex: 'created_at',
        key: 'created_at',
        width: 160,
        render: (dt: string) => (dt ? new Date(dt).toLocaleString('ru-RU') : '—'),
      },
      {
        title: 'Менеджер',
        dataIndex: 'created_by_name',
        key: 'created_by_name',
        width: 140,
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
        render: (note: string) => <Text italic type="secondary">{note || '—'}</Text>,
      },
      {
        title: 'Действия',
        key: 'actions',
        width: 260,
        render: (_: any, record: any) => (
          <Space>
            <Button
              size="small"
              icon={<EyeOutlined />}
              onClick={() => setViewOrderModal(record)}
            >
              Состав
            </Button>
            <Button
              type="dashed"
              size="small"
              icon={<ImportOutlined />}
              onClick={() => handleImportArchiveOrderToProd(record)}
            >
              Загрузить в цех
            </Button>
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
            scroll={{ x: 'max-content' }}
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
            scroll={{ x: 'max-content' }}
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
            <Button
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
            </Button>,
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
    {
      key: 'sales',
      label: (
        <span>
          <ShoppingCartOutlined /> Заказ стеклопакетов (Продажи)
        </span>
      ),
      children: renderSalesTab(),
    },
    {
      key: 'production',
      label: (
        <span>
          <CalculatorOutlined /> Калькулятор стеклопакета (Производство)
          {pendingOrders.length > 0 && <Badge count={pendingOrders.length} style={{ marginLeft: 6 }} />}
        </span>
      ),
      children: renderProdTab(),
    },
    {
      key: 'layout',
      label: (
        <span>
          <AppstoreOutlined /> Интерактивный раскрой и площади
        </span>
      ),
      children: renderLayoutTab(),
    },
    {
      key: 'history',
      label: (
        <span>
          <HistoryOutlined /> 🗂 История и архив
        </span>
      ),
      children: renderHistoryTab(),
    },
    {
      key: 'settings',
      label: (
        <span>
          <SettingOutlined /> Справочник цен и нормативов
        </span>
      ),
      children: renderSettingsTab(),
    },
  ]

  return (
    <div style={{ padding: '24px', maxWidth: 1400, margin: '0 auto' }}>
      <div style={{ marginBottom: 16 }}>
        <Title level={3} style={{ margin: 0 }}>
          🪟 Модуль стеклопакетов (НГ-Групп → БДК)
        </Title>
        <Text type="secondary">
          Сквозной процесс: Заявка от менеджера (в т.ч. авто-импорт из заказа дверей +30 мм) → Покомпонентная себестоимость в цехе → 2D-раскрой стекла и триплекса → Выгрузка бланков «Отчёт по заполнениям».
        </Text>
      </div>

      <Tabs items={tabItems} activeKey={activeTab} onChange={setActiveTab} type="card" />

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
                № {ord.order_number || `Заказ-${ord.id}`} · Клиент: {ord.customer_name || '—'} · Дверей: {ord.items_count || ord.total_quantity || 0}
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
    </div>
  )
}
