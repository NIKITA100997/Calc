import React, { useState, useEffect, useCallback } from 'react'
import {
  Modal,
  Button,
  Space,
  Radio,
  Spin,
  message,
  Typography,
  Card,
  Row,
  Col,
  Input,
} from 'antd'
import {
  PrinterOutlined,
  DownloadOutlined,
  FilePdfOutlined,
  PictureOutlined,
  TagOutlined,
  UndoOutlined,
  EditOutlined,
} from '@ant-design/icons'
import { api } from '../api'

interface LabelPrintModalProps {
  open: boolean
  onClose: () => void
  params?: any
  orderNum?: string
  doorNum?: string
  clientMarking?: string
  doorDescription?: string
  title?: string
  orderId?: number
  isBatch?: boolean
  totalDoors?: number
}

export const LabelPrintModal: React.FC<LabelPrintModalProps> = ({
  open,
  onClose,
  params,
  orderNum = '1',
  doorNum = '1',
  clientMarking = '',
  doorDescription = '',
  title,
  orderId,
  isBatch: _isBatch = false,
  totalDoors = 1,
}) => {
  const [orientation, setOrientation] = useState<'vertical' | 'horizontal'>('vertical')
  const [loading, setLoading] = useState(false)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [pdfDownloading, setPdfDownloading] = useState(false)
  const [batchDownloading, setBatchDownloading] = useState(false)

  // Редактируемые поля этикетки
  const [fields, setFields] = useState<{
    order_num: string
    door_num: string
    client_marking: string
    door_title: string
    dims_and_side: string
    color: string
    company: string
    email: string
  }>({
    order_num: orderNum,
    door_num: doorNum,
    client_marking: clientMarking,
    door_title: doorDescription,
    dims_and_side: '',
    color: '',
    company: 'НОВЫЙ ГОРОД-ГРУПП',
    email: 'info@newcity-group.ru',
  })

  // Инициализация при открытии модального окна
  useEffect(() => {
    if (!open || !params) return
    const initFields = async () => {
      setLoading(true)
      try {
        const { data } = await api.post('/api/labels/preview', {
          params,
          order_num: orderNum,
          door_num: doorNum,
          client_marking: clientMarking,
          door_description: doorDescription,
          orientation,
        })
        if (data.ok && data.fields) {
          setFields(data.fields)
          setPreviewUrl(data.image_data_url)
        }
      } catch (e: any) {
        message.error(`Ошибка загрузки данных этикетки: ${e?.message || e}`)
      } finally {
        setLoading(false)
      }
    }
    initFields()
  }, [open, params, orderNum, doorNum, clientMarking, doorDescription, orientation])

  // Перерисовка превью при изменении полей
  const updatePreview = useCallback(async (currentFields: typeof fields, currOrientation: typeof orientation) => {
    try {
      const { data } = await api.post('/api/labels/preview', {
        fields: currentFields,
        orientation: currOrientation,
      })
      if (data.ok) {
        setPreviewUrl(data.image_data_url)
      }
    } catch {
      // ignore
    }
  }, [])

  const handleFieldChange = (key: keyof typeof fields, val: string) => {
    const updated = { ...fields, [key]: val }
    setFields(updated)
    updatePreview(updated, orientation)
  }

  const handleOrientationChange = (val: 'vertical' | 'horizontal') => {
    setOrientation(val)
    updatePreview(fields, val)
  }

  // Сброс к исходным значениям из калькулятора/заказа
  const handleReset = async () => {
    if (!params) return
    setLoading(true)
    try {
      const { data } = await api.post('/api/labels/preview', {
        params,
        order_num: orderNum,
        door_num: doorNum,
        client_marking: clientMarking,
        door_description: doorDescription,
        orientation,
      })
      if (data.ok && data.fields) {
        setFields(data.fields)
        setPreviewUrl(data.image_data_url)
        message.info('Поля этикетки сброшены к значениям из расчета')
      }
    } finally {
      setLoading(false)
    }
  }

  // Печать через браузер на Godex 500
  const handlePrint = () => {
    if (!previewUrl) return
    const printWindow = window.open('', '_blank', 'width=800,height=600')
    if (!printWindow) {
      message.error('Разрешите всплывающие окна для печати')
      return
    }

    const isHoriz = orientation === 'horizontal'
    const pageW = isHoriz ? '100mm' : '80mm'
    const pageH = isHoriz ? '80mm' : '100mm'

    printWindow.document.write(`
      <!DOCTYPE html>
      <html>
        <head>
          <title>Этикетка Godex 500 (100x80)</title>
          <style>
            @page {
              size: ${pageW} ${pageH};
              margin: 0;
            }
            body {
              margin: 0;
              padding: 0;
              display: flex;
              align-items: center;
              justify-content: center;
              width: ${pageW};
              height: ${pageH};
              background: #fff;
            }
            img {
              width: ${pageW};
              height: ${pageH};
              object-fit: contain;
              display: block;
            }
          </style>
        </head>
        <body>
          <img src="${previewUrl}" onload="window.print(); window.close();" />
        </body>
      </html>
    `)
    printWindow.document.close()
  }

  // Скачивание отдельного PDF с текущими отредактированными полями
  const handleDownloadPdf = async () => {
    setPdfDownloading(true)
    try {
      const response = await api.post(
        '/api/labels/download-pdf',
        {
          fields,
          orientation,
        },
        { responseType: 'blob' }
      )
      const blob = new Blob([response.data], { type: 'application/pdf' })
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = `Этикетка_100x80_Заявка_${fields.order_num}_Дверь_${fields.door_num}.pdf`
      link.click()
      URL.revokeObjectURL(link.href)
      message.success('PDF-файл этикетки 100×80 скачан')
    } catch (e: any) {
      message.error(`Ошибка скачивания PDF: ${e?.message || e}`)
    } finally {
      setPdfDownloading(false)
    }
  }

  // Скачивание всей пачки этикеток заказа
  const handleDownloadBatchPdf = async () => {
    if (!orderId) return
    setBatchDownloading(true)
    try {
      const response = await api.get(`/api/labels/order/${orderId}/batch-pdf`, {
        params: { orientation },
        responseType: 'blob',
      })
      const blob = new Blob([response.data], { type: 'application/pdf' })
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = `Все_этикетки_100x80_Заказ_${orderNum}_${totalDoors}шт.pdf`
      link.click()
      URL.revokeObjectURL(link.href)
      message.success(`Многостраничный PDF (${totalDoors} этикеток 100×80) успешно скачан!`)
    } catch (e: any) {
      message.error(`Ошибка скачивания этикеток заказа: ${e?.message || e}`)
    } finally {
      setBatchDownloading(false)
    }
  }

  // Скачивание PNG
  const handleDownloadPng = () => {
    if (!previewUrl) return
    const link = document.createElement('a')
    link.href = previewUrl
    link.download = `Этикетка_100x80_Заявка_${fields.order_num}_Дверь_${fields.door_num}.png`
    link.click()
  }

  return (
    <Modal
      title={
        <Space>
          <TagOutlined style={{ color: '#d97706' }} />
          <span>
            {title || `Термоэтикетка 100×80 (Godex G500) — Дверь №${fields.door_num}`}
          </span>
        </Space>
      }
      open={open}
      onCancel={onClose}
      width={940}
      footer={[
        <Button key="close" onClick={onClose}>
          Закрыть
        </Button>,
        <Button key="reset" icon={<UndoOutlined />} onClick={handleReset}>
          Сбросить к исходным
        </Button>,
        orderId && (
          <Button
            key="batch"
            icon={<DownloadOutlined />}
            loading={batchDownloading}
            onClick={handleDownloadBatchPdf}
            title="Скачать единый PDF со всеми этикетками заказа 100x80"
          >
            📦 Все этикетки заказа ({totalDoors} шт)
          </Button>
        ),
        <Button
          key="png"
          icon={<PictureOutlined />}
          onClick={handleDownloadPng}
          disabled={!previewUrl}
        >
          PNG
        </Button>,
        <Button
          key="pdf"
          icon={<FilePdfOutlined />}
          loading={pdfDownloading}
          onClick={handleDownloadPdf}
          disabled={!previewUrl}
        >
          PDF (100×80)
        </Button>,
        <Button
          key="print"
          type="primary"
          icon={<PrinterOutlined />}
          onClick={handlePrint}
          style={{ background: '#d97706', borderColor: '#d97706' }}
          disabled={!previewUrl}
        >
          🖨️ Печать на принтер
        </Button>,
      ]}
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        {/* Переключатель ориентации */}
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            background: '#f8fafc',
            padding: '8px 14px',
            borderRadius: 6,
          }}
        >
          <Space>
            <Typography.Text strong style={{ fontSize: 13 }}>Ориентация этикетки:</Typography.Text>
            <Radio.Group
              size="small"
              value={orientation}
              onChange={(e) => handleOrientationChange(e.target.value)}
            >
              <Radio.Button value="vertical">80×100 мм (Книжная, как на образце)</Radio.Button>
              <Radio.Button value="horizontal">100×80 мм (Альбомная рулонная)</Radio.Button>
            </Radio.Group>
          </Space>

          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            Размер: <b>100×80 мм</b> · Разрешение: <b>203 DPI</b>
          </Typography.Text>
        </div>

        <Row gutter={16} align="top">
          {/* Левая колонка: предпросмотр */}
          <Col span={11}>
            <div
              style={{
                background: '#e2e8f0',
                padding: 16,
                borderRadius: 8,
                display: 'flex',
                justifyContent: 'center',
                alignItems: 'center',
                minHeight: 440,
              }}
            >
              {loading ? (
                <Spin size="large" tip="Формирование этикетки..." />
              ) : previewUrl ? (
                <div
                  style={{
                    boxShadow: '0 8px 24px rgba(0,0,0,0.15)',
                    background: '#fff',
                    borderRadius: 4,
                    padding: 4,
                    display: 'inline-block',
                    border: '1px solid #cbd5e1',
                  }}
                >
                  <img
                    src={previewUrl}
                    alt="Термоэтикетка Godex"
                    style={{
                      maxHeight: orientation === 'vertical' ? 420 : 260,
                      maxWidth: '100%',
                      display: 'block',
                      objectFit: 'contain',
                    }}
                  />
                </div>
              ) : null}
            </div>
          </Col>

          {/* Правая колонка: форма редактирования всех полей */}
          <Col span={13}>
            <Card
              size="small"
              title={
                <Space>
                  <EditOutlined style={{ color: '#2563eb' }} />
                  <span>Редактирование полей перед печатью</span>
                </Space>
              }
              style={{ background: '#fafafa' }}
            >
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                {/* 1. Пометка клиента из КП (ключевое поле!) */}
                <div>
                  <Typography.Text strong style={{ fontSize: 12, color: '#d97706' }}>
                    🏷️ Пометка / маркировка клиента (из КП):
                  </Typography.Text>
                  <Input
                    value={fields.client_marking}
                    onChange={(e) => handleFieldChange('client_marking', e.target.value)}
                    placeholder="Например: Д-1, Поз. 3 по проекту, 2 этаж..."
                    allowClear
                    style={{ borderColor: fields.client_marking ? '#d97706' : undefined }}
                  />
                  <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                    {fields.client_marking
                      ? 'Отображается в отдельной колонке на этикетке'
                      : 'Если пусто — этикетка формируется без этой колонки (4 колонки)'}
                  </Typography.Text>
                </div>

                <Row gutter={8}>
                  <Col span={12}>
                    <Typography.Text strong style={{ fontSize: 12 }}>Заявка (№ заказа/счёта):</Typography.Text>
                    <Input
                      value={fields.order_num}
                      onChange={(e) => handleFieldChange('order_num', e.target.value)}
                      placeholder="8"
                    />
                  </Col>
                  <Col span={12}>
                    <Typography.Text strong style={{ fontSize: 12 }}>Номер двери / шильды:</Typography.Text>
                    <Input
                      value={fields.door_num}
                      onChange={(e) => handleFieldChange('door_num', e.target.value)}
                      placeholder="52"
                    />
                  </Col>
                </Row>

                <div>
                  <Typography.Text strong style={{ fontSize: 12 }}>Обозначение двери:</Typography.Text>
                  <Input
                    value={fields.door_title}
                    onChange={(e) => handleFieldChange('door_title', e.target.value)}
                    placeholder="ДПМ-1 EI60 (наруж)"
                  />
                </div>

                <div>
                  <Typography.Text strong style={{ fontSize: 12 }}>Габариты и открывание:</Typography.Text>
                  <Input
                    value={fields.dims_and_side}
                    onChange={(e) => handleFieldChange('dims_and_side', e.target.value)}
                    placeholder="1 070х2 070 Левая"
                  />
                </div>

                <div>
                  <Typography.Text strong style={{ fontSize: 12 }}>Цвет и тип покрытия:</Typography.Text>
                  <Input
                    value={fields.color}
                    onChange={(e) => handleFieldChange('color', e.target.value)}
                    placeholder="7024 шагрень"
                  />
                </div>

                <Row gutter={8}>
                  <Col span={12}>
                    <Typography.Text strong style={{ fontSize: 11, color: '#64748b' }}>Компания:</Typography.Text>
                    <Input
                      size="small"
                      value={fields.company}
                      onChange={(e) => handleFieldChange('company', e.target.value)}
                    />
                  </Col>
                  <Col span={12}>
                    <Typography.Text strong style={{ fontSize: 11, color: '#64748b' }}>Email:</Typography.Text>
                    <Input
                      size="small"
                      value={fields.email}
                      onChange={(e) => handleFieldChange('email', e.target.value)}
                    />
                  </Col>
                </Row>
              </div>
            </Card>
          </Col>
        </Row>
      </div>
    </Modal>
  )
}

export default LabelPrintModal
