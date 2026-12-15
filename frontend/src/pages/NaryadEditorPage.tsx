import { useEffect, useMemo, useState } from 'react'
import {
  Alert, Button, Card, Col, Descriptions, Divider, Empty, Input, Row, Segmented, Select, Space,
  Statistic, Switch, Table, Tag, Typography, message, Spin
} from 'antd'
import type { ColumnsType } from 'antd/es/table'
import {
  CheckCircleOutlined, InfoCircleOutlined, ReloadOutlined,
  SearchOutlined, UnorderedListOutlined, TableOutlined, CloseCircleOutlined,
  FileExcelOutlined, BookOutlined, DownloadOutlined, CloseOutlined,
  LinkOutlined, AimOutlined, DisconnectOutlined
} from '@ant-design/icons'
import NaryadGrid from '../components/NaryadGrid'
import GlazingPositionDialog, { getGlazingPositionPanes, hasGlazing, type GlassPositionSettings } from '../components/GlazingPositionDialog'
import {
  api, getBindings, getFields, getLabels, getPreview, getVariables, setBinding, setLabel,
  getKpPreview, getKpColumns, getPasportPreview,
  type Binding, type GridImage, type PrintableField, type VariableEntry, type KpColumnSpec,
  type PasportResponse,
} from '../api'

function colLetter(col0: number): string {
  return String.fromCharCode(65 + col0) // A..Z
}

function cellRef(row0: number, col0: number): string {
  return `${colLetter(col0)}${row0 + 1}`
}

const PANEL_WIDTH = 460

const ADMIN_CELLS: Record<string, { title: string; desc: string }> = {
  C3: {
    title: 'Дата отгрузки',
    desc: 'Служебное поле заказа — плановая дата отгрузки партии дверей. Заполняется диспетчером в карточке наряда.',
  },
  D3: {
    title: 'Номер счёта / договора',
    desc: 'Служебное поле заказа — номер счёта из CRM/1С или номер договора с клиентом.',
  },
  F3: {
    title: '№ двери / общий тираж',
    desc: 'Служебное поле заказа — порядковый номер двери в партии и общее количество (напр. 1/5).',
  },
  H3: {
    title: 'Кол-во позиции КП',
    desc: 'Служебное поле заказа — количество дверей в текущей позиции спецификации.',
  },
  C62: {
    title: 'Шильда № (заводской номер)',
    desc: 'Служебное поле заказа — уникальный номер металлического шильда двери. Назначается при запуске в производство.',
  },
  B65: {
    title: 'Заголовок примечания',
    desc: 'Служебный заголовок раздела примечаний наряда.',
  },
  B66: {
    title: 'Примечание к наряду',
    desc: 'Служебное поле заказа — произвольный комментарий менеджера или диспетчера производства.',
  },
}

