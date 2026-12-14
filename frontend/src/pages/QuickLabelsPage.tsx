import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Alert,
  Badge,
  Button,
  Card,
  Checkbox,
  Col,
  Descriptions,
  Divider,
  Empty,
  Form,
  Input,
  Progress,
  Popconfirm,
  Radio,
  Row,
  Select,
  Space,
  Spin,
  Statistic,
  Table,
  Tabs,
  Tag,
  Typography,
  Upload,
  message,
  Modal,
  Tooltip,
} from 'antd'
import type { ColumnsType } from 'antd/es/table'
import type { RcFile } from 'antd/es/upload'
import {
  CameraOutlined,
  CheckCircleOutlined,
  DeleteOutlined,
  DownloadOutlined,
  FileExcelOutlined,
  InfoCircleOutlined,
  PrinterOutlined,
  PlusOutlined,
  QrcodeOutlined,
  ReloadOutlined,
  SendOutlined,
  SettingOutlined,
  ThunderboltOutlined,
  UndoOutlined,
  UploadOutlined,
  SearchOutlined,
} from '@ant-design/icons'
import { api } from '../api'
import QrCameraScannerModal from '../components/QrCameraScannerModal'

type LabelFields = {
  order_num: string
  door_num: string
  client_marking: string
  door_title: string
  dims_and_side: string
  color: string
  company: string
  email: string
}

type DoorLabel = {
  id: string
  source_row: number
  item_number: string
  unit_index: number
  fields: LabelFields
  // Ручной флаг: позиция без стороны открывания. Хранится отдельно от печатных полей,
  // поэтому не попадает ни в предпросмотр, ни в PDF, ни в комплект этикеток.
  no_opening_side?: boolean
}

type LabelGroup = {
  source_row: number
  item_number: string
  description: string
  quantity: number
  job_range: string
  label_start: number
  label_count: number
}

type SpecRowSummary = {
  key: string
  source_row: number
  item_number: string
  description: string
  declared: number | null
  created: number
  job_range: string
  errors: string[]
}

type ParseIssue = { kind: string; row: number | null; message: string }
type ParsedSpecification = {
  filename: string
  invoice_num: string
  spec_sheet: string
  auxiliary_sheet: string | null
  expected_total: number | null
  label_count: number
  groups: LabelGroup[]
  labels: DoorLabel[]
  issues: ParseIssue[]
}

type ColumnInfo = {
  col_index: number
  col_letter: string
  header_text: string
  detected_role: string
  sample_values: string[]
}

type SampleRow = {
  row_num: number
  is_header: boolean
  cells: Record<string, string>
}

type AvailableRole = {
  key: string
  label: string
  required?: boolean
}

type SpecificationPreview = {
  filename: string
  invoice_num: string
  sheet_name: string
  sheets: string[]
  header_row: number
  detected_columns: Record<string, number>
  columns_info: ColumnInfo[]
  sample_rows: SampleRow[]
  available_roles: AvailableRole[]
}

const EDITABLE_FIELDS: { key: keyof LabelFields; label: string; required?: boolean }[] = [
  { key: 'client_marking', label: 'Маркировка' },
  { key: 'door_num', label: 'Порядковый № в заказе', required: true },
  { key: 'door_title', label: 'Полное наименование', required: true },
  { key: 'dims_and_side', label: 'Размер и сторона', required: true },
  { key: 'color', label: 'Цвет и покрытие', required: true },
  { key: 'company', label: 'Компания', required: true },
  { key: 'email', label: 'Email', required: true },
]

const isStandaloneTransom = (label: DoorLabel) => /^фрамуг/i.test(label.fields.door_title.trim())

function getOrderNumberProblems(labels: DoorLabel[]) {
  const doors = new Set<string>()
  const duplicates = new Set<string>()
  const missing: string[] = []
  for (const label of labels.filter((entry) => !isStandaloneTransom(entry))) {
    const number = label.fields.door_num.trim().toLowerCase()
    if (!number) missing.push(label.id)
    else if (doors.has(number)) duplicates.add(number)
    else doors.add(number)
  }
  for (const label of labels.filter(isStandaloneTransom)) {
    if (!doors.has(label.fields.door_num.trim().toLowerCase())) missing.push(label.id)
  }
  return { duplicates, missing }
}

const MANUAL_FIELDS = [
  { key: 'order_num', label: 'Номер счёта / заявки', required: true } as const,
  ...EDITABLE_FIELDS,
]

const EMPTY_MANUAL_LABEL: LabelFields = {
  order_num: '', door_num: '', door_title: '', client_marking: '', dims_and_side: '', color: '',
  company: 'НОВЫЙ ГОРОД-ГРУПП', email: 'info@newcity-group.ru',
}

function printableFields(fields: LabelFields): LabelFields {
  const title = [fields.door_title.trim(), fields.client_marking.trim()].filter(Boolean).join(' ')
  return { ...fields, door_title: title, client_marking: '' }
}

