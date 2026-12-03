import { useEffect, useState } from 'react'
import { InputNumber, Modal, Radio, Space, Typography, message } from 'antd'

export type GlassPositionSettings = {
  glass_position_mode?: 'standard' | 'custom'
  glass_pos_bottom_mm?: number
  glass2_position_mode?: 'standard' | 'custom'
  glass2_pos_bottom_mm?: number
}

export type GlazingPositionItem = {
  id: number | string
  title: string
  params: Record<string, any>
}

type Choice = { mode?: 'standard' | 'custom'; mm?: number }
type Choices = Record<string, Choice>

export function hasGlazing(params: Record<string, any> | undefined | null) {
  if (!params) return false
  return (params.glazing_type && params.glazing_type !== 'none')
    || (params.glazing2_type && params.glazing2_type !== 'none')
}

export function getGlazingPositionPanes(params: Record<string, any>) {
  const panes: Array<{ key: 'glass' | 'glass2'; label: string }> = []
  if (params.glazing_type && params.glazing_type !== 'none') panes.push({ key: 'glass', label: 'Основная створка' })
  if (params.glazing2_type && params.glazing2_type !== 'none') panes.push({ key: 'glass2', label: 'Дополнительная створка' })
  return panes
}

type Props = {
  open: boolean
  items: GlazingPositionItem[]
  title?: string
  onCancel: () => void
  onConfirm: (settingsById: Record<string, GlassPositionSettings>) => void
  confirmLoading?: boolean
}

export default function GlazingPositionDialog({
  open,
  items,
  title = 'Положение остекления для наряда',
  onCancel,
  onConfirm,
  confirmLoading = false,
}: Props) {
  const [choices, setChoices] = useState<Choices>({})
  const glazedItems = items.filter((item) => hasGlazing(item.params))

  useEffect(() => {
    if (open) setChoices({})
  }, [open])

  const update = (key: string, value: Choice) => setChoices((prev) => ({ ...prev, [key]: value }))

  const submit = () => {
    const settingsById: Record<string, GlassPositionSettings> = {}
    for (const item of glazedItems) {
      const settings: GlassPositionSettings = {}
      for (const pane of getGlazingPositionPanes(item.params)) {
        const choice = choices[`${item.id}:${pane.key}`]
        if (!choice?.mode) {
          message.error(`Выберите положение стекла: ${item.title}, ${pane.label.toLowerCase()}.`)
          return
        }
        if (choice.mode === 'custom' && (choice.mm === undefined || choice.mm === null || choice.mm < 0)) {
          message.error(`Укажите расстояние от пола: ${item.title}, ${pane.label.toLowerCase()}.`)
          return
        }
        if (pane.key === 'glass') {
          settings.glass_position_mode = choice.mode
          if (choice.mode === 'custom') settings.glass_pos_bottom_mm = choice.mm
        } else {
          settings.glass2_position_mode = choice.mode
          if (choice.mode === 'custom') settings.glass2_pos_bottom_mm = choice.mm
        }
      }
      settingsById[String(item.id)] = settings
    }
    onConfirm(settingsById)
  }

  return (
    <Modal
      open={open}
      title={title}
      okText="Продолжить"
      cancelText="Отмена"
      onOk={submit}
      onCancel={onCancel}
      confirmLoading={confirmLoading}
      destroyOnClose
      width={620}
    >
      <Typography.Paragraph type="secondary" style={{ marginBottom: 16 }}>
        Положение стекла не фиксируется при расчёте КП. Для наряда укажите стандартное размещение по решению конструктора или точное расстояние от пола.
      </Typography.Paragraph>
      {glazedItems.map((item) => (
        <div key={String(item.id)} style={{ border: '1px solid #e2e8f0', borderRadius: 8, padding: 12, marginBottom: 12 }}>
          <Typography.Text strong>{item.title}</Typography.Text>
          {getGlazingPositionPanes(item.params).map((pane) => {
            const choiceKey = `${item.id}:${pane.key}`
            const choice = choices[choiceKey] || {}
            return (
              <div key={pane.key} style={{ marginTop: 10 }}>
                <Typography.Text>{pane.label}</Typography.Text>
                <Radio.Group
                  value={choice.mode}
                  onChange={(event) => update(choiceKey, { ...choice, mode: event.target.value })}
                  style={{ display: 'block', marginTop: 6 }}
                >
                  <Space direction="vertical" size={4}>
                    <Radio value="standard">Стандарт — положение определит конструктор</Radio>
                    <Radio value="custom">Указать расстояние от пола</Radio>
                  </Space>
                </Radio.Group>
                {choice.mode === 'custom' && (
                  <InputNumber
                    aria-label={`Расстояние от пола: ${item.title}, ${pane.label}`}
                    min={0}
                    max={2500}
                    step={10}
                    addonAfter="мм"
                    placeholder="Например, 1000"
                    value={choice.mm}
                    onChange={(value) => update(choiceKey, { ...choice, mm: value ?? undefined })}
                    style={{ width: 220, marginTop: 8 }}
                  />
                )}
              </div>
            )
          })}
        </div>
      ))}
      {!glazedItems.length && <Typography.Text>В выбранных позициях нет остекления.</Typography.Text>}
    </Modal>
  )
}
