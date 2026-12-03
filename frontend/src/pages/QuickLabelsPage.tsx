import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Alert,
  Badge,
  Button,
  Card,
  Col,
  Descriptions,
  Divider,
  Empty,
  Input,
  Radio,
  Row,
  Select,
  Space,
  Spin,
  Statistic,
  Table,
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
  CheckCircleOutlined,
  DownloadOutlined,
  FileExcelOutlined,
  InfoCircleOutlined,
  PrinterOutlined,
  ReloadOutlined,
  SettingOutlined,
  ThunderboltOutlined,
  UndoOutlined,
  UploadOutlined,
  SearchOutlined,
} from '@ant-design/icons'
import { api } from '../api'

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

function getOrderNumberProblems(labels: DoorLabel[]) {
  const seen = new Map<string, string>()
  const duplicates = new Set<string>()
  const missing: string[] = []
  labels.forEach((label) => {
    const orderNumber = label.fields.door_num.trim()
    if (!orderNumber) missing.push(label.id)
    if (orderNumber) {
      if (seen.has(orderNumber)) duplicates.add(orderNumber)
      else seen.set(orderNumber, label.id)
    }
  })
  return { duplicates, missing }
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
  const [filterMode, setFilterMode] = useState<'all' | 'errors' | 'valid'>('all')
  const [messageApi, messageContext] = message.useMessage()

  const canExport = (() => {
    try {
      const user = JSON.parse(localStorage.getItem('calc_dev_user') || '{}')
      return !!user?.platform_admin || !!user?.companies?.find((company: { code: string }) => company.code === 'fire_doors')?.permissions?.['documents.export']
    } catch {
      return false
    }
  })()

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
          ? { ...label, fields: { ...selected.fields, door_num: label.fields.door_num, order_num: current.invoice_num } }
          : label),
      } : current),
    })
  }

  const orderProblems = useMemo(() => {
    if (!parsed) return { duplicates: new Set<string>(), missing: [] as string[] }
    return getOrderNumberProblems(parsed.labels)
  }, [parsed])

  const isNoSideProduct = useCallback((label: DoorLabel) => (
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
        errors.push('Не указан порядковый номер двери в заказе')
      } else if (orderProblems.duplicates.has(doorNum)) {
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
    if (orderProblems.missing.length) errors.push(`${orderProblems.missing.length} дверям нужно указать порядковый номер в заказе.`)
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
    if (filterMode === 'errors') {
      return parsed.labels.filter((l) => (labelIssuesMap.get(l.id)?.errors.length ?? 0) > 0)
    }
    if (filterMode === 'valid') {
      return parsed.labels.filter((l) => (labelIssuesMap.get(l.id)?.errors.length ?? 0) === 0)
    }
    return parsed.labels
  }, [parsed, filterMode, labelIssuesMap])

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

  const exportPdf = async (mode: 'download' | 'print') => {
    if (!parsed || validation.errors.length || !canExport) return
    const printWindow = mode === 'print' ? window.open('about:blank', '_blank') : null
    if (mode === 'print' && !printWindow) {
      messageApi.error('Разрешите всплывающие окна, чтобы открыть PDF для печати')
      return
    }
    setExporting(true)
    try {
      const { data } = await api.post('/api/labels/specification/pdf', {
        labels: parsed.labels.map(({ fields }) => ({ fields: printableFields({ ...fields, order_num: parsed.invoice_num }) })),
        orientation,
      }, { responseType: 'blob' })
      const url = URL.createObjectURL(new Blob([data], { type: 'application/pdf' }))
      if (mode === 'print' && printWindow) printWindow.location.href = url
      else {
        const link = document.createElement('a')
        link.href = url
        link.download = `Этикетки_счёт_${parsed.invoice_num || 'без-номера'}_${labels.length}шт.pdf`
        link.click()
      }
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
      messageApi.success(`Подготовлено этикеток: ${labels.length}`)
    } catch (error: any) {
      printWindow?.close()
      const detail = error?.response?.data?.detail
      messageApi.error(typeof detail === 'string' ? detail : 'Не удалось сформировать PDF')
    } finally {
      setExporting(false)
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
        const isDup = val && orderProblems.duplicates.has(val)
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
      render: (val) => {
        const str = String(val || '').trim()
        const missingSide = !str || !/(правая|левая)/i.test(str)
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
      <Space align="start" size={12} style={{ marginBottom: 8 }}>
        <FileExcelOutlined style={{ fontSize: 26, color: '#278451', marginTop: 3 }} />
        <div>
          <Typography.Title level={2} style={{ margin: 0 }}>Быстрые этикетки из спецификации</Typography.Title>
          <Typography.Text type="secondary">Одна этикетка на дверь. Полное наименование печатается вместе с маркировкой; порядковый номер двери в заказе можно отредактировать.</Typography.Text>
        </div>
      </Space>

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
                  Обнаружены ошибки перед печатью ({validation.errors.length} общих замечаний, {labelsWithErrors.length} проблемных этикеток)
                </div>
              }
              description={
                <div style={{ marginTop: 6 }}>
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
                              if (!/\d[\d ]*\s*[xх×]\s*\d/.test(v) || !/(правая|левая)/i.test(v)) return 'error'
                            }
                            if (field.key === 'door_num') {
                              const v = selected.fields.door_num?.trim() || ''
                              if (!v || orderProblems.duplicates.has(v)) return 'error'
                            }
                            return undefined
                          })()}
                          aria-label={field.label}
                        />
                      </Col>
                    ))}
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
                  <Button icon={<DownloadOutlined />} loading={exporting} disabled={!canExport || validation.errors.length > 0} onClick={() => void exportPdf('download')}>
                    Скачать PDF · {labels.length} этикеток
                  </Button>
                  <Button type="primary" icon={<PrinterOutlined />} loading={exporting} disabled={!canExport || validation.errors.length > 0} onClick={() => void exportPdf('print')}>
                    Открыть для печати
                  </Button>
                </Space>
                {!canExport && <Typography.Text type="danger">Нет разрешения на экспорт документов.</Typography.Text>}
              </Col>
            </Row>
          </Card>
        </>
      )}
    </div>
  )
}