export default function QuickLabelsPage() {
  const [selectedFile, setSelectedFile] = useState<RcFile | null>(null)
  const [previewData, setPreviewData] = useState<SpecificationPreview | null>(null)
  const [isMappingModalOpen, setIsMappingModalOpen] = useState(false)
  const [colMapping, setColMapping] = useState<Record<number, string>>({})
  const [customInvoice, setCustomInvoice] = useState('')
  const [busyPreview, setBusyPreview] = useState(false)
  const [busyParsing, setBusyParsing] = useState(false)

  const [parsed, setParsed] = useState<ParsedSpecification | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [orientation, setOrientation] = useState<'horizontal' | 'vertical'>('horizontal')
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [exporting, setExporting] = useState(false)
  const [manualLabel, setManualLabel] = useState<LabelFields | null>(null)
  const [manualOrientation, setManualOrientation] = useState<'horizontal' | 'vertical'>('horizontal')
  const [manualPreview, setManualPreview] = useState<{ label: LabelFields; orientation: string; url?: string } | null>(null)
  const [filterMode, setFilterMode] = useState<'all' | 'errors' | 'valid'>('all')
  const [selectedSpecRow, setSelectedSpecRow] = useState<number | null>(null)
  const [messageApi, messageContext] = message.useMessage()

  const canAssignTransom = (() => {
    try {
      const user = JSON.parse(localStorage.getItem('calc_dev_user') || '{}')
      return !!user?.platform_admin || !!user?.companies?.find((company: { code: string }) =>
        company.code === 'fire_doors')?.permissions?.['orders.edit']
    } catch {
      return false
    }
  })()

  const canExport = (() => {
    try {
      const user = JSON.parse(localStorage.getItem('calc_dev_user') || '{}')
      return !!user?.platform_admin || !!user?.companies?.find((company: { code: string }) => company.code === 'fire_doors')?.permissions?.['documents.export']
    } catch {
      return false
    }
  })()

  const canCreateManualLabel = canExport && (() => {
    try {
      const user = JSON.parse(localStorage.getItem('calc_dev_user') || '{}')
      return !!user?.platform_admin || !!user?.companies?.find((company: { code: string }) =>
        company.code === 'fire_doors')?.permissions?.['production.manage']
    } catch {
      return false
    }
  })()
  const manualReady = !!manualLabel && MANUAL_FIELDS.every(({ key, required }) =>
    !required || !!manualLabel[key].trim()
  ) && /\d[\d ]*\s*[xх×]\s*\d/i.test(manualLabel.dims_and_side)
  const currentManualPreview = manualPreview?.label === manualLabel && manualPreview?.orientation === manualOrientation
    ? manualPreview : null

  useEffect(() => {
    if (!manualLabel || !manualReady) return
    let active = true
    const timer = window.setTimeout(async () => {
      try {
        const { data } = await api.post('/api/labels/preview', {
          fields: printableFields(manualLabel),
          orientation: manualOrientation,
        })
        if (active) setManualPreview({ label: manualLabel, orientation: manualOrientation, url: data.image_data_url })
      } catch {
        if (active) setManualPreview({ label: manualLabel, orientation: manualOrientation })
      }
    }, 250)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [manualLabel, manualOrientation, manualReady])

  const labels = parsed?.labels ?? []
  const selected = labels.find((label) => label.id === selectedId) ?? labels[0] ?? null

  const handleSelectFile = useCallback(async (file: RcFile) => {
    setSelectedFile(file)
    setBusyPreview(true)
    try {
      const body = new FormData()
      body.append('file', file)
      const { data } = await api.post<SpecificationPreview>('/api/labels/specification/preview', body)
      setPreviewData(data)
      setCustomInvoice(data.invoice_num || '')
      const initialMap: Record<number, string> = {}
      data.columns_info.forEach((col) => {
        initialMap[col.col_index] = col.detected_role || 'ignore'
      })
      setColMapping(initialMap)
      setIsMappingModalOpen(true)
    } catch (error: any) {
      const detail = error?.response?.data?.detail
      messageApi.error(typeof detail === 'string' ? detail : 'Не удалось прочитать структуру спецификации')
    } finally {
      setBusyPreview(false)
    }
  }, [messageApi])

  const resetToDetected = useCallback(() => {
    if (!previewData) return
    const initialMap: Record<number, string> = {}
    previewData.columns_info.forEach((col) => {
      initialMap[col.col_index] = col.detected_role || 'ignore'
    })
    setColMapping(initialMap)
    setCustomInvoice(previewData.invoice_num || '')
    messageApi.info('Назначение столбцов сброшено к автоопределению')
  }, [previewData, messageApi])

  const handleParseWithMapping = useCallback(async () => {
    if (!selectedFile || !previewData) return

    const hasQuantity = Object.values(colMapping).includes('quantity')
    if (!hasQuantity) {
      messageApi.warning('Необходимо назначить столбец «Количество дверей»')
      return
    }

    setBusyParsing(true)
    try {
      const body = new FormData()
      body.append('file', selectedFile)

      const roleToCol: Record<string, number> = {}
      Object.entries(colMapping).forEach(([colIdxStr, role]) => {
        if (role && role !== 'ignore') {
          roleToCol[role] = Number(colIdxStr)
        }
      })

      body.append('custom_columns', JSON.stringify(roleToCol))
      if (customInvoice.trim()) {
        body.append('invoice_num', customInvoice.trim())
      }
      if (previewData.header_row) {
        body.append('header_row', String(previewData.header_row))
      }
      if (previewData.sheet_name) {
        body.append('sheet_name', previewData.sheet_name)
      }

      const { data } = await api.post<ParsedSpecification>('/api/labels/specification/parse', body)
      setParsed(data)
      setSelectedSpecRow(null)
      setSelectedId(data.labels[0]?.id ?? null)
      setIsMappingModalOpen(false)
      messageApi.success(`Успешно сформировано ${data.labels.length} этикеток из ${data.groups.length} строк`)
    } catch (error: any) {
      const detail = error?.response?.data?.detail
      messageApi.error(typeof detail === 'string' ? detail : 'Ошибка формирования этикеток')
    } finally {
      setBusyParsing(false)
    }
  }, [selectedFile, previewData, colMapping, customInvoice, messageApi])

  useEffect(() => {
    if (!selected) {
      setPreviewUrl(null)
      return
    }
    let active = true
    const timer = window.setTimeout(async () => {
      try {
        const { data } = await api.post('/api/labels/preview', {
          fields: printableFields({ ...selected.fields, order_num: parsed?.invoice_num ?? selected.fields.order_num }),
          orientation,
        })
        if (active) setPreviewUrl(data.image_data_url)
      } catch {
        if (active) setPreviewUrl(null)
      }
    }, 250)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [selected, orientation, parsed?.invoice_num])

  const updateLabel = (id: string, updater: (label: DoorLabel) => DoorLabel) => {
    setParsed((current) => current ? {
      ...current,
      labels: current.labels.map((label) => label.id === id ? updater(label) : label),
    } : current)
  }

  const updateField = (key: keyof LabelFields, value: string) => {
    if (!selected) return
    updateLabel(selected.id, (label) => ({
      ...label,
      fields: { ...label.fields, [key]: value },
    }))
  }

  const applyFieldsToSourceRow = () => {
    if (!selected) return
    const rowLabels = labels.filter((label) => label.source_row === selected.source_row)
    if (rowLabels.length < 2) return
    Modal.confirm({
      title: `Применить поля к ${rowLabels.length} дверям из строки ${selected.source_row}?`,
      content: 'Порядковый номер каждой двери и общий номер счёта сохранятся.',
      okText: 'Применить',
      cancelText: 'Отмена',
      onOk: () => setParsed((current) => current ? {
        ...current,
        labels: current.labels.map((label) => label.source_row === selected.source_row
          ? { ...label, no_opening_side: selected.no_opening_side, fields: { ...selected.fields, door_num: label.fields.door_num, order_num: current.invoice_num } }
          : label),
      } : current),
    })
  }

  const orderProblems = useMemo(() => {
    if (!parsed) return { duplicates: new Set<string>(), missing: [] as string[] }
    return getOrderNumberProblems(parsed.labels)
  }, [parsed])

  const isNoSideProduct = useCallback((label: DoorLabel) => (
    label.no_opening_side === true ||
    /фрамуг/i.test(label.fields.door_title || '') ||
    /фрамуг/i.test(label.fields.client_marking || '')
  ), [])

  const labelIssuesMap = useMemo(() => {
    if (!parsed) return new Map<string, { errors: string[]; warnings: string[] }>()
    const map = new Map<string, { errors: string[]; warnings: string[] }>()
    const missingSet = new Set(orderProblems.missing)

    parsed.labels.forEach((label) => {
      const errors: string[] = []
      const warnings: string[] = []

      const doorNum = (label.fields.door_num || '').trim()
      if (!doorNum || missingSet.has(label.id)) {
        errors.push(isStandaloneTransom(label) ? 'Укажите номер двери, к которой относится фрамуга' : 'Не указан порядковый номер двери в заказе')
      } else if (orderProblems.duplicates.has(doorNum.toLowerCase())) {
        errors.push(`Повторяется порядковый номер двери: "${doorNum}"`)
      }

      if (!label.fields.door_title?.trim()) {
        errors.push('Не заполнено наименование двери')
      }

      const noSide = isNoSideProduct(label)
      const dims = (label.fields.dims_and_side || '').trim()
      if (!dims) {
        errors.push(noSide ? 'Не указаны габариты' : 'Не указаны габариты и сторона открывания')
      } else {
        if (!/\d[\d ]*\s*[xх×]\s*\d/.test(dims)) {
          errors.push('В поле размера нет формата (например: 1 070х2 070)')
        }
        if (!noSide && !/(правая|левая)/i.test(dims)) {
          errors.push('Не указана сторона открывания (Левая или Правая)')
        }
      }

      if (!label.fields.color?.trim()) {
        errors.push('Не указан цвет / RAL')
      }

      parsed.issues
        .filter((iss) => iss.row === label.source_row)
        .forEach((iss) => {
          if (!errors.includes(iss.message)) {
            errors.push(iss.message)
          }
        })

      map.set(label.id, { errors, warnings })
    })

    return map
  }, [parsed, orderProblems, isNoSideProduct])

  const labelsWithErrors = useMemo(() => {
    if (!parsed) return []
    return parsed.labels.filter((l) => (labelIssuesMap.get(l.id)?.errors.length ?? 0) > 0)
  }, [parsed, labelIssuesMap])

  const selectedErrors = useMemo(() => {
    if (!selected) return []
    return labelIssuesMap.get(selected.id)?.errors ?? []
  }, [selected, labelIssuesMap])

  const validation = useMemo(() => {
    if (!parsed) return { errors: [] as string[], warnings: [] as string[] }
    const errors: string[] = []
    const warnings: string[] = []
    if (orderProblems.missing.length) errors.push(`Укажите номер двери для позиций с ошибкой, включая связанные фрамуги.`)
    if (orderProblems.duplicates.size) errors.push(`Повторяются порядковые номера в заказе: ${[...orderProblems.duplicates].join(', ')}.`)
    if (!parsed.invoice_num.trim()) errors.push('Укажите общий номер счёта / заявки из ячейки B2 или отредактируйте его в поле «Счёт».')
    const missingFields = new Set<string>()
    parsed.labels.forEach((label) => {
      EDITABLE_FIELDS.filter((field) => field.required).forEach((field) => {
        if (!label.fields[field.key].trim()) missingFields.add(field.label)
      })
      const dimensions = label.fields.dims_and_side
      if (dimensions && !/\d[\d ]*\s*[xх×]\s*\d/.test(dimensions)) missingFields.add('Размер двери')
      if (dimensions && !isNoSideProduct(label) && !/(правая|левая)/i.test(dimensions)) missingFields.add('Сторона открывания')
    })
    if (missingFields.size) errors.push(`Заполните обязательные поля: ${[...missingFields].join(', ')}.`)
    parsed.issues.filter((issue) => ['quantity', 'total'].includes(issue.kind)).forEach((issue) => errors.push(issue.message))
    if (parsed.expected_total !== null && parsed.expected_total !== parsed.labels.length) {
      errors.push(`В спецификации заявлено ${parsed.expected_total} дверей, сформировано ${parsed.labels.length} этикеток.`)
    }
    return { errors: [...new Set(errors)], warnings: [...new Set(warnings)] }
  }, [parsed, orderProblems, isNoSideProduct])

  const filteredLabels = useMemo(() => {
    if (!parsed) return []
    const byRow = selectedSpecRow === null
      ? parsed.labels
      : parsed.labels.filter((l) => l.source_row === selectedSpecRow)
    if (filterMode === 'errors') {
      return byRow.filter((l) => (labelIssuesMap.get(l.id)?.errors.length ?? 0) > 0)
    }
    if (filterMode === 'valid') {
      return byRow.filter((l) => (labelIssuesMap.get(l.id)?.errors.length ?? 0) === 0)
    }
    return byRow
  }, [parsed, filterMode, labelIssuesMap, selectedSpecRow])

  // Сводка по строкам спецификации: что заявлено в Excel и сколько этикеток создано.
  const specSummary = useMemo<SpecRowSummary[]>(() => {
    if (!parsed) return []
    const rows = new Map<number, SpecRowSummary>()
    parsed.groups.forEach((group) => {
      rows.set(group.source_row, {
        key: 'row-' + group.source_row,
        source_row: group.source_row,
        item_number: group.item_number || '—',
        description: group.description || '—',
        declared: group.quantity,
        created: 0,
        job_range: group.job_range || '—',
        errors: [],
      })
    })
    parsed.labels.forEach((label) => {
      const row = rows.get(label.source_row)
      if (!row) return
      row.created += 1
      ;(labelIssuesMap.get(label.id)?.errors ?? []).forEach((error) => {
        if (!row.errors.includes(error)) row.errors.push(error)
      })
    })
    parsed.issues.forEach((issue) => {
      if (issue.row === null) return
      let row = rows.get(issue.row)
      if (!row) {
        row = {
          key: 'row-' + issue.row,
          source_row: issue.row,
          item_number: '—',
          description: 'Строка без этикеток',
          declared: null,
          created: 0,
          job_range: '—',
          errors: [],
        }
        rows.set(issue.row, row)
      }
      if (!row.errors.includes(issue.message)) row.errors.push(issue.message)
    })
    return [...rows.values()].sort((a, b) => a.source_row - b.source_row)
  }, [parsed, labelIssuesMap])

  const specSummaryColumns: ColumnsType<SpecRowSummary> = [
    { title: 'Строка Excel', dataIndex: 'source_row', width: 95 },
    { title: '№', dataIndex: 'item_number', width: 70 },
    { title: 'Наименование', dataIndex: 'description', ellipsis: true },
    {
      title: 'Заявлено',
      dataIndex: 'declared',
      width: 95,
      align: 'right',
      render: (value: number | null) => value ?? '—',
    },
    {
      title: 'Создано этикеток',
      dataIndex: 'created',
      width: 140,
      align: 'right',
      render: (value: number, row) => (
        row.declared !== null && value !== row.declared
          ? <Tag color="error" style={{ margin: 0, fontWeight: 700 }}>{value}</Tag>
          : <span style={{ fontWeight: 600 }}>{value}</span>
      ),
    },
    { title: 'Диапазон нарядов', dataIndex: 'job_range', width: 170, ellipsis: true },
    {
      title: 'Ошибки строки',
      dataIndex: 'errors',
      width: 150,
      render: (errors: string[]) => {
        if (!errors.length) return <Tag color="success" style={{ margin: 0 }}>OK</Tag>
        return (
          <Tooltip
            color="#cf1322"
            title={
              <div>
                <div style={{ fontWeight: 700, marginBottom: 4 }}>Ошибки строки ({errors.length}):</div>
                <ul style={{ margin: 0, paddingLeft: 16 }}>
                  {errors.map((error, idx) => <li key={idx}>{error}</li>)}
                </ul>
              </div>
            }
          >
            <Tag color="error" style={{ margin: 0, fontWeight: 600, cursor: 'pointer' }}>
              {errors.length} {errors.length === 1 ? 'ошибка' : 'ошибки'}
            </Tag>
          </Tooltip>
        )
      },
    },
  ]

  const jumpToFirstError = useCallback(() => {
    if (!parsed) return
    const firstErr = parsed.labels.find((l) => (labelIssuesMap.get(l.id)?.errors.length ?? 0) > 0)
    if (firstErr) {
      setSelectedId(firstErr.id)
      messageApi.info(`Выбрана этикетка с ошибкой: поз. ${firstErr.item_number}, № ${firstErr.fields.door_num || '?'}`)
    }
  }, [parsed, labelIssuesMap, messageApi])

  const updateOrderNumberForAll = (value: string) => {
    setParsed((current) => current ? {
      ...current,
      invoice_num: value,
      labels: current.labels.map((label) => ({ ...label, fields: { ...label.fields, order_num: value } })),
    } : current)
  }

  const exportPdf = async (mode: 'download' | 'print', manual = false) => {
    if (!canExport || exporting) return
    const fields = manual
      ? canCreateManualLabel && manualReady && manualLabel && currentManualPreview?.url ? [manualLabel] : []
      : parsed && validation.errors.length === 0
        ? parsed.labels.map((label) => ({ ...label.fields, order_num: parsed.invoice_num })) : []
    if (!fields.length) return
    const printWindow = mode === 'print' ? window.open('about:blank', '_blank') : null
    if (mode === 'print' && !printWindow) {
      messageApi.error('Разрешите всплывающие окна, чтобы открыть PDF для печати')
      return
    }
    setExporting(true)
    try {
      const { data } = await api.post('/api/labels/specification/pdf', {
        labels: fields.map((label) => ({ fields: printableFields(label) })),
        orientation: manual ? manualOrientation : orientation,
      }, { responseType: 'blob' })
      const url = URL.createObjectURL(new Blob([data], { type: 'application/pdf' }))
      if (mode === 'print' && printWindow) printWindow.location.href = url
      else {
        const link = document.createElement('a')
        link.href = url
        link.download = `Этикетки_счёт_${fields[0].order_num || 'без-номера'}_${fields.length}шт.pdf`
        link.click()
      }
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
      messageApi.success(`Подготовлено этикеток: ${fields.length}`)
    } catch (error: any) {
      printWindow?.close()
      const detail = error?.response?.data?.detail
      messageApi.error(typeof detail === 'string' ? detail : 'Не удалось сформировать PDF')
    } finally {
      setExporting(false)
    }
  }

  // --- Сборочный терминал (Вариант 1: QR-лист + сканер, Вариант 2: поштучная печать) ---
  const [activeTab, setActiveTab] = useState<'upload' | 'assembly'>('upload')
  const [batches, setBatches] = useState<any[]>([])
  const [loadingBatches, setLoadingBatches] = useState(false)
  const [selectedBatchId, setSelectedBatchId] = useState<number | null>(null)
  const [selectedBatchDetail, setSelectedBatchDetail] = useState<any | null>(null)
  const [loadingBatchDetail, setLoadingBatchDetail] = useState(false)
  const [sendingToAssembly, setSendingToAssembly] = useState(false)
  const [productionDetails, setProductionDetails] = useState<{
    launch_date: string; ready_date: string; ship_date: string; starting_shield_num: string
    new_order_client: string; selected_order_id: string
  } | null>(null)
  const [scanInput, setScanInput] = useState('')
  const [scanning, setScanning] = useState(false)
  const [assemblySearch, setAssemblySearch] = useState('')
  const [lastPrintedInfo, setLastPrintedInfo] = useState<{ item: any; imageUrl: string } | null>(null)
  const [duplicateWarningItem, setDuplicateWarningItem] = useState<any | null>(null)
  const [isCameraScannerOpen, setIsCameraScannerOpen] = useState(false)
  const [scannerListenMode, setScannerListenMode] = useState(false)
  const [serialConnected, setSerialConnected] = useState(false)
  const [sheetCodeType, setSheetCodeType] = useState<'qr' | 'barcode'>('barcode')
  const scanInputRef = useRef<any>(null)
  const scanningRef = useRef(false)
  const scanBufferRef = useRef<{ value: string; lastTs: number }>({ value: '', lastTs: 0 })
  const handleScanPrintRef = useRef<(codeOverride?: string) => void>(() => {})
  const serialPortRef = useRef<any>(null)
  const serialReaderRef = useRef<any>(null)
  const serialStopRef = useRef(false)

  const loadAssemblyBatches = useCallback(async () => {
    setLoadingBatches(true)
    try {
      const { data } = await api.get<any[]>('/api/labels/batches')
      setBatches([...(data || [])].sort((a, b) =>
        String(a.invoice_num).localeCompare(String(b.invoice_num), 'ru', { numeric: true }) || a.id - b.id))
      if (data?.length && !selectedBatchId) {
        setSelectedBatchId(data[0].id)
      }
    } catch (err) {
      console.error(err)
    } finally {
      setLoadingBatches(false)
    }
  }, [selectedBatchId])

  const loadBatchDetail = useCallback(async (batchId: number) => {
    setLoadingBatchDetail(true)
    try {
      const { data } = await api.get(`/api/labels/batches/${batchId}`)
      setSelectedBatchDetail(data)
    } catch (err) {
      console.error(err)
    } finally {
      setLoadingBatchDetail(false)
    }
  }, [])

  useEffect(() => {
    if (activeTab === 'assembly') {
      void loadAssemblyBatches()
    }
  }, [activeTab, loadAssemblyBatches])

  useEffect(() => {
    if (activeTab === 'assembly' && selectedBatchId) {
      void loadBatchDetail(selectedBatchId)
    }
  }, [activeTab, selectedBatchId, loadBatchDetail])

  const isTabletOrMobile = () =>
    'ontouchstart' in window ||
    navigator.maxTouchPoints > 0 ||
    /Android|iPhone|iPad|iPod|Mobile|Tablet/i.test(navigator.userAgent)

  const printLabelImageOnGodex = (imageDataUrl: string, labelOrientation: string) => {
    const isHoriz = labelOrientation !== 'vertical'
    const wMm = isHoriz ? 100 : 80
    const hMm = isHoriz ? 80 : 100

    // Используем @media print на основном окне (скрытый iframe на планшетах печатает скриншот страницы)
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

    // Не удаляем #godex-print-style и #godex-print-root по afterprint/таймеру:
    // на Android Chrome window.print() не блокирует поток и afterprint может сработать
    // пока пользователь ещё выбирает принтер в диалоге печати. На экране блок скрыт (display: none).
    const triggerPrint = () => {
      window.setTimeout(() => {
        window.print()
        scanInputRef.current?.focus?.()
      }, 80)
    }
    if (!img.complete) {
      img.onload = triggerPrint
    } else {
      triggerPrint()
    }
  }

  const handleSendToAssembly = async (linkProductionOrder = false) => {
    if (!parsed || validation.errors.length) return
    setSendingToAssembly(true)
    try {
      const { data } = await api.post('/api/labels/batches', {
        labels: parsed.labels.map(({ fields }) => ({ fields: printableFields({ ...fields, order_num: parsed.invoice_num }) })),
        orientation,
        source_filename: selectedFile?.name || '',
        link_production_order: linkProductionOrder,
        ...(linkProductionOrder && productionDetails ? {
          ...productionDetails,
          selected_order_id: productionDetails.selected_order_id.trim() || null,
        } : {}),
      })
      setProductionDetails(null)
      messageApi.success(data.batch?.order_id
        ? `Счёт № ${parsed.invoice_num} передан в производство. Заказ № ${data.batch.order_id}.`
        : `Спецификация №${parsed.invoice_num} передана на сборку (${labels.length} дверей)!`)
      await loadAssemblyBatches()
      setSelectedBatchId(data.batch_id)
      setSelectedBatchDetail(data.batch)
      setActiveTab('assembly')
    } catch (error: any) {
      const detail = error?.response?.data?.detail
      messageApi.error(typeof detail === 'string' ? detail : 'Не удалось передать спецификацию на сборку')
    } finally {
      setSendingToAssembly(false)
    }
  }

  const handleDownloadQrSheet = async (batchId: number, invoiceNum: string) => {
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

  const handlePrintQrSheet = async (batchId: number) => {
    const mobile = isTabletOrMobile()
    // Открываем вкладку синхронно в обработчике клика, чтобы мобильный браузер не заблокировал попап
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
      messageApi.error('Не удалось распечатать QR-лист: ' + (err?.response?.data?.detail || err.message))
    }
  }

  const normalizeScanCode = (raw: string): string => {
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

  const handleScanPrint = async (codeOverride?: string, allowDuplicate: boolean = false) => {
    const code = normalizeScanCode(codeOverride ?? scanInput)
    if (!code) return
    scanningRef.current = true
    setScanning(true)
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
      setScanInput('')
      printLabelImageOnGodex(data.image_data_url, data.item?.orientation || 'horizontal')
      messageApi.success(`Печать этикетки: Дверь №${data.item?.door_num}`)
    } catch (err: any) {
      messageApi.error(err?.response?.data?.detail || 'Код не найден')
    } finally {
      scanningRef.current = false
      setScanning(false)
      window.setTimeout(() => scanInputRef.current?.focus?.(), 100)
    }
  }

  useEffect(() => {
    handleScanPrintRef.current = (code?: string) => {
      void handleScanPrint(code)
    }
  })

  useEffect(() => {
    if (!scannerListenMode || activeTab !== 'assembly' || isCameraScannerOpen) return
    scanInputRef.current?.focus?.()

    const onKeyDown = (e: KeyboardEvent) => {
      const activeEl = document.activeElement as HTMLElement | null
      const scanDomInput = scanInputRef.current?.input as HTMLInputElement | undefined
      if (activeEl && scanDomInput && activeEl === scanDomInput) {
        return
      }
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
          setScanInput(code)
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
  }, [scannerListenMode, activeTab, isCameraScannerOpen])

  const disconnectSerialScanner = useCallback(async () => {
    serialStopRef.current = true
    try {
      await serialReaderRef.current?.cancel?.()
    } catch {
      // ignore cancel errors
    }
    serialReaderRef.current = null
    try {
      await serialPortRef.current?.close?.()
    } catch {
      // ignore close errors
    }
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
        setScanInput(clean)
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
    window.setTimeout(() => scanInputRef.current?.focus?.(), 50)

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
      // Если пользователь отменил выбор COM-порта, остаёмся в клавиатурном режиме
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

  const handleSingleItemPrint = async (itemId: number, allowDuplicate: boolean = true) => {
    setScanning(true)
    try {
      const { data } = await api.post(`/api/labels/batches/items/${itemId}/print`, {
        allow_duplicate: allowDuplicate,
      })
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
      setScanning(false)
    }
  }

  const columns: ColumnsType<DoorLabel> = [
    {
      title: 'Статус',
      key: 'status',
      width: 95,
      render: (_, label) => {
        const issues = labelIssuesMap.get(label.id)
        const errCount = issues?.errors.length ?? 0
        if (errCount > 0) {
          return (
            <Tooltip
              title={
                <div>
                  <div style={{ fontWeight: 700, marginBottom: 4 }}>Ошибки ({errCount}):</div>
                  <ul style={{ margin: 0, paddingLeft: 16 }}>
                    {issues!.errors.map((e, idx) => (
                      <li key={idx}>{e}</li>
                    ))}
                  </ul>
                </div>
              }
              color="#cf1322"
            >
              <Tag color="error" style={{ cursor: 'pointer', margin: 0, fontWeight: 600 }}>
                {errCount} {errCount === 1 ? 'ошибка' : 'ошибки'}
              </Tag>
            </Tooltip>
          )
        }
        return (
          <Tag color="success" style={{ margin: 0 }}>
            OK
          </Tag>
        )
      },
    },
    { title: 'Поз.', dataIndex: 'item_number', width: 65, render: (value) => value || '—' },
    {
      title: 'Дверь',
      dataIndex: 'unit_index',
      width: 75,
      render: (_, label) => `${label.unit_index} / ${parsed?.groups.find((group) => group.source_row === label.source_row)?.quantity ?? '?'}`,
    },
    {
      title: '№ в заказе',
      dataIndex: ['fields', 'door_num'],
      width: 105,
      render: (val, label) => {
        const isMissing = !val || orderProblems.missing.includes(label.id)
        const isDup = val && orderProblems.duplicates.has(val.toLowerCase())
        if (isMissing || isDup) {
          return (
            <Tooltip title={isMissing ? 'Не указан номер' : `Дубликат номера "${val}"`}>
              <Tag color="error" style={{ fontWeight: 700, margin: 0 }}>
                {val || '— пусто —'}
              </Tag>
            </Tooltip>
          )
        }
        return <span style={{ fontWeight: 600 }}>{val}</span>
      },
    },
    {
      title: 'Наименование',
      width: 270,
      ellipsis: true,
      render: (_, label) => {
        const title = [label.fields.door_title, label.fields.client_marking].filter(Boolean).join(' ')
        if (!label.fields.door_title?.trim()) {
          return <Tag color="error">Не заполнено имя</Tag>
        }
        return title
      },
    },
    {
      title: 'Размер / сторона',
      dataIndex: ['fields', 'dims_and_side'],
      ellipsis: true,
      render: (val, label) => {
        const str = String(val || '').trim()
        const noSideAllowed = isNoSideProduct(label)
        const missingSide = !noSideAllowed && (!str || !/(правая|левая)/i.test(str))
        const missingDims = !str || !/\d[\d ]*\s*[xх×]\s*\d/.test(str)
        if (missingSide || missingDims) {
          return (
            <Space size={4} wrap>
              <span style={{ color: '#cf1322', fontWeight: 600 }}>{str || '—'}</span>
              {missingDims && <Tag color="error" style={{ fontSize: 10, padding: '0 4px', margin: 0 }}>нет размера</Tag>}
              {missingSide && <Tag color="error" style={{ fontSize: 10, padding: '0 4px', margin: 0 }}>нет стороны</Tag>}
            </Space>
          )
        }
        if (noSideAllowed && str && !/(правая|левая)/i.test(str)) {
          return (
            <Space size={4} wrap>
              <span>{str}</span>
              <Tag color="blue" style={{ fontSize: 10, padding: '0 4px', margin: 0 }}>без стороны</Tag>
            </Space>
          )
        }
        return str
      },
    },
    {
      title: 'Цвет',
      dataIndex: ['fields', 'color'],
      width: 130,
      ellipsis: true,
      render: (val) => {
        const str = String(val || '').trim()
        return str ? str : <Tag color="error">Не указан цвет</Tag>
      },
    },
    { title: 'Строка', dataIndex: 'source_row', width: 70 },
  ]

  // Единая интерактивная таблица Excel-предпросмотра с селектором роли прямо в шапке каждого столбца
  const unifiedSpreadsheetColumns: ColumnsType<SampleRow> = useMemo(() => {
    if (!previewData) return []

    const cols: ColumnsType<SampleRow> = [
      {
        title: (
          <div style={{ textAlign: 'center', fontWeight: 700, fontSize: 13, minWidth: 65 }}>
            Строка
          </div>
        ),
        dataIndex: 'row_num',
        width: 75,
        fixed: 'left',
        render: (rNum, record) => (
          <div style={{ textAlign: 'center' }}>
            <span style={{ fontWeight: 600, color: '#475569' }}>{rNum}</span>
            {record.is_header && (
              <div style={{ marginTop: 2 }}>
                <Tag color="orange" style={{ fontSize: 9, padding: '0 4px', margin: 0, lineHeight: '14px' }}>
                  Шапка
                </Tag>
              </div>
            )}
          </div>
        ),
      },
    ]

    previewData.columns_info.forEach((c) => {
      const currentRole = colMapping[c.col_index] || 'ignore'
      const isMapped = currentRole !== 'ignore'
      const isQuantity = currentRole === 'quantity'

      cols.push({
        title: (
          <div style={{ minWidth: 210, maxWidth: 260, padding: '2px 0' }}>
            {/* 1. Буква столбца, номер и статус */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
              <Tag
                color={isQuantity ? 'green' : isMapped ? 'blue' : 'default'}
                style={{ fontWeight: 700, fontSize: 13, padding: '1px 8px', margin: 0 }}
              >
                {c.col_letter} ({c.col_index})
              </Tag>
              {isMapped ? (
                <span style={{ fontSize: 11, color: isQuantity ? '#278451' : '#1677ff', fontWeight: 600 }}>
                  {isQuantity ? '✓ Кол-во' : '✓ Назначен'}
                </span>
              ) : (
                <span style={{ fontSize: 11, color: '#94a3b8' }}>Пропуск</span>
              )}
            </div>

            {/* 2. Селектор роли столбца */}
            <div style={{ marginBottom: 6 }}>
              <Select
                size="small"
                value={currentRole}
                style={{ width: '100%' }}
                dropdownMatchSelectWidth={false}
                onChange={(val) => {
                  setColMapping((prev) => {
                    const next = { ...prev }
                    if (val !== 'ignore') {
                      Object.keys(next).forEach((k) => {
                        const cIdx = Number(k)
                        if (cIdx !== c.col_index && next[cIdx] === val) {
                          next[cIdx] = 'ignore'
                        }
                      })
                    }
                    next[c.col_index] = val
                    return next
                  })
                }}
                options={previewData.available_roles.map((r) => ({
                  value: r.key,
                  label: (
                    <span>
                      {r.label}
                      {r.required ? <span style={{ color: '#ff4d4f' }}> *</span> : ''}
                    </span>
                  ),
                }))}
              />
            </div>

            {/* 3. Исходный заголовок из Excel */}
            <div
              title={c.header_text}
              style={{
                fontSize: 11,
                color: '#334155',
                lineHeight: 1.3,
                maxHeight: 38,
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'normal',
                background: isMapped ? '#eff6ff' : '#f8fafc',
                padding: '4px 6px',
                borderRadius: 4,
                border: `1px solid ${isMapped ? '#bfdbfe' : '#e2e8f0'}`,
              }}
            >
              {c.header_text || <span style={{ color: '#94a3b8' }}>— без заголовка —</span>}
            </div>
          </div>
        ),
        width: 230,
        render: (_, record) => {
          const val = record.cells[String(c.col_index)] || ''
          return (
            <div
              style={{
                fontSize: 12,
                wordBreak: 'break-word',
                fontWeight: record.is_header ? 600 : 400,
                color: record.is_header ? '#1e293b' : undefined,
                background: isMapped && !record.is_header ? 'rgba(39, 132, 81, 0.05)' : undefined,
                padding: '2px 4px',
                borderRadius: 3,
                minHeight: 20,
              }}
            >
              {val}
            </div>
          )
        },
      })
    })

    return cols
  }, [previewData, colMapping])

  // Список уже назначенных ролей для верхней информационной плашки
  const mappedSummary = useMemo(() => {
    if (!previewData) return []
    const res: { role: string; label: string; colLetter: string; isReq?: boolean }[] = []
    Object.entries(colMapping).forEach(([colIdxStr, role]) => {
      if (role && role !== 'ignore') {
        const colIdx = Number(colIdxStr)
        const colInfo = previewData.columns_info.find((c) => c.col_index === colIdx)
        const roleMeta = previewData.available_roles.find((r) => r.key === role)
        if (colInfo && roleMeta) {
          res.push({
            role,
            label: roleMeta.label,
            colLetter: colInfo.col_letter,
            isReq: roleMeta.required,
          })
        }
      }
    })
    return res
  }, [previewData, colMapping])

  const hasQuantity = Object.values(colMapping).includes('quantity')

  return (
    <div style={{ maxWidth: 1500, margin: '0 auto', padding: '20px 24px 40px' }}>
      {messageContext}
      <Space align="start" size={12} style={{ marginBottom: 12 }}>
        <FileExcelOutlined style={{ fontSize: 26, color: '#278451', marginTop: 3 }} />
        <div>
          <Typography.Title level={2} style={{ margin: 0 }}>Быстрые этикетки</Typography.Title>
          <Typography.Text type="secondary">Пакетная выгрузка или поштучная печать на сборке (Godex G500) по сканеру QR-кода и вручную.</Typography.Text>
        </div>
      </Space>

      <Tabs
        activeKey={activeTab}
        onChange={(k) => setActiveTab(k as 'upload' | 'assembly')}
        items={[
          {
            key: 'upload',
            label: 'Загрузка спецификации',
            children: (
              <>
      {canCreateManualLabel && (
        <Button type="primary" icon={<PlusOutlined />} onClick={() => {
          setManualPreview(null)
          setManualLabel({ ...EMPTY_MANUAL_LABEL })
        }}>
          Создать этикетку вручную
        </Button>
      )}
      <Modal
        title="Создать этикетку вручную"
        open={manualLabel !== null}
        onCancel={() => setManualLabel(null)}
        width={880}
        footer={[
          <Button key="cancel" onClick={() => setManualLabel(null)}>Закрыть</Button>,
          <Button key="download" icon={<DownloadOutlined />} loading={exporting}
            disabled={!currentManualPreview?.url} onClick={() => void exportPdf('download', true)}>
            Скачать PDF
          </Button>,
          <Button key="print" type="primary" icon={<PrinterOutlined />} loading={exporting}
            disabled={!currentManualPreview?.url} onClick={() => void exportPdf('print', true)}>
            Открыть для печати
          </Button>,
        ]}
      >
        {manualLabel && (
          <Row gutter={[24, 12]}>
            <Col xs={24} md={13}>
              <Form layout="vertical">
                <Row gutter={[8, 0]}>
                  {MANUAL_FIELDS.map(({ key, label, required }) => (
                    <Col xs={24} sm={key === 'door_title' ? 24 : 12} key={key}>
                      <Form.Item label={label} htmlFor={`manual-label-${key}`} required={required} style={{ marginBottom: 10 }}>
                        <Input id={`manual-label-${key}`} maxLength={key === 'client_marking' ? 59 : 180}
                          placeholder={key === 'dims_and_side' ? '970×2070 Левая' : undefined}
                          value={manualLabel[key]} onChange={(event) => {
                            const value = event.target.value
                            setManualLabel((current) => current ? { ...current, [key]: value } : current)
                          }} />
                      </Form.Item>
                    </Col>
                  ))}
                </Row>
              </Form>
            </Col>
            <Col xs={24} md={11}>
              <Space direction="vertical" style={{ width: '100%' }}>
                <Radio.Group size="small" aria-label="Размер ручной этикетки" value={manualOrientation}
                  onChange={(event) => setManualOrientation(event.target.value)}>
                  <Radio.Button value="horizontal">100×80 мм</Radio.Button>
                  <Radio.Button value="vertical">80×100 мм</Radio.Button>
                </Radio.Group>
                {currentManualPreview?.url
                  ? <img src={currentManualPreview.url} alt="Предпросмотр ручной этикетки" style={{ maxWidth: '100%', maxHeight: 290 }} />
                  : manualReady ? currentManualPreview
                    ? <Alert type="error" showIcon message="Не удалось загрузить предпросмотр" />
                    : <Spin />
                    : <Typography.Text type="secondary">Заполните обязательные поля. Размер укажите в формате «ширина × высота».</Typography.Text>}
              </Space>
            </Col>
          </Row>
        )}
      </Modal>
      {!parsed && (
        <Card style={{ marginTop: 20 }}>
          <Upload.Dragger
            accept=".xlsx"
            maxCount={1}
            showUploadList={false}
            beforeUpload={(file) => { void handleSelectFile(file); return false }}
            disabled={busyPreview}
            aria-label="Загрузить Excel-спецификацию"
          >
            {busyPreview ? <Spin size="large" /> : <UploadOutlined style={{ color: '#278451', fontSize: 34 }} />}
            <p className="ant-upload-text">Перетащите спецификацию сюда или выберите файл</p>
            <p className="ant-upload-hint">Поддерживается XLSX до 15 МБ. Перед формированием откроется таблица сопоставления колонок.</p>
          </Upload.Dragger>
        </Card>
      )}

      <Modal open={productionDetails !== null}
        title={`Передать в производство · счёт № ${parsed?.invoice_num || '—'}`}
        okText="Передать"
        cancelText="Отмена"
        confirmLoading={sendingToAssembly}
        onCancel={() => { if (!sendingToAssembly) setProductionDetails(null) }}
        onOk={() => void handleSendToAssembly(true)}
      >
        <Typography.Paragraph>
          Если счёт уже есть, комплект будет привязан к заказу. Для нового счёта укажите клиента. Передавайте только согласованные спецификации.
          Даты и начальный номер шильды необязательны.
        </Typography.Paragraph>
        <Space direction="vertical" style={{ width: '100%' }}>
          {([
            ['new_order_client', 'Клиент для нового заказа'],
            ['selected_order_id', 'Номер карточки, если найдено несколько заказов'],
            ['launch_date', 'Дата запуска'],
            ['ready_date', 'Дата готовности'],
            ['ship_date', 'Дата отгрузки'],
            ['starting_shield_num', 'Начальный номер шильды'],
          ] as const).map(([field, label]) => (
            <label key={field} style={{ display: 'block' }}>
              {label}
              <Input type={field.endsWith('_date') ? 'date' : field === 'selected_order_id' ? 'number' : 'text'}
                disabled={sendingToAssembly}
                value={productionDetails?.[field] || ''}
                onChange={(event) => {
                  const value = event.target.value
                  setProductionDetails((current) => current && { ...current, [field]: value })
                }}
              />
            </label>
          ))}
        </Space>
      </Modal>

      {/* Модальное окно: Единая таблица сопоставления и предпросмотра колонок Excel */}
      <Modal
        title={
          <Space align="center" style={{ fontSize: 16 }}>
            <FileExcelOutlined style={{ color: '#278451', fontSize: 22 }} />
            <span>Сопоставление столбцов спецификации · {previewData?.filename}</span>
          </Space>
        }
        open={isMappingModalOpen}
        onCancel={() => setIsMappingModalOpen(false)}
        width="min(98vw, 1500px)"
        style={{ top: 20 }}
        footer={[
          <Button key="reset" icon={<UndoOutlined />} onClick={resetToDetected} style={{ float: 'left' }}>
            Сбросить к автоопределению
          </Button>,
          <Button key="cancel" onClick={() => setIsMappingModalOpen(false)}>
            Отмена
          </Button>,
          <Button
            key="submit"
            type="primary"
            icon={<ThunderboltOutlined />}
            loading={busyParsing}
            disabled={!hasQuantity}
            onClick={handleParseWithMapping}
            style={{ background: '#278451', borderColor: '#278451' }}
          >
            Сформировать этикетки
          </Button>,
        ]}
      >
        {previewData && (
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            <Row gutter={[16, 12]} align="middle">
              <Col xs={24} sm={8}>
                <Typography.Text strong style={{ display: 'block', marginBottom: 4 }}>
                  Общий счёт / заявка для этикеток:
                </Typography.Text>
                <Input
                  value={customInvoice}
                  onChange={(e) => setCustomInvoice(e.target.value)}
                  placeholder="Например: 75 или 78"
                />
              </Col>
              <Col xs={12} sm={5}>
                <Typography.Text type="secondary" style={{ display: 'block', fontSize: 12 }}>Лист спецификации:</Typography.Text>
                <Tag color="cyan" style={{ fontSize: 13, marginTop: 4 }}>{previewData.sheet_name}</Tag>
              </Col>
              <Col xs={12} sm={5}>
                <Typography.Text type="secondary" style={{ display: 'block', fontSize: 12 }}>Строка шапки:</Typography.Text>
                <Tag color="geekblue" style={{ fontSize: 13, marginTop: 4 }}>Строка {previewData.header_row}</Tag>
              </Col>
              <Col xs={24} sm={6} style={{ textAlign: 'right' }}>
                {hasQuantity ? (
                  <Tag color="success" icon={<CheckCircleOutlined />} style={{ fontSize: 12, padding: '4px 8px' }}>
                    Количество дверей назначено
                  </Tag>
                ) : (
                  <Tag color="error" style={{ fontSize: 12, padding: '4px 8px' }}>
                    ⚠ Назначьте столбец количества
                  </Tag>
                )}
              </Col>
            </Row>

            {/* Активные назначения */}
            <div style={{ background: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: 6, padding: '8px 12px' }}>
              <Space wrap size={[6, 6]}>
                <span style={{ fontSize: 12, fontWeight: 600, color: '#475569' }}>Назначенные столбцы:</span>
                {mappedSummary.map((m) => (
                  <Tag key={m.role} color={m.isReq ? 'green' : 'blue'} style={{ fontSize: 11 }}>
                    {m.label.split('(')[0].trim()}: <strong>{m.colLetter}</strong>
                  </Tag>
                ))}
              </Space>
            </div>

            <Alert
              type="info"
              showIcon
              icon={<InfoCircleOutlined />}
              message="Выберите назначение прямо в шапке нужного столбца таблицы"
              description="Столбцы соответствуют реальному файлу Excel. Под каждым выпадающим списком видны реальные строки спецификации. Для формирования этикеток обязательно должен быть выбран столбец «Количество дверей»."
              style={{ padding: '6px 12px' }}
            />

            {/* Единая горизонтальная таблица сопоставления и предпросмотра */}
            <Table<SampleRow>
              rowKey="row_num"
              size="small"
              columns={unifiedSpreadsheetColumns}
              dataSource={previewData.sample_rows}
              pagination={false}
              scroll={{ x: 'max-content', y: 440 }}
              bordered
            />
          </Space>
        )}
      </Modal>

      {parsed && (
        <>
          <Card size="small" style={{ marginTop: 18, marginBottom: 14 }}>
            <Row gutter={[18, 12]} align="middle">
              <Col xs={24} md={6}>
                <Typography.Text strong><FileExcelOutlined /> {parsed.filename}</Typography.Text>
                <br />
                <Typography.Text type="secondary">
                  Лист «{parsed.spec_sheet}»{parsed.auxiliary_sheet ? ` · данные нарядов из «${parsed.auxiliary_sheet}»` : ''}
                </Typography.Text>
              </Col>
              <Col xs={12} md={3}><Statistic title="Дверей / этикеток" value={labels.length} /></Col>
              <Col xs={12} md={3}><Statistic title="Строк спецификации" value={parsed.groups.length} /></Col>
              <Col xs={24} md={5}>
                <Typography.Text strong>Общий счёт / заявка</Typography.Text>
                <Input value={parsed.invoice_num} onChange={(event) => updateOrderNumberForAll(event.target.value)} aria-label="Номер счёта для всех этикеток" />
              </Col>
              <Col xs={24} md={7}>
                <Space wrap>
                  <Button
                    icon={<SettingOutlined />}
                    onClick={() => {
                      if (previewData) {
                        setIsMappingModalOpen(true)
                      }
                    }}
                    disabled={!previewData}
                  >
                    Настроить колонки
                  </Button>
                  <Button
                    icon={<ReloadOutlined />}
                    onClick={() => {
                      setParsed(null)
                      setSelectedSpecRow(null)
                      setSelectedId(null)
                      setPreviewUrl(null)
                      setSelectedFile(null)
                      setPreviewData(null)
                    }}
                  >
                    Загрузить другой
                  </Button>
                </Space>
              </Col>
            </Row>
          </Card>

          <style>{`
            .label-row-error {
              background-color: #fff1f0 !important;
            }
            .label-row-error:hover > td {
              background-color: #ffe8e6 !important;
            }
            .label-row-selected td {
              background-color: #e6f4ff !important;
            }
          `}</style>

          {validation.errors.length > 0 && (
            <Alert
              type="error"
              showIcon
              message={
                <div style={{ fontWeight: 700, fontSize: 14 }}>
                  Печать заблокирована до исправления ошибок
                </div>
              }
              description={
                <div style={{ marginTop: 6 }}>
                  {parsed.issues.some((issue) => issue.kind === 'quantity') && (
                    <Typography.Paragraph>
                      Строки Excel с нераспознанным количеством перечислены ниже. Для них этикетки ещё не созданы.
                      Исправьте количество в Excel или проверьте назначение столбца, затем загрузите файл заново.
                    </Typography.Paragraph>
                  )}
                  <ul style={{ margin: '0 0 10px 0', paddingLeft: 20 }}>
                    {validation.errors.map((error) => (
                      <li key={error}>{error}</li>
                    ))}
                  </ul>

                  {labelsWithErrors.length > 0 && (
                    <div style={{ marginTop: 8, paddingTop: 8, borderTop: '1px dashed #ffccc7' }}>
                      <div style={{ fontWeight: 600, marginBottom: 6, color: '#a8071a' }}>
                        Конкретные этикетки с ошибками (нажмите для мгновенного перехода):
                      </div>
                      <Space wrap size={[6, 6]}>
                        {labelsWithErrors.slice(0, 30).map((l) => {
                          const lErrs = labelIssuesMap.get(l.id)?.errors || []
                          const isCur = selected?.id === l.id
                          return (
                            <Button
                              key={l.id}
                              size="small"
                              danger
                              type={isCur ? 'primary' : 'dashed'}
                              onClick={() => setSelectedId(l.id)}
                              style={{ fontSize: 12, borderRadius: 4 }}
                            >
                              Поз. {l.item_number || '—'} · № {l.fields.door_num || '?'} (стр. {l.source_row}): {lErrs[0] || 'ошибка'}
                            </Button>
                          )
                        })}
                        {labelsWithErrors.length > 30 && (
                          <Tag color="error">...и ещё {labelsWithErrors.length - 30} этикеток</Tag>
                        )}
                      </Space>
                    </div>
                  )}
                </div>
              }
              style={{ marginBottom: 12 }}
            />
          )}
          {validation.warnings.map((warning) => <Alert key={warning} type="warning" showIcon message={warning} style={{ marginBottom: 8 }} />)}
          {parsed.expected_total !== null && parsed.expected_total === labels.length && <Alert type="success" showIcon message={`Итог проверен: ${labels.length} этикеток, как в спецификации.`} style={{ marginBottom: 10 }} />}

          <Card
            size="small"
            title="Сводка по строкам спецификации"
            style={{ marginBottom: 14 }}
            extra={selectedSpecRow !== null ? (
              <Space size={6}>
                <Tag color="blue" style={{ margin: 0 }}>Фильтр: строка {selectedSpecRow}</Tag>
                <Button size="small" onClick={() => setSelectedSpecRow(null)}>Показать все строки</Button>
              </Space>
            ) : (
              <Typography.Text type="secondary">Нажмите на строку, чтобы отфильтровать этикетки</Typography.Text>
            )}
          >
            <Table<SpecRowSummary>
              size="small"
              rowKey="key"
              columns={specSummaryColumns}
              dataSource={specSummary}
              pagination={false}
              scroll={{ x: 900 }}
              rowClassName={(record) => [
                record.errors.length ? 'label-row-error' : '',
                record.source_row === selectedSpecRow ? 'label-row-selected' : '',
              ].filter(Boolean).join(' ')}
              onRow={(record) => ({
                onClick: () => setSelectedSpecRow((current) => current === record.source_row ? null : record.source_row),
                style: { cursor: 'pointer' },
              })}
              locale={{ emptyText: <Empty description="Нет строк спецификации" /> }}
            />
          </Card>

          <Row gutter={[14, 14]} align="top">
            <Col xs={24} xl={15}>
              <Card
                size="small"
                title="Поштучный список этикеток"
                extra={
                  <Space wrap size={8}>
                    <Radio.Group
                      size="small"
                      value={filterMode}
                      onChange={(e) => setFilterMode(e.target.value)}
                    >
                      <Radio.Button value="all">Все ({labels.length})</Radio.Button>
                      <Radio.Button value="errors">
                        <Badge count={labelsWithErrors.length} size="small" offset={[6, -2]}>
                          <span>С ошибками</span>
                        </Badge>
                      </Radio.Button>
                      <Radio.Button value="valid">Без ошибок ({labels.length - labelsWithErrors.length})</Radio.Button>
                    </Radio.Group>
                    {labelsWithErrors.length > 0 && (
                      <Button
                        size="small"
                        danger
                        icon={<SearchOutlined />}
                        onClick={jumpToFirstError}
                      >
                        К ошибке
                      </Button>
                    )}
                    <Tag color={validation.errors.length ? 'red' : 'green'}>
                      {validation.errors.length ? 'Есть ошибки' : 'Можно печатать'}
                    </Tag>
                  </Space>
                }
              >
                <Table<DoorLabel>
                  rowKey="id"
                  size="small"
                  columns={columns}
                  dataSource={filteredLabels}
                  pagination={{ pageSize: 20, showSizeChanger: true, pageSizeOptions: [10, 20, 50, 100], showTotal: (total) => `${total} дверей` }}
                  scroll={{ x: 920, y: 560 }}
                  rowClassName={(record) => {
                    const hasErr = (labelIssuesMap.get(record.id)?.errors.length ?? 0) > 0
                    const isSel = selected?.id === record.id
                    return [
                      hasErr ? 'label-row-error' : '',
                      isSel ? 'label-row-selected' : '',
                    ].filter(Boolean).join(' ')
                  }}
                  rowSelection={{ type: 'radio', selectedRowKeys: selected ? [selected.id] : [], onChange: (keys) => setSelectedId(String(keys[0] ?? '')) }}
                  onRow={(record) => ({ onClick: () => setSelectedId(record.id) })}
                  locale={{ emptyText: <Empty description="Нет этикеток, удовлетворяющих фильтру" /> }}
                />
              </Card>
            </Col>

            <Col xs={24} xl={9}>
              {selected ? (
                <Card size="small" title={`Этикетка · поз. ${selected.item_number || '—'} · № в заказе ${selected.fields.door_num}`}>
                  <Typography.Text type="secondary">Исходная строка {selected.source_row}. Изменения применяются только к выбранной двери.</Typography.Text>
                  {selectedErrors.length > 0 && (
                    <Alert
                      type="error"
                      showIcon
                      style={{ marginTop: 8, marginBottom: 8 }}
                      message={`Ошибки в этой этикетке (${selectedErrors.length}):`}
                      description={
                        <ul style={{ margin: 0, paddingLeft: 18, fontSize: 12 }}>
                          {selectedErrors.map((err, i) => (
                            <li key={i}>{err}</li>
                          ))}
                        </ul>
                      }
                    />
                  )}
                  <Divider style={{ margin: '10px 0' }} />
                  <Row gutter={[10, 8]}>
                    {EDITABLE_FIELDS.map((field) => (
                      <Col key={field.key} span={field.key === 'client_marking' || field.key === 'door_title' || field.key === 'dims_and_side' ? 24 : 12}>
                        <Typography.Text strong style={{ fontSize: 12 }}>{field.label}{field.required ? ' *' : ''}</Typography.Text>
                        <Input
                          value={selected.fields[field.key]}
                          onChange={(event) => updateField(field.key, event.target.value)}
                          status={(() => {
                            if (field.required && !selected.fields[field.key].trim()) return 'error'
                            if (field.key === 'dims_and_side') {
                              const v = selected.fields.dims_and_side || ''
                              const sideOk = selected.no_opening_side === true || /(правая|левая)/i.test(v)
                              if (!/\d[\d ]*\s*[xх×]\s*\d/.test(v) || !sideOk) return 'error'
                            }
                            if (field.key === 'door_num') {
                              const v = selected.fields.door_num?.trim() || ''
                              if (!v || orderProblems.duplicates.has(v.toLowerCase())) return 'error'
                            }
                            return undefined
                          })()}
                          aria-label={field.label}
                        />
                      </Col>
                    ))}
                  </Row>
                  <Row gutter={[10, 8]} style={{ marginTop: 8 }}>
                    <Col span={24}>
                      <Checkbox
                        checked={selected.no_opening_side === true}
                        onChange={(event) => updateLabel(selected.id, (label) => ({
                          ...label,
                          no_opening_side: event.target.checked,
                        }))}
                      >
                        Позиция без стороны открывания
                      </Checkbox>
                      <Typography.Text type="secondary" style={{ display: 'block', fontSize: 12 }}>
                        Отключает требование стороны для этой двери: ошибка и подсветка «нет стороны» не показываются.
                      </Typography.Text>
                    </Col>
                  </Row>
                  {(parsed.groups.find((group) => group.source_row === selected.source_row)?.quantity ?? 0) > 1 && (
                    <Button size="small" style={{ marginTop: 8 }} onClick={applyFieldsToSourceRow}>
                      Применить остальные поля ко всей строке
                    </Button>
                  )}
                  <Divider style={{ margin: '12px 0' }} />
                  <Space wrap style={{ marginBottom: 8 }}>
                    <Typography.Text strong>Размер этикетки:</Typography.Text>
                    <Radio.Group size="small" value={orientation} onChange={(event) => setOrientation(event.target.value)}>
                      <Radio.Button value="horizontal">100×80 мм</Radio.Button>
                      <Radio.Button value="vertical">80×100 мм</Radio.Button>
                    </Radio.Group>
                  </Space>
                  <div style={{ minHeight: 260, padding: 14, background: '#f3f5f7', display: 'grid', placeItems: 'center', borderRadius: 8 }}>
                    {previewUrl ? <img src={previewUrl} alt={`Предпросмотр этикетки для двери ${selected.unit_index}`} style={{ maxWidth: '100%', maxHeight: 300, boxShadow: '0 2px 12px #0002' }} /> : <Spin tip="Обновление предпросмотра..." />}
                  </div>
                </Card>
              ) : <Card><Empty description="Выберите дверь в списке" /></Card>}
            </Col>
          </Row>

          <Card size="small" style={{ marginTop: 14 }}>
            <Row gutter={[12, 12]} align="middle" justify="space-between">
              <Col xs={24} lg={14}>
                <Space wrap>
                  <Badge status={validation.errors.length ? 'error' : 'success'} />
                  <Typography.Text>{validation.errors.length ? 'Печать заблокирована до исправления ошибок.' : 'Проверка пройдена. Просмотрите этикетки перед печатью.'}</Typography.Text>
                </Space>
                {parsed.groups.length > 0 && <Descriptions size="small" column={{ xs: 1, sm: 2 }} style={{ marginTop: 8 }}>
                  <Descriptions.Item label="Диапазоны нарядов">{parsed.groups.map((group) => group.job_range || '—').filter((value, index, array) => array.indexOf(value) === index).join(', ') || '—'}</Descriptions.Item>
                  <Descriptions.Item label="Дверей по строкам">{parsed.groups.reduce((sum, group) => sum + group.quantity, 0)}</Descriptions.Item>
                </Descriptions>}
              </Col>
              <Col xs={24} lg={10}>
                <Space wrap style={{ justifyContent: 'flex-end', width: '100%' }}>
                  <Button
                    type="primary"
                    icon={<SendOutlined />}
                    loading={sendingToAssembly}
                    disabled={!canExport || validation.errors.length > 0}
                    onClick={() => setProductionDetails({
                      launch_date: '', ready_date: '', ship_date: '', starting_shield_num: '',
                      new_order_client: '', selected_order_id: '',
                    })}
                    style={{ background: '#1677ff' }}
                  >
                    Передать в производство
                  </Button>
                  <Button loading={sendingToAssembly} disabled={!canExport || validation.errors.length > 0}
                    onClick={() => void handleSendToAssembly()}>
                    Только комплект этикеток
                  </Button>
                  <Button icon={<DownloadOutlined />} loading={exporting} disabled={!canExport || validation.errors.length > 0} onClick={() => void exportPdf('download')}>
                    Скачать PDF · {labels.length} этикеток
                  </Button>
                  <Button icon={<PrinterOutlined />} loading={exporting} disabled={!canExport || validation.errors.length > 0} onClick={() => void exportPdf('print')}>
                    Открыть для печати
                  </Button>
                </Space>
                {!canExport && <Typography.Text type="danger">Нет разрешения на экспорт документов.</Typography.Text>}
              </Col>
            </Row>
          </Card>
        </>
      )}
              </>
            ),
          },
          {
            key: 'assembly',
            label: (
              <Space size={6}>
                <QrcodeOutlined />
                <span>Терминал сборки (Godex G500)</span>
              </Space>
            ),
            children: (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                {/* Блок 1: Сканер QR-кодов */}
                <Card
                  size="small"
                  style={scannerListenMode ? { borderColor: '#16a34a', background: '#f6ffed' } : undefined}
                  title={
                    <Space>
                      <QrcodeOutlined style={{ color: scannerListenMode ? '#16a34a' : '#1677ff' }} />
                      <span>Вариант 1: Мгновенная печать по сканеру QR-кода</span>
                    </Space>
                  }
                  extra={
                    <Space wrap>
                      <Button
                        size="small"
                        type={scannerListenMode ? 'primary' : 'default'}
                        style={scannerListenMode ? { background: '#16a34a', borderColor: '#16a34a' } : undefined}
                        icon={<ThunderboltOutlined />}
                        onClick={() => void toggleScannerListenMode()}
                      >
                        {scannerListenMode
                          ? (serialConnected ? 'Режим сканирования: ВКЛ (COM)' : 'Режим сканирования: ВКЛ')
                          : 'Режим сканирования'}
                      </Button>
                      <Tag color="blue">Chrome --kiosk-printing → Godex G500</Tag>
                    </Space>
                  }
                >
                  <Row gutter={[16, 12]} align="middle">
                    <Col xs={24} md={14}>
                      <Space.Compact style={{ width: '100%' }}>
                        <Input
                          ref={scanInputRef}
                          size="large"
                          autoFocus
                          placeholder="Отсканируйте QR с листа (например LBL-12-3) и нажмите Enter..."
                          value={scanInput}
                          onChange={(e) => setScanInput(e.target.value)}
                          onPressEnter={() => void handleScanPrint()}
                        />
                        <Button
                          size="large"
                          type="primary"
                          icon={<PrinterOutlined />}
                          loading={scanning}
                          onClick={() => void handleScanPrint()}
                        >
                          Печать
                        </Button>
                        <Button
                          size="large"
                          icon={<CameraOutlined />}
                          onClick={() => setIsCameraScannerOpen(true)}
                        >
                          Камера
                        </Button>
                      </Space.Compact>
                    </Col>
                    <Col xs={24} md={10}>
                      {scannerListenMode && (
                        <Alert
                          style={{ marginBottom: 8 }}
                          type="success"
                          showIcon
                          message="Режим сканирования активен — просто пикайте QR-код сканером, печать пойдёт автоматически (даже если фокус ушёл с поля)"
                        />
                      )}
                      {lastPrintedInfo ? (
                        <Alert
                          type="success"
                          showIcon
                          message={`Отпечатана дверь №${lastPrintedInfo.item?.door_num} (${lastPrintedInfo.item?.scan_code})`}
                          description={`${lastPrintedInfo.item?.fields?.door_title || ''} · ${lastPrintedInfo.item?.fields?.dims_and_side || ''}`}
                        />
                      ) : (
                        <Typography.Text type="secondary">
                          Поставьте курсор в поле слева и пикните QR-код на листе наряда — наклейка 100×80 мм вылетит автоматически.
                        </Typography.Text>
                      )}
                    </Col>
                  </Row>
                  {duplicateWarningItem && (
                    <Alert
                      style={{ marginTop: 12 }}
                      type="warning"
                      showIcon
                      message={`Внимание: этикетка для двери №${duplicateWarningItem.door_num} (${duplicateWarningItem.scan_code}) уже печаталась (${duplicateWarningItem.printed_count} раз)!`}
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
                </Card>

                {/* Блок 2: Активные спецификации и поштучная печать */}
                <Row gutter={[16, 16]}>
                  <Col xs={24} lg={8}>
                    <Card
                      size="small"
                      title="Спецификации на сборке"
                      extra={<Button size="small" icon={<ReloadOutlined />} loading={loadingBatches} onClick={() => void loadAssemblyBatches()} />}
                    >
                      {batches.length === 0 ? (
                        <Empty description="Нет переданных спецификаций" />
                      ) : (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 8, maxHeight: 520, overflowY: 'auto' }}>
                          {batches.map((b) => {
                            const pct = b.total_doors ? Math.round((b.printed_doors / b.total_doors) * 100) : 0
                            const isSel = selectedBatchId === b.id
                            return (
                              <Card
                                key={b.id}
                                size="small"
                                hoverable
                                onClick={() => setSelectedBatchId(b.id)}
                                style={{
                                  borderColor: isSel ? '#1677ff' : '#f0f0f0',
                                  background: isSel ? '#f0f7ff' : '#fff',
                                }}
                              >
                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                                  <Typography.Text strong>Счёт № {b.invoice_num}</Typography.Text>
                                  <Tag color={pct === 100 ? 'green' : 'blue'}>{b.printed_doors} / {b.total_doors}</Tag>
                                </div>
                                <Progress percent={pct} size="small" showInfo={false} />
                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 6 }}>
                                  <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                                    {b.created_at?.slice(0, 16)}
                                  </Typography.Text>
                                  <Space size={4} onClick={(e) => e.stopPropagation()}>
                                    <Tooltip title="Печать QR-листа А4">
                                      <Button
                                        size="small"
                                        type="primary"
                                        ghost
                                        icon={<PrinterOutlined />}
                                        onClick={() => void handlePrintQrSheet(b.id)}
                                      />
                                    </Tooltip>
                                    <Button
                                      size="small"
                                      icon={<QrcodeOutlined />}
                                      onClick={() => void handleDownloadQrSheet(b.id, b.invoice_num)}
                                    >
                                      QR-лист А4
                                    </Button>
                                    <Popconfirm
                                      title="Удалить партию?"
                                      onConfirm={async () => {
                                        try {
                                          await api.delete(`/api/labels/batches/${b.id}`)
                                        } catch (error: any) {
                                          messageApi.error(error?.response?.data?.detail || 'Не удалось удалить комплект')
                                          return
                                        }
                                        if (selectedBatchId === b.id) {
                                          setSelectedBatchId(null)
                                          setSelectedBatchDetail(null)
                                        }
                                        await loadAssemblyBatches()
                                      }}
                                    >
                                      <Button size="small" danger icon={<DeleteOutlined />} />
                                    </Popconfirm>
                                  </Space>
                                </div>
                              </Card>
                            )
                          })}
                        </div>
                      )}
                    </Card>
                  </Col>

                  <Col xs={24} lg={16}>
                    <Card
                      size="small"
                      title={
                        selectedBatchDetail
                          ? `Вариант 2: Поштучная печать — Счёт № ${selectedBatchDetail.invoice_num} (${selectedBatchDetail.printed_doors}/${selectedBatchDetail.total_doors})`
                          : 'Выберите спецификацию слева'
                      }
                      extra={
                        selectedBatchDetail ? (
                          <Space wrap>
                            <Input.Search
                              allowClear
                              placeholder="Поиск по № двери или маркировке..."
                              value={assemblySearch}
                              onChange={(e) => setAssemblySearch(e.target.value)}
                              style={{ width: 240 }}
                            />
                            <Radio.Group
                              size="small"
                              optionType="button"
                              buttonStyle="solid"
                              value={sheetCodeType}
                              onChange={(e) => setSheetCodeType(e.target.value)}
                              options={[
                                { label: 'Штрих-код 1D', value: 'barcode' },
                                { label: 'QR-код', value: 'qr' },
                              ]}
                            />
                            <Button
                              type="primary"
                              icon={<PrinterOutlined />}
                              onClick={() => void handlePrintQrSheet(selectedBatchDetail.id)}
                            >
                              Печать листа (А4)
                            </Button>
                            <Button
                              icon={<QrcodeOutlined />}
                              onClick={() => void handleDownloadQrSheet(selectedBatchDetail.id, selectedBatchDetail.invoice_num)}
                            >
                              Скачать лист (А4)
                            </Button>
                          </Space>
                        ) : null
                      }
                    >
                      {loadingBatchDetail ? (
                        <div style={{ textAlign: 'center', padding: 40 }}><Spin /></div>
                      ) : !selectedBatchDetail ? (
                        <Empty description="Выберите спецификацию слева" />
                      ) : (
                        <Table
                          size="small"
                          rowKey="id"
                          loading={scanning}
                          pagination={{ pageSize: 15, showSizeChanger: true }}
                          dataSource={(selectedBatchDetail.items || []).filter((it: any) => {
                            const q = assemblySearch.trim().toLowerCase()
                            if (!q) return true
                            const doorNum = String(it.door_num || '').trim().toLowerCase()
                            const marking = String(it.fields?.client_marking || '').trim().toLowerCase()
                            if (/^\d+$/.test(q)) {
                              const doorNumStripped = doorNum.replace(/^0+/, '') || '0'
                              const qStripped = q.replace(/^0+/, '') || '0'
                              return doorNum === q || doorNumStripped === qStripped || marking.includes(q)
                            }
                            return doorNum.includes(q) || marking.includes(q)
                          })}
                          columns={[
                            { title: '№', dataIndex: 'door_num', width: 70, render: (v: string) => <Typography.Text strong>{v}</Typography.Text> },
                            {
                              title: 'Дверь / Маркировка',
                              key: 'title',
                              render: (_: any, r: any) => (
                                <div>
                                  <div>{r.fields?.door_title}</div>
                                  {r.fields?.client_marking && <Typography.Text type="secondary" style={{ fontSize: 12 }}>Марк.: {r.fields.client_marking}</Typography.Text>}
                                  {canAssignTransom && r.is_transom && !r.packed_at && (r.assembly_group_ids?.length ?? 0) < 2 && (
                                    <Select<number>
                                      size="small"
                                      aria-label="Дверь для фрамуги"
                                      placeholder="Укажите дверь для фрамуги"
                                      style={{ width: '100%', marginTop: 4 }}
                                      options={selectedBatchDetail.items
                                        .filter((door: any) => !door.is_transom && !door.packed_at)
                                        .map((door: any) => ({ value: door.id, label: `№ ${door.door_num} · ${door.fields?.door_title || ''}` }))}
                                      onChange={async (doorId) => {
                                        const batchId = selectedBatchDetail.id
                                        try {
                                          const { data } = await api.patch(`/api/labels/batches/${batchId}/items/${r.id}/transom-door`, { door_id: doorId })
                                          setSelectedBatchDetail((current: any) => current?.id === batchId ? data.batch : current)
                                          messageApi.success('Фрамуга привязана к двери')
                                        } catch (error: any) {
                                          messageApi.error(error.response?.data?.detail || 'Не удалось привязать фрамугу')
                                        }
                                      }}
                                    />
                                  )}
                                </div>
                              ),
                            },
                            {
                              title: 'Размеры / Откр.',
                              key: 'dims',
                              width: 155,
                              render: (_: any, r: any) => r.fields?.dims_and_side,
                            },
                            {
                              title: 'QR-код',
                              dataIndex: 'scan_code',
                              width: 115,
                              render: (c: string) => <Tag>{c}</Tag>,
                            },
                            {
                              title: 'Статус',
                              dataIndex: 'printed_count',
                              width: 115,
                              render: (cnt: number) => cnt > 0
                                ? <Tag color="green">Отпечатано ({cnt})</Tag>
                                : <Tag color="default">Ожидает</Tag>,
                            },
                            {
                              title: 'Действие',
                              key: 'act',
                              width: 120,
                              render: (_: any, r: any) => (
                                <Button
                                  size="small"
                                  type={r.printed_count > 0 ? 'default' : 'primary'}
                                  icon={<PrinterOutlined />}
                                  onClick={() => void handleSingleItemPrint(r.id, true)}
                                >
                                  {r.printed_count > 0 ? 'Дубликат' : 'Печать 1 шт'}
                                </Button>
                              ),
                            },
                          ]}
                        />
                      )}
                    </Card>
                  </Col>
                </Row>
              </div>
            ),
          },
        ]}
      />
      <QrCameraScannerModal
        open={isCameraScannerOpen}
        onClose={() => setIsCameraScannerOpen(false)}
        onDetected={(code) => {
          setScanInput(code)
          void handleScanPrint(code)
        }}
      />
    </div>
  )
}