export default function NaryadEditorPage() {
  const currentUser = (() => {
    try { return JSON.parse(localStorage.getItem('calc_dev_user') || '{}') }
    catch { return {} }
  })()
  const firePermissions = currentUser.companies?.find((company: any) => company.code === 'fire_doors')?.permissions || {}
  const canEditSettings = !!currentUser.platform_admin || !!firePermissions['settings.edit']
  const canExportDocuments = !!currentUser.platform_admin || !!firePermissions['documents.export']
  const [selectedDoc, setSelectedDoc] = useState<'naryad' | 'kp' | 'pasport'>(() => {
    const q = new URLSearchParams(window.location.search).get('doc')
    if (q === 'kp' || q === 'pasport') return q
    return 'naryad'
  })
  const [activeTab, setActiveTab] = useState<'grid' | 'variables'>('grid')

  // Параметры двери из калькулятора (если пришли из мастера расчета)
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [activeDoorParams, setActiveDoorParams] = useState<Record<string, any> | null>(() => {
    try {
      const saved = localStorage.getItem('calc_active_door_params')
      return saved ? JSON.parse(saved) : null
    } catch {
      return null
    }
  })
  const [glazingDialogOpen, setGlazingDialogOpen] = useState(false)

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [grid, setGrid] = useState<Record<string, any> | null>(null)
  const [images, setImages] = useState<GridImage[]>([])
  const [variables, setVariables] = useState<VariableEntry[]>([])
  const [fields, setFields] = useState<PrintableField[]>([])
  const [bindings, setBindings] = useState<Binding[]>([])
  const [labels, setLabels] = useState<Record<string, string>>({})
  const [kpColumns, setKpColumns] = useState<KpColumnSpec[]>([])
  const [pasportData, setPasportData] = useState<PasportResponse | null>(null)
  const [downloadingDocx, setDownloadingDocx] = useState(false)

  const [selected, setSelected] = useState<{ ref: string; row0: number; col0: number } | null>(null)
  const [labelDraft, setLabelDraft] = useState('')
  const [customVarDraft, setCustomVarDraft] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  // Интерактивная привязка переменных и вкладки боковой панели
  const [pendingVarToBind, setPendingVarToBind] = useState<VariableEntry | null>(null)
  const [sideTab, setSideTab] = useState<'unbound' | 'cell' | 'schemes'>('unbound')
  const [showOnlyUnbound, setShowOnlyUnbound] = useState(true)

  // Фильтры для вкладки "Список переменных"
  const [searchQuery, setSearchQuery] = useState('')
  const [selectedGroup, setSelectedGroup] = useState<string>('all')
  const [statusFilter, setStatusFilter] = useState<'all' | 'bound' | 'unbound'>('all')

  const refresh = async () => {
    setLoading(true)
    try {
      const [vars, kpCols] = await Promise.all([
        getVariables(),
        getKpColumns(),
      ])
      setVariables(vars)
      setKpColumns(kpCols)

      if (selectedDoc === 'naryad') {
        if (activeDoorParams && hasGlazing(activeDoorParams) && getGlazingPositionPanes(activeDoorParams).some((pane) => !activeDoorParams[pane.key === 'glass' ? 'glass_position_mode' : 'glass2_position_mode'])) {
          setGlazingDialogOpen(true)
          setGrid(null)
          setImages([])
          return
        }
        const [f, b, l, p] = await Promise.all([
          getFields(), getBindings(), getLabels(), getPreview(activeDoorParams || undefined),
        ])
        setFields(f.fields)
        setBindings(b)
        setLabels(l)
        setGrid(p.grid)
        setImages(p.images)
      } else if (selectedDoc === 'kp') {
        const kpP = await getKpPreview(activeDoorParams || undefined)
        setGrid(kpP.grid)
        setImages(kpP.images || [])
      } else if (selectedDoc === 'pasport') {
        const pasport = await getPasportPreview(activeDoorParams || undefined)
        setPasportData(pasport)
      }
    } catch (e) {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const err = e as any
      console.error('Ошибка загрузки данных редактора документов:', err)
      const detail = err?.response
        ? `HTTP ${err.response.status}: ${JSON.stringify(err.response.data)}`
        : err?.message || String(err)
      message.error(`Не удалось загрузить данные: ${detail}`, 8)
    } finally {
      setLoading(false)
    }
  }

  const [downloadingNaryad, setDownloadingNaryad] = useState(false)
  const [downloadingKp, setDownloadingKp] = useState(false)

  const handleDownloadNaryadExcel = async () => {
    if (!canExportDocuments) return
    if (activeDoorParams && hasGlazing(activeDoorParams) && getGlazingPositionPanes(activeDoorParams).some((pane) => !activeDoorParams[pane.key === 'glass' ? 'glass_position_mode' : 'glass2_position_mode'])) {
      setGlazingDialogOpen(true)
      return
    }
    setDownloadingNaryad(true)
    try {
      const response = await api.post('/api/naryad/download', {
        params: activeDoorParams || undefined,
      }, { responseType: 'blob' })
      const blob = new Blob([response.data], {
        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      })
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = `Наряд_${activeDoorParams?.width || 900}x${activeDoorParams?.height || 2100}.xlsx`
      link.click()
      URL.revokeObjectURL(link.href)
      message.success('Наряд Excel с эскизом сформирован и скачан!')
    } catch (e: any) {
      message.error(`Ошибка скачивания наряда: ${e?.message || e}`)
    } finally {
      setDownloadingNaryad(false)
    }
  }

  const saveGlazingPositions = (settingsById: Record<string, GlassPositionSettings>) => {
    const next = { ...(activeDoorParams || {}), ...(settingsById.current || {}) }
    setActiveDoorParams(next)
    localStorage.setItem('calc_active_door_params', JSON.stringify(next))
    setGlazingDialogOpen(false)
  }

  const handleDownloadKpExcel = async () => {
    if (!canExportDocuments) return
    setDownloadingKp(true)
    try {
      const response = await api.post('/api/kp/download', {
        params: activeDoorParams || undefined,
      }, { responseType: 'blob' })
      const blob = new Blob([response.data], {
        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      })
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = `КП_${activeDoorParams?.width || 900}x${activeDoorParams?.height || 2100}.xlsx`
      link.click()
      URL.revokeObjectURL(link.href)
      message.success('КП Excel успешно сформировано и скачано!')
    } catch (e: any) {
      message.error(`Ошибка скачивания КП: ${e?.message || e}`)
    } finally {
      setDownloadingKp(false)
    }
  }

  const handleDownloadDocx = async () => {
    if (!canExportDocuments) return
    setDownloadingDocx(true)
    try {
      const response = await api.post('/api/pasport/download', {
        params: activeDoorParams || undefined,
        factory_number: '0001',
      }, { responseType: 'blob' })
      const blob = new Blob([response.data], {
        type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      })
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = `Паспорт_${pasportData?.designation_base || 'ДПМ'}.docx`
      link.click()
      URL.revokeObjectURL(link.href)
      message.success('Паспорт Word успешно сформирован и скачан!')
    } catch (e: any) {
      message.error(`Ошибка скачивания: ${e.message}`)
    } finally {
      setDownloadingDocx(false)
    }
  }

  const clearActiveDoorParams = () => {
    localStorage.removeItem('calc_active_door_params')
    setActiveDoorParams(null)
    message.info('Параметры двери сброшены на стандартный образец')
  }

  useEffect(() => {
    refresh()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedDoc, activeDoorParams])

  const selectedField = useMemo(() => {
    if (!selected || selectedDoc !== 'naryad') return null
    return fields.find((f) => f.value_cell === selected.ref || f.label_cell === selected.ref) ?? null
  }, [selected, fields, selectedDoc])

  const selectedKpCol = useMemo(() => {
    if (!selected || selectedDoc !== 'kp') return null
    const letter = colLetter(selected.col0)
    return kpColumns.find((c) => c.col === letter) ?? null
  }, [selected, kpColumns, selectedDoc])

  const currentBindingFor = (ref: string) => bindings.find((b) => b.cell_ref === ref)?.variable_key ?? null
  const currentLabelFor = (ref: string, defaultLabel: string) => labels[ref] ?? defaultLabel

  // Синхронизируем черновики при выборе новой ячейки
  useEffect(() => {
    if (!selected) {
      setLabelDraft('')
      setCustomVarDraft(null)
      return
    }
    if (selectedField?.label_cell === selected.ref) {
      setLabelDraft(currentLabelFor(selectedField.label_cell, selectedField.default_label))
    } else {
      setLabelDraft('')
    }
    const bound = currentBindingFor(selected.ref)
    setCustomVarDraft(bound ?? selectedField?.variable_key ?? null)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected, selectedField, bindings])

  const onCellSelected = async (row0: number, col0: number) => {
    const ref = cellRef(row0, col0)
    setSelected({ ref, row0, col0 })

    if (pendingVarToBind && canEditSettings) {
      try {
        await setBinding(ref, pendingVarToBind.key)
        message.success(`Переменная «${pendingVarToBind.label}» успешно привязана к ячейке ${ref}!`)
        setPendingVarToBind(null)
        refresh()
      } catch (err: any) {
        message.error(`Ошибка привязки: ${err?.message || err}`)
      }
    }
  }

  const handleQuickBind = async (variable: VariableEntry, targetCellRef?: string) => {
    if (!canEditSettings) return
    const targetRef = targetCellRef || selected?.ref
    if (!targetRef) {
      setPendingVarToBind(variable)
      message.info(`🎯 Кликните по нужной ячейке в таблице слева, чтобы привязать «${variable.label}»`, 6)
      return
    }
    try {
      await setBinding(targetRef, variable.key)
      message.success(`Переменная «${variable.label}» успешно привязана к ячейке ${targetRef}!`)
      setPendingVarToBind(null)
      refresh()
    } catch (err: any) {
      message.error(`Ошибка привязки: ${err?.message || err}`)
    }
  }

  const handleUnbind = async (cell_ref: string, var_label?: string) => {
    if (!canEditSettings) return
    try {
      await setBinding(cell_ref, null)
      message.success(var_label ? `Переменная «${var_label}» отвязана от ячейки ${cell_ref}` : `Привязка для ячейки ${cell_ref} сброшена`)
      refresh()
    } catch (err: any) {
      message.error(`Ошибка отвязки: ${err?.message || err}`)
    }
  }

  const handleSaveVariable = async (targetCell: string, variableKey: string | null) => {
    if (!canEditSettings) return
    await setBinding(targetCell, variableKey)
    if (variableKey) {
      message.success(`Ячейка ${targetCell} привязана к ${variableKey}`)
    } else {
      message.info(`Привязка для ячейки ${targetCell} сброшена`)
    }
    refresh()
  }

  const handleSaveLabel = async () => {
    if (!canEditSettings || !selectedField?.label_cell) return
    await setLabel(selectedField.label_cell, labelDraft)
    message.success('Название сохранено')
    refresh()
  }

  const varOptions = useMemo(() => {
    return variables.map((v) => ({
      value: v.key,
      label: `${v.label} [${v.key}] (${v.group})`,
      key: v.key,
      group: v.group,
    }))
  }, [variables])

  const groupsList = useMemo(() => {
    const set = new Set<string>()
    variables.forEach((v) => { if (v.group) set.add(v.group) })
    return Array.from(set).sort()
  }, [variables])

  // Статистика переменных
  const totalVars = variables.length
  const boundVars = variables.filter((v) => v.bound_cells && v.bound_cells.length > 0).length
  const unboundVars = totalVars - boundVars

  // Фильтрованный список для таблицы переменных
  const filteredVariables = useMemo(() => {
    return variables.filter((v) => {
      if (selectedGroup !== 'all' && v.group !== selectedGroup) return false
      const isBound = v.bound_cells && v.bound_cells.length > 0
      if (statusFilter === 'bound' && !isBound) return false
      if (statusFilter === 'unbound' && isBound) return false
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase().trim()
        const matchKey = v.key.toLowerCase().includes(q)
        const matchLabel = v.label.toLowerCase().includes(q)
        const matchGroup = v.group.toLowerCase().includes(q)
        const matchCells = v.bound_cells?.some((c) => c.toLowerCase().includes(q))
        if (!matchKey && !matchLabel && !matchGroup && !matchCells) return false
      }
      return true
    })
  }, [variables, selectedGroup, statusFilter, searchQuery])

  const sideVariablesList = useMemo(() => {
    return variables.filter((v) => {
      const isBound = v.bound_cells && v.bound_cells.length > 0
      if (showOnlyUnbound && isBound) return false
      if (selectedGroup !== 'all' && v.group !== selectedGroup) return false
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase().trim()
        const matchKey = v.key.toLowerCase().includes(q)
        const matchLabel = v.label.toLowerCase().includes(q)
        const matchGroup = v.group.toLowerCase().includes(q)
        if (!matchKey && !matchLabel && !matchGroup) return false
      }
      return true
    })
  }, [variables, showOnlyUnbound, selectedGroup, searchQuery])

  const columns: ColumnsType<VariableEntry> = [
    {
      title: 'Название переменной',
      dataIndex: 'label',
      key: 'label',
      render: (text: string, record) => (
        <div>
          <Typography.Text strong>{text}</Typography.Text>
          <div style={{ color: '#888', fontSize: '12px' }}>{record.key}</div>
        </div>
      ),
    },
    {
      title: 'Раздел калькулятора',
      dataIndex: 'group',
      key: 'group',
      width: 170,
      render: (group: string) => <Tag color="blue">{group}</Tag>,
    },
    {
      title: 'Где используется в наряде',
      dataIndex: 'bound_cells',
      key: 'bound_cells',
      width: 260,
      render: (cells: string[]) => {
        if (!cells || cells.length === 0) {
          return <Tag color="default">Не используется в наряде</Tag>
        }
        return (
          <Space orientation="horizontal" size={[4, 4]} wrap>
            {cells.map((cell) => (
              <Tag
                color="cyan"
                key={cell}
                style={{ fontWeight: 600, cursor: 'pointer' }}
                title="Нажмите, чтобы перейти к этой ячейке в макете"
                onClick={() => {
                  setActiveTab('grid')
                  setSideTab('cell')
                  const match = cell.match(/^([A-Z]+)(\d+)$/)
                  if (match) {
                    const col0 = match[1].charCodeAt(0) - 65
                    const row0 = parseInt(match[2], 10) - 1
                    setSelected({ ref: cell, row0, col0 })
                  }
                }}
              >
                {cell} ↗
              </Tag>
            ))}
          </Space>
        )
      },
    },
    {
      title: 'Действие',
      key: 'action',
      width: 180,
      render: (_: any, record: VariableEntry) => {
        if (!canEditSettings) return <Tag>Только просмотр</Tag>
        const isBound = record.bound_cells && record.bound_cells.length > 0
        if (!isBound) {
          return (
            <Button
              size="small"
              type="primary"
              ghost
              icon={<AimOutlined />}
              onClick={() => {
                setPendingVarToBind(record)
                setActiveTab('grid')
                setSideTab('unbound')
                message.info(`🎯 Перешли в макет. Кликните по нужной ячейке таблицы, чтобы привязать «${record.label}»`, 6)
              }}
            >
              Привязать к ячейке
            </Button>
          )
        }
        return (
          <Button
            size="small"
            danger
            type="text"
            icon={<DisconnectOutlined />}
            onClick={() => {
              record.bound_cells.forEach((cell) => handleUnbind(cell, record.label))
            }}
          >
            Отвязать
          </Button>
        )
      },
    },
  ]

  const adminCellInfo = selected && selectedDoc === 'naryad' ? ADMIN_CELLS[selected.ref] : null
  const currentBoundKey = selected && selectedDoc === 'naryad' ? currentBindingFor(selected.ref) : null

  return (
    <div className="naryad-editor-page" style={{ height: '100vh', display: 'flex', flexDirection: 'column' }}>
      {(!canEditSettings || !canExportDocuments) && (
        <Alert
          banner
          type="info"
          message={canEditSettings
            ? 'Редактирование шаблонов доступно. Экспорт документов требует права «Экспорт документов».'
            : 'Режим просмотра шаблонов. Для изменения привязок и подписей запросите право «Настройки: редактирование».'}
        />
      )}
      {/* Шапка страницы */}
      {activeDoorParams && (
        <div style={{
          background: '#e6f7ff', borderBottom: '1px solid #91d5ff', padding: '6px 20px',
          display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexShrink: 0,
        }}>
          <Space size={10}>
            <Tag color="blue">Дверь из калькулятора</Tag>
            <Typography.Text strong style={{ fontSize: 13 }}>
              {activeDoorParams.width}×{activeDoorParams.height} мм | {activeDoorParams.pp_class || 'EI60'} | RAL {activeDoorParams.color_ral || '7035'} | Замок: {activeDoorParams.lock || 'Стандарт'}
            </Typography.Text>
          </Space>
          <Button size="small" type="link" icon={<CloseOutlined />} onClick={clearActiveDoorParams}>
            Сбросить на стандартный образец
          </Button>
        </div>
      )}

      <div className="naryad-toolbar" style={{
        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
        padding: '10px 20px', borderBottom: '1px solid #eee', flexShrink: 0,
      }}>
        <Space className="naryad-toolbar-main" size={16} align="center">
          <Select
            value={selectedDoc}
            onChange={(val) => {
              setSelectedDoc(val)
              setSelected(null)
            }}
            className="naryad-document-select"
            style={{ width: 310 }}
            options={[
              { label: '📋 Наряд на производство (Excel)', value: 'naryad' },
              { label: '📊 Коммерческое предложение (Excel)', value: 'kp' },
              { label: '📘 Паспорт изделия (Word / ТУ)', value: 'pasport' },
            ]}
          />
          {selectedDoc !== 'pasport' && (
            <Segmented
              value={activeTab}
              onChange={(val) => setActiveTab(val as 'grid' | 'variables')}
              options={[
                { label: 'Макет документа (Таблица)', value: 'grid', icon: <TableOutlined /> },
                { label: `Все переменные калькулятора (${totalVars})`, value: 'variables', icon: <UnorderedListOutlined /> },
              ]}
            />
          )}
        </Space>
        <Space className="naryad-toolbar-actions" wrap>
          {selectedDoc !== 'pasport' ? (
            <>
              <Tag color="geekblue">Привязано в наряде: {boundVars} / {totalVars}</Tag>
              {unboundVars > 0 && <Tag color="orange">Свободно: {unboundVars}</Tag>}
            </>
          ) : (
            <Tag color="purple">ГОСТ / ТУ шаблон предприятия</Tag>
          )}
          {canExportDocuments && selectedDoc === 'naryad' && (
            <Button
              type="primary"
              icon={<DownloadOutlined />}
              loading={downloadingNaryad}
              onClick={handleDownloadNaryadExcel}
            >
              Скачать Наряд (.xlsx)
            </Button>
          )}
          {canExportDocuments && selectedDoc === 'kp' && (
            <Button
              type="primary"
              icon={<DownloadOutlined />}
              loading={downloadingKp}
              onClick={handleDownloadKpExcel}
            >
              Скачать КП (.xlsx)
            </Button>
          )}
          <Button icon={<ReloadOutlined />} onClick={refresh} loading={loading}>Обновить</Button>
        </Space>
      </div>

      {/* Режим 3: Паспорт изделия (Word / ТУ) */}
      <GlazingPositionDialog
        open={glazingDialogOpen}
        title="Положение стекла для наряда"
        items={activeDoorParams && hasGlazing(activeDoorParams) ? [{ id: 'current', title: `${activeDoorParams.width || 900}×${activeDoorParams.height || 2100} мм`, params: activeDoorParams }] : []}
        onCancel={() => setGlazingDialogOpen(false)}
        onConfirm={saveGlazingPositions}
      />

      {selectedDoc === 'pasport' && (
        <div style={{ flex: 1, overflowY: 'auto', padding: 24, background: '#f5f5f5' }}>
          {loading ? (
            <div style={{ textAlign: 'center', padding: 80 }}><Spin size="large" /></div>
          ) : pasportData ? (
            <div style={{ maxWidth: 1000, margin: '0 auto', display: 'flex', flexDirection: 'column', gap: 20 }}>
              <Card
                title={
                  <Space align="center">
                    <BookOutlined style={{ color: '#1890ff', fontSize: 20 }} />
                    <span style={{ fontSize: 17 }}>{pasportData.is_technical ? 'Паспорт технической двери (Word)' : 'Паспорт противопожарной двери (Word / ТУ)'}</span>
                  </Space>
                }
                extra={canExportDocuments ? <Button
                    type="primary"
                    icon={<DownloadOutlined />}
                    size="large"
                    loading={downloadingDocx}
                    onClick={handleDownloadDocx}
                  >
                    Скачать в Word (.docx)
                  </Button> : null}
              >
                <Row gutter={[24, 24]}>
                  <Col span={14}>
                    <Descriptions title={pasportData.is_technical ? 'Идентификация' : 'Идентификация и ТУ'} bordered column={1} size="small">
                      <Descriptions.Item label="Маркировка изделия">
                        <Tag color="magenta" style={{ fontSize: 14, fontWeight: 700, padding: '4px 8px' }}>
                          {pasportData.designation}
                        </Tag>
                      </Descriptions.Item>
                      <Descriptions.Item label="Базовое обозначение">
                        <b>{pasportData.designation_base}</b>
                      </Descriptions.Item>
                      {!pasportData.is_technical && (
                        <Descriptions.Item label="Технические условия (ТУ)">
                          <Tag color="blue">{pasportData.tu_number}</Tag>
                        </Descriptions.Item>
                      )}
                      <Descriptions.Item label="ТУ на стеклопакет">
                        <Tag color="cyan">{pasportData.glass_tu_number}</Tag>
                      </Descriptions.Item>
                      <Descriptions.Item label="Файл шаблона">
                        <Tag>{pasportData.template_filename}</Tag>
                      </Descriptions.Item>
                    </Descriptions>
                  </Col>
                  <Col span={10}>
                    <Card type="inner" title="Справка по заполнению" size="small" style={{ background: '#fafafa' }}>
                      <Typography.Paragraph type="secondary" style={{ fontSize: 13, marginBottom: 8 }}>
                        {pasportData.is_technical
                          ? 'Паспорт формируется автоматически на базе шаблона предприятия. Для технических дверей ТУ и сертификат не указываются.'
                          : 'Паспорт формируется автоматически на базе реального ГОСТ/ТУ шаблона предприятия.'}
                      </Typography.Paragraph>
                      <Typography.Paragraph type="secondary" style={{ fontSize: 13, marginBottom: 0 }}>
                        При выгрузке заполняются заводской номер, дата изготовления, габариты полотна и коробки, состав фурнитуры{pasportData.is_technical ? '' : ' и предел огнестойкости'}.
                      </Typography.Paragraph>
                    </Card>
                  </Col>
                </Row>

                <Divider style={{ margin: '20px 0' }} />

                <Typography.Title level={5}>1. Техническое описание изделия</Typography.Title>
                <div style={{ background: '#fafafa', padding: 14, borderRadius: 6, border: '1px solid #e8e8e8', fontSize: 13, lineHeight: 1.6 }}>
                  {pasportData.full_description}
                </div>

                <Divider style={{ margin: '20px 0' }} />

                <Typography.Title level={5}>2. Свидетельство о приёмке (Приемо-сдаточные испытания)</Typography.Title>
                <div style={{ background: '#fafafa', padding: 14, borderRadius: 6, border: '1px solid #e8e8e8', fontSize: 13, lineHeight: 1.6 }}>
                  {pasportData.acceptance_text}
                </div>

                <Divider style={{ margin: '20px 0' }} />

                <Typography.Title level={5}>3. Свидетельство об упаковывании и консервации</Typography.Title>
                <div style={{ background: '#fafafa', padding: 14, borderRadius: 6, border: '1px solid #e8e8e8', fontSize: 13, lineHeight: 1.6 }}>
                  {pasportData.packaging_text}
                </div>
              </Card>
            </div>
          ) : (
            <Empty description="Данные паспорта не найдены" />
          )}
        </div>
      )}

      {/* Режим 1: Сетка документа + инспектор ячейки */}
      {selectedDoc !== 'pasport' && activeTab === 'grid' && (
        <div className="naryad-workspace" style={{ flex: 1, display: 'flex', minHeight: 0 }}>
          <div className="naryad-grid-container" style={{ flex: 1, minWidth: 0 }}>
            <NaryadGrid data={grid} images={images} onCellSelected={onCellSelected} />
          </div>

          <div className="naryad-inspector" style={{
            width: PANEL_WIDTH, flexShrink: 0, borderLeft: '1px solid #eee',
            padding: 20, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 16,
          }}>
            {/* ИНСПЕКТОР ДЛЯ ШАБЛОНА КП */}
            {selected && selectedDoc === 'kp' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                <div>
                  <Space align="center" style={{ marginBottom: 4 }}>
                    <Typography.Title level={5} style={{ margin: 0 }}>Ячейка {selected.ref}</Typography.Title>
                    <Tag color="purple"><FileExcelOutlined /> Шаблон КП</Tag>
                  </Space>
                  <Typography.Text type="secondary" style={{ display: 'block' }}>
                    {selected.row0 < 10 && 'Блок шапки документа (Поставщик, Заказчик, № КП)'}
                    {selected.row0 >= 10 && selected.row0 <= 13 && 'Заголовок столбца спецификации'}
                    {selected.row0 >= 14 && selected.row0 <= 25 && `Позиция спецификации двери №${selected.row0 - 13}`}
                    {selected.row0 === 26 && 'Строка "ИТОГО" (автоматическая сумма)'}
                    {selected.row0 > 26 && 'Блок подписи и контактов менеджера'}
                  </Typography.Text>
                </div>

                {selectedKpCol && (
                  <Card size="small" style={{ background: '#f6ffed', borderColor: '#b7eb8f' }}>
                    <Typography.Text strong style={{ display: 'block', marginBottom: 4 }}>
                      Столбец {selectedKpCol.col}: {selectedKpCol.header}
                    </Typography.Text>
                    <Typography.Text type="secondary" style={{ fontSize: '13px', display: 'block', marginBottom: 8 }}>
                      {selectedKpCol.desc}
                    </Typography.Text>
                    <Tag color="blue">Переменная калькулятора: {selectedKpCol.var_key}</Tag>
                  </Card>
                )}

                {!selectedKpCol && (
                  <Typography.Text type="secondary" style={{ fontSize: '13px' }}>
                    Вспомогательная ячейка макета коммерческого предложения.
                  </Typography.Text>
                )}
              </div>
            )}

            {/* ИНСПЕКТОР И СПИСОК ПЕРЕМЕННЫХ ДЛЯ ШАБЛОНА НАРЯДА */}
            {selectedDoc === 'naryad' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                {/* 1. БАННЕР ВЫБОРА ЯЧЕЙКИ ДЛЯ ПРИВЯЗКИ */}
                {pendingVarToBind && (
                  <Alert
                    type="warning"
                    showIcon
                    message={
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                        <span style={{ fontSize: 13 }}>🎯 Кликните ячейку в таблице для: <b>{pendingVarToBind.label}</b></span>
                        <Button size="small" type="text" onClick={() => setPendingVarToBind(null)}>Отмена</Button>
                      </div>
                    }
                  />
                )}

                {/* 2. ТЕКУЩАЯ ВЫБРАННАЯ ЯЧЕЙКА */}
                <div style={{
                  background: selected ? '#e6f7ff' : '#fafafa',
                  border: `1px solid ${selected ? '#91d5ff' : '#e8e8e8'}`,
                  borderRadius: 8, padding: '10px 14px',
                  display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                }}>
                  <div>
                    <Typography.Text type="secondary" style={{ fontSize: 11, display: 'block', textTransform: 'uppercase', letterSpacing: 0.5 }}>
                      Активная ячейка
                    </Typography.Text>
                    <Space align="center" size={8} style={{ marginTop: 2 }}>
                      <Typography.Text strong style={{ fontSize: 18, color: selected ? '#1890ff' : '#888' }}>
                        {selected ? selected.ref : '— Не выбрана —'}
                      </Typography.Text>
                      {currentBoundKey ? (
                        <Tag color="green" style={{ fontWeight: 600 }}>{currentBoundKey}</Tag>
                      ) : selected ? (
                        <Tag color="default">Свободная</Tag>
                      ) : null}
                    </Space>
                  </div>
                  {canEditSettings && currentBoundKey && selected && (
                    <Button
                      size="small"
                      danger
                      icon={<DisconnectOutlined />}
                      onClick={() => handleUnbind(selected.ref, currentBoundKey)}
                    >
                      Отвязать
                    </Button>
                  )}
                </div>

                {/* 3. ВКЛАДКИ БОКОВОЙ ПАНЕЛИ */}
                <Segmented
                  block
                  value={sideTab}
                  onChange={(val) => setSideTab(val as any)}
                  options={[
                    { label: `⚡ Свободные (${unboundVars})`, value: 'unbound' },
                    { label: `🔍 Ячейка ${selected ? selected.ref : ''}`, value: 'cell' },
                    { label: `🖼️ Схемы (${images.length})`, value: 'schemes' },
                  ]}
                />

                {/* ВКЛАДКА 1: СПИСОК ПЕРЕМЕННЫХ С ПРЯМОЙ ПРИВЯЗКОЙ */}
                {sideTab === 'unbound' && (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    <Input.Search
                      placeholder="Поиск по полям (название, ключ)..."
                      allowClear
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      size="small"
                    />
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <Select
                        size="small"
                        value={selectedGroup}
                        onChange={setSelectedGroup}
                        style={{ width: 170 }}
                      >
                        <Select.Option value="all">Все разделы ({totalVars})</Select.Option>
                        {groupsList.map((g) => (
                          <Select.Option key={g} value={g}>{g}</Select.Option>
                        ))}
                      </Select>
                      <Space size={6}>
                        <Typography.Text style={{ fontSize: 12 }}>Только свободные:</Typography.Text>
                        <Switch
                          size="small"
                          checked={showOnlyUnbound}
                          onChange={setShowOnlyUnbound}
                        />
                      </Space>
                    </div>

                    <div style={{
                      overflowY: 'auto', maxHeight: 'calc(100vh - 310px)',
                      display: 'flex', flexDirection: 'column', gap: 8, paddingRight: 4,
                    }}>
                      {sideVariablesList.length === 0 ? (
                        <Empty
                          image={Empty.PRESENTED_IMAGE_SIMPLE}
                          description="Нет подходящих полей"
                        />
                      ) : (
                        sideVariablesList.map((v) => {
                          const isBound = v.bound_cells && v.bound_cells.length > 0
                          const isPending = pendingVarToBind?.key === v.key

                          return (
                            <Card
                              key={v.key}
                              size="small"
                              hoverable
                              style={{
                                borderColor: isPending ? '#faad14' : isBound ? '#e8e8e8' : '#d9d9d9',
                                background: isPending ? '#fffbe6' : '#fff',
                                transition: 'all 0.2s',
                              }}
                            >
                              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                                <div style={{ flex: 1, minWidth: 0, marginRight: 8 }}>
                                  <Typography.Text strong style={{ fontSize: 13, display: 'block' }}>
                                    {v.label}
                                  </Typography.Text>
                                  <Space size={4} wrap style={{ marginTop: 2 }}>
                                    <Typography.Text type="secondary" code style={{ fontSize: 11 }}>
                                      {v.key}
                                    </Typography.Text>
                                    <Tag color="blue" style={{ fontSize: 10, lineHeight: '18px', padding: '0 4px' }}>
                                      {v.group}
                                    </Tag>
                                    {isBound && v.bound_cells?.map((c) => (
                                      <Tag color="cyan" key={c} style={{ fontSize: 10, lineHeight: '18px', padding: '0 4px', fontWeight: 600 }}>
                                        {c}
                                      </Tag>
                                    ))}
                                  </Space>
                                </div>
                                <div>
                                  {selected ? (
                                    <Button
                                      type="primary"
                                      size="small"
                                      icon={<LinkOutlined />}
                                      disabled={!canEditSettings}
                                      onClick={() => handleQuickBind(v, selected.ref)}
                                      title={`Привязать «${v.label}» к ячейке ${selected.ref}`}
                                    >
                                      к {selected.ref}
                                    </Button>
                                  ) : isPending ? (
                                    <Button
                                      size="small"
                                      danger
                                      onClick={() => setPendingVarToBind(null)}
                                    >
                                      Отмена
                                    </Button>
                                  ) : (
                                    <Button
                                      size="small"
                                      icon={<AimOutlined />}
                                      disabled={!canEditSettings}
                                      onClick={() => handleQuickBind(v)}
                                      title="Нажмите, затем кликните нужную ячейку в таблице"
                                    >
                                      Привязать
                                    </Button>
                                  )}
                                </div>
                              </div>
                            </Card>
                          )
                        })
                      )}
                    </div>
                  </div>
                )}

                {/* ВКЛАДКА 2: ИНСПЕКТОР ВЫБРАННОЙ ЯЧЕЙКИ */}
                {sideTab === 'cell' && (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                    {!selected && (
                      <Empty
                        style={{ marginTop: 40 }}
                        description="Кликните по любой ячейке в таблице слева для настройки"
                      />
                    )}

                    {selected && (
                      <>
                        {/* 1. СЛУЖЕБНОЕ ПОЛЕ ШАПКИ ЗАКАЗА */}
                        {adminCellInfo && (
                          <Card size="small" style={{ background: '#fffbe6', borderColor: '#ffe58f' }}>
                            <Space align="center" style={{ marginBottom: 6 }}>
                              <Typography.Title level={5} style={{ margin: 0 }}>Ячейка {selected.ref}</Typography.Title>
                              <Tag color="orange"><InfoCircleOutlined /> Поле заказа</Tag>
                            </Space>
                            <Typography.Text strong style={{ display: 'block', marginBottom: 4 }}>
                              {adminCellInfo.title}
                            </Typography.Text>
                            <Typography.Text type="secondary" style={{ fontSize: '13px' }}>
                              {adminCellInfo.desc}
                            </Typography.Text>
                          </Card>
                        )}

                        {/* 2. ПОЛЕ ИЗ РАЗМЕТКИ ШАБЛОНА (NARYAD_PRINTABLE_FIELDS) */}
                        {selectedField && (
                          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                            <div>
                              <Space align="center" style={{ marginBottom: 4 }}>
                                <Typography.Title level={5} style={{ margin: 0 }}>Ячейка {selected.ref}</Typography.Title>
                                <Tag color={selectedField.kind === 'variable' ? 'blue' : 'purple'}>
                                  {selectedField.kind === 'variable' ? 'переменная' : 'автоматическое поле'}
                                </Tag>
                              </Space>
                              <Typography.Text type="secondary">{selectedField.group}</Typography.Text>
                            </div>

                            {/* Если кликнули на ячейку названия */}
                            {selectedField.label_cell === selected.ref && (
                              <div>
                                <Typography.Text strong style={{ display: 'block', marginBottom: 6 }}>
                                  Название позиции (как печатается в наряде)
                                </Typography.Text>
                                <Space.Compact style={{ width: '100%' }}>
                                  <Input
                                    value={labelDraft}
                                    disabled={!canEditSettings}
                                    onChange={(e) => setLabelDraft(e.target.value)}
                                    onPressEnter={handleSaveLabel}
                                  />
                                  <Button type="primary" disabled={!canEditSettings} onClick={handleSaveLabel}>Сохранить</Button>
                                </Space.Compact>
                              </div>
                            )}

                            {/* Если кликнули на ячейку значения переменной */}
                            {selectedField.value_cell === selected.ref && (
                              <div>
                                <Typography.Text strong style={{ display: 'block', marginBottom: 6 }}>
                                  Переменная из калькулятора ПП-двери
                                </Typography.Text>
                                <Select
                                  style={{ width: '100%', marginBottom: 8 }}
                                  disabled={!canEditSettings}
                                  showSearch
                                  placeholder="Выберите переменную"
                                  options={varOptions}
                                  value={customVarDraft}
                                  onChange={(val) => setCustomVarDraft(val)}
                                  filterOption={(input, option) =>
                                    ((option?.label as string) || '').toLowerCase().includes(input.toLowerCase())}
                                />
                                <Space style={{ width: '100%', justifyContent: 'space-between' }}>
                                  <Button
                                    type="primary"
                                    disabled={!canEditSettings}
                                    onClick={() => handleSaveVariable(selected.ref, customVarDraft)}
                                  >
                                    Сохранить привязку
                                  </Button>
                                  {currentBoundKey && (
                                    <Button
                                      danger
                                      disabled={!canEditSettings}
                                      onClick={() => handleSaveVariable(selected.ref, null)}
                                    >
                                      Сбросить
                                    </Button>
                                  )}
                                </Space>
                              </div>
                            )}

                            {selectedField.kind === 'auto' && selectedField.value_cell !== selected.ref && (
                              <Typography.Text type="secondary" style={{ fontSize: '13px' }}>
                                Автоматическое поле — формируется генератором на основе параметров двери.
                              </Typography.Text>
                            )}
                          </div>
                        )}

                        {/* 3. ПРОИЗВОЛЬНАЯ / СВОБОДНАЯ ЯЧЕЙКА */}
                        {!adminCellInfo && !selectedField && (
                          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                            <div>
                              <Space align="center" style={{ marginBottom: 4 }}>
                                <Typography.Title level={5} style={{ margin: 0 }}>Ячейка {selected.ref}</Typography.Title>
                                <Tag color={currentBoundKey ? 'green' : 'default'}>
                                  {currentBoundKey ? <CheckCircleOutlined /> : null} {currentBoundKey ? 'Привязано вручную' : 'Свободная ячейка'}
                                </Tag>
                              </Space>
                              <Typography.Text type="secondary" style={{ fontSize: '13px', display: 'block' }}>
                                Вы можете привязать к этой ячейке любую переменную калькулятора.
                              </Typography.Text>
                            </div>

                            <div>
                              <Typography.Text strong style={{ display: 'block', marginBottom: 6 }}>
                                Переменная калькулятора
                              </Typography.Text>
                              <Select
                                style={{ width: '100%', marginBottom: 8 }}
                                disabled={!canEditSettings}
                                showSearch
                                allowClear
                                placeholder="Выберите переменную для привязки"
                                options={varOptions}
                                value={customVarDraft}
                                onChange={(val) => setCustomVarDraft(val)}
                                filterOption={(input, option) =>
                                  ((option?.label as string) || '').toLowerCase().includes(input.toLowerCase())}
                              />
                              <Space style={{ width: '100%', justifyContent: 'space-between' }}>
                                <Button
                                  type="primary"
                                  disabled={!canEditSettings || !customVarDraft}
                                  onClick={() => handleSaveVariable(selected.ref, customVarDraft)}
                                >
                                  Привязать к {selected.ref}
                                </Button>
                                {currentBoundKey && (
                                  <Button
                                    danger
                                    disabled={!canEditSettings}
                                    onClick={() => handleSaveVariable(selected.ref, null)}
                                  >
                                    Сбросить
                                  </Button>
                                )}
                              </Space>
                            </div>
                          </div>
                        )}
                      </>
                    )}
                  </div>
                )}

                {/* ВКЛАДКА 3: ВСТРОЕННЫЕ СХЕМЫ */}
                {sideTab === 'schemes' && (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                    {images.length > 0 ? (
                      <Space direction="vertical" style={{ width: '100%' }} size={12}>
                        {images.map((img, idx) => {
                          const isLeafScheme = img.height > 150 || img.row === 4 || img.column === 1
                          return (
                            <div key={idx} style={{ textAlign: 'center', background: '#fafafa', padding: 10, borderRadius: 6, border: '1px solid #e8e8e8' }}>
                              <img
                                src={img.dataUrl}
                                alt={`Схема ${idx + 1}`}
                                style={{ maxWidth: '100%', maxHeight: 220, objectFit: 'contain', background: '#fff' }}
                              />
                              <div style={{ fontSize: 13, fontWeight: 600, color: '#333', marginTop: 8 }}>
                                {isLeafScheme ? '📐 Чертеж полотна двери (эскиз)' : '🔄 Схема направления открывания'}
                              </div>
                              <div style={{ fontSize: 11, color: '#888', marginTop: 2 }}>
                                Размер: {img.width}×{img.height} px
                              </div>
                            </div>
                          )
                        })}
                      </Space>
                    ) : (
                      <Empty description="Схемы пока не загружены" />
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Режим 2: Каталог и реверс-список всех переменных калькулятора */}
      {selectedDoc !== 'pasport' && activeTab === 'variables' && (
        <div style={{ flex: 1, padding: 24, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 16 }}>
          {/* Сводные плашки */}
          <Row gutter={16}>
            <Col span={8}>
              <Card size="small">
                <Statistic title="Всего параметров калькулятора" value={totalVars} prefix={<UnorderedListOutlined />} />
              </Card>
            </Col>
            <Col span={8}>
              <Card size="small">
                <Statistic
                  title="Отражено в наряде"
                  value={boundVars}
                  styles={{ content: { color: '#3f8600' } }}
                  prefix={<CheckCircleOutlined />}
                />
              </Card>
            </Col>
            <Col span={8}>
              <Card size="small">
                <Statistic
                  title="Не используется в наряде"
                  value={unboundVars}
                  styles={{ content: { color: unboundVars > 0 ? '#fa8c16' : '#888' } }}
                  prefix={<CloseCircleOutlined />}
                />
              </Card>
            </Col>
          </Row>

          {/* Панель поиска и фильтров */}
          <Space size={12} wrap style={{ background: '#fafafa', padding: 12, borderRadius: 6 }}>
            <Input
              placeholder="Поиск по названию, ключу или ячейке..."
              prefix={<SearchOutlined />}
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              style={{ width: 320 }}
              allowClear
            />
            <Select
              value={selectedGroup}
              onChange={setSelectedGroup}
              style={{ width: 200 }}
              options={[
                { label: 'Все группы', value: 'all' },
                ...groupsList.map((g) => ({ label: g, value: g })),
              ]}
            />
            <Select
              value={statusFilter}
              onChange={setStatusFilter}
              style={{ width: 220 }}
              options={[
                { label: 'Все переменные', value: 'all' },
                { label: 'Только в наряде', value: 'bound' },
                { label: 'Только непривязанные', value: 'unbound' },
              ]}
            />
            <Typography.Text type="secondary">
              Найдено: {filteredVariables.length} из {totalVars}
            </Typography.Text>
          </Space>

          {/* Таблица переменных */}
          <Table
            columns={columns}
            dataSource={filteredVariables}
            rowKey="key"
            size="middle"
            pagination={{ pageSize: 25, showSizeChanger: true }}
          />
        </div>
      )}
    </div>
  )
}
