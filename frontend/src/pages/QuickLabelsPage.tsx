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
  Space,
  Spin,
  Statistic,
  Table,
  Tag,
  Typography,
  Upload,
  message,
  Modal,
} from 'antd'
import type { ColumnsType } from 'antd/es/table'
import type { RcFile } from 'antd/es/upload'
import {
  DownloadOutlined,
  FileExcelOutlined,
  PrinterOutlined,
  ReloadOutlined,
  UploadOutlined,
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
  const [parsed, setParsed] = useState<ParsedSpecification | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [orientation, setOrientation] = useState<'horizontal' | 'vertical'>('horizontal')
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [messageApi, messageContext] = message.useMessage()
  const canExport = (() => {
    try {
      const user = JSON.parse(localStorage.getItem('calc_dev_user') || '{}')
      return !!user?.companies?.find((company: { code: string }) => company.code === 'fire_doors')?.permissions?.['documents.export']
    } catch {
      return false
    }
  })()

  const labels = parsed?.labels ?? []
  const selected = labels.find((label) => label.id === selectedId) ?? labels[0] ?? null

  const parseFile = useCallback(async (file: RcFile) => {
    setBusy(true)
    setParsed(null)
    setPreviewUrl(null)
    try {
      const body = new FormData()
      body.append('file', file)
      const { data } = await api.post<ParsedSpecification>('/api/labels/specification/parse', body)
      setParsed(data)
      setSelectedId(data.labels[0]?.id ?? null)
      messageApi.success(`Распознано ${data.labels.length} этикеток из ${data.groups.length} строк спецификации`)
    } catch (error: any) {
      const detail = error?.response?.data?.detail
      messageApi.error(typeof detail === 'string' ? detail : 'Не удалось разобрать спецификацию')
    } finally {
      setBusy(false)
    }
  }, [messageApi])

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

  const validation = useMemo(() => {
    if (!parsed) return { errors: [] as string[], warnings: [] as string[] }
    const errors: string[] = []
    const warnings: string[] = []
    const { duplicates, missing } = getOrderNumberProblems(parsed.labels)
    if (missing.length) errors.push(`${missing.length} дверям нужно указать порядковый номер в заказе.`)
    if (duplicates.size) errors.push(`Повторяются порядковые номера в заказе: ${[...duplicates].join(', ')}.`)
    if (!parsed.invoice_num.trim()) errors.push('Укажите общий номер счёта / заявки из ячейки B2 или отредактируйте его в поле «Счёт».')
    const missingFields = new Set<string>()
    parsed.labels.forEach((label) => {
      EDITABLE_FIELDS.filter((field) => field.required).forEach((field) => {
        if (!label.fields[field.key].trim()) missingFields.add(field.label)
      })
      const dimensions = label.fields.dims_and_side
      if (dimensions && !/\d[\d ]*\s*[xх×]\s*\d/.test(dimensions)) missingFields.add('Размер двери')
      if (dimensions && !/(правая|левая)/i.test(dimensions)) missingFields.add('Сторона открывания')
    })
    if (missingFields.size) errors.push(`Заполните обязательные поля: ${[...missingFields].join(', ')}.`)
    parsed.issues.filter((issue) => ['quantity', 'total'].includes(issue.kind)).forEach((issue) => errors.push(issue.message))
    if (parsed.expected_total !== null && parsed.expected_total !== parsed.labels.length) {
      errors.push(`В спецификации заявлено ${parsed.expected_total} дверей, сформировано ${parsed.labels.length} этикеток.`)
    }
    return { errors: [...new Set(errors)], warnings: [...new Set(warnings)] }
  }, [parsed])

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
    { title: 'Поз.', dataIndex: 'item_number', width: 70, render: (value) => value || '—' },
    { title: 'Дверь', dataIndex: 'unit_index', width: 75, render: (_, label) => `${label.unit_index} / ${parsed?.groups.find((group) => group.source_row === label.source_row)?.quantity ?? '?'}` },
    { title: '№ в заказе', dataIndex: ['fields', 'door_num'], width: 100 },
    { title: 'Наименование', width: 280, ellipsis: true, render: (_, label) => [label.fields.door_title, label.fields.client_marking].filter(Boolean).join(' ') },
    { title: 'Размер / сторона', dataIndex: ['fields', 'dims_and_side'], ellipsis: true },
    { title: 'Цвет', dataIndex: ['fields', 'color'], width: 130, ellipsis: true },
    { title: 'Строка', dataIndex: 'source_row', width: 72 },
  ]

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
            beforeUpload={(file) => { void parseFile(file); return false }}
            disabled={busy}
            aria-label="Загрузить Excel-спецификацию"
          >
            {busy ? <Spin size="large" /> : <UploadOutlined style={{ color: '#278451', fontSize: 34 }} />}
            <p className="ant-upload-text">Перетащите спецификацию сюда или выберите файл</p>
            <p className="ant-upload-hint">Поддерживается XLSX до 15 МБ. Файл используется только для разбора и не сохраняется.</p>
          </Upload.Dragger>
        </Card>
      )}

      {parsed && (
        <>
          <Card size="small" style={{ marginTop: 18, marginBottom: 14 }}>
            <Row gutter={[18, 12]} align="middle">
              <Col xs={24} md={7}><Typography.Text strong><FileExcelOutlined /> {parsed.filename}</Typography.Text><br /><Typography.Text type="secondary">Лист «{parsed.spec_sheet}»{parsed.auxiliary_sheet ? ` · данные нарядов из «${parsed.auxiliary_sheet}»` : ''}</Typography.Text></Col>
              <Col xs={12} md={4}><Statistic title="Дверей / этикеток" value={labels.length} /></Col>
              <Col xs={12} md={4}><Statistic title="Строк спецификации" value={parsed.groups.length} /></Col>
              <Col xs={24} md={5}>
                <Typography.Text strong>Общий счёт / заявка</Typography.Text>
                <Input value={parsed.invoice_num} onChange={(event) => updateOrderNumberForAll(event.target.value)} aria-label="Номер счёта для всех этикеток" />
              </Col>
              <Col xs={24} md={4}>
                <Button icon={<ReloadOutlined />} onClick={() => { setParsed(null); setSelectedId(null); setPreviewUrl(null) }}>Загрузить другой</Button>
              </Col>
            </Row>
          </Card>

          {validation.errors.length > 0 && <Alert type="error" showIcon message="Нужно исправить перед печатью" description={<ul style={{ margin: 0, paddingLeft: 20 }}>{validation.errors.map((error) => <li key={error}>{error}</li>)}</ul>} style={{ marginBottom: 10 }} />}
          {validation.warnings.map((warning) => <Alert key={warning} type="warning" showIcon message={warning} style={{ marginBottom: 8 }} />)}
          {parsed.expected_total !== null && parsed.expected_total === labels.length && <Alert type="success" showIcon message={`Итог проверен: ${labels.length} этикеток, как в спецификации.`} style={{ marginBottom: 10 }} />}

          <Row gutter={[14, 14]} align="top">
            <Col xs={24} xl={15}>
              <Card size="small" title="Поштучный список этикеток" extra={<Tag color={validation.errors.length ? 'red' : 'green'}>{validation.errors.length ? 'Есть ошибки' : 'Можно печатать'}</Tag>}>
                <Table<DoorLabel>
                  rowKey="id"
                  size="small"
                  columns={columns}
                  dataSource={labels}
                  pagination={{ pageSize: 20, showSizeChanger: true, pageSizeOptions: [10, 20, 50, 100], showTotal: (total) => `${total} дверей` }}
                  scroll={{ x: 900, y: 560 }}
                  rowSelection={{ type: 'radio', selectedRowKeys: selected ? [selected.id] : [], onChange: (keys) => setSelectedId(String(keys[0] ?? '')) }}
                  onRow={(record) => ({ onClick: () => setSelectedId(record.id) })}
                  locale={{ emptyText: <Empty description="После разбора здесь появятся двери" /> }}
                />
              </Card>
            </Col>

            <Col xs={24} xl={9}>
              {selected ? (
                <Card size="small" title={`Этикетка · поз. ${selected.item_number || '—'} · № в заказе ${selected.fields.door_num}`}>
                  <Typography.Text type="secondary">Исходная строка {selected.source_row}. Изменения применяются только к выбранной двери.</Typography.Text>
                  <Divider style={{ margin: '10px 0' }} />
                  <Row gutter={[10, 8]}>
                    {EDITABLE_FIELDS.map((field) => (
                      <Col key={field.key} span={field.key === 'client_marking' || field.key === 'door_title' || field.key === 'dims_and_side' ? 24 : 12}>
                        <Typography.Text strong style={{ fontSize: 12 }}>{field.label}{field.required ? ' *' : ''}</Typography.Text>
                        <Input
                          value={selected.fields[field.key]}
                          onChange={(event) => updateField(field.key, event.target.value)}
                          status={field.required && !selected.fields[field.key].trim() ? 'error' : undefined}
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
