import { useCallback, useEffect, useState } from 'react'
import { Alert, Button, Card, Col, DatePicker, Row, Select, Space, Statistic, Table, Typography, message } from 'antd'
import { DownloadOutlined, ReloadOutlined } from '@ant-design/icons'
import dayjs, { type Dayjs } from 'dayjs'
import { api } from '../api'

type AnalyticsData = {
  period: { start: string; end: string }
  summary: { orders: number; positions: number; doors: number; revenue: number; average_order: number; estimated_cost: number; estimated_margin_percent: number | null; cost_coverage_percent: number }
  monthly: Array<{ month: string; orders: number; doors: number; revenue: number }>
  stages: Array<{ stage: string; orders: number }>
  categories: Array<{ category: string; doors: number }>
  sizes: Array<{ size: string; doors: number }>
  colors: Array<{ color: string; doors: number }>
  paint_finishes: Array<{ finish: string; doors: number }>
  metal: Array<{ thickness: string; doors: number }>
  glazing: Array<{ type: string; doors: number }>
  glazing_sizes: Array<{ size: string; doors: number }>
  hardware: Array<{ item: string; doors: number }>
  clients: Array<{ client: string; orders: number; doors: number; revenue: number; cost: number }>
}

const money = (v: number) => `${(v || 0).toLocaleString('ru-RU', { maximumFractionDigits: 0 })} ₽`
const stageNames: Record<string, string> = { new: 'Черновик', kp_sent: 'КП сформировано', approved: 'Согласовано', in_production: 'В производстве', ready: 'Готов к отгрузке', shipped: 'Отгружен', cancelled: 'Отменён' }

