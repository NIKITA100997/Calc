import { useEffect, useMemo, useRef, useState } from 'react'
import { Alert, Button, Card, Checkbox, Col, Collapse, Descriptions, Divider, Form, Image, Input, InputNumber, Modal, Row, Select, Space, Spin, Statistic, Steps, Switch, Table, Typography, message } from 'antd'
import { CalculatorOutlined, HistoryOutlined, ReloadOutlined, SaveOutlined, SettingOutlined } from '@ant-design/icons'
import { entranceCalculatorApi, type EntranceCalculatorSchema } from '../api'
import DoorPanelLayoutEditor from '../components/DoorPanelLayoutEditor'

type CalculationResponse = Awaited<ReturnType<typeof entranceCalculatorApi.calculate>>

export default function EntranceCalculatorPage() {
  const [form] = Form.useForm<Record<string, any>>()
  const [schema, setSchema] = useState<EntranceCalculatorSchema | null>(null)
  const [loadingSchema, setLoadingSchema] = useState(true)
  const [calculating, setCalculating] = useState(false)
  const [error, setError] = useState('')
  const [calculation, setCalculation] = useState<CalculationResponse | null>(null)
  const [resultStale, setResultStale] = useState(false)
  const [submittedParams, setSubmittedParams] = useState<Record<string, any> | null>(null)
  const [historyOpen, setHistoryOpen] = useState(false)
  const [historyLoading, setHistoryLoading] = useState(false)
  const [historyRows, setHistoryRows] = useState<Awaited<ReturnType<typeof entranceCalculatorApi.getHistory>>>([])
  const [savingHistory, setSavingHistory] = useState(false)
  const [priceManagerOpen, setPriceManagerOpen] = useState(false)
  const [priceLoading, setPriceLoading] = useState(false)
  const [priceRows, setPriceRows] = useState<Awaited<ReturnType<typeof entranceCalculatorApi.getPrices>>>([])
  const [priceHistoryRows, setPriceHistoryRows] = useState<Awaited<ReturnType<typeof entranceCalculatorApi.getPriceHistory>>>([])
  const [priceDrafts, setPriceDrafts] = useState<Record<string, number>>({})
  const [priceQuery, setPriceQuery] = useState('')
  const [priceGroup, setPriceGroup] = useState<string>()
  const [savingPriceKey, setSavingPriceKey] = useState<string | null>(null)
  const [currentStep, setCurrentStep] = useState(0)
  const [claddingPhotoUrl, setCladdingPhotoUrl] = useState<string | null>(null)
  const doorType = Form.useWatch('door_type', form)
  const fillType = Form.useWatch('fill_type', form)
  const outerFinishKind = Form.useWatch('outer_finish_kind', form) || 'metal'
  const outerMdf = outerFinishKind === 'mdf'
  const innerFinishKind = Form.useWatch('inner_finish_kind', form) || 'metal'
  const innerMdf = innerFinishKind === 'mdf'
  const isWeldedConstruction = !['thermo', 'termolux'].includes(doorType || '')
    && !(outerMdf && innerMdf)
    && ['minvata', 'izovol'].includes(fillType || '')
  const ribCountOptions = isWeldedConstruction ? [0, 1, 2, 3, 4] : [0, 1, 2, 3]
  const constructionType = ['thermo', 'termolux'].includes(doorType || '')
    ? 'bonded'
    : outerMdf && innerMdf ? '2side_mdf' : isWeldedConstruction ? 'welded' : 'bonded'
  const innerMdfDensity = Form.useWatch('mdf_density_inner', form) || 'standard'
  const lockMechanism = Form.useWatch('lock_mechanism', form) || 'suvald'
  const secondLock = Form.useWatch('second_lock', form)
  const secondLockMechanism = Form.useWatch('lock2_mechanism', form) || 'suvald'
  const hasPeephole = Form.useWatch('has_peephole', form)
  const hasTurnKnob = Form.useWatch('has_turn_knob', form)
  const hasBolt = Form.useWatch('has_bolt', form)
  const cylinderType = Form.useWatch('cylinder_mechanism_type', form)
  const paintType = Form.useWatch('paint_type', form)
  const hasInnerSteelLeaf = Form.useWatch('has_inner_steel_leaf', form)
  const claddingSeries = Form.useWatch('interior_cladding_series', form) || 'pet'
  const claddingModelId = Form.useWatch('interior_cladding_model_id', form)
  const hasCladdingMirror = Form.useWatch('cladding_has_mirror', form)
  const outerMdfDensity = Form.useWatch('mdf_density_outer', form) || 'standard'
  const leafPattern = Form.useWatch('leaf_pattern', form) || 'stamp'
  const hasOuterTwoColors = Form.useWatch('has_outer_two_colors', form)
  const outerPanelMode = Form.useWatch('outer_panel_mode', form) || 'single'
  const outerPanelLayout = Form.useWatch('outer_panel_layout', form) || []
  const outerFilm = Form.useWatch('pvc_film_name_outer', form)
  const outerFilm2 = Form.useWatch('pvc_film_name_outer_2', form)
  const hasNalichnik = Form.useWatch('has_nalichnik_mdf', form)
  const hasFalshFramuga = Form.useWatch('has_falsh_framuga', form)
  const outerMillingLevel = Form.useWatch('outer_milling_level', form) || 'none'
  const doorWidth = Form.useWatch('width', form)
  const doorHeight = Form.useWatch('height', form)
  const leafCount = Form.useWatch('leaf_count', form) || 1
  const filenkaCount = Form.useWatch('filenka_count', form) || 1
  const glazedPositions = Form.useWatch('filenka_glazed_positions', form) || []
  const kovkaPosition = Form.useWatch('kovka_position', form) || 'none'
  const hasGlazing = Form.useWatch('has_glazing', form)
  const previousBoxDimensionBase = useRef<{ key: string; nalichnik: number; threshold: number } | null>(null)

  const boxDimensionBase = schema?.box_dimension_defaults?.[doorType || '2k']?.[constructionType]
    || schema?.box_dimension_defaults?.['2k']?.bonded
    || { nalichnik_metal_mm: 65, threshold_height_mm: 44 }

  useEffect(() => {
    entranceCalculatorApi.getSchema()
      .then((result) => {
        setSchema(result)
      })
      .catch((e: any) => setError(e.response?.data?.detail || 'Не удалось загрузить параметры калькулятора.'))
      .finally(() => setLoadingSchema(false))
  }, [form])

  useEffect(() => {
    let objectUrl: string | null = null
    let cancelled = false
    setCladdingPhotoUrl(null)
    if (innerFinishKind !== 'interior' || !claddingModelId || !schema?.interior_cladding[claddingSeries]) {
      return () => { cancelled = true }
    }
    entranceCalculatorApi.getInteriorModelPhoto(claddingSeries, claddingModelId)
      .then((blob) => {
        if (cancelled) return
        objectUrl = URL.createObjectURL(blob)
        setCladdingPhotoUrl(objectUrl)
      })
      .catch(() => { if (!cancelled) setCladdingPhotoUrl(null) })
    return () => {
      cancelled = true
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [schema, innerFinishKind, claddingSeries, claddingModelId])

  useEffect(() => {
    if (!schema || !doorType) return
    const nextBase = schema.box_dimension_defaults?.[doorType]?.[constructionType]
    if (!nextBase) return
    const nextKey = `${doorType}:${constructionType}`
    const previous = previousBoxDimensionBase.current
    if (previous && previous.key !== nextKey) {
      if (Number(form.getFieldValue('nalichnik_metal_mm')) === previous.nalichnik) {
        form.setFieldValue('nalichnik_metal_mm', nextBase.nalichnik_metal_mm)
      }
      if (Number(form.getFieldValue('threshold_height_mm')) === previous.threshold) {
        form.setFieldValue('threshold_height_mm', nextBase.threshold_height_mm)
      }
    }
    previousBoxDimensionBase.current = {
      key: nextKey,
      nalichnik: nextBase.nalichnik_metal_mm,
      threshold: nextBase.threshold_height_mm,
    }
  }, [schema, form, doorType, constructionType])

  const leafThicknessOptions = useMemo(
    () => schema?.leaf_thickness_options_by_type[doorType || '2k'] || [],
    [schema, doorType],
  )
  const fillDensityOptions = schema?.fill_densities[fillType || 'foam'] || []
  const outerMdfThicknessPrices = schema?.mdf_density_options[outerMdfDensity]?.thickness_prices || {}
  const innerMdfThicknessPrices = schema?.mdf_density_options[innerMdfDensity]?.thickness_prices || {}
  const isStandardLeaf = !!schema?.standard_leaf_sizes.widths_mm.includes(Number(doorWidth))
    && Number(doorHeight) === schema?.standard_leaf_sizes.height_mm
  const leafPatternOptions = schema?.leaf_pattern_options.filter((pattern) => pattern !== 'stamp' || isStandardLeaf) || []
  const outerPanelColors = [...new Set([
    outerPanelMode === 'layout'
      ? outerPanelLayout.map((section: any) => section.film_name)
      : [outerFilm, hasOuterTwoColors ? outerFilm2 : ''],
  ].flat().filter((value): value is string => !!value))]

  const calculate = async (values: Record<string, any>) => {
    setCalculating(true)
    setError('')
    try {
      const response = await entranceCalculatorApi.calculate(values)
      setCalculation(response)
      setSubmittedParams(values)
      setResultStale(false)
      if (response.result.blocked) {
        message.info('Для выбранной конфигурации требуется уточнение стоимости.')
      }
    } catch (e: any) {
      // Не связываем старую сумму с новыми параметрами, если запрос не прошёл.
      // Сохранение останется заблокированным до успешного пересчёта.
      if (calculation) setResultStale(true)
      setError(e.response?.data?.detail || 'Не удалось выполнить расчёт.')
    } finally {
      setCalculating(false)
    }
  }

  const openHistory = async () => {
    setHistoryOpen(true)
    setHistoryLoading(true)
    try {
      setHistoryRows(await entranceCalculatorApi.getHistory())
    } catch (e: any) {
      message.error(e.response?.data?.detail || 'Не удалось загрузить историю расчётов')
    } finally {
      setHistoryLoading(false)
    }
  }

  const saveHistory = async () => {
    if (!submittedParams || !calculation?.result || calculation.result.blocked) return
    setSavingHistory(true)
    try {
      const saved = await entranceCalculatorApi.save(submittedParams)
      setCalculation(saved)
      message.success('Расчёт сохранён в истории')
      if (historyOpen) setHistoryRows(await entranceCalculatorApi.getHistory())
    } catch (e: any) {
      message.error(e.response?.data?.detail || 'Не удалось сохранить расчёт')
    } finally {
      setSavingHistory(false)
    }
  }

  const loadSavedCalculation = async (id: number) => {
    try {
      const saved = await entranceCalculatorApi.getSaved(id)
      form.setFieldsValue(saved.params)
      setSubmittedParams(saved.params)
      setCalculation({ result: saved.result, price_snapshot: saved.price_snapshot })
      setResultStale(false)
      setHistoryOpen(false)
      setCurrentStep(3)
    } catch (e: any) {
      message.error(e.response?.data?.detail || 'Не удалось открыть сохранённый расчёт')
    }
  }

  const openPriceManager = async () => {
    setPriceManagerOpen(true)
    setPriceLoading(true)
    try {
      const [prices, history] = await Promise.all([
        entranceCalculatorApi.getPrices(), entranceCalculatorApi.getPriceHistory(),
      ])
      setPriceRows(prices)
      setPriceHistoryRows(history)
      setPriceDrafts({})
    } catch (e: any) {
      message.error(e.response?.data?.detail || 'Не удалось загрузить цены компании')
    } finally {
      setPriceLoading(false)
    }
  }

  const savePrice = async (key: string) => {
    const value = priceDrafts[key]
    if (!Number.isFinite(value) || value < 0) return
    setSavingPriceKey(key)
    try {
      const updated = await entranceCalculatorApi.updatePrice(key, value)
      setPriceRows((rows) => rows.map((row) => row.key === key ? updated : row))
      setPriceDrafts((drafts) => { const next = { ...drafts }; delete next[key]; return next })
      setPriceHistoryRows(await entranceCalculatorApi.getPriceHistory())
      setResultStale(!!calculation)
      message.success('Цена сохранена')
    } catch (e: any) {
      message.error(e.response?.data?.detail || 'Не удалось сохранить цену')
    } finally {
      setSavingPriceKey(null)
    }
  }

  const resetPrice = async (key: string) => {
    setSavingPriceKey(key)
    try {
      const updated = await entranceCalculatorApi.resetPrice(key)
      setPriceRows((rows) => rows.map((row) => row.key === key ? updated : row))
      setPriceDrafts((drafts) => { const next = { ...drafts }; delete next[key]; return next })
      setPriceHistoryRows(await entranceCalculatorApi.getPriceHistory())
      setResultStale(!!calculation)
      message.success('Для цены восстановлено значение по умолчанию')
    } catch (e: any) {
      message.error(e.response?.data?.detail || 'Не удалось восстановить цену')
    } finally {
      setSavingPriceKey(null)
    }
  }

  const result = calculation?.result
  const articleRows = Object.entries(result?.articles || {}).map(([name, item], index) => ({
    key: `${index}-${name}`,
    name,
    unit: item.unit || '—',
    sum: item.sum,
  }))
  const priceGroups = [...new Set(priceRows.map((row) => row.group))].sort((a, b) => a.localeCompare(b, 'ru'))
  const visiblePriceRows = priceRows.filter((row) =>
    (!priceGroup || row.group === priceGroup)
    && (!priceQuery || `${row.label} ${row.group} ${row.key}`.toLocaleLowerCase('ru').includes(priceQuery.toLocaleLowerCase('ru'))),
  )
  const money = (value?: number) => value == null ? '—' : `${new Intl.NumberFormat('ru-RU').format(value)} ₽`
  const stepItems = [
    { title: 'Конструкция', description: 'Размеры и основа' },
    { title: 'Отделка', description: 'Панели, стекло и декор' },
    { title: 'Фурнитура', description: 'Замки и комплектующие' },
    { title: 'Цена', description: 'Расходы и расчёт' },
  ]
  const advanceStep = async () => {
    const requiredFields = currentStep === 0
      ? ['door_type', 'width', 'height', 'batch_qty', 'thickness_leaf', 'thickness_box', 'leaf_thickness_mm', 'fill_type', 'fill_density', 'paint_type']
      : currentStep === 1 && hasCladdingMirror
        ? ['cladding_mirror_width_mm', 'cladding_mirror_height_mm']
        : []
    try {
      await form.validateFields(requiredFields)
      setCurrentStep((step) => Math.min(stepItems.length - 1, step + 1))
    } catch {
      // Validation messages are shown next to the fields in the current step.
    }
  }

  if (loadingSchema) return <div style={{ display: 'grid', minHeight: 320, placeItems: 'center' }}><Spin size="large" /></div>
  if (!schema) return <div style={{ padding: 24 }}><Alert type="error" showIcon message="Калькулятор пока недоступен" description={error} /></div>

  return (
    <main style={{ maxWidth: 1500, margin: '0 auto', padding: '24px 20px 40px' }}>
      <Space align="start" style={{ marginBottom: 20 }}>
        <CalculatorOutlined style={{ fontSize: 24, color: '#1677ff', marginTop: 5 }} />
        <div>
          <Typography.Title level={2} style={{ margin: 0 }}>Калькулятор входных дверей</Typography.Title>
          <Typography.Text type="secondary">Расчёт себестоимости и цены по прайсу компании</Typography.Text>
        </div>
      </Space>

      {error && <Alert type="error" showIcon closable message={error} style={{ marginBottom: 16 }} onClose={() => setError('')} />}
      <Row gutter={[16, 16]} align="top">
        <Col xs={24} xl={15}>
          <Card title="Параметры двери" extra={<Button icon={<ReloadOutlined />} onClick={() => { form.resetFields(); setCalculation(null); setSubmittedParams(null); setResultStale(false); setCurrentStep(0) }}>Сбросить</Button>}>
            <Steps className="entrance-calculator-steps" current={currentStep} items={stepItems} responsive />
            <Form
              form={form}
              layout="vertical"
              initialValues={schema.defaults}
              disabled={calculating}
              onValuesChange={(changed) => {
                if (calculation) setResultStale(true)
                if (changed.door_type) {
                  const options = schema.leaf_thickness_options_by_type[changed.door_type] || []
                  form.setFieldValue('leaf_thickness_mm', options[0])
                  form.setFieldValue('box_type', changed.door_type === 'thermo' ? 'open' : 'closed')
                  if (!['2k', '3k'].includes(changed.door_type)) form.setFieldValue('leaf_count', 1)
                  if (changed.door_type === 'termolux') {
                  form.setFieldsValue({ outer_finish_kind: 'metal', mdf_outer_side: false, outer_panel_mode: 'single', outer_panel_layout: [], outer_milling_level: 'none', uv_print_patina: false })
                  }
                }
                if (changed.fill_type) form.setFieldValue('fill_density', (schema.fill_densities[changed.fill_type] || [])[0])
                if (changed.outer_finish_kind) {
                  const useMdf = changed.outer_finish_kind === 'mdf'
                  form.setFieldValue('mdf_outer_side', useMdf)
                  if (!useMdf) form.setFieldsValue({ outer_panel_mode: 'single', outer_panel_layout: [], outer_milling_level: 'none', uv_print_patina: false, has_outer_two_colors: false, pvc_film_name_outer_2: '' })
                }
                if (changed.outer_panel_mode === 'layout') {
                  form.setFieldsValue({ pvc_film_name_outer: '', pvc_film_name_outer_2: '', has_outer_two_colors: false })
                }
                if (changed.outer_panel_mode === 'single') form.setFieldValue('outer_panel_layout', [])
                if (changed.mdf_density_outer) {
                  const thicknesses = Object.keys(schema.mdf_density_options[changed.mdf_density_outer]?.thickness_prices || {})
                  if (!thicknesses.includes(String(form.getFieldValue('mdf_thickness_outer')))) {
                    form.setFieldValue('mdf_thickness_outer', Number(thicknesses[0]))
                  }
                }
                if (changed.mdf_density_inner) {
                  const thicknesses = Object.keys(schema.mdf_density_options[changed.mdf_density_inner]?.thickness_prices || {})
                  if (!thicknesses.includes(String(form.getFieldValue('mdf_thickness_inner')))) {
                    form.setFieldValue('mdf_thickness_inner', Number(thicknesses[0]))
                  }
                }
                if (changed.width || changed.height || changed.door_type) {
                  const standard = schema.standard_leaf_sizes.widths_mm.includes(Number(form.getFieldValue('width')))
                    && Number(form.getFieldValue('height')) === schema.standard_leaf_sizes.height_mm
                  if (!standard && form.getFieldValue('leaf_pattern') === 'stamp') form.setFieldValue('leaf_pattern', 'flat')
                }
                if (changed.has_outer_two_colors === false) form.setFieldValue('pvc_film_name_outer_2', '')
                if (changed.pvc_film_name_outer || changed.pvc_film_name_outer_2 || changed.has_outer_two_colors === false || changed.outer_panel_mode || changed.outer_panel_layout) {
                  const activeColors = form.getFieldValue('outer_panel_mode') === 'layout'
                    ? (form.getFieldValue('outer_panel_layout') || []).map((section: any) => section.film_name).filter(Boolean)
                    : [form.getFieldValue('pvc_film_name_outer'), form.getFieldValue('has_outer_two_colors') ? form.getFieldValue('pvc_film_name_outer_2') : ''].filter(Boolean)
                  if (!activeColors.includes(form.getFieldValue('falsh_framuga_color_source'))) {
                    form.setFieldValue('falsh_framuga_color_source', activeColors[0] || '')
                  }
                }
                if (changed.filenka_count) {
                  form.setFieldValue('filenka_glazed_positions', [])
                  form.setFieldValue('kovka_position', 'none')
                  form.setFieldValue('kovka_overlay', false)
                }
                if (changed.filenka_glazed_positions && changed.filenka_glazed_positions.length === 0) {
                  form.setFieldValue('kovka_position', 'none')
                  form.setFieldValue('kovka_overlay', false)
                }
                if (changed.kovka_position === 'none') form.setFieldValue('kovka_overlay', false)
                if (changed.inner_finish_kind) {
                  form.setFieldValue('mdf_inner_side', changed.inner_finish_kind === 'mdf')
                  form.setFieldValue('has_interior_cladding', changed.inner_finish_kind === 'interior')
                  if (changed.inner_finish_kind === 'interior' && !form.getFieldValue('interior_cladding_model_id')) {
                    const series = schema.interior_cladding[form.getFieldValue('interior_cladding_series') || 'pet']
                    form.setFieldValue('interior_cladding_model_id', series?.models?.[0]?.id)
                  }
                }
                if (changed.interior_cladding_series) {
                  const firstModel = schema.interior_cladding[changed.interior_cladding_series]?.models?.[0]
                  form.setFieldsValue({
                    interior_cladding_model_id: firstModel?.id,
                    interior_cladding_variant_idx: 0,
                    interior_cladding_color_idx: 0,
                  })
                }
                if (changed.interior_cladding_model_id) {
                  form.setFieldsValue({ interior_cladding_variant_idx: 0, interior_cladding_color_idx: 0 })
                }
                if (changed.lock_mechanism) form.setFieldValue('lock_brand', Object.keys(schema.lock_brands[changed.lock_mechanism] || {})[0])
                if (changed.lock2_mechanism) form.setFieldValue('lock2_brand', Object.keys(schema.lock_brands[changed.lock2_mechanism] || {})[0])
                const current = { ...form.getFieldsValue(), ...changed }
                if (!['thermo', 'termolux'].includes(current.door_type)) {
                  const construction = current.mdf_outer_side && current.mdf_inner_side
                    ? '2side_mdf'
                    : ['minvata', 'izovol'].includes(current.fill_type) ? 'welded' : 'bonded'
                  form.setFieldValue('construction_type', construction)
                }
                const currentOuterMdf = changed.outer_finish_kind ? changed.outer_finish_kind === 'mdf' : current.mdf_outer_side
                const currentInnerMdf = changed.inner_finish_kind ? changed.inner_finish_kind === 'mdf' : current.mdf_inner_side
                const fourRibsAllowed = !['thermo', 'termolux'].includes(current.door_type)
                  && !(currentOuterMdf && currentInnerMdf)
                  && ['minvata', 'izovol'].includes(current.fill_type)
                if (form.getFieldValue('rib_count') === 4 && !fourRibsAllowed) form.setFieldValue('rib_count', 3)
                const currentHasInnerSteel = changed.has_inner_steel_leaf ?? form.getFieldValue('has_inner_steel_leaf')
                if (!(currentOuterMdf && currentInnerMdf && currentHasInnerSteel)) {
                  form.setFieldValue('extra_corner_brackets', false)
                }
              }}
              onFinish={calculate}
            >
              <Col span={24} style={{ display: currentStep === 0 ? undefined : 'none' }}><Row gutter={12}>
                <Col xs={24} md={12}>
                  <Form.Item name="door_type" label="Тип двери" rules={[{ required: true }]}>
                    <Select options={Object.entries(schema.door_types).map(([value, label]) => ({ value, label }))} />
                  </Form.Item>
                </Col>
                <Col xs={12} md={6}><Form.Item name="width" label="Ширина, мм" rules={[{ required: true }]}><InputNumber min={100} max={5000} step={10} style={{ width: '100%' }} /></Form.Item></Col>
                <Col xs={12} md={6}><Form.Item name="height" label="Высота, мм" rules={[{ required: true }]}><InputNumber min={100} max={5000} step={10} style={{ width: '100%' }} /></Form.Item></Col>
                {['2k', '3k'].includes(doorType || '2k') && <Col xs={24} md={12}><Form.Item name="leaf_count" label="Двухпольная дверь" valuePropName="checked" getValueProps={(value) => ({ checked: value === 2 })} getValueFromEvent={(checked) => checked ? 2 : 1}><Switch checkedChildren="Два полотна" unCheckedChildren="Одно полотно" /></Form.Item></Col>}
                {leafCount === 2 && <>
                  <Col xs={12} md={8}><Form.Item name="width_2" label="Ширина второго полотна, мм"><InputNumber min={100} max={5000} step={10} style={{ width: '100%' }} /></Form.Item></Col>
                  <Col xs={12} md={8}><Form.Item name="hinge_count_2" label="Петли второго полотна"><Select options={schema.hinge_count_options.map((value) => ({ value, label: String(value) }))} /></Form.Item></Col>
                </>}
                {doorType === 'thermo' && <Col xs={24} md={8}><Form.Item name="contour_count" label="Количество контуров"><Select options={schema.thermo_contour_options.map((value) => ({ value, label: String(value) }))} /></Form.Item></Col>}
                <Col xs={12} md={8}><Form.Item name="batch_qty" label="Количество дверей" rules={[{ required: true }]}><InputNumber min={1} max={10000} style={{ width: '100%' }} /></Form.Item></Col>
                <Col xs={12} md={8}>
                  <Form.Item name="thickness_leaf" label="Сталь полотна, мм" rules={[{ required: true }]}>
                    <Select options={schema.steel_thickness_options.map((value) => ({ value, label: String(value) }))} />
                  </Form.Item>
                </Col>
                <Col xs={12} md={8}>
                  <Form.Item name="thickness_box" label="Сталь короба, мм" rules={[{ required: true }]}>
                    <Select options={schema.steel_thickness_options.map((value) => ({ value, label: String(value) }))} />
                  </Form.Item>
                </Col>
                <Col xs={24} md={12}>
                  <Form.Item name="leaf_thickness_mm" label="Толщина полотна, мм" rules={[{ required: true }]}>
                    <Select options={leafThicknessOptions.map((value) => ({ value, label: String(value) }))} />
                  </Form.Item>
                </Col>
                <Col xs={24} md={12}>
                  <Form.Item name="rib_count" label="Рёбра жёсткости полотна, шт">
                    <Select options={ribCountOptions.map((value) => ({ value, label: value === 0 ? 'Без рёбер' : String(value) }))} />
                  </Form.Item>
                  <Typography.Text type="secondary">Число рёбер влияет на металл и сварку (+100 ₽ за каждое). Четыре ребра доступны только для сварной конструкции.</Typography.Text>
                </Col>
                <Col xs={24} md={12}>
                  <Form.Item name="nalichnik_metal_mm" label={`Наличник короба, мм · база ${boxDimensionBase.nalichnik_metal_mm}`}>
                    <InputNumber min={30} max={150} step={5} precision={0} style={{ width: '100%' }} />
                  </Form.Item>
                  <Typography.Text type="secondary">Отклонение от базы меняет расход металла стоек и поперечины.</Typography.Text>
                </Col>
                <Col xs={24} md={12}>
                  <Form.Item name="threshold_height_mm" label={`Высота порога, мм · база ${boxDimensionBase.threshold_height_mm}`}>
                    <InputNumber min={20} max={100} step={1} precision={0} style={{ width: '100%' }} />
                  </Form.Item>
                  <Typography.Text type="secondary">Каждый миллиметр отклонения меняет расход металла порога вдвое.</Typography.Text>
                </Col>
                <Col xs={24} md={8}><Form.Item name="box_type" label="Короб"><Select disabled={doorType === 'thermo'} options={Object.entries(schema.box_options).map(([value, label]) => ({ value, label }))} /></Form.Item></Col>
                <Col xs={24} md={8}><Form.Item name="opening_side" label="Сторона открывания"><Select options={Object.entries(schema.opening_side_options).map(([value, label]) => ({ value, label }))} /></Form.Item></Col>
                <Col xs={24} md={8}><Form.Item name="opening" label="Направление открывания"><Select options={Object.entries(schema.opening_options).map(([value, label]) => ({ value, label }))} /></Form.Item></Col>
                <Col xs={24} md={12}>
                  <Form.Item name="fill_type" label="Наполнение" rules={[{ required: true }]}>
                    <Select options={Object.entries(schema.fill_types).map(([value, label]) => ({ value, label }))} />
                  </Form.Item>
                </Col>
                <Col xs={12} md={12}>
                  <Form.Item name="fill_density" label="Плотность, кг/м³" rules={[{ required: true }]}>
                    <Select options={fillDensityOptions.map((value) => ({ value, label: String(value) }))} />
                  </Form.Item>
                </Col>
                <Col xs={12} md={12}>
                  <Form.Item name="paint_type" label="Покрытие" rules={[{ required: true }]}>
                    <Select options={Object.entries(schema.paint_options).map(([value, label]) => ({ value, label }))} />
                  </Form.Item>
                  {paintType === 'custom_ral' && <Form.Item name="paint_custom_price" label="Цена краски по запросу, ₽/кг"><InputNumber min={0} max={5000} step={50} style={{ width: '100%' }} /></Form.Item>}
                </Col>
                </Row></Col>
                <Col span={24} style={{ display: currentStep === 1 ? undefined : 'none' }}><Row gutter={12}>
                <Col xs={24} md={12}>
                  {doorType !== 'termolux' ? <Form.Item name="outer_finish_kind" label="Наружная отделка"><Select options={[{ value: 'metal', label: 'Металл с узором' }, { value: 'mdf', label: 'МДФ-панель' }]} /></Form.Item> : <Alert type="info" showIcon message="Снаружи — филёнки термолюкса" />}
                  {outerFinishKind === 'metal' && doorType !== 'termolux' && <>
                    <Form.Item name="leaf_pattern" label="Узор полотна"><Select options={leafPatternOptions.map((pattern) => {
                      const price = pattern === 'texture' || !isStandardLeaf ? schema.leaf_pattern_labor.manual : schema.leaf_pattern_labor.auto_by_type[doorType || '2k']
                      const label = pattern === 'stamp' ? 'Штамп' : pattern === 'flat' ? 'Плоское полотно' : 'Тиснение'
                      return { value: pattern, label: `${label} · ${price} ₽` }
                    })} /></Form.Item>
                    {!isStandardLeaf && <Typography.Text type="secondary">На нестандартном размере штамп недоступен; применяется ручная гибка.</Typography.Text>}
                    {leafPattern === 'stamp' && <Form.Item name="leaf_stamp_count" label="Количество филёнок штампа"><Select options={schema.stamp_pattern_options.map((value) => ({ value, label: `${value}ф` }))} /></Form.Item>}
                  </>}
                  {outerMdf && <>
                    <Form.Item name="mdf_density_outer" label="Плотность наружной МДФ"><Select options={Object.entries(schema.mdf_density_options).map(([value, option]) => ({ value, label: option.label }))} /></Form.Item>
                    <Form.Item name="mdf_thickness_outer" label="Толщина наружной панели"><Select options={Object.entries(outerMdfThicknessPrices).map(([value, price]) => ({ value: Number(value), label: `${value} мм · ${new Intl.NumberFormat('ru-RU').format(price)} ₽/лист` }))} /></Form.Item>
                    <Form.Item name="outer_milling_level" label="Фрезеровка ЧПУ"><Select options={Object.entries(schema.cnc_milling_options).map(([value, option]) => ({ value, label: `${option.label} · ${option.price} ₽` }))} /></Form.Item>
                    {outerMillingLevel !== 'none' && <Form.Item name="uv_print_patina" label={`УФ-печать: патина/чернение (+${schema.uv_print_patina_price} ₽)`} valuePropName="checked"><Switch checkedChildren="Есть" unCheckedChildren="Нет" /></Form.Item>}
                    <Form.Item name="outer_panel_mode" label="Раскрой наружной панели">
                      <Select options={Object.entries(schema.outer_panel_mode_options || { single: 'Один цвет', layout: 'Несколько секций' }).map(([value, label]) => ({ value, label }))} />
                    </Form.Item>
                    {outerPanelMode === 'single'
                      ? <>
                        <Form.Item name="pvc_film_name_outer" label="Плёнка наружной панели"><Select allowClear placeholder="Без плёнки" options={schema.film_options.map((option) => ({ value: option.value, label: option.label }))} /></Form.Item>
                        <Form.Item name="has_outer_two_colors" label="Две отдельные наружные панели разных цветов" valuePropName="checked"><Switch checkedChildren="Есть" unCheckedChildren="Нет" /></Form.Item>
                        {hasOuterTwoColors && <Form.Item name="pvc_film_name_outer_2" label="Плёнка второй панели"><Select allowClear placeholder="Без плёнки" options={schema.film_options.map((option) => ({ value: option.value, label: option.label }))} /></Form.Item>}
                      </>
                      : <>
                        <Alert type="info" showIcon message={leafCount === 2 ? 'Схема относится к первому полотну. Для второго выберите плёнку ниже.' : 'Нарисуйте границы секций и назначьте плёнку каждой секции. Непокрытый остаток рассчитывается отдельно.'} style={{ marginBottom: 12 }} />
                        <Form.Item name="outer_panel_layout" label="Схема секций">
                          <DoorPanelLayoutEditor width={Number(doorWidth) || Number(schema.defaults.width) || 960} height={Number(doorHeight) || Number(schema.defaults.height) || 2050} filmOptions={schema.film_options} />
                        </Form.Item>
                      </>}
                    {leafCount === 2 && <Form.Item name="pvc_film_name_outer_leaf2" label="Плёнка наружной панели второго полотна"><Select allowClear placeholder="Без плёнки" options={schema.film_options.map((option) => ({ value: option.value, label: option.label }))} /></Form.Item>}
                    <Form.Item name="has_inner_steel_leaf" label="Внутренний стальной лист" valuePropName="checked"><Switch checkedChildren="Есть" unCheckedChildren="Нет" /></Form.Item>
                    {hasInnerSteelLeaf && <Form.Item name="thickness_leaf_inner" label="Толщина внутреннего листа, мм"><Select options={schema.steel_thickness_options.map((value) => ({ value, label: String(value) }))} /></Form.Item>}
                    {innerMdf && hasInnerSteelLeaf && <Form.Item name="extra_corner_brackets" label="Дополнительные уголки стоевой и поперечины (по 2 шт.)" valuePropName="checked"><Switch checkedChildren="Добавить" unCheckedChildren="Нет" /></Form.Item>}
                  </>}
                </Col>
                <Col xs={24} md={12}>
                  <Form.Item name="inner_finish_kind" label="Внутренняя отделка"><Select options={[{ value: 'metal', label: 'Металл' }, { value: 'mdf', label: 'Панель МДФ' }, { value: 'interior', label: 'Дизайн межкомнатной двери' }]} /></Form.Item>
                  {innerMdf && <Form.Item name="mdf_density_inner" label="Плотность внутренней МДФ"><Select options={Object.entries(schema.mdf_density_options).map(([value, option]) => ({ value, label: option.label }))} /></Form.Item>}
                  {innerMdf && <Form.Item name="mdf_thickness_inner" label="Толщина внутренней панели, мм"><Select options={Object.entries(innerMdfThicknessPrices).map(([value, price]) => ({ value: Number(value), label: `${value} мм · ${new Intl.NumberFormat('ru-RU').format(price)} ₽/лист` }))} /></Form.Item>}
                  {innerMdf && <Form.Item name="pvc_film_name_inner" label="Плёнка внутренней панели"><Select allowClear placeholder="Без плёнки" options={schema.film_options.map((option) => ({ value: option.value, label: option.label }))} /></Form.Item>}
                </Col>
                <Col span={24}><Divider orientation="horizontal" titlePlacement="start">Наличник и фальшфрамуга</Divider></Col>
                <Col xs={24} md={12}>
                  <Form.Item name="has_nalichnik_mdf" label="Комплект наличников из МДФ (верхний + 2 боковых)" valuePropName="checked"><Switch checkedChildren="Есть" unCheckedChildren="Нет" /></Form.Item>
                  {hasNalichnik && <>
                    <Form.Item name="nalichnik_film_name" label="Плёнка наличников"><Select allowClear placeholder="Без плёнки" options={schema.film_options.map((option) => ({ value: option.value, label: option.label }))} /></Form.Item>
                    <Row gutter={16}>
                      <Col xs={12}><Form.Item name="nalichnik_thickness_mm" label="Толщина МДФ"><Select options={schema.nalichnik_thickness_options.map((value) => ({ value, label: `${value} мм` }))} /></Form.Item></Col>
                      <Col xs={12}><Form.Item name="nalichnik_width_mm" label="Ширина, мм"><InputNumber min={20} max={200} step={5} style={{ width: '100%' }} /></Form.Item></Col>
                    </Row>
                    <Form.Item name="has_nalichnik_g_obraznyy" label="Г-образный профиль" valuePropName="checked"><Switch checkedChildren="Да" unCheckedChildren="Нет" /></Form.Item>
                    <Typography.Paragraph type="secondary">Если цвет наличника совпадает с наружной панелью, расчёт учитывает совместный пресс. Стоимость комплекта рассчитывается по выбранным размерам и материалу.</Typography.Paragraph>
                  </>}
                </Col>
                {outerMdf && doorType !== 'termolux' && <Col xs={24} md={12}>
                  <Form.Item name="has_falsh_framuga" label="Фальшфрамуга над дверью" valuePropName="checked"><Switch checkedChildren="Добавить" unCheckedChildren="Нет" /></Form.Item>
                  {hasFalshFramuga && <>
                    {outerPanelColors.length > 0
                      ? <Form.Item name="falsh_framuga_color_source" label="Цвет наружной панели"><Select options={outerPanelColors.map((value) => ({ value, label: value }))} /></Form.Item>
                      : <Alert type="info" showIcon message="Сначала выберите плёнку наружной панели." />}
                    <Row gutter={16}>
                      <Col xs={12}><Form.Item name="falsh_framuga_width_mm" label="Ширина, мм"><InputNumber min={0} max={3000} step={10} style={{ width: '100%' }} /></Form.Item></Col>
                      <Col xs={12}><Form.Item name="falsh_framuga_height_mm" label="Высота, мм"><InputNumber min={0} max={1500} step={10} style={{ width: '100%' }} /></Form.Item></Col>
                    </Row>
                    <Typography.Paragraph type="secondary">Декоративная накладка на стену над дверью повторяет цвет наружной МДФ-панели. Это не функциональная фрамуга.</Typography.Paragraph>
                  </>}
                </Col>}
                {innerFinishKind === 'interior' && <>
                  <Col span={24}><Divider orientation="horizontal" titlePlacement="start">Дизайн внутренней облицовки</Divider></Col>
                  <Col xs={24} md={12}>
                    <Form.Item name="interior_cladding_series" label="Серия">
                      <Select options={Object.entries(schema.interior_cladding).map(([value, series]) => ({ value, label: `${series.label} · ${series.style}, ${Math.round(series.price_share * 100)}% цены полотна` }))} />
                    </Form.Item>
                    {schema.interior_cladding[claddingSeries]?.hint && <Typography.Paragraph type="secondary">{schema.interior_cladding[claddingSeries].hint}</Typography.Paragraph>}
                  </Col>
                  <Col xs={24} md={12}>
                    <Form.Item name="interior_cladding_model_id" label="Модель">
                      <Select options={(schema.interior_cladding[claddingSeries]?.models || []).map((model) => ({
                        value: model.id,
                        label: model.variants.length
                          ? `${model.name} · от ${new Intl.NumberFormat('ru-RU').format(Math.min(...model.variants.map((item) => item.price)))} ₽`
                          : `${model.name} · ${new Intl.NumberFormat('ru-RU').format(model.price || 0)} ₽`,
                      }))} />
                    </Form.Item>
                  </Col>
                  {claddingPhotoUrl && <Col span={24}>
                    <Card size="small" title="Фото выбранной модели" style={{ maxWidth: 360 }}>
                      <Image src={claddingPhotoUrl} alt="Фото выбранной модели внутренней облицовки" style={{ width: '100%', maxHeight: 280, objectFit: 'contain' }} />
                    </Card>
                  </Col>}
                  {claddingModelId && (schema.interior_cladding[claddingSeries]?.models.find((model) => model.id === claddingModelId)?.variants.length || 0) > 0 && <Col xs={24} md={12}>
                    <Form.Item name="interior_cladding_variant_idx" label="Вариант">
                      <Select options={(schema.interior_cladding[claddingSeries]?.models.find((model) => model.id === claddingModelId)?.variants || []).map((variant, index) => ({ value: index, label: `${variant.label} · ${new Intl.NumberFormat('ru-RU').format(variant.price)} ₽` }))} />
                    </Form.Item>
                  </Col>}
                  {!!schema.interior_cladding[claddingSeries]?.colors.length && <Col xs={24} md={12}>
                    <Form.Item name="interior_cladding_color_idx" label="Цвет (на цену не влияет)">
                      <Select options={schema.interior_cladding[claddingSeries].colors.map((color, index) => ({ value: index, label: color }))} />
                    </Form.Item>
                  </Col>}
                  <Col span={24}><Divider orientation="horizontal" titlePlacement="start">Зеркало на облицовке</Divider></Col>
                  <Col xs={24} md={8}><Form.Item name="cladding_has_mirror" label="Добавить зеркало 4 мм" valuePropName="checked"><Switch checkedChildren="Есть" unCheckedChildren="Нет" /></Form.Item></Col>
                  {hasCladdingMirror && <>
                    <Col xs={12} md={8}><Form.Item name="cladding_mirror_width_mm" label="Ширина зеркала, мм" rules={[{ required: true }]}><InputNumber min={1} max={3000} step={10} style={{ width: '100%' }} /></Form.Item></Col>
                    <Col xs={12} md={8}><Form.Item name="cladding_mirror_height_mm" label="Высота зеркала, мм" rules={[{ required: true }]}><InputNumber min={1} max={3000} step={10} style={{ width: '100%' }} /></Form.Item></Col>
                    {schema.interior_cladding[claddingSeries]?.style === 'Щитовая' && <Col xs={24} md={12}>
                      <Form.Item name="cladding_mirror_edge" label="Обработка кромки зеркала"><Select options={Object.entries(schema.cladding_mirror.edge_options).map(([value, option]) => ({ value, label: `${option.label} · ${option.price_per_m} ₽/м` }))} /></Form.Item>
                    </Col>}
                  </>}
                </>}
                {doorType === 'termolux' && <>
                  <Col span={24}><Divider orientation="horizontal" titlePlacement="start">Филёнки, стекло и ковка</Divider></Col>
                  <Col xs={24} md={8}><Form.Item name="filenka_count" label="Количество филёнок"><Select options={schema.filenka_options.map((value) => ({ value, label: String(value) }))} /></Form.Item></Col>
                  <Col span={24}>
                    {schema.filenka_positions_by_count[String(filenkaCount)]?.length ? <Form.Item name="filenka_glazed_positions" label={`Стеклопакет (около ${schema.glazing_price_per_m2.toLocaleString('ru-RU')} ₽/м²)`}>
                      <Checkbox.Group options={schema.filenka_positions_by_count[String(filenkaCount)].map((position) => ({ value: position.value, label: `${position.label} · ${position.width_mm}×${position.height_mm} мм` }))} />
                    </Form.Item> : <Alert type="info" showIcon message="Для этой раскладки остекление не предусмотрено" />}
                  </Col>
                  {!!glazedPositions.length && <>
                    <Col xs={24} md={12}><Form.Item name="kovka_position" label="Декоративная ковка"><Select options={Object.entries(schema.kovka_options).map(([value, label]) => ({ value, label }))} /></Form.Item></Col>
                    {filenkaCount === 10 && kovkaPosition !== 'none' && <Col xs={24} md={12}><Form.Item name="kovka_overlay" label="Накладная ковка, лист 5 мм" valuePropName="checked"><Switch checkedChildren="Добавить" unCheckedChildren="Нет" /></Form.Item></Col>}
                  </>}
                  <Col span={24}><Typography.Text type="secondary">Цена трубы и листа для ковки в текущем справочнике не подтверждена; расчёт показывает эти статьи отдельно.</Typography.Text></Col>
                </>}
                {doorType !== 'termolux' && <>
                  <Col span={24}><Divider orientation="horizontal" titlePlacement="start">Стеклопакет</Divider></Col>
                  <Col xs={24} md={12}><Form.Item name="has_glazing" label="Добавить стеклопакет" valuePropName="checked"><Switch checkedChildren="Есть" unCheckedChildren="Нет" /></Form.Item></Col>
                  {hasGlazing && <>
                    <Col xs={12} md={6}><Form.Item name="glazing_width_mm" label="Ширина стеклопакета, мм"><InputNumber min={0} max={3000} step={10} style={{ width: '100%' }} /></Form.Item></Col>
                    <Col xs={12} md={6}><Form.Item name="glazing_height_mm" label="Высота стеклопакета, мм"><InputNumber min={0} max={3000} step={10} style={{ width: '100%' }} /></Form.Item></Col>
                    <Col xs={24} md={12}><Form.Item name="glazing_facet" label={`Фацет (+${schema.glazing_facet_surcharge.toLocaleString('ru-RU')} ₽)`} valuePropName="checked"><Switch checkedChildren="Да" unCheckedChildren="Нет" /></Form.Item></Col>
                    <Col xs={24} md={12}><Form.Item name="glazing_kovka" label={`Внутренняя ковка (+${schema.glazing_kovka_surcharge.toLocaleString('ru-RU')} ₽)`} valuePropName="checked"><Switch checkedChildren="Да" unCheckedChildren="Нет" /></Form.Item></Col>
                  </>}
                </>}
                </Row></Col>
                <Col span={24} style={{ display: currentStep === 2 ? undefined : 'none' }}><Row gutter={12}>
                <Col span={24}><Divider orientation="horizontal" titlePlacement="start">Замки и фурнитура</Divider></Col>
                <Col xs={24} md={8}>
                  <Form.Item name="lock_mechanism" label="Механизм основного замка"><Select options={[{ value: 'suvald', label: 'Сувальдный' }, { value: 'cylinder', label: 'Цилиндровый' }]} /></Form.Item>
                </Col>
                <Col xs={24} md={8}>
                  <Form.Item name="lock_brand" label="Основной замок"><Select options={Object.entries(schema.lock_brands[lockMechanism] || {}).map(([value, label]) => ({ value, label }))} /></Form.Item>
                </Col>
                <Col xs={24} md={8}>
                  {!!schema.lock_lengths_by_type[doorType || '2k']?.length && <Form.Item name="lock_length" label="Усилитель замка"><Select options={schema.lock_lengths_by_type[doorType || '2k'].map((value) => ({ value, label: value }))} /></Form.Item>}
                </Col>
                {lockMechanism === 'cylinder' && <>
                  <Col xs={24} md={8}><Form.Item name="cylinder_mechanism" label="Цилиндровый механизм"><Select options={Object.entries(schema.cylinder_options).map(([value, label]) => ({ value, label }))} /></Form.Item></Col>
                  <Col xs={24} md={8}><Form.Item name="cylinder_mechanism_type" label="Задняя часть цилиндра"><Select options={[{ value: 'key', label: 'Ключ-ключ' }, { value: 'shaft', label: 'Ключ-шток' }, { value: 'knob', label: 'Ключ-вертушка' }]} /></Form.Item></Col>
                  {cylinderType === 'shaft' && <Col xs={24} md={8}><Form.Item name="cylinder_turntable" label="Вертушка на шток"><Select options={Object.entries(schema.cylinder_turntable_options).map(([value, label]) => ({ value, label }))} /></Form.Item></Col>}
                </>}
                <Col xs={24} md={8}><Form.Item name="handle_finish" label="Ручка"><Select options={Object.entries(schema.handle_options).map(([value, label]) => ({ value, label }))} /></Form.Item></Col>
                <Col xs={24} md={8}><Form.Item name="hinge_type" label="Тип петель"><Select options={Object.entries(schema.hinge_options).map(([value, label]) => ({ value, label }))} /></Form.Item></Col>
                <Col xs={24} md={8}><Form.Item name="hinge_count" label="Количество петель"><Select options={schema.hinge_count_options.map((value) => ({ value, label: String(value) }))} /></Form.Item></Col>
                <Col xs={24} md={8}><Form.Item name="has_peephole" label="Глазок" valuePropName="checked"><Switch checkedChildren="Есть" unCheckedChildren="Нет" /></Form.Item>
                  {hasPeephole && <Form.Item name="peephole" label="Модель глазка"><Select options={Object.entries(schema.peephole_options).map(([value, label]) => ({ value, label }))} /></Form.Item>}
                </Col>
                <Col xs={24} md={8}><Form.Item name="has_turn_knob" label="Поворотник" valuePropName="checked"><Switch checkedChildren="Есть" unCheckedChildren="Нет" /></Form.Item>
                  {hasTurnKnob && <Form.Item name="turn_knob_finish" label="Модель поворотника"><Select options={Object.entries(schema.turn_knob_options).map(([value, label]) => ({ value, label }))} /></Form.Item>}
                </Col>
                <Col xs={24} md={8}><Form.Item name="has_bolt" label="Задвижка" valuePropName="checked"><Switch checkedChildren="Есть" unCheckedChildren="Нет" /></Form.Item>
                  {hasBolt && <Form.Item name="bolt_type" label="Тип задвижки"><Select options={Object.entries(schema.bolt_options).map(([value, label]) => ({ value, label }))} /></Form.Item>}
                </Col>
                <Col xs={24} md={12}><Form.Item name="armor_outer_choice" label="Броня или накладка снаружи"><Select options={schema.armor_side_options} /></Form.Item></Col>
                <Col xs={24} md={12}><Form.Item name="armor_inner_choice" label="Броня или накладка изнутри"><Select options={schema.armor_side_options} /></Form.Item></Col>
                <Col xs={24} md={12}><Form.Item name="weatherstrip" label="Уплотнитель"><Select options={Object.entries(schema.weatherstrip_options).map(([value, label]) => ({ value, label }))} /></Form.Item></Col>
                <Col xs={24} md={12}><Form.Item name="second_lock" label="Дополнительный замок" valuePropName="checked"><Switch checkedChildren="Добавить" unCheckedChildren="Нет" /></Form.Item></Col>
                {secondLock && <>
                  <Col xs={24} md={12}><Form.Item name="lock2_mechanism" label="Механизм дополнительного замка"><Select options={[{ value: 'suvald', label: 'Сувальдный' }, { value: 'cylinder', label: 'Цилиндровый' }]} /></Form.Item></Col>
                  <Col xs={24} md={12}><Form.Item name="lock2_brand" label="Дополнительный замок"><Select options={Object.entries(schema.lock_brands[secondLockMechanism] || {}).map(([value, label]) => ({ value, label }))} /></Form.Item></Col>
                  {secondLockMechanism === 'cylinder' && <Col xs={24} md={12}><Form.Item name="cylinder_mechanism_2" label="Цилиндровый механизм дополнительного замка"><Select options={Object.entries(schema.cylinder_options).map(([value, label]) => ({ value, label }))} /></Form.Item></Col>}
                </>}
                </Row></Col>
                <Col span={24} style={{ display: currentStep === 3 ? undefined : 'none' }}><Row gutter={12}>
                <Col span={24}><Divider orientation="horizontal" titlePlacement="start">Расходы и цена</Divider></Col>
                <Col xs={12} md={8}><Form.Item name="paint_kg" label="Расход краски, кг"><InputNumber min={0} max={5} step={0.1} style={{ width: '100%' }} /></Form.Item></Col>
                <Col xs={12} md={8}><Form.Item name="fill_volume_m3" label="Объём наполнения, м³"><InputNumber min={0} max={5} step={0.01} style={{ width: '100%' }} /></Form.Item></Col>
                <Col xs={12} md={8}><Form.Item name="margin_percent" label="Наценка, %"><InputNumber min={0} max={500} step={1} style={{ width: '100%' }} /></Form.Item></Col>
                <Col xs={12} md={8}><Form.Item name="overhead" label="Накладные расходы, ₽"><InputNumber min={0} max={1000000} step={100} style={{ width: '100%' }} /></Form.Item></Col>
                <Col xs={24} md={16}><Form.Item name="lock_area_insulation" label="Утепление замковых скважин" valuePropName="checked"><Switch checkedChildren="Включено" unCheckedChildren="Выключено" /></Form.Item></Col>
              </Row></Col>
              <Space className="entrance-calculator-step-actions" style={{ width: '100%', justifyContent: 'space-between', marginTop: 8 }}>
                <Button disabled={currentStep === 0} onClick={() => setCurrentStep((step) => Math.max(0, step - 1))}>Назад</Button>
                {currentStep < stepItems.length - 1
                  ? <Button type="primary" onClick={advanceStep}>Далее</Button>
                  : <Button type="primary" htmlType="submit" icon={<CalculatorOutlined />} loading={calculating} disabled={!schema?.can_calculate}>Рассчитать</Button>}
              </Space>
            </Form>
          </Card>
        </Col>

        <Col xs={24} xl={9}>
          <Card className="entrance-calculator-summary" title="Расчёт и сводка" style={{ minHeight: 300 }}>
            {schema && !schema.can_calculate && <Alert type="info" showIcon message="Доступен просмотр параметров" description="Для расчёта и сохранения результата попросите администратора компании включить право «Расчёт входных дверей»." style={{ marginBottom: 16 }} />}
            {resultStale && <Alert type="warning" showIcon message="Параметры изменены" description="Показан предыдущий расчёт. Пересчитайте дверь, чтобы обновить цену." style={{ marginBottom: 16 }} />}
            {calculating && <div role="status" aria-live="polite" style={{ textAlign: 'center', padding: 32 }}><Spin tip="Считаем стоимость…" /></div>}
            {!calculating && !calculation && <Alert type="info" showIcon message="Заполните параметры и нажмите «Рассчитать»" />}
            {submittedParams && <Descriptions title="Проверьте конфигурацию" size="small" column={1} style={{ marginBottom: 16 }}>
              <Descriptions.Item label="Дверь">
                {schema.door_types[submittedParams.door_type] || submittedParams.door_type} · {submittedParams.width}{submittedParams.leaf_count === 2 ? ` + ${submittedParams.width_2}` : ''} × {submittedParams.height} мм · {submittedParams.batch_qty} шт.
              </Descriptions.Item>
              <Descriptions.Item label="Наружная отделка">
                {submittedParams.door_type === 'termolux'
                  ? `Термолюкс · ${submittedParams.filenka_count} филёнок${submittedParams.filenka_glazed_positions?.length ? ` · стекло: ${submittedParams.filenka_glazed_positions.join(', ')}` : ''}`
                  : submittedParams.outer_finish_kind === 'mdf'
                    ? `МДФ ${schema.mdf_density_options[submittedParams.mdf_density_outer]?.label || ''}, ${submittedParams.mdf_thickness_outer} мм${submittedParams.outer_panel_mode === 'layout' ? ` · секций: ${(submittedParams.outer_panel_layout || []).filter((section: any) => !section.is_remainder).length}, цветов: ${[...new Set((submittedParams.outer_panel_layout || []).map((section: any) => section.film_name).filter(Boolean))].length}` : `${submittedParams.pvc_film_name_outer ? ` · ${submittedParams.pvc_film_name_outer}` : ''}${submittedParams.has_outer_two_colors ? ' · вторая цветная панель' : ''}`}${submittedParams.leaf_count === 2 && submittedParams.pvc_film_name_outer_leaf2 ? ` · 2-е полотно: ${submittedParams.pvc_film_name_outer_leaf2}` : ''}`
                    : `Металл · ${{ stamp: 'штамп', flat: 'плоский', texture: 'тиснение' }[submittedParams.leaf_pattern as 'stamp' | 'flat' | 'texture'] || 'узор'}`}
              </Descriptions.Item>
              <Descriptions.Item label="Внутренняя отделка">
                {submittedParams.inner_finish_kind === 'interior'
                  ? `${schema.interior_cladding[submittedParams.interior_cladding_series]?.label || ''} · ${schema.interior_cladding[submittedParams.interior_cladding_series]?.models.find((model) => model.id === submittedParams.interior_cladding_model_id)?.name || ''}`
                  : submittedParams.inner_finish_kind === 'mdf'
                    ? `МДФ ${schema.mdf_density_options[submittedParams.mdf_density_inner]?.label || ''}, ${submittedParams.mdf_thickness_inner} мм${submittedParams.pvc_film_name_inner ? ` · ${submittedParams.pvc_film_name_inner}` : ''}`
                    : 'Металл'}
              </Descriptions.Item>
              <Descriptions.Item label="Наполнение и покраска">
                {`${schema.fill_types[submittedParams.fill_type] || submittedParams.fill_type} · ${submittedParams.fill_density} кг/м³ · ${schema.paint_options[submittedParams.paint_type] || submittedParams.paint_type}`}
              </Descriptions.Item>
              <Descriptions.Item label="Фурнитура">
                {`${submittedParams.lock_mechanism === 'suvald' ? 'Сувальдный' : 'Цилиндровый'} замок · ${schema.lock_brands[submittedParams.lock_mechanism]?.[submittedParams.lock_brand] || submittedParams.lock_brand}${submittedParams.second_lock ? ' + дополнительный замок' : ''}`}
              </Descriptions.Item>
              {(submittedParams.has_nalichnik_mdf || submittedParams.has_falsh_framuga) && <Descriptions.Item label="Дополнительно">
                {[
                  submittedParams.has_nalichnik_mdf && `Наличники ${submittedParams.nalichnik_width_mm} мм, МДФ ${submittedParams.nalichnik_thickness_mm} мм${submittedParams.nalichnik_film_name ? ` · ${submittedParams.nalichnik_film_name}` : ''}`,
                  submittedParams.has_falsh_framuga && `Фальшфрамуга ${submittedParams.falsh_framuga_width_mm}×${submittedParams.falsh_framuga_height_mm} мм${submittedParams.falsh_framuga_color_source ? ` · ${submittedParams.falsh_framuga_color_source}` : ''}`,
                ].filter(Boolean).join(' · ')}
              </Descriptions.Item>}
            </Descriptions>}
            {!calculating && result?.blocked && <Alert type="warning" showIcon message="Эта конфигурация требует индивидуального расчёта" description={result.reason === 'nonstandard_size' ? 'Для нестандартного размера цена автоматически не рассчитывается.' : 'Проверьте комплектацию двери.'} />}
            {!calculating && result && !result.blocked && <>
              <Row gutter={16} style={{ marginBottom: 20 }}>
                <Col span={12}><Statistic title="Себестоимость" value={result.total_cost || 0} suffix="₽" formatter={(value) => new Intl.NumberFormat('ru-RU').format(Number(value))} /></Col>
                <Col span={12}><Statistic title="Цена продажи" value={result.selling_price || 0} suffix="₽" formatter={(value) => new Intl.NumberFormat('ru-RU').format(Number(value))} /></Col>
              </Row>
              <Descriptions size="small" column={2} style={{ marginBottom: 16 }}>
                <Descriptions.Item label="Наценка">{result.margin_percent ?? '—'}%</Descriptions.Item>
                <Descriptions.Item label="Сумма наценки">{money(result.margin)}</Descriptions.Item>
                <Descriptions.Item label="Накладные расходы">{money(result.overhead)}</Descriptions.Item>
                <Descriptions.Item label="Партия">{submittedParams?.batch_qty || 1} шт.</Descriptions.Item>
              </Descriptions>
              <Collapse items={[{ key: 'details', label: `Статьи расчёта · ${articleRows.length}`, children: <Table
                size="small"
                pagination={false}
                scroll={{ x: true, y: 320 }}
                dataSource={articleRows}
                columns={[
                  { title: 'Статья', dataIndex: 'name', key: 'name' },
                  { title: 'Пояснение', dataIndex: 'unit', key: 'unit', responsive: ['md'] },
                  { title: 'Сумма', dataIndex: 'sum', key: 'sum', align: 'right', width: 130, render: money },
                ]}
              /> }]} />
              <Space style={{ marginTop: 12 }} wrap>
                <Typography.Text type="secondary">Расчёт выполнен по текущим ценам компании.</Typography.Text>
                {schema.can_calculate && <Button
                  icon={<SaveOutlined />}
                  loading={savingHistory}
                  disabled={resultStale}
                  title={resultStale ? 'Сначала пересчитайте параметры и проверьте актуальную цену' : undefined}
                  onClick={saveHistory}
                >Сохранить расчёт</Button>}
              </Space>
            </>}
          </Card>
        </Col>
      </Row>
      <Space style={{ marginTop: 12 }} wrap>
        {schema.can_view_history && <Button icon={<HistoryOutlined />} onClick={openHistory}>История расчётов</Button>}
        {schema.can_view_prices && <Button icon={<SettingOutlined />} onClick={openPriceManager}>Прайс калькулятора{schema.can_manage_prices ? '' : ' · просмотр'}</Button>}
      </Space>
      <Modal title="История расчётов входных дверей" open={historyOpen} onCancel={() => setHistoryOpen(false)} footer={null} width={920}>
        <Table
          rowKey="id"
          size="small"
          loading={historyLoading}
          dataSource={historyRows}
          pagination={{ pageSize: 10 }}
          scroll={{ x: true }}
          columns={[
            { title: 'Дата', dataIndex: 'calculation_date', key: 'calculation_date', width: 160, render: (value: string) => value ? new Date(value).toLocaleString('ru-RU') : '—' },
            { title: 'Дверь', key: 'door', render: (_, row) => `${schema.door_types[row.door_type] || row.door_type} · ${row.width} × ${row.height} мм · ${row.batch_qty} шт.` },
            { title: 'Цена продажи', dataIndex: 'selling_price', key: 'selling_price', align: 'right' as const, width: 140, render: money },
            { title: 'Автор', dataIndex: 'user_name', key: 'user_name', width: 150, render: (value: string) => value || '—' },
            { title: '', key: 'action', width: 110, render: (_, row) => <Button size="small" onClick={() => loadSavedCalculation(row.id)}>Открыть</Button> },
          ]}
        />
      </Modal>
      <Modal title="Цены входного калькулятора" open={priceManagerOpen} onCancel={() => setPriceManagerOpen(false)} footer={null} width={1080}>
        <Space style={{ width: '100%', marginBottom: 12 }} wrap>
          <Input.Search placeholder="Найти цену или группу" allowClear onChange={(event) => setPriceQuery(event.target.value)} style={{ width: 300 }} />
          <Select
            allowClear
            placeholder="Все группы"
            value={priceGroup}
            onChange={setPriceGroup}
            options={priceGroups.map((group) => ({ value: group, label: group }))}
            style={{ width: 280 }}
          />
          <Typography.Text type="secondary">Изменение применяется к новым расчётам.</Typography.Text>
        </Space>
        <Table
          rowKey="key"
          size="small"
          loading={priceLoading}
          dataSource={visiblePriceRows}
          pagination={{ pageSize: 15, showSizeChanger: false }}
          scroll={{ x: 820, y: 460 }}
          columns={[
            { title: 'Позиция', dataIndex: 'label', key: 'label', width: 260 },
            { title: 'Группа', dataIndex: 'group', key: 'group', width: 230 },
            { title: 'Цена', key: 'value', width: 170, render: (_, row) => <InputNumber disabled={!schema.can_manage_prices} min={0} max={1_000_000_000} precision={2} value={priceDrafts[row.key] ?? row.value} onChange={(value) => setPriceDrafts((drafts) => ({ ...drafts, [row.key]: Number(value ?? 0) }))} style={{ width: '100%' }} /> },
            { title: 'Ед.', dataIndex: 'unit', key: 'unit', width: 95 },
            { title: '', key: 'actions', width: 175, render: (_, row) => <Space>
              {schema.can_manage_prices && <Button size="small" type="primary" loading={savingPriceKey === row.key} disabled={priceDrafts[row.key] == null || priceDrafts[row.key] === row.value} onClick={() => savePrice(row.key)}>Сохранить</Button>}
              {schema.can_manage_prices && row.is_override && <Button size="small" loading={savingPriceKey === row.key} onClick={() => resetPrice(row.key)}>Сбросить</Button>}
            </Space> },
          ]}
        />
        <Collapse style={{ marginTop: 12 }} items={[{ key: 'history', label: `История изменения цен · ${priceHistoryRows.length}`, children: <Table
          rowKey={(row) => `${row.source}-${row.id}`}
          size="small"
          pagination={{ pageSize: 8, showSizeChanger: false }}
          dataSource={priceHistoryRows}
          columns={[
            { title: 'Дата', dataIndex: 'changed_at', key: 'changed_at', width: 160, render: (value: string) => value ? new Date(value).toLocaleString('ru-RU') : '—' },
            { title: 'Ключ', dataIndex: 'key', key: 'key' },
            { title: 'Было', dataIndex: 'old_value', key: 'old_value', align: 'right' as const, render: money },
            { title: 'Стало', dataIndex: 'new_value', key: 'new_value', align: 'right' as const, render: money },
            { title: 'Автор', dataIndex: 'changed_by_name', key: 'changed_by_name', render: (value: string) => value || '—' },
          ]}
        /> }]} />
      </Modal>
    </main>
  )
}
