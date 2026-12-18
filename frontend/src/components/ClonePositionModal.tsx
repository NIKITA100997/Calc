import React, { useState } from 'react'
import { Modal, Form, Input, InputNumber, Radio, Row, Col, Space, message, Typography } from 'antd'
import { CopyOutlined } from '@ant-design/icons'
import { api } from '../api'

const { Text } = Typography

interface ClonePositionModalProps {
  open: boolean
  onClose: () => void
  item: any | null
  orderId: number
  onSuccess: () => void
}

export default function ClonePositionModal({
  open,
  onClose,
  item,
  orderId,
  onSuccess,
}: ClonePositionModalProps) {
  const [form] = Form.useForm()
  const [submitting, setSubmitting] = useState(false)
  const cloneWidth = Form.useWatch('width', form)
  const cloneHeight = Form.useWatch('height', form)
  const cloneSide = Form.useWatch('opening_side', form)
  const cloneQuantity = Form.useWatch('quantity', form)

  React.useEffect(() => {
    if (open && item) {
      const p = item.params || {}
      form.setFieldsValue({
        width: item.width || p.width || 900,
        height: item.height || p.height || 2100,
        opening_side: p.opening_side || 'right',
        quantity: item.quantity || 1,
        client_marking: item.client_marking ? `${item.client_marking} (копия)` : '',
        notes: item.notes || '',
      })
    }
  }, [open, item, form])

  const handleClone = async () => {
    try {
      const values = await form.validateFields()
      setSubmitting(true)

      // Клонируем исходные параметры двери и обновляем изменённые поля
      const clonedParams = {
        ...(item?.params || {}),
        width: values.width,
        height: values.height,
        opening_side: values.opening_side,
      }

      await api.post(`/api/orders/${orderId}/items`, {
        params: clonedParams,
        quantity: values.quantity || 1,
        markup_pct: item?.markup_pct || 0,
        markup_rub: item?.markup_rub || 0,
        client_marking: values.client_marking || '',
        notes: values.notes || '',
      })

      message.success('Позиция успешно скопирована и добавлена в заказ!')
      onSuccess()
      onClose()
    } catch (err: any) {
      if (err.errorFields) return // валидация
      message.error('Ошибка копирования позиции: ' + (err.response?.data?.detail || err.message))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Modal
      title={
        <Space>
          <CopyOutlined style={{ color: '#1890ff' }} />
          <span>Быстрое клонирование позиции #{item?.item_number}</span>
        </Space>
      }
      open={open}
      onCancel={onClose}
      onOk={handleClone}
      confirmLoading={submitting}
      okText="Создать копию позиции"
      cancelText="Отмена"
      destroyOnClose
    >
      <div style={{ marginBottom: 16 }}>
        <Text type="secondary">
          Создаёт точную копию комплектации двери (металл, замок, ручка, покраска, остекление) с возможностью быстро скорректировать габариты, сторону петель или маркировку.
        </Text>
      </div>

      {item && (
        <div style={{ marginBottom: 16, padding: 12, background: '#f5f7fa', borderRadius: 6 }}>
          <Text strong>Сравнение с исходной позицией</Text>
          <div style={{ marginTop: 6 }}>
            <Text type="secondary">Размер: </Text>
            <Text delete>{item.width}×{item.height} мм</Text>
            <Text> → {cloneWidth || item.width}×{cloneHeight || item.height} мм</Text>
            <br />
            <Text type="secondary">Петли: </Text>
            <Text>{(item.params?.opening_side || 'right') === 'left' ? 'левая' : 'правая'} → {cloneSide === 'left' ? 'левая' : 'правая'}</Text>
            <br />
            <Text type="secondary">Количество: </Text>
            <Text>{item.quantity || 1} → {cloneQuantity || item.quantity || 1} шт.</Text>
            <br />
            <Text type="secondary">Комплектация и цены будут скопированы из позиции #{item.item_number}.</Text>
          </div>
        </div>
      )}

      <Form form={form} layout="vertical">
        <Row gutter={16}>
          <Col span={12}>
            <Form.Item
              name="width"
              label="Ширина двери (мм)"
              rules={[{ required: true, message: 'Укажите ширину' }]}
            >
              <InputNumber min={500} max={2500} step={10} style={{ width: '100%' }} />
            </Form.Item>
          </Col>
          <Col span={12}>
            <Form.Item
              name="height"
              label="Высота двери (мм)"
              rules={[{ required: true, message: 'Укажите высоту' }]}
            >
              <InputNumber min={1000} max={3000} step={10} style={{ width: '100%' }} />
            </Form.Item>
          </Col>
        </Row>

        <Row gutter={16}>
          <Col span={12}>
            <Form.Item name="opening_side" label="Сторона петель (открывание)">
              <Radio.Group buttonStyle="solid" style={{ width: '100%' }}>
                <Radio.Button value="right" style={{ width: '50%', textAlign: 'center' }}>
                  Правая
                </Radio.Button>
                <Radio.Button value="left" style={{ width: '50%', textAlign: 'center' }}>
                  Левая
                </Radio.Button>
              </Radio.Group>
            </Form.Item>
          </Col>
          <Col span={12}>
            <Form.Item
              name="quantity"
              label="Количество дверей (шт.)"
              rules={[{ required: true, message: 'Укажите кол-во' }]}
            >
              <InputNumber min={1} max={1000} style={{ width: '100%' }} />
            </Form.Item>
          </Col>
        </Row>

        <Form.Item name="client_marking" label="Маркировка клиента (на бирку/шильд)">
          <Input placeholder="Например: Д-12 (2 этаж, коридор)" />
        </Form.Item>

        <Form.Item name="notes" label="Примечание к позиции">
          <Input.TextArea rows={2} placeholder="Любые технические комментарии..." />
        </Form.Item>
      </Form>
    </Modal>
  )
}