export default function AnalyticsPage() {
  const [range, setRange] = useState<[Dayjs, Dayjs]>([dayjs().startOf('year'), dayjs()])
  const [stage, setStage] = useState('')
  const [data, setData] = useState<AnalyticsData | null>(null)
  const [loading, setLoading] = useState(false)
  const params = { start_date: range[0].format('YYYY-MM-DD'), end_date: range[1].format('YYYY-MM-DD'), stage: stage || undefined }

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const response = await api.get<AnalyticsData>('/api/analytics/summary', { params })
      setData(response.data)
    } catch (error: any) {
      message.error(error?.response?.data?.detail || 'Не удалось загрузить аналитику')
    } finally {
      setLoading(false)
    }
  }, [params.start_date, params.end_date, params.stage])

  useEffect(() => { load() }, [load])

  const exportXlsx = async () => {
    try {
      const response = await api.get('/api/analytics/export-xlsx', { params, responseType: 'blob' })
      const url = URL.createObjectURL(new Blob([response.data]))
      const link = document.createElement('a')
      link.href = url
      link.download = `Аналитика_${params.start_date}_${params.end_date}.xlsx`
      link.click()
      URL.revokeObjectURL(url)
    } catch (error: any) {
      message.error(error?.response?.data?.detail || 'Не удалось сформировать Excel')
    }
  }

  return (
    <div style={{ padding: 24, maxWidth: 1500, margin: '0 auto' }}>
      <Space direction="vertical" size={16} style={{ width: '100%' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <div>
            <Typography.Title level={3} style={{ margin: 0 }}>Аналитика заказов</Typography.Title>
            <Typography.Text type="secondary">Сводка по сохранённым заказам за выбранный период их создания</Typography.Text>
          </div>
          <Space wrap>
            <DatePicker.RangePicker value={range} onChange={(v) => { if (v?.[0] && v?.[1]) setRange([v[0], v[1]]) }} />
            <Select value={stage} onChange={setStage} style={{ width: 190 }} options={[
              { value: '', label: 'Все этапы' }, { value: 'new', label: 'Черновик' }, { value: 'kp_sent', label: 'КП сформировано' },
              { value: 'approved', label: 'Согласовано' }, { value: 'in_production', label: 'В производстве' }, { value: 'ready', label: 'Готов к отгрузке' },
              { value: 'shipped', label: 'Отгружен' }, { value: 'cancelled', label: 'Отменён' },
            ]} />
            <Button icon={<ReloadOutlined />} onClick={load} loading={loading}>Обновить</Button>
            <Button type="primary" icon={<DownloadOutlined />} onClick={exportXlsx} disabled={!data}>Экспорт Excel</Button>
          </Space>
        </div>

        <Alert type="info" showIcon message="Показатели рассчитаны по сохранённым заказам за период их создания. Себестоимость оценочная; это не складской факт и не бухгалтерская выручка. Маржа показывается только при заполненной себестоимости по всем дверям." />

        <Row gutter={[12, 12]}>
          <Col xs={12} md={6}><Card loading={loading}><Statistic title="Заказы" value={data?.summary.orders || 0} /></Card></Col>
          <Col xs={12} md={6}><Card loading={loading}><Statistic title="Двери" value={data?.summary.doors || 0} suffix="шт." /></Card></Col>
          <Col xs={12} md={6}><Card loading={loading}><Statistic title="Сумма позиций" value={data?.summary.revenue || 0} suffix="₽" formatter={(v) => Number(v || 0).toLocaleString('ru-RU', { maximumFractionDigits: 0 })} /></Card></Col>
          <Col xs={12} md={6}><Card loading={loading}><Statistic title="Средний заказ" value={data?.summary.average_order || 0} suffix="₽" formatter={(v) => Number(v || 0).toLocaleString('ru-RU', { maximumFractionDigits: 0 })} /></Card></Col>
        </Row>
        <Row gutter={[12, 12]}>
          <Col xs={24} md={12}><Card loading={loading}><Statistic title="Расчётная себестоимость" value={data?.summary.estimated_cost || 0} suffix="₽" formatter={(v) => Number(v || 0).toLocaleString('ru-RU', { maximumFractionDigits: 0 })} /></Card></Col>
          <Col xs={24} md={12}><Card loading={loading}><Statistic title="Оценочная маржа" value={data?.summary.estimated_margin_percent ?? '—'} suffix={data?.summary.estimated_margin_percent == null ? '' : '%'} /></Card></Col>
          <Col xs={24}><Card loading={loading}><Statistic title="Покрытие себестоимостью" value={data?.summary.cost_coverage_percent || 0} suffix="% дверей с расчётной себестоимостью" /></Card></Col>
        </Row>

        <Row gutter={[12, 12]}>
          <Col xs={24} xl={12}><Card title="Динамика по месяцам" loading={loading}><Table size="small" rowKey="month" pagination={false} dataSource={data?.monthly || []} columns={[
            { title: 'Месяц', dataIndex: 'month', key: 'month' }, { title: 'Заказы', dataIndex: 'orders', key: 'orders' }, { title: 'Двери', dataIndex: 'doors', key: 'doors' }, { title: 'Сумма', dataIndex: 'revenue', key: 'revenue', render: money },
          ]} /></Card></Col>
          <Col xs={24} xl={12}><Card title="Клиенты: топ-10 по сумме" loading={loading}><Table size="small" rowKey="client" pagination={false} dataSource={data?.clients || []} columns={[
            { title: 'Клиент', dataIndex: 'client', key: 'client' }, { title: 'Заказы', dataIndex: 'orders', key: 'orders' }, { title: 'Двери', dataIndex: 'doors', key: 'doors' }, { title: 'Сумма', dataIndex: 'revenue', key: 'revenue', render: money }, { title: 'Маржа, оценка', dataIndex: 'estimated_margin_percent', key: 'margin', render: (v: number | null) => v == null ? '—' : `${v}%` },
          ]} /></Card></Col>
          <Col xs={24} md={12}><Card title="Статусы заказов" loading={loading}><Table size="small" rowKey="stage" pagination={false} dataSource={data?.stages || []} columns={[{ title: 'Статус', dataIndex: 'stage', key: 'stage', render: (v: string) => stageNames[v] || v }, { title: 'Заказы', dataIndex: 'orders', key: 'orders' }]} /></Card></Col>
          <Col xs={24} md={12}><Card title="Категории и конфигурации" loading={loading}><Table size="small" rowKey="category" pagination={false} dataSource={data?.categories || []} columns={[{ title: 'Категория', dataIndex: 'category', key: 'category' }, { title: 'Дверей', dataIndex: 'doors', key: 'doors' }]} /></Card></Col>
          <Col xs={24} md={12}><Card title="Популярные размеры" loading={loading}><Table size="small" rowKey="size" pagination={false} dataSource={data?.sizes || []} columns={[{ title: 'Размер', dataIndex: 'size', key: 'size' }, { title: 'Дверей', dataIndex: 'doors', key: 'doors' }]} /></Card></Col>
          <Col xs={24} md={12}><Card title="Цвета RAL" loading={loading}><Table size="small" rowKey="color" pagination={false} dataSource={data?.colors || []} columns={[{ title: 'Цвет', dataIndex: 'color', key: 'color' }, { title: 'Дверей', dataIndex: 'doors', key: 'doors' }]} /></Card></Col>
          <Col xs={24} md={12}><Card title="Типы покрытия" loading={loading}><Table size="small" rowKey="finish" pagination={false} dataSource={data?.paint_finishes || []} columns={[{ title: 'Покрытие', dataIndex: 'finish', key: 'finish' }, { title: 'Дверей', dataIndex: 'doors', key: 'doors' }]} /></Card></Col>
          <Col xs={24} md={12}><Card title="Толщина металла" loading={loading}><Table size="small" rowKey="thickness" pagination={false} dataSource={data?.metal || []} columns={[{ title: 'Элемент / толщина', dataIndex: 'thickness', key: 'thickness' }, { title: 'Дверей', dataIndex: 'doors', key: 'doors' }]} /></Card></Col>
          <Col xs={24} md={12}><Card title="Остекление" loading={loading}><Table size="small" rowKey="type" pagination={false} dataSource={data?.glazing || []} columns={[{ title: 'Тип', dataIndex: 'type', key: 'type' }, { title: 'Дверей', dataIndex: 'doors', key: 'doors' }]} /></Card></Col>
          <Col xs={24} md={12}><Card title="Размеры остекления" loading={loading}><Typography.Text type="secondary">Размеры показаны как сохранённые в калькуляторе; м² и закупочные размеры не рассчитываются.</Typography.Text><Table size="small" rowKey="size" pagination={false} dataSource={data?.glazing_sizes || []} columns={[{ title: 'Видимый размер', dataIndex: 'size', key: 'size' }, { title: 'Дверей', dataIndex: 'doors', key: 'doors' }]} /></Card></Col>
          <Col xs={24} md={12}><Card title="Фурнитура и опции" loading={loading}><Table size="small" rowKey="item" pagination={{ pageSize: 8 }} dataSource={data?.hardware || []} columns={[{ title: 'Параметр', dataIndex: 'item', key: 'item' }, { title: 'Дверей', dataIndex: 'doors', key: 'doors' }]} /></Card></Col>
        </Row>
      </Space>
    </div>
  )
}
