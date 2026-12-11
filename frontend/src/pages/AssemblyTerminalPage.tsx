import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import {
  Alert,
  Button,
  Card,
  Collapse,
  ConfigProvider,
  Empty,
  Input,
  Radio,
  Select,
  Space,
  Spin,
  Tag,
  Typography,
  message,
  theme,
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
import './AssemblyTerminalPage.css'
import { assemblyOfflineStore, assemblyPrintFormat, offlineLabelKey, readOfflineBatch, syncAssemblyOffline, updateOfflineBatch, type AssemblySyncConflict } from '../assemblyOffline'

const labelGroup = (item: any, detail: any) =>
  (item.assembly_group_ids ?? [item.id]).map((id: number) =>
    detail.items.find((entry: any) => entry.id === id),
  ).filter(Boolean) as any[]

const assemblyTheme = {
  algorithm: theme.darkAlgorithm,
  token: {
    colorBgBase: '#111a24',
    colorBgContainer: '#243344',
    colorBgElevated: '#26394a',
    colorText: '#e5edf4',
    colorTextSecondary: '#b1c3d2',
    colorBorder: '#53697e',
    colorPrimary: '#246c90',
    colorSuccess: '#70d3a0',
    colorWarning: '#edbc68',
    colorError: '#ff9494',
  },
}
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
  const [offline, setOffline] = useState(false)
  const [syncState, setSyncState] = useState<'updating' | 'saved' | 'paused' | 'waiting' | null>(null)
  const [syncConflicts, setSyncConflicts] = useState<AssemblySyncConflict[]>([])
  const [selectedBatchId, setSelectedBatchId] = useState<number | null>(null)
  const selectedBatchIdRef = useRef<number | null>(null)
  const [selectedBatchDetail, setSelectedBatchDetail] = useState<any | null>(null)
  const [loadingBatchDetail, setLoadingBatchDetail] = useState(false)

  const [invoiceSearch, setInvoiceSearch] = useState('')
  const [doorSearch, setDoorSearch] = useState('')
  const [printing, setPrinting] = useState(false)
  const [networkPrinter, setNetworkPrinter] = useState<{ configured: boolean } | null>(null)
  const [directPrint, setDirectPrint] = useState(false)
  const [lastPrintedInfo, setLastPrintedInfo] = useState<{ item: any; direct?: boolean } | null>(null)
  const [feedback, setFeedback] = useState<{ type: 'error' | 'warning'; text: string } | null>(null)
  const detailRequestRef = useRef(0)
  const scanSeenRef = useRef({ code: '', at: 0 })

  const [isCameraScannerOpen, setIsCameraScannerOpen] = useState(false)
  const [scannerListenMode, setScannerListenMode] = useState(false)
  const [serialConnected, setSerialConnected] = useState(false)
  const [connectingScanner, setConnectingScanner] = useState(false)
  const [sheetCodeType, setSheetCodeType] = useState<'qr' | 'barcode'>('barcode')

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

  const printLabelPdf = (pdf: Blob) => new Promise<void>((resolve, reject) => {
    const url = URL.createObjectURL(pdf)
    const frame = document.createElement('iframe')
    frame.title = 'Печать этикетки'
    Object.assign(frame.style, { position: 'fixed', bottom: '0', right: '0', width: '0', height: '0', border: '0' })
    const cleanup = () => {
      frame.remove()
      URL.revokeObjectURL(url)
    }
    const timeout = window.setTimeout(() => {
      cleanup()
      reject(new Error('PDF этикетки не загрузился'))
    }, 10000)
    frame.onload = () => {
      window.clearTimeout(timeout)
      try {
        if (!frame.contentWindow) throw new Error('Окно печати недоступно')
        frame.contentWindow.focus()
        frame.contentWindow.print()
        window.setTimeout(cleanup, 120000)
        resolve()
      } catch (error) {
        cleanup()
        reject(error)
      }
    }
    frame.src = url
    document.body.appendChild(frame)
  })

  const printLabelImageOnGodex = async (imageDataUrls: string[], labelOrientation: string) => {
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
        html, body {
          display: block !important;
          position: static !important;
          margin: 0 !important;
          padding: 0 !important;
          width: auto !important;
          height: auto !important;
          min-height: 0 !important;
          overflow: visible !important;
          background: #fff !important;
        }
        body > *:not(#godex-print-root) { display: none !important; }
        #godex-print-root { display: block !important; }
        .assembly-print-page {
          display: flex;
          align-items: center;
          justify-content: center;
          box-sizing: border-box;
          width: 100%;
          max-width: ${wMm - 0.5}mm;
          height: ${hMm - 0.5}mm;
          margin: 0;
          padding: 0;
          background: #fff;
        }
        .assembly-print-page + .assembly-print-page { break-before: page; }
        #godex-print-root img {
          max-width: 100%;
          max-height: 100%;
          width: 100%;
          height: 100%;
          object-fit: contain;
          display: block;
        }
      }
    `
    const root = document.createElement('div')
    root.id = 'godex-print-root'
    const images = imageDataUrls.map((src) => {
      const page = document.createElement('div')
      page.className = 'assembly-print-page'
      const img = document.createElement('img')
      img.src = src
      page.appendChild(img)
      root.appendChild(page)
      return img
    })

    document.head.appendChild(style)
    document.body.appendChild(root)

    await Promise.all(images.map((img) => img.decode()))
    window.print()
  }

  const loadBatches = useCallback(async () => {
    setLoadingBatches(true)
    try {
      const { data } = await api.get<any[]>('/api/labels/batches', { timeout: 8000 })
      setBatches(data || [])
      setOffline(false)
    } catch (err: any) {
      if (!err.response) {
        const saved = await (await assemblyOfflineStore()?.read('index'))?.json()
        setBatches(saved || [])
        setOffline(true)
        return
      }
      messageApi.error(err?.response?.data?.detail || 'Не удалось загрузить список счетов')
    } finally {
      setLoadingBatches(false)
    }
  }, [messageApi])

  const loadBatchDetail = useCallback(async (batchId: number) => {
    const request = ++detailRequestRef.current
    setLoadingBatchDetail(true)
    try {
      const { data } = await api.get(`/api/labels/batches/${batchId}`, { timeout: 8000 })
      if (request === detailRequestRef.current) setSelectedBatchDetail(data)
      void updateOfflineBatch(data).catch(() => {})
    } catch (err: any) {
      if (!err.response && request === detailRequestRef.current) {
        const saved = await readOfflineBatch(batchId)
        if (request === detailRequestRef.current) {
          setSelectedBatchDetail(saved)
          setOffline(true)
        }
        return
      }
      if (request === detailRequestRef.current) messageApi.error(err?.response?.data?.detail || 'Не удалось загрузить двери счёта')
    } finally {
      if (request === detailRequestRef.current) setLoadingBatchDetail(false)
    }
  }, [messageApi])

  useEffect(() => {
    void loadBatches()
  }, [loadBatches])

  useEffect(() => {
    let active = true
    const loadPrinter = () => {
      void api.get('/api/labels/batches/network-printer', { timeout: 5000 }).then(({ data }) => {
        if (active) setNetworkPrinter(data)
      }).catch(() => {})
    }
    loadPrinter()
    window.addEventListener('online', loadPrinter)
    return () => {
      active = false
      window.removeEventListener('online', loadPrinter)
    }
  }, [])

  useEffect(() => {
    let stopped = false
    let running = false
    const refresh = async (prepareShell = false) => {
      if (running || stopped || !navigator.onLine) return
      running = true
      setSyncState('updating')
      try {
        const conflicts = await syncAssemblyOffline(prepareShell)
        if (!stopped) {
          setSyncConflicts(conflicts)
          setSyncState('saved')
          void loadBatches()
          if (selectedBatchIdRef.current !== null && !scanningRef.current) {
            void loadBatchDetail(selectedBatchIdRef.current)
          }
        }
      } catch (error: any) {
        if (!stopped) setSyncState(error.response ? 'paused' : 'waiting')
      } finally {
        running = false
      }
    }
    const reconnect = () => { void refresh(true) }
    const timer = window.setInterval(() => void refresh(), 60000)
    window.addEventListener('online', reconnect)
    void refresh(true)
    return () => {
      stopped = true
      window.clearInterval(timer)
      window.removeEventListener('online', reconnect)
    }
  }, [loadBatches, loadBatchDetail])

  useEffect(() => {
    selectedBatchIdRef.current = selectedBatchId
    if (selectedBatchId) {
      void loadBatchDetail(selectedBatchId)
      setDoorSearch('')
      setFeedback(null)
    }
  }, [selectedBatchId, loadBatchDetail])

  const requestPrint = async (target: { code: string } | { item: any; repeat: boolean }) => {
    if (scanningRef.current || !selectedBatchId) return
    const byScan = 'code' in target
    const code = byScan ? normalizeScanCode(target.code) : ''
    if (byScan) {
      if (!code) return
      const now = Date.now()
      if (scanSeenRef.current.code === code && now - scanSeenRef.current.at < 1500) return
      scanSeenRef.current = { code, at: now }
    } else if (target.item.batch_id !== selectedBatchId) {
      return
    }

    const matchingDoor = byScan
      ? selectedBatchDetail?.items?.find((item: any) => item.scan_code === code)
      : target.item
    if ((byScan || !target.repeat) && matchingDoor && assemblyOfflineStore()?.pending().some((event) =>
      event.kind === 'print' && event.batchId === selectedBatchId && event.itemId === matchingDoor.id
    )) {
      setFeedback({ type: 'warning', text: 'Этикетка уже отправлялась с этого ноутбука. Для повтора выберите дверь вручную.' })
      return
    }

    scanningRef.current = true
    setPrinting(true)
    setFeedback(null)
    setLastPrintedInfo(null)
    try {
      if (!navigator.onLine) throw new Error('Offline')
      const print_format = assemblyPrintFormat()
      const { data } = byScan
        ? await api.post('/api/labels/batches/scan-print', {
            assembly: true,
            direct_print: directPrint,
            print_format,
            scan_code: code,
            expected_batch_id: selectedBatchId,
            allow_duplicate: false,
          }, { timeout: 8000 })
        : await api.post('/api/labels/batches/items/' + target.item.id + '/print', {
            assembly: true,
            direct_print: directPrint,
            print_format,
            allow_duplicate: target.repeat,
          }, { timeout: 8000 })
      if (data.already_printed) {
        setFeedback({ type: 'warning', text: 'Этикетка двери № ' + data.item.door_num + ' уже отправлялась. Для повторной печати выберите дверь вручную.' })
        void loadBatchDetail(selectedBatchId)
        return
      }
      if (data.batch) {
        detailRequestRef.current += 1
        setLoadingBatchDetail(false)
        setSelectedBatchDetail(data.batch)
        void updateOfflineBatch(data.batch).catch(() => {})
        setBatches((prev) => prev.map((batch) => batch.id === data.batch.id ? { ...batch, printed_doors: data.batch.printed_doors } : batch))
      }
      if (!data.sent_directly) {
        if (data.pdf_data_url) {
          await printLabelPdf(await (await fetch(data.pdf_data_url)).blob())
        } else {
          await printLabelImageOnGodex(data.image_data_urls ?? [data.image_data_url], data.item?.orientation || 'horizontal')
        }
      }
      setLastPrintedInfo({ item: data.item, direct: data.sent_directly })
    } catch (err: any) {
      if (directPrint) {
        setFeedback({ type: 'error', text: err.response?.data?.detail ||
          'Отправку на GoDEX подтвердить не удалось. Проверьте, вышли ли этикетки. Для печати без сети выберите «Через браузер».' })
        return
      }
      if ((!navigator.onLine || (err.isAxiosError && !err.response)) && selectedBatchDetail?.id === selectedBatchId) {
        try {
          const store = assemblyOfflineStore()
          const local = await readOfflineBatch(selectedBatchId)
          const item = local?.items.find((entry: any) => byScan ? entry.scan_code === code : entry.id === target.item.id)
          if (store && item) {
            if (item.is_transom && (item.assembly_group_ids?.length ?? 0) < 2) {
              throw new Error('Укажите дверь для фрамуги в сохранённом комплекте этикеток')
            }
            if (item.printed_count > 0 && (byScan || !target.repeat)) {
              setFeedback({ type: 'warning', text: 'Этикетка уже отправлялась. Повторите печать вручную.' })
              return
            }
            const group = labelGroup(item, local)
            const [primary, ...transoms] = group
            const format = assemblyPrintFormat()
            const vector = format === 'pdf' && primary.pdf_revision && primary.assembly_group_ids
              ? await store.read(offlineLabelKey(selectedBatchId, primary, 'pdf')) : null
            if (vector) {
              await printLabelPdf(await vector.blob())
            } else {
              const pages = [primary, ...(primary.is_transom ? [] : [primary]), ...transoms]
              const cached = await Promise.all(pages.map((entry) =>
                store.read(offlineLabelKey(selectedBatchId, entry, 'png'))))
              if (cached.some((entry) => !entry)) {
                throw new Error('Обновите офлайн-комплект при подключении к серверу')
              }
              const urls = await Promise.all(cached.map(async (entry) => URL.createObjectURL(await entry!.blob())))
              try {
                await printLabelImageOnGodex(urls, local.orientation || 'horizontal')
              } finally {
                window.setTimeout(() => urls.forEach((url) => URL.revokeObjectURL(url)), 120000)
              }
            }
            for (const entry of group) {
              store.enqueue({ batchId: selectedBatchId, itemId: entry.id, kind: 'print', invoice: local.invoice_num, door: primary.door_num })
            }
            setSelectedBatchDetail(await readOfflineBatch(selectedBatchId))
            setLastPrintedInfo({ item: primary })
            setOffline(true)
            return
          }
          setFeedback({ type: 'error', text: 'Этикетка не сохранена на ноутбуке. Нужна связь с сервером.' })
          return
        } catch (error) {
          setFeedback({ type: 'error', text: error instanceof Error ? error.message : 'Не удалось обработать этикетку в автономном режиме.' })
          return
        }
      }
      setFeedback({ type: 'error', text: err?.response?.data?.detail || 'Печать не запустилась. Проверьте принтер и статус двери.' })
    } finally {
      setPrinting(false)
      scanningRef.current = false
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
      if (code && !isCameraScannerOpen) void requestPrint({ code })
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
        if (code.length >= 3) {
          e.preventDefault()
          e.stopPropagation()
          if (!scanningRef.current) handleScanPrintRef.current(code)
        }
        return
      }
      if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
        scanBufferRef.current.value += e.key
        scanBufferRef.current.lastTs = now
      }
    }

    window.addEventListener('keydown', onKeyDown, true)
    return () => window.removeEventListener('keydown', onKeyDown, true)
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
    if (connectingScanner) return
    scanBufferRef.current = { value: '', lastTs: 0 }
    if (scannerListenMode) {
      setScannerListenMode(false)
      await disconnectSerialScanner()
      return
    }
    setScannerListenMode(true)
    const navSerial = (navigator as any).serial
    if (!navSerial) return
    setConnectingScanner(true)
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
    } finally {
      setConnectingScanner(false)
    }
  }

  useEffect(() => {
    return () => {
      void disconnectSerialScanner()
    }
  }, [disconnectSerialScanner])

  const filteredItems = useMemo(() => {
    const items: any[] = selectedBatchDetail?.items || []
    const number = doorSearch.trim().toLowerCase()
    return number ? items.filter((item) => String(item.door_num ?? '').trim().toLowerCase() === number &&
      (!item.is_transom || (item.assembly_group_ids?.length ?? 0) < 2)) : []
  }, [selectedBatchDetail, doorSearch])

  const batch = selectedBatchDetail?.id === selectedBatchId ? selectedBatchDetail : null
  const findInvoiceMatches = (number: string) => number ? batches.filter((entry) =>
    String(entry.invoice_num).trim().toLowerCase() === number
  ) : []
  const invoiceNumber = invoiceSearch.trim().toLowerCase()
  const invoiceOptions = findInvoiceMatches(invoiceNumber)
    .map((entry) => ({ value: entry.id, label: `№ ${entry.invoice_num}` }))
  const packedCount = batch?.items?.filter((item: any) => item.packed_at).length ?? 0
  const doors = batch?.items?.filter((item: any) => !item.is_transom || (item.assembly_group_ids?.length ?? 0) < 2) ?? []
  const packedDoors = doors.filter((item: any) => labelGroup(item, batch).every((entry) => entry.packed_at)).length
  const lastPrintedDoor = batch?.items?.find((item: any) => item.id === lastPrintedInfo?.item.id)
  const chooseBatch = (id: number | null) => {
    if (scanningRef.current || scannerListenMode || id === selectedBatchId) return
    detailRequestRef.current += 1
    scanSeenRef.current = { code: '', at: 0 }
    setSelectedBatchDetail(null)
    setLastPrintedInfo(null)
    setDoorSearch('')
    setFeedback(null)
    setSelectedBatchId(id)
  }

  const headerStatus = document.getElementById('assembly-header-status')
  const status = offline ? 'offline' : syncState
  const pendingCount = offline ? assemblyOfflineStore()?.pending().length ?? 0 : 0
  const statusLabels = {
    updating: ['Обновление…', 'Обновляем комплекты на ноутбуке'],
    saved: ['Сохранено', 'Комплекты в работе сохранены на ноутбуке'],
    paused: ['Сбой обновления', 'Синхронизация остановлена. Проверьте комплект и права доступа.'],
    waiting: ['Ожидаем сеть', 'Синхронизация продолжится при восстановлении связи'],
    offline: [pendingCount ? `Офлайн · ${pendingCount}` : 'Офлайн', `Автономный режим. Ожидают отправки: ${pendingCount}`],
  }

  return (
    <ConfigProvider theme={assemblyTheme}>
    <main className="assembly-terminal">
      {messageContext}
      {headerStatus && createPortal(
        <div className="assembly-header-status" data-state={status ?? undefined} role="status">
          {status && <span title={statusLabels[status][1]}>{statusLabels[status][0]}</span>}
        </div>,
        headerStatus,
      )}
      {syncConflicts.length > 0 && (
        <Alert type="warning" showIcon message="Некоторые отметки требуют сверки"
          description={<ul style={{ margin: 0, paddingInlineStart: 20 }}>
            {syncConflicts.map((event) => (
              <li key={`${event.batchId}/${event.itemId}/${event.kind}`}>
                {event.invoice ? `Счёт № ${event.invoice}` : `Комплект № ${event.batchId}`},
                {' '}{event.door ? `дверь № ${event.door}` : `этикетка № ${event.itemId}`} · {event.kind === 'print' ? 'Печать' : 'Упаковка'} — {event.reason}
              </li>
            ))}
          </ul>}
        />
      )}
      <div className="assembly-workspace">
        <Card className="assembly-invoices" size="small" title={<span className="assembly-column-title">Номер счёта</span>}
          extra={
            <Button size="large" aria-label="Обновить данные счетов" icon={<ReloadOutlined />} loading={loadingBatches} disabled={printing}
              onClick={() => {
                void loadBatches()
                if (selectedBatchId) void loadBatchDetail(selectedBatchId)
              }}
            />
          }>
          <Input
            className="assembly-invoice-select"
            size="large"
            aria-label="Номер счёта"
            placeholder="Введите полный номер счёта"
            allowClear
            prefix={<SearchOutlined />}
            disabled={loadingBatches || printing || scannerListenMode}
            value={invoiceSearch}
            onChange={(event) => {
              const value = event.target.value
              const matches = findInvoiceMatches(value.trim().toLowerCase())
              setInvoiceSearch(value)
              chooseBatch(matches.length === 1 ? matches[0].id : null)
            }}
          />
          {invoiceOptions.length > 1 && (
            <Select
              className="assembly-invoice-select"
              aria-label="Комплект этикеток по номеру счёта"
              placeholder="Выберите комплект"
              disabled={printing || scannerListenMode}
              value={selectedBatchId ?? undefined}
              onChange={chooseBatch}
              options={invoiceOptions}
            />
          )}
          {invoiceNumber && !loadingBatches && invoiceOptions.length === 0 && (
            <Typography.Text type="secondary" role="status">Счёт с таким номером не найден</Typography.Text>
          )}
        </Card>
        <section className="assembly-actions" aria-label="Действия с этикетками">
      <Card size="small" title={<span className="assembly-column-title">Номер наряда</span>}>
              <Space direction="vertical" style={{ width: '100%' }}>
                <Input size="large" allowClear prefix={<SearchOutlined />}
                  aria-label="Номер наряда"
                  placeholder={batch ? 'Введите полный номер наряда' : 'Сначала выберите счёт'}
                  disabled={!batch || loadingBatchDetail || printing}
                  value={doorSearch} onChange={(event) => {
                    setDoorSearch(event.target.value)
                  }}
                />
                {batch && !loadingBatchDetail && doorSearch.trim() && (filteredItems.length ? (
                  <div className="assembly-door-list">
                    {filteredItems.map((item) => (
                      <div key={item.id} className="assembly-door-entry">
                      <button type="button" className="assembly-door"
                        disabled={printing || item.is_transom}
                        data-state={item.packed_at ? 'packed' : item.printed_count > 0 ? 'printed' : 'new'}
                        onClick={() => void requestPrint({ item, repeat: item.printed_count > 0 })}>
                        <span className="assembly-door-details">
                          <strong>Дверь № {item.door_num}{item.fields?.client_marking ? ' · ' + item.fields.client_marking : ''}</strong>
                          <span title={item.fields?.door_title}>{item.fields?.door_title}</span>
                          <span>{item.fields?.dims_and_side}</span>
                          {(item.assembly_group_ids?.length ?? 0) > 1 && <span>Вместе с фрамугой</span>}
                        </span>
                        <span className="assembly-door-action">
                          {item.is_transom ? 'Привяжите к двери' : <><PrinterOutlined /> {item.printed_count > 0 ? 'Повтор' : 'Печать'}</>}
                        </span>
                      </button>
                      {item.packed_at && <Tag color="green">Упаковано</Tag>}
                      </div>
                    ))}
                  </div>
                ) : <Empty description="В этом счёте двери не найдены" />)}
              </Space>
      </Card>
      <Card size="small" title={selectedBatchId ? `Счёт № ${batches.find((entry) => entry.id === selectedBatchId)?.invoice_num ?? batch?.invoice_num ?? '—'}` : 'Действия с этикетками'}>
        <Space direction="vertical" size="small" style={{ width: '100%' }}>
          <Radio.Group
            aria-label="Способ печати"
            optionType="button"
            buttonStyle="solid"
            disabled={printing}
            value={directPrint ? 'direct' : 'browser'}
            onChange={(event) => setDirectPrint(event.target.value === 'direct')}
            options={[
              { label: 'Через браузер', value: 'browser' },
              { label: 'Сетевой GoDEX', value: 'direct', disabled: !networkPrinter?.configured || offline },
            ]}
          />
          {navigator.onLine && !offline && networkPrinter && !networkPrinter.configured && (
            <Typography.Text type="secondary">Сетевой GoDEX пока не настроен</Typography.Text>
          )}
          {batch && <span className="assembly-packing" data-complete={packedCount === batch.total_doors}>
            Упаковано <strong>{packedDoors} из {doors.length}</strong>
          </span>}
          {batch?.order_stage === 'ready' && <Alert type="success" showIcon message="Заказ готов к отгрузке" />}
          {batch?.order_stage === 'in_production' && packedCount === batch.total_doors && (
            <Alert type={offline ? 'info' : 'warning'} showIcon message={offline
              ? 'Все двери отмечены. Статус заказа проверится после синхронизации.'
              : 'Все двери упакованы. Мастер должен подтвердить готовность после сверки.'} />
          )}
          <div className="assembly-scan" data-active={scannerListenMode} aria-live="polite">
            <Typography.Title level={3}>
              {printing ? 'Открываем печать…' : !selectedBatchId ? 'Выберите счёт' : scannerListenMode ? 'Сканируйте код двери' : 'Подключите сканер или откройте камеру'}
            </Typography.Title>
            {scannerListenMode && <Tag color="green">{serialConnected ? 'Сканер подключён по COM' : 'Приём с клавиатурного сканера включён'}</Tag>}
            {scannerListenMode && <p>Чтобы сменить счёт, отключите режим сканирования.</p>}
            <Space wrap>
              <Button size="large" color={scannerListenMode ? 'gold' : 'primary'} variant="solid" icon={<ThunderboltOutlined />}
                loading={connectingScanner} disabled={!selectedBatchId || printing} aria-pressed={scannerListenMode} onClick={() => void toggleScannerListenMode()}>
                {scannerListenMode ? 'Отключить сканер' : 'Включить сканер'}
              </Button>
              <Button size="large" color="cyan" variant="solid" icon={<CameraOutlined />} disabled={!selectedBatchId || printing} onClick={() => setIsCameraScannerOpen(true)}>
                Камера
              </Button>
            </Space>
          </div>
          {feedback && <Alert type={feedback.type} showIcon message={feedback.text} role="alert" />}
          {lastPrintedInfo && (
            <Alert type="success" showIcon icon={<CheckCircleOutlined />}
              message={(lastPrintedInfo.direct ? 'На GoDEX отправлены этикетки двери № ' : 'Вызвана печать этикетки двери № ') + lastPrintedInfo.item.door_num}
              description={[lastPrintedInfo.item.fields?.client_marking, lastPrintedInfo.item.fields?.dims_and_side].filter(Boolean).join(' · ')}
              action={lastPrintedDoor?.packed_at && <Tag color="green">Упаковано</Tag>}
            />
          )}
        </Space>
      </Card>
      {selectedBatchId && loadingBatchDetail && <Spin />}
      {batch && !loadingBatchDetail && (
        <Collapse items={[
          {
            key: 'sheet',
            label: 'Лист кодов А4',
            children: (
              <Space wrap>
                <Radio.Group value={sheetCodeType} onChange={(event) => setSheetCodeType(event.target.value)}
                  options={[{ label: 'Штрихкод', value: 'barcode' }, { label: 'QR', value: 'qr' }]} />
                <Button size="large" disabled={printing || scannerListenMode} icon={<PrinterOutlined />} onClick={() => void handlePrintSheet(batch.id)}>Печать А4</Button>
                <Button size="large" disabled={printing} icon={<QrcodeOutlined />} onClick={() => void handleDownloadSheet(batch.id, batch.invoice_num)}>Скачать А4</Button>
              </Space>
            ),
          },
        ]} />
      )}
        </section>
      </div>
      <QrCameraScannerModal
        open={isCameraScannerOpen}
        onClose={() => setIsCameraScannerOpen(false)}
        onDetected={(code) => {
          setIsCameraScannerOpen(false)
          void requestPrint({ code })
        }}
      />
    </main>
    </ConfigProvider>
  )
}
