import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  Input,
  Progress,
  Radio,
  Row,
  Space,
  Spin,
  Table,
  Tag,
  Typography,
  message,
} from 'antd'
import {
  CameraOutlined,
  CheckCircleOutlined,
  PrinterOutlined,
  QrcodeOutlined,
  ReloadOutlined,
  SearchOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons'
import { api } from '../api'
import QrCameraScannerModal from '../components/QrCameraScannerModal'

function normalizeScanCode(raw: string): string {
  const ruToEn: Record<string, string> = {
    'й': 'q', 'ц': 'w', 'у': 'e', 'к': 'r', 'е': 't', 'н': 'y', 'г': 'u', 'ш': 'i', 'щ': 'o', 'з': 'p',
    'х': '[', 'ъ': ']', 'ф': 'a', 'ы': 's', 'в': 'd', 'а': 'f', 'п': 'g', 'р': 'h', 'о': 'j', 'л': 'k',
    'д': 'l', 'ж': ';', 'э': '\'', 'я': 'z', 'ч': 'x', 'с': 'c', 'м': 'v', 'и': 'b', 'т': 'n', 'ь': 'm',
    'б': ',', 'ю': '.', 'ё': '`',
    'Й': 'Q', 'Ц': 'W', 'У': 'E', 'К': 'R', 'Е': 'T', 'Н': 'Y', 'Г': 'U', 'Ш': 'I', 'Щ': 'O', 'З': 'P',
    'Х': '{', 'Ъ': '}', 'Ф': 'A', 'Ы': 'S', 'В': 'D', 'А': 'F', 'П': 'G', 'Р': 'H', 'О': 'J', 'Л': 'K',
    'Д': 'L', 'Ж': ':', 'Э': '"', 'Я': 'Z', 'Ч': 'X', 'С': 'C', 'М': 'V', 'И': 'B', 'Т': 'N', 'Ь': 'M',
    'Б': '<', 'Ю': '>', 'Ё': '~',
  }
  return raw
    .trim()
    .split('')
    .map((ch) => ruToEn[ch] ?? ch)
    .join('')
    .toUpperCase()
}

export default function AssemblyTerminalPage() {
  const [messageApi, messageContext] = message.useMessage()

  const [batches, setBatches] = useState<any[]>([])
  const [loadingBatches, setLoadingBatches] = useState(false)
  const [selectedBatchId, setSelectedBatchId] = useState<number | null>(null)
  const [selectedBatchDetail, setSelectedBatchDetail] = useState<any | null>(null)
  const [loadingBatchDetail, setLoadingBatchDetail] = useState(false)

  const [invoiceSearch, setInvoiceSearch] = useState('')
  const [invoiceStatusFilter, setInvoiceStatusFilter] = useState<'all' | 'active' | 'done'>('all')
  const [doorSearch, setDoorSearch] = useState('')
  const [printing, setPrinting] = useState(false)

  const [lastPrintedInfo, setLastPrintedInfo] = useState<{ item: any; imageUrl: string } | null>(null)
  const [duplicateWarningItem, setDuplicateWarningItem] = useState<any | null>(null)

  const [isCameraScannerOpen, setIsCameraScannerOpen] = useState(false)
  const [scannerListenMode, setScannerListenMode] = useState(false)
  const [serialConnected, setSerialConnected] = useState(false)
  const [sheetCodeType, setSheetCodeType] = useState<'qr' | 'barcode'>('barcode')

  const doorSearchInputRef = useRef<any>(null)
  const scanningRef = useRef(false)
  const scanBufferRef = useRef<{ value: string; lastTs: number }>({ value: '', lastTs: 0 })
  const handleScanPrintRef = useRef<(code?: string) => void>(() => {})
  const serialPortRef = useRef<any>(null)
  const serialReaderRef = useRef<any>(null)
  const serialStopRef = useRef(false)

  const isTabletOrMobile = () =>
    'ontouchstart' in window ||
    navigator.maxTouchPoints > 0 ||
    /Android|iPhone|iPad|iPod|Mobile|Tablet/i.test(navigator.userAgent)

  const printLabelImageOnGodex = (imageDataUrl: string, labelOrientation: string) => {
    const isHoriz = labelOrientation !== 'vertical'
    const wMm = isHoriz ? 100 : 80
    const hMm = isHoriz ? 80 : 100

    document.getElementById('godex-print-style')?.remove()
    document.getElementById('godex-print-root')?.remove()

    const style = document.createElement('style')
    style.id = 'godex-print-style'
    style.textContent = `
      #godex-print-root { display: none; }
      @media print {
        @page { size: ${wMm}mm ${hMm}mm; margin: 0; }
        html, body { margin: 0 !important; padding: 0 !important; background: #fff !important; }
        body > *:not(#godex-print-root) { display: none !important; }
        #godex-print-root {
          display: flex !important;
          align-items: center;
          justify-content: center;
          width: 100vw;
          height: 100vh;
          margin: 0;
          padding: 0;
          background: #fff;
        }
        #godex-print-root img {
          max-width: 100%;
          max-height: 100%;
          width: ${wMm}mm;
          height: ${hMm}mm;
          object-fit: contain;
          display: block;
        }
      }
    `
    const root = document.createElement('div')
    root.id = 'godex-print-root'
    const img = document.createElement('img')
    img.src = imageDataUrl
    root.appendChild(img)

    document.head.appendChild(style)
    document.body.appendChild(root)

    const triggerPrint = () => {
      window.setTimeout(() => {
        window.print()
        doorSearchInputRef.current?.focus?.()
      }, 80)
    }
    if (!img.complete) {
      img.onload = triggerPrint
    } else {
      triggerPrint()
    }
  }

  const loadBatches = useCallback(async () => {
    setLoadingBatches(true)
    try {
      const { data } = await api.get<any[]>('/api/labels/batches')
      setBatches(data || [])
      if (data?.length && !selectedBatchId) {
        setSelectedBatchId(data[0].id)
      }
    } catch (err: any) {
      messageApi.error(err?.response?.data?.detail || 'Не удалось загрузить список счетов')
    } finally {
      setLoadingBatches(false)
    }
  }, [selectedBatchId, messageApi])

  const loadBatchDetail = useCallback(async (batchId: number) => {
    setLoadingBatchDetail(true)
    try {
      const { data } = await api.get(`/api/labels/batches/${batchId}`)
      setSelectedBatchDetail(data)
    } catch (err: any) {
      messageApi.error(err?.response?.data?.detail || 'Не удалось загрузить двери счёта')
    } finally {
      setLoadingBatchDetail(false)
    }
  }, [messageApi])

  useEffect(() => {
    void loadBatches()
  }, [loadBatches])

  useEffect(() => {
    if (selectedBatchId) {
      void loadBatchDetail(selectedBatchId)
      setDoorSearch('')
      window.setTimeout(() => doorSearchInputRef.current?.focus?.(), 80)
    }
  }, [selectedBatchId, loadBatchDetail])

  const handleScanPrint = async (codeOverride?: string, allowDuplicate: boolean = false) => {
    const code = normalizeScanCode(codeOverride || '')
    if (!code) return
    scanningRef.current = true
    setPrinting(true)
    try {
      const { data } = await api.post('/api/labels/batches/scan-print', {
        scan_code: code,
        allow_duplicate: allowDuplicate,
      })
      if (data.already_printed) {
        setDuplicateWarningItem(data.item)
        messageApi.warning(`Дверь №${data.item?.door_num} (${data.item?.scan_code}) уже была напечатана!`)
        return
      }
      setDuplicateWarningItem(null)
      setLastPrintedInfo({ item: data.item, imageUrl: data.image_data_url })
      if (data.batch) {
        setSelectedBatchId(data.batch.id)
        setSelectedBatchDetail(data.batch)
        setBatches((prev) => prev.map((b) => (b.id === data.batch.id ? { ...b, printed_doors: data.batch.printed_doors } : b)))
      }
      printLabelImageOnGodex(data.image_data_url, data.item?.orientation || 'horizontal')
      messageApi.success(`Печать этикетки: Дверь №${data.item?.door_num}`)
    } catch (err: any) {
      messageApi.error(err?.response?.data?.detail || 'Код не найден')
    } finally {
      scanningRef.current = false
      setPrinting(false)
    }
  }

  const handleSingleItemPrint = async (itemId: number, allowDuplicate: boolean = true) => {
    setPrinting(true)
    try {
      const { data } = await api.post(`/api/labels/batches/items/${itemId}/print`, {
        allow_duplicate: allowDuplicate,
      })
      setDuplicateWarningItem(null)
      setLastPrintedInfo({ item: data.item, imageUrl: data.image_data_url })
      if (data.batch) {
        setSelectedBatchDetail(data.batch)
        setBatches((prev) => prev.map((b) => (b.id === data.batch.id ? { ...b, printed_doors: data.batch.printed_doors } : b)))
      }
      printLabelImageOnGodex(data.image_data_url, data.item?.orientation || 'horizontal')
      messageApi.success(`Отправлена на печать: Дверь №${data.item?.door_num}`)
    } catch (err: any) {
      messageApi.error(err?.response?.data?.detail || 'Не удалось напечатать этикетку')
    } finally {
      setPrinting(false)
      window.setTimeout(() => doorSearchInputRef.current?.focus?.(), 100)
    }
  }

  const handleDownloadSheet = async (batchId: number, invoiceNum: string) => {
    try {
      const { data } = await api.get(`/api/labels/batches/${batchId}/qr-sheet-pdf?code_type=${sheetCodeType}`, { responseType: 'blob' })
      const url = URL.createObjectURL(new Blob([data], { type: 'application/pdf' }))
      const link = document.createElement('a')
      link.href = url
      const prefix = sheetCodeType === 'barcode' ? 'ШК_лист' : 'QR_лист'
      link.download = `${prefix}_сборка_Счёт_${invoiceNum}.pdf`
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (err: any) {
      messageApi.error('Не удалось скачать лист: ' + (err?.response?.data?.detail || err.message))
    }
  }

  const handlePrintSheet = async (batchId: number) => {
    const mobile = isTabletOrMobile()
    const mobileWin = mobile ? window.open('', '_blank') : null
    try {
      const { data } = await api.get(`/api/labels/batches/${batchId}/qr-sheet-pdf?code_type=${sheetCodeType}`, { responseType: 'blob' })
      const url = URL.createObjectURL(new Blob([data], { type: 'application/pdf' }))
      if (mobile) {
        if (mobileWin) {
          mobileWin.location.href = url
        } else {
          window.open(url, '_blank')
        }
        window.setTimeout(() => URL.revokeObjectURL(url), 120_000)
        return
      }
      const iframe = document.createElement('iframe')
      iframe.style.position = 'fixed'
      iframe.style.right = '0'
      iframe.style.bottom = '0'
      iframe.style.width = '0'
      iframe.style.height = '0'
      iframe.style.border = '0'
      iframe.src = url
      iframe.onload = () => {
        window.setTimeout(() => {
          try {
            iframe.contentWindow?.focus()
            iframe.contentWindow?.print()
          } catch {
            window.open(url, '_blank')
          }
          window.setTimeout(() => {
            iframe.remove()
            URL.revokeObjectURL(url)
          }, 60_000)
        }, 300)
      }
      document.body.appendChild(iframe)
    } catch (err: any) {
      mobileWin?.close()
      messageApi.error('Не удалось распечатать лист: ' + (err?.response?.data?.detail || err.message))
    }
  }

  useEffect(() => {
    handleScanPrintRef.current = (code?: string) => {
      void handleScanPrint(code)
    }
  })

  useEffect(() => {
    if (!scannerListenMode || isCameraScannerOpen) return

    const onKeyDown = (e: KeyboardEvent) => {
      const activeEl = document.activeElement as HTMLElement | null
      if (activeEl && (activeEl.tagName === 'INPUT' || activeEl.tagName === 'TEXTAREA' || activeEl.isContentEditable)) {
        return
      }
      const now = Date.now()
      if (now - scanBufferRef.current.lastTs > 450) {
        scanBufferRef.current.value = ''
      }
      if (e.key === 'Enter') {
        const code = scanBufferRef.current.value.trim()
        scanBufferRef.current.value = ''
        if (code.length >= 3 && !scanningRef.current) {
          e.preventDefault()
          handleScanPrintRef.current(code)
        }
        return
      }
      if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
        scanBufferRef.current.value += e.key
        scanBufferRef.current.lastTs = now
      }
    }

    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [scannerListenMode, isCameraScannerOpen])

  const disconnectSerialScanner = useCallback(async () => {
    serialStopRef.current = true
    try { await serialReaderRef.current?.cancel?.() } catch {}
    serialReaderRef.current = null
    try { await serialPortRef.current?.close?.() } catch {}
    serialPortRef.current = null
    setSerialConnected(false)
  }, [])

  const openSerialPort = async (port: any) => {
    await port.open({ baudRate: 9600 })
    serialPortRef.current = port
    serialStopRef.current = false
    setSerialConnected(true)

    const decoder = new TextDecoder()
    let buffer = ''
    let flushTimer: number | null = null

    const flushCode = (raw: string) => {
      const clean = raw.replace(/[\r\n\x00-\x1F]+/g, '').trim()
      if (clean.length >= 3 && !scanningRef.current) {
        handleScanPrintRef.current(clean)
      }
    }

    const reader = port.readable.getReader()
    serialReaderRef.current = reader

    void (async () => {
      try {
        while (!serialStopRef.current) {
          const { value, done } = await reader.read()
          if (done) break
          if (value) {
            buffer += decoder.decode(value, { stream: true })
            if (flushTimer !== null) {
              window.clearTimeout(flushTimer)
              flushTimer = null
            }
            if (buffer.includes('\r') || buffer.includes('\n')) {
              const lines = buffer.split(/[\r\n]+/)
              buffer = lines.pop() || ''
              for (const line of lines) {
                flushCode(line)
              }
            } else {
              flushTimer = window.setTimeout(() => {
                const rest = buffer
                buffer = ''
                flushCode(rest)
              }, 140)
            }
          }
        }
      } catch (err: any) {
        if (!serialStopRef.current) {
          messageApi.error('Потеряна связь с COM-сканером: ' + (err?.message || ''))
        }
      } finally {
        if (flushTimer !== null) window.clearTimeout(flushTimer)
        try { reader.releaseLock() } catch {}
        await disconnectSerialScanner()
      }
    })()
  }

  const toggleScannerListenMode = async () => {
    if (scannerListenMode) {
      setScannerListenMode(false)
      await disconnectSerialScanner()
      return
    }
    setScannerListenMode(true)
    const navSerial = (navigator as any).serial
    if (!navSerial) return
    try {
      const existingPorts = await navSerial.getPorts()
      const port = existingPorts?.length ? existingPorts[0] : await navSerial.requestPort()
      if (port) {
        await openSerialPort(port)
        messageApi.success('Режим сканирования включён (COM + клавиатура)')
      }
    } catch (err: any) {
      if (err?.name !== 'NotFoundError') {
        messageApi.warning('COM-порт недоступен, работаем в режиме клавиатурного сканера')
      }
    }
  }

  useEffect(() => {
    return () => {
      void disconnectSerialScanner()
    }
  }, [disconnectSerialScanner])

  const filteredBatches = useMemo(() => {
    const q = invoiceSearch.trim().toLowerCase()
    return batches.filter((b) => {
      const total = Number(b.total_doors || 0)
      const printed = Number(b.printed_doors || 0)
      const isDone = total > 0 && printed >= total
      if (invoiceStatusFilter === 'active' && isDone) return false
      if (invoiceStatusFilter === 'done' && !isDone) return false
      if (!q) return true
      return String(b.invoice_num || '').toLowerCase().includes(q)
    })
  }, [batches, invoiceSearch, invoiceStatusFilter])

  const filteredItems = useMemo(() => {
    const items: any[] = selectedBatchDetail?.items || []
    const q = doorSearch.trim().toLowerCase()
    if (!q) return items

    const matches = items.filter((it) => {
      const doorNum = String(it.door_num || '').toLowerCase()
      const marking = String(it.fields?.client_marking || '').toLowerCase()
      const scanCode = String(it.scan_code || '').toLowerCase()
      return doorNum.includes(q) || marking.includes(q) || scanCode === q
    })

    // Точное совпадение № двери всегда поднимаем в самый верх
    return matches.sort((a, b) => {
      const da = String(a.door_num || '').toLowerCase()
      const db = String(b.door_num || '').toLowerCase()
      const aExact = da === q ? 0 : da.startsWith(q) ? 1 : 2
      const bExact = db === q ? 0 : db.startsWith(q) ? 1 : 2
      if (aExact !== bExact) return aExact - bExact
      return Number(a.seq_num || 0) - Number(b.seq_num || 0)
    })
  }, [selectedBatchDetail, doorSearch])

  const handleDoorSearchEnterOrPrint = () => {
    const raw = doorSearch.trim()
    if (!raw) return
    const normalized = normalizeScanCode(raw)
    if (normalized.startsWith('LBL-') || /^\d{10,}$/.test(normalized)) {
      void handleScanPrint(normalized)
      setDoorSearch('')
      return
    }
    const q = raw.toLowerCase()
    const exactMatch = filteredItems.find((it) => String(it.door_num || '').toLowerCase() === q)
    const target = exactMatch || (filteredItems.length === 1 ? filteredItems[0] : null)
    if (target) {
      void handleSingleItemPrint(target.id, true)
      setDoorSearch('')
    } else if (filteredItems.length === 0) {
      messageApi.warning(`Дверь «${raw}» не найдена в этом счёте`)
    } else {
      messageApi.info(`Найдено дверей: ${filteredItems.length}. Нажмите «Печать» в нужной строке или уточните номер.`)
    }
  }

  return (
    <div style={{ padding: '12px 16px', maxWidth: 1480, margin: '0 auto' }}>
      {messageContext}

      {/* Верхняя панель терминала */}
      <Card
        size="small"
        style={{
          marginBottom: 14,
          borderColor: scannerListenMode ? '#16a34a' : '#d9d9d9',
          background: scannerListenMode ? '#f6ffed' : '#ffffff',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <div>
            <Typography.Title level={4} style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
              <PrinterOutlined style={{ color: '#1677ff' }} />
              <span>Сборка — печать этикеток</span>
            </Typography.Title>
            <Typography.Text type="secondary" style={{ fontSize: 13 }}>
              Выберите счёт слева → введите № двери и нажмите Enter или кнопку «Печать»
            </Typography.Text>
          </div>
          <Space wrap>
            <Button
              size="large"
              type={scannerListenMode ? 'primary' : 'default'}
              style={scannerListenMode ? { background: '#16a34a', borderColor: '#16a34a' } : undefined}
              icon={<ThunderboltOutlined />}
              onClick={() => void toggleScannerListenMode()}
            >
              {scannerListenMode
                ? (serialConnected ? 'Режим сканирования: ВКЛ (COM)' : 'Режим сканирования: ВКЛ')
                : 'Режим сканирования'}
            </Button>
            <Button size="large" icon={<CameraOutlined />} onClick={() => setIsCameraScannerOpen(true)}>
              Камера
            </Button>
            <Button size="large" icon={<ReloadOutlined />} loading={loadingBatches} onClick={() => void loadBatches()}>
              Обновить
            </Button>
          </Space>
        </div>
      </Card>

      <Row gutter={[16, 16]}>
        {/* Левая колонка: Список счетов (30+) с большим поиском */}
        <Col xs={24} lg={8} xl={7}>
          <Card
            size="small"
            title={
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontSize: 16, fontWeight: 700 }}>Счета в работе</span>
                <Tag color="blue" style={{ margin: 0, fontSize: 13 }}>{filteredBatches.length}</Tag>
              </div>
            }
            styles={{ body: { padding: 12 } }}
          >
            <Input
              allowClear
              size="large"
              prefix={<SearchOutlined style={{ fontSize: 18, color: '#1677ff' }} />}
              placeholder="Поиск № счёта..."
              value={invoiceSearch}
              onChange={(e) => setInvoiceSearch(e.target.value)}
              style={{ height: 48, fontSize: 18, fontWeight: 600, marginBottom: 10 }}
            />

            <Radio.Group
              block
              optionType="button"
              buttonStyle="solid"
              size="middle"
              value={invoiceStatusFilter}
              onChange={(e) => setInvoiceStatusFilter(e.target.value)}
              style={{ marginBottom: 10, width: '100%', display: 'flex' }}
              options={[
                { label: 'Все', value: 'all' },
                { label: 'В работе', value: 'active' },
                { label: 'Готовые', value: 'done' },
              ]}
            />

            {loadingBatches && batches.length === 0 ? (
              <div style={{ textAlign: 'center', padding: 40 }}><Spin /></div>
            ) : filteredBatches.length === 0 ? (
              <Empty description="Счета не найдены" style={{ margin: '24px 0' }} />
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8, maxHeight: 'calc(100vh - 300px)', minHeight: 360, overflowY: 'auto', paddingRight: 2 }}>
                {filteredBatches.map((b) => {
                  const total = Number(b.total_doors || 0)
                  const printed = Number(b.printed_doors || 0)
                  const pct = total ? Math.round((printed / total) * 100) : 0
                  const isSel = selectedBatchId === b.id
                  const isDone = total > 0 && printed >= total
                  return (
                    <div
                      key={b.id}
                      onClick={() => setSelectedBatchId(b.id)}
                      style={{
                        cursor: 'pointer',
                        padding: '10px 12px',
                        borderRadius: 8,
                        border: isSel ? '2px solid #1677ff' : '1px solid #e5e7eb',
                        background: isSel ? '#eff6ff' : '#ffffff',
                        transition: 'all 0.15s',
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                        <span style={{ fontSize: 17, fontWeight: 700, color: '#111827' }}>
                          Счёт № {b.invoice_num}
                        </span>
                        <Tag color={isDone ? 'green' : 'blue'} style={{ margin: 0, fontSize: 13, fontWeight: 600 }}>
                          {printed} / {total}
                        </Tag>
                      </div>
                      <Progress percent={pct} size="small" showInfo={false} status={isDone ? 'success' : 'active'} />
                      <div style={{ fontSize: 11, color: '#6b7280', marginTop: 2 }}>
                        {b.created_at?.slice(0, 16)}
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </Card>
        </Col>

        {/* Правая колонка: Поиск двери и печать */}
        <Col xs={24} lg={16} xl={17}>
          <Card
            size="small"
            title={
              selectedBatchDetail ? (
                <Space size={12} wrap>
                  <span style={{ fontSize: 20, fontWeight: 700 }}>Счёт № {selectedBatchDetail.invoice_num}</span>
                  <Tag
                    color={
                      selectedBatchDetail.printed_doors >= selectedBatchDetail.total_doors ? 'green' : 'blue'
                    }
                    style={{ fontSize: 14, padding: '2px 10px' }}
                  >
                    Отпечатано: {selectedBatchDetail.printed_doors} из {selectedBatchDetail.total_doors}
                  </Tag>
                </Space>
              ) : (
                <span style={{ fontSize: 18 }}>Выберите счёт слева</span>
              )
            }
            extra={
              selectedBatchDetail ? (
                <Space wrap size={6}>
                  <Radio.Group
                    size="small"
                    optionType="button"
                    buttonStyle="solid"
                    value={sheetCodeType}
                    onChange={(e) => setSheetCodeType(e.target.value)}
                    options={[
                      { label: '1D', value: 'barcode' },
                      { label: 'QR', value: 'qr' },
                    ]}
                  />
                  <Button
                    icon={<PrinterOutlined />}
                    onClick={() => void handlePrintSheet(selectedBatchDetail.id)}
                  >
                    Печать листа А4
                  </Button>
                  <Button
                    icon={<QrcodeOutlined />}
                    onClick={() => void handleDownloadSheet(selectedBatchDetail.id, selectedBatchDetail.invoice_num)}
                  >
                    Скачать А4
                  </Button>
                </Space>
              ) : null
            }
          >
            {!selectedBatchDetail && !loadingBatchDetail ? (
              <Empty description="Выберите счёт из списка слева" style={{ padding: '48px 0' }} />
            ) : loadingBatchDetail ? (
              <div style={{ textAlign: 'center', padding: 60 }}><Spin size="large" /></div>
            ) : (
              <>
                {/* Большое поле поиска двери */}
                <div style={{ display: 'flex', gap: 10, marginBottom: 14, flexWrap: 'wrap' }}>
                  <Input
                    ref={doorSearchInputRef}
                    allowClear
                    size="large"
                    prefix={<SearchOutlined style={{ fontSize: 22, color: '#1677ff' }} />}
                    placeholder="Введите № двери (напр. 5, 11) или маркировку → Enter для печати"
                    value={doorSearch}
                    onChange={(e) => setDoorSearch(e.target.value)}
                    onPressEnter={handleDoorSearchEnterOrPrint}
                    style={{
                      flex: 1,
                      minWidth: 260,
                      height: 56,
                      fontSize: 20,
                      fontWeight: 600,
                      borderWidth: 2,
                      borderColor: '#1677ff',
                    }}
                  />
                  <Button
                    type="primary"
                    size="large"
                    icon={<PrinterOutlined />}
                    loading={printing}
                    onClick={handleDoorSearchEnterOrPrint}
                    style={{ height: 56, paddingInline: 28, fontSize: 18, fontWeight: 700 }}
                  >
                    Печать
                  </Button>
                </div>

                {lastPrintedInfo && (
                  <Alert
                    style={{ marginBottom: 12 }}
                    type="success"
                    showIcon
                    icon={<CheckCircleOutlined />}
                    message={
                      <span style={{ fontSize: 15, fontWeight: 600 }}>
                        Отпечатана дверь №{lastPrintedInfo.item?.door_num} ({lastPrintedInfo.item?.scan_code})
                      </span>
                    }
                    description={`${lastPrintedInfo.item?.fields?.door_title || ''} · ${lastPrintedInfo.item?.fields?.dims_and_side || ''}`}
                  />
                )}

                {duplicateWarningItem && (
                  <Alert
                    style={{ marginBottom: 12 }}
                    type="warning"
                    showIcon
                    message={`Дверь №${duplicateWarningItem.door_num} (${duplicateWarningItem.scan_code}) уже печаталась (${duplicateWarningItem.printed_count} раз)!`}
                    action={
                      <Space>
                        <Button size="small" type="primary" onClick={() => void handleScanPrint(duplicateWarningItem.scan_code, true)}>
                          Напечатать дубликат
                        </Button>
                        <Button size="small" onClick={() => setDuplicateWarningItem(null)}>Отмена</Button>
                      </Space>
                    }
                  />
                )}

                <Table
                  size="middle"
                  rowKey="id"
                  loading={printing}
                  pagination={{ pageSize: 20, showSizeChanger: true, pageSizeOptions: ['20', '50', '100'] }}
                  dataSource={filteredItems}
                  columns={[
                    {
                      title: '№ двери',
                      key: 'door_num',
                      width: 130,
                      render: (_, it: any) => (
                        <div>
                          <span style={{ fontSize: 20, fontWeight: 800, color: '#111827' }}>
                            №{it.door_num}
                          </span>
                          {it.fields?.client_marking && (
                            <div style={{ fontSize: 12, color: '#4b5563', fontWeight: 600 }}>
                              ({it.fields.client_marking})
                            </div>
                          )}
                        </div>
                      ),
                    },
                    {
                      title: 'Дверь / параметры',
                      key: 'title',
                      render: (_, it: any) => (
                        <div>
                          <div style={{ fontWeight: 600, fontSize: 14, color: '#111827' }}>
                            {it.fields?.door_title}
                          </div>
                          <div style={{ fontSize: 12, color: '#6b7280' }}>
                            {it.fields?.dims_and_side} · {it.fields?.color}
                          </div>
                        </div>
                      ),
                    },
                    {
                      title: 'Статус',
                      key: 'status',
                      width: 150,
                      render: (_, it: any) =>
                        it.printed_count > 0 ? (
                          <Tag color="green" icon={<CheckCircleOutlined />} style={{ fontSize: 13, padding: '2px 8px' }}>
                            Напечатана ({it.printed_count})
                          </Tag>
                        ) : (
                          <Tag style={{ fontSize: 13, padding: '2px 8px' }}>Не печаталась</Tag>
                        ),
                    },
                    {
                      title: 'Печать',
                      key: 'act',
                      width: 145,
                      align: 'right' as const,
                      render: (_, it: any) => (
                        <Button
                          size="large"
                          type={it.printed_count > 0 ? 'default' : 'primary'}
                          icon={<PrinterOutlined />}
                          onClick={() => void handleSingleItemPrint(it.id, true)}
                          style={{ fontWeight: 600 }}
                        >
                          {it.printed_count > 0 ? 'Повтор' : 'Печать'}
                        </Button>
                      ),
                    },
                  ]}
                />
              </>
            )}
          </Card>
        </Col>
      </Row>

      <QrCameraScannerModal
        open={isCameraScannerOpen}
        onClose={() => setIsCameraScannerOpen(false)}
        onDetected={(code) => {
          void handleScanPrint(code)
        }}
      />
    </div>
  )
}
