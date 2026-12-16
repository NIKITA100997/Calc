import React, { useState } from 'react'
import {
  Modal,
  Tabs,
  Table,
  Button,
  Row,
  Col,
  Card,
  Statistic,
  Tag,
  Typography,
  Space,
  message,
  Spin,
} from 'antd'
import {
  DownloadOutlined,
  AppstoreOutlined,
  LockOutlined,
  BgColorsOutlined,
  BuildOutlined,
  UnorderedListOutlined,
} from '@ant-design/icons'
import { api } from '../api'

const { Text, Title } = Typography

interface MaterialsSummaryModalProps {
  open: boolean
  onClose: () => void
  orderIds: number[]
}

export default function MaterialsSummaryModal({
  open,
  onClose,
  orderIds,
}: MaterialsSummaryModalProps) {
  const [loading, setLoading] = useState(false)
  const [downloading, setDownloading] = useState(false)
  const [summaryData, setSummaryData] = useState<any | null>(null)

  // Загрузка данных ведомости при открытии
  React.useEffect(() => {
    if (open && orderIds.length > 0) {
      setLoading(true)
      api
        .post('/api/orders/materials-summary', { order_ids: orderIds })
        .then((res) => {
          setSummaryData(res.data)
        })
        .catch((err) => {
          message.error('Ошибка расчета материалов: ' + (err.response?.data?.detail || err.message))
        })
        .finally(() => {
          setLoading(false)
        })
    } else {
      setSummaryData(null)
    }
  }, [open, orderIds])

  // Скачивание Excel-файла ведомости
  const handleDownloadExcel = async () => {
    setDownloading(true)
    try {
      const response = await api.post(
        '/api/orders/materials-summary/export-xlsx',
        { order_ids: orderIds },
        { responseType: 'blob' }
      )
      const blob = new Blob([response.data], {
        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      })
      const url = window.URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `Сводная_ведомость_материалов_${new Date().toISOString().slice(0, 10)}.xlsx`
      document.body.appendChild(link)
      link.click()
      document.body.removeChild(link)
      window.URL.revokeObjectURL(url)
      message.success('Ведомость материалов успешно выгружена в Excel!')
    } catch (err: any) {
      message.error('Ошибка выгрузки Excel: ' + (err.response?.data?.detail || err.message))
    } finally {
      setDownloading(false)
    }
  }

  const kpi = summaryData?.kpi || {}

  // Преобразуем металл в плоский массив для таблицы
  const metalRows: any[] = []
  if (summaryData?.metal) {
    Object.entries(summaryData.metal).forEach(([_, val]: [string, any]) => {
      const sheets = val.sheets || {}
      Object.entries(sheets).forEach(([lengthM, count]: [string, any]) => {
        const th = val.thickness || 1.2
        const lm = parseFloat(lengthM)
        const cnt = parseFloat(count)
        const weight = cnt * lm * 1.25 * (th / 1000.0) * 7850.0
        metalRows.push({
          key: `${val.type}_${th}_${lm}`,
          type: val.type,
          thickness: th,
          length_m: lm,
          sheets_count: cnt,
          width_m: 1.25,
          weight_kg: weight,
        })
      })
    })
  }

  // Вкладка 1: Металлопрокат
  const renderMetalTab = () => (
    <Table
      dataSource={metalRows}
      pagination={false}
      size="small"
      columns={[
        { title: 'Марка / Тип стали', dataIndex: 'type', key: 'type', render: (t) => <Text strong>{t}</Text> },
        { title: 'Толщина', dataIndex: 'thickness', key: 'thickness', width: 100, align: 'center', render: (t) => `${t} мм` },
        { title: 'Длина листа', dataIndex: 'length_m', key: 'length_m', width: 120, align: 'center', render: (l) => `${l} м` },
        { title: 'Ширина', dataIndex: 'width_m', key: 'width_m', width: 90, align: 'center', render: (w) => `${w} м` },
        {
          title: 'Количество листов',
          dataIndex: 'sheets_count',
          key: 'sheets_count',
          width: 170,
          align: 'right',
          render: (c) => <Tag color="blue" style={{ fontSize: 13, padding: '2px 8px' }}>{Number(c).toFixed(2)} шт.</Tag>,
        },
        {
          title: 'Вес металла',
          dataIndex: 'weight_kg',
          key: 'weight_kg',
          width: 140,
          align: 'right',
          render: (w) => <Text strong>{Number(w).toLocaleString('ru-RU', { maximumFractionDigits: 1 })} кг</Text>,
        },
      ]}
      summary={() => (
        <Table.Summary.Row style={{ background: '#fafafa', fontWeight: 'bold' }}>
          <Table.Summary.Cell index={0} colSpan={4}>ИТОГО МЕТАЛЛОПРОКАТ:</Table.Summary.Cell>
          <Table.Summary.Cell index={1} align="right">
            {metalRows.reduce((acc, r) => acc + r.sheets_count, 0).toFixed(2)} шт.
          </Table.Summary.Cell>
          <Table.Summary.Cell index={2} align="right">
            {metalRows.reduce((acc, r) => acc + r.weight_kg, 0).toLocaleString('ru-RU', { maximumFractionDigits: 1 })} кг
          </Table.Summary.Cell>
        </Table.Summary.Row>
      )}
    />
  )

  // Вкладка 2: Замки и фурнитура
  const renderHardwareTab = () => (
    <Table
      dataSource={summaryData?.hardware || []}
      rowKey="code"
      pagination={false}
      size="small"
      columns={[
        { title: 'Категория', dataIndex: 'category', key: 'category', width: 180, render: (c) => <Tag color="geekblue">{c}</Tag> },
        { title: 'Наименование комплектующего', dataIndex: 'name', key: 'name', render: (n) => <Text strong>{n}</Text> },
        { title: 'Код / Артикул', dataIndex: 'code', key: 'code', width: 140, render: (cd) => <code>{cd}</code> },
        {
          title: 'Потребность',
          dataIndex: 'qty',
          key: 'qty',
          width: 140,
          align: 'right',
          render: (q: any, r: any) => (
            <Space>
              <Text strong style={{ fontSize: 14, color: '#1890ff' }}>{q}</Text>
              <Text type="secondary">{r.unit}</Text>
            </Space>
          ),
        },
      ]}
    />
  )

  // Вкладка 3: Остекление
  const renderGlazingTab = () => {
    const glList = summaryData?.glazing || []
    if (glList.length === 0) {
      return (
        <div style={{ padding: '30px', textAlign: 'center', color: '#8c8c8c' }}>
          В выбранных заказах нет позиций с противопожарным остеклением.
        </div>
      )
    }
    return (
      <Table
        dataSource={glList}
        rowKey={(_, idx) => String(idx)}
        pagination={false}
        size="small"
        columns={[
          { title: 'Заказ', dataIndex: 'order_title', key: 'order_title', width: 180 },
          { title: 'Изделие', dataIndex: 'door_desc', key: 'door_desc' },
          {
            title: 'Габариты (Ш х В)',
            key: 'dims',
            width: 140,
            align: 'center',
            render: (_: any, r: any) => `${r.glass_width} × ${r.glass_height} мм`,
          },
          { title: 'Формула / Огнестойкость', dataIndex: 'formula', key: 'formula', render: (f) => <Tag color="orange">{f}</Tag> },
          { title: 'Рамка под стекло', dataIndex: 'frame', key: 'frame' },
          {
            title: 'Количество',
            dataIndex: 'qty',
            key: 'qty',
            width: 120,
            align: 'right',
            render: (q) => <Text strong>{q} шт.</Text>,
          },
        ]}
      />
    )
  }

  // Вкладка 4: Краска RAL и уплотнители
  const renderPaintAndSealsTab = () => {
    const seals = summaryData?.seals || {}
    const insul = summaryData?.insulation || {}
    const paintList = summaryData?.paint || []

    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
        <Card title="Порошковая окраска по каталогу RAL" size="small">
          <Table
            dataSource={paintList}
            rowKey={(r: any) => `${r.ral}_${r.surface}`}
            pagination={false}
            size="small"
            columns={[
              { title: 'Цвет по RAL', dataIndex: 'ral', key: 'ral', width: 160, render: (r) => <Tag color="magenta" style={{ fontSize: 13 }}>{r}</Tag> },
              { title: 'Фактура поверхности', dataIndex: 'surface', key: 'surface', render: (s) => <Text>{s}</Text> },
              {
                title: 'Площадь окраски',
                dataIndex: 'area_m2',
                key: 'area_m2',
                width: 160,
                align: 'right',
                render: (a) => `${Number(a).toFixed(1)} м²`,
              },
              {
                title: 'Расход порошковой краски',
                dataIndex: 'paint_kg',
                key: 'paint_kg',
                width: 200,
                align: 'right',
                render: (p) => <Text strong style={{ color: '#52c41a' }}>{Number(p).toFixed(1)} кг</Text>,
              },
            ]}
          />
        </Card>

        <Card title="Уплотнители, погонаж и минераловатное заполнение" size="small">
          <Row gutter={[16, 16]}>
            <Col span={12}>
              <Card type="inner" title="Терморасширяющаяся лента (противопожарная)">
                <Statistic
                  value={seals.thermo?.meters || 0}
                  precision={1}
                  suffix="п.м."
                  valueStyle={{ color: '#cf1322' }}
                />
                <Text type="secondary">Огнестойкий контур коробки (+5% технологический нахлест)</Text>
              </Card>
            </Col>
            <Col span={12}>
              <Card type="inner" title="Резиновый трубчатый D-уплотнитель">
                <Statistic
                  value={(seals.rubber_d?.meters || 0) + (seals.rubber_d_leaf?.meters || 0)}
                  precision={1}
                  suffix="п.м."
                  valueStyle={{ color: '#1890ff' }}
                />
                <Text type="secondary">1-й и 2-й контуры притвора полотна и коробки</Text>
              </Card>
            </Col>
            <Col span={12}>
              <Card type="inner" title="Минераловатная плита ДПМ (110-130 кг/м³)">
                <Statistic
                  value={insul.dpm?.m3 || 0}
                  precision={2}
                  suffix="м³"
                />
                <Text type="secondary">Вес: {Number(insul.dpm?.kg || 0).toFixed(1)} кг (для ПП-дверей EI60)</Text>
              </Card>
            </Col>
            <Col span={12}>
              <Card type="inner" title="Полиуретановый клей для минплиты">
                <Statistic
                  value={insul.glue?.kg || 0}
                  precision={1}
                  suffix="кг"
                />
                <Text type="secondary">Расход на приклеивание минераловатного заполнения</Text>
              </Card>
            </Col>
          </Row>
        </Card>
      </div>
    )
  }

  // Вкладка 5: Детализация по заказам
  const renderOrdersDetailTab = () => (
    <Table
      dataSource={summaryData?.detailed_items || []}
      rowKey={(_, idx) => String(idx)}
      pagination={{ pageSize: 15 }}
      size="small"
      columns={[
        { title: 'Заказ', dataIndex: 'order_title', key: 'order_title', width: 140 },
        { title: 'Маркировка', dataIndex: 'client_marking', key: 'client_marking', width: 120 },
        { title: 'Наименование изделия', dataIndex: 'door_desc', key: 'door_desc' },
        { title: 'Размер', key: 'dims', width: 110, align: 'center', render: (_: any, r: any) => `${r.width}×${r.height}` },
        { title: 'Кол-во', dataIndex: 'quantity', key: 'quantity', width: 80, align: 'center', render: (q: any) => <Tag color="blue">{q} шт.</Tag> },
        { title: 'Металл', key: 'metal', width: 110, align: 'center', render: (_: any, r: any) => `${r.leaf_t}/${r.box_t} мм` },
        { title: 'Замок', dataIndex: 'lock', key: 'lock', width: 160 },
        { title: 'Ручка', dataIndex: 'handle', key: 'handle', width: 160 },
        { title: 'Доводчик', dataIndex: 'closer', key: 'closer', width: 140 },
        { title: 'Петли', dataIndex: 'hinges', key: 'hinges', width: 180 },
        { title: 'Заклёпки', dataIndex: 'rivets', key: 'rivets', width: 110, align: 'center' },
        { title: 'Упаковка', dataIndex: 'packaging', key: 'packaging', width: 140 },
        { title: 'Минплата', dataIndex: 'minplita', key: 'minplita', width: 180 },
        { title: 'Цвет', dataIndex: 'ral', key: 'ral', width: 100, align: 'center' },
        { title: 'Вес металла', dataIndex: 'metal_kg', key: 'metal_kg', width: 110, align: 'right', render: (m) => `${m} кг` },
      ]}
    />
  )

  const items = [
    {
      key: 'metal',
      label: (
        <span>
          <AppstoreOutlined /> 🔩 Листовой металл ({metalRows.length})
        </span>
      ),
      children: renderMetalTab(),
    },
    {
      key: 'hardware',
      label: (
        <span>
          <LockOutlined /> 🔐 Замки и фурнитура ({summaryData?.hardware?.length || 0})
        </span>
      ),
      children: renderHardwareTab(),
    },
    {
      key: 'glazing',
      label: (
        <span>
          <BuildOutlined /> 🪟 Остекление ({summaryData?.glazing?.length || 0})
        </span>
      ),
      children: renderGlazingTab(),
    },
    {
      key: 'paint_seals',
      label: (
        <span>
          <BgColorsOutlined /> 🎨 Краска и уплотнители
        </span>
      ),
      children: renderPaintAndSealsTab(),
    },
    {
      key: 'detailed',
      label: (
        <span>
          <UnorderedListOutlined /> 📋 Позиции заказов ({summaryData?.detailed_items?.length || 0})
        </span>
      ),
      children: renderOrdersDetailTab(),
    },
  ]

  return (
    <Modal
      title={
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', paddingRight: 32 }}>
          <div>
            <Title level={4} style={{ margin: 0 }}>
              📊 Сводная ведомость потребности в материалах (Снабжение)
            </Title>
            <Text type="secondary" style={{ fontSize: 13 }}>
              Выбрано заказов: <b>{orderIds.length}</b> | Общая партия: <b>{kpi.total_doors || 0} дверей</b>
            </Text>
          </div>
          <Button
            type="primary"
            icon={<DownloadOutlined />}
            loading={downloading}
            onClick={handleDownloadExcel}
            style={{ background: '#52c41a', borderColor: '#52c41a' }}
          >
            Скачать заявку в Excel (.xlsx)
          </Button>
        </div>
      }
      open={open}
      onCancel={onClose}
      width={1250}
      footer={[
        <Button key="close" onClick={onClose}>
          Закрыть
        </Button>,
        <Button
          key="download"
          type="primary"
          icon={<DownloadOutlined />}
          loading={downloading}
          onClick={handleDownloadExcel}
          style={{ background: '#52c41a', borderColor: '#52c41a' }}
        >
          Скачать заявку в Excel (.xlsx)
        </Button>,
      ]}
      destroyOnClose
    >
      {loading ? (
        <div style={{ textAlign: 'center', padding: '60px 0' }}>
          <Spin size="large" tip="Выполняется сквозной расчёт потребности в материалах..." />
        </div>
      ) : summaryData ? (
        <div>
          {/* Сводные KPI карточки */}
          <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
            <Col span={5}>
              <Card size="small" style={{ background: '#f0f5ff', borderColor: '#adc6ff' }}>
                <Statistic
                  title="Всего дверей"
                  value={kpi.total_doors || 0}
                  suffix="шт."
                  valueStyle={{ color: '#1d39c4', fontWeight: 'bold' }}
                />
              </Card>
            </Col>
            <Col span={5}>
              <Card size="small" style={{ background: '#f6ffed', borderColor: '#b7eb8f' }}>
                <Statistic
                  title="Металлопрокат"
                  value={kpi.total_metal_tons || 0}
                  precision={3}
                  suffix="т"
                  valueStyle={{ color: '#389e0d', fontWeight: 'bold' }}
                />
                <Text type="secondary" style={{ fontSize: 11 }}>{kpi.total_metal_kg || 0} кг</Text>
              </Card>
            </Col>
            <Col span={5}>
              <Card size="small" style={{ background: '#fff7e6', borderColor: '#ffd591' }}>
                <Statistic
                  title="Остекление"
                  value={kpi.total_glass_count || 0}
                  suffix="пакетов"
                  valueStyle={{ color: '#d46b08', fontWeight: 'bold' }}
                />
              </Card>
            </Col>
            <Col span={5}>
              <Card size="small" style={{ background: '#fff0f6', borderColor: '#ffadd2' }}>
                <Statistic
                  title="Порошковая краска"
                  value={kpi.total_paint_kg || 0}
                  precision={1}
                  suffix="кг"
                  valueStyle={{ color: '#c41d7f', fontWeight: 'bold' }}
                />
                <Text type="secondary" style={{ fontSize: 11 }}>{kpi.total_paint_area_m2 || 0} м²</Text>
              </Card>
            </Col>
            <Col span={4}>
              <Card size="small" style={{ background: '#f9f0ff', borderColor: '#d3adf7' }}>
                <Statistic
                  title="Минплита"
                  value={kpi.total_minplita_m3 || 0}
                  precision={2}
                  suffix="м³"
                  valueStyle={{ color: '#531dab', fontWeight: 'bold' }}
                />
                <Text type="secondary" style={{ fontSize: 11 }}>{kpi.total_minplita_kg || 0} кг</Text>
              </Card>
            </Col>
          </Row>

          <Tabs defaultActiveKey="metal" items={items} />
        </div>
      ) : null}
    </Modal>
  )
}
