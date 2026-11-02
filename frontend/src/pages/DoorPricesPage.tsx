import { useState, useEffect } from 'react'
import {
  Card,
  Tabs,
  Table,
  InputNumber,
  Button,
  Space,
  Typography,
  message,
  Modal,
  Form,
  Input,
  Select,
  Tag,
  Divider,
  Popconfirm,
  Alert,
} from 'antd'
import {
  SaveOutlined,
  ReloadOutlined,
  PlusOutlined,
  DeleteOutlined,
  DollarOutlined,
  CheckCircleOutlined,
} from '@ant-design/icons'
import { doorPricesApi, type DoorPriceCategory, type DoorPriceItem, type CustomDoorItem } from '../api'

const { Title, Text, Paragraph } = Typography

export default function DoorPricesPage() {
  const [loading, setLoading] = useState(false)
  const [categories, setCategories] = useState<DoorPriceCategory[]>([])
  const [customItems, setCustomItems] = useState<CustomDoorItem[]>([])
  const [editedPrices, setEditedPrices] = useState<Record<string, Record<string, number>>>({})
  const [savingCategory, setSavingCategory] = useState<string | null>(null)

  // Модалка добавления кастомной позиции
  const [isAddModalOpen, setIsAddModalOpen] = useState(false)
  const [addForm] = Form.useForm()

  const loadPrices = async () => {
    setLoading(true)
    try {
      const data = await doorPricesApi.getAll()
      setCategories(data.categories || [])
      setCustomItems(data.custom_items || [])
      // Инициализируем локальные значения для редактирования
      const initial: Record<string, Record<string, number>> = {}
      for (const cat of data.categories || []) {
        initial[cat.id] = {}
        for (const it of cat.items) {
          initial[cat.id][it.key] = it.price
        }
      }
      setEditedPrices(initial)
    } catch (err: any) {
      message.error('Ошибка загрузки цен: ' + (err.response?.data?.detail || err.message))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadPrices()
  }, [])

  const handlePriceChange = (categoryId: string, key: string, value: number | null) => {
    if (value === null) return
    setEditedPrices((prev) => ({
      ...prev,
      [categoryId]: {
        ...(prev[categoryId] || {}),
        [key]: value,
      },
    }))
  }

  const handleSaveCategory = async (categoryId: string) => {
    setSavingCategory(categoryId)
    try {
      const pricesToSave = editedPrices[categoryId] || {}
      await doorPricesApi.updateCategory(categoryId, pricesToSave)
      message.success('Цены категории успешно сохранены и применены в калькулятор!')
      await loadPrices()
    } catch (err: any) {
      message.error('Ошибка сохранения цен: ' + (err.response?.data?.detail || err.message))
    } finally {
      setSavingCategory(null)
    }
  }

  const handleResetToDefaults = async () => {
    setLoading(true)
    try {
      await doorPricesApi.reset()
      message.success('Все цены сброшены к исходным заводским значениям!')
      await loadPrices()
    } catch (err: any) {
      message.error('Ошибка сброса цен: ' + (err.response?.data?.detail || err.message))
    } finally {
      setLoading(false)
    }
  }

  const handleAddCustomItem = async (values: any) => {
    try {
      await doorPricesApi.addCustomItem({
        category: values.category,
        key: values.key,
        name: values.name,
        price: values.price,
        unit: values.unit || '₽/шт',
        description: values.description,
      })
      message.success(`Позиция «${values.name}» успешно добавлена в справочник!`)
      setIsAddModalOpen(false)
      addForm.resetFields()
      await loadPrices()
    } catch (err: any) {
      message.error('Ошибка добавления: ' + (err.response?.data?.detail || err.message))
    }
  }

  const handleDeleteCustomItem = async (key: string) => {
    try {
      await doorPricesApi.deleteCustomItem(key)
      message.success('Пользовательская позиция удалена')
      await loadPrices()
    } catch (err: any) {
      message.error('Ошибка удаления: ' + (err.response?.data?.detail || err.message))
    }
  }

  const renderCategoryTable = (cat: DoorPriceCategory) => {
    const isCategoryChanged = cat.items.some(
      (it) => (editedPrices[cat.id]?.[it.key] ?? it.price) !== it.price
    )

    const columns = [
      {
        title: 'Код / Ключ',
        dataIndex: 'key',
        key: 'key',
        width: 170,
        render: (key: string, record: DoorPriceItem) => (
          <Space orientation="vertical" size={2}>
            <Text code>{key}</Text>
            {record.overridden && <Tag color="orange">Изменено</Tag>}
          </Space>
        ),
      },
      {
        title: 'Наименование позиции / Описание',
        dataIndex: 'name',
        key: 'name',
        render: (name: string, record: DoorPriceItem) => (
          <div>
            <Text strong>{name}</Text>
            {record.desc && (
              <div>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  {record.desc}
                </Text>
              </div>
            )}
          </div>
        ),
      },
      {
        title: 'Единица',
        dataIndex: 'unit',
        key: 'unit',
        width: 100,
        render: (unit: string) => <Tag color="blue">{unit}</Tag>,
      },
      {
        title: 'Текущая цена в системе, ₽',
        dataIndex: 'price',
        key: 'price',
        width: 200,
        render: (_: number, record: DoorPriceItem) => {
          const currentVal = editedPrices[cat.id]?.[record.key] ?? record.price
          const isItemEdited = currentVal !== record.price

          return (
            <Space>
              <InputNumber
                value={currentVal}
                min={0}
                step={50}
                onChange={(val) => handlePriceChange(cat.id, record.key, val)}
                style={{ width: 130, borderColor: isItemEdited ? '#faad14' : undefined }}
              />
              {isItemEdited && (
                <Tag color="warning" icon={<CheckCircleOutlined />}>
                  не сохр.
                </Tag>
              )}
            </Space>
          )
        },
      },
    ]

    return (
      <Card
        title={cat.title}
        extra={
          <Space>
            <Button
              type="primary"
              icon={<SaveOutlined />}
              loading={savingCategory === cat.id}
              onClick={() => handleSaveCategory(cat.id)}
            >
              Сохранить цены категории
            </Button>
          </Space>
        }
        style={{ marginBottom: 20 }}
      >
        {isCategoryChanged && (
          <Alert
            message="В этой категории есть несохранённые изменения цен. Нажмите «Сохранить цены категории», чтобы применить их в калькулятор."
            type="warning"
            showIcon
            style={{ marginBottom: 16 }}
          />
        )}
        <Table
          dataSource={cat.items}
          columns={columns}
          rowKey="key"
          pagination={false}
          size="middle"
        />
      </Card>
    )
  }

  const renderCustomItemsTable = () => {
    const columns = [
      {
        title: 'Категория',
        dataIndex: 'category',
        key: 'category',
        width: 140,
        render: (cat: string) => {
          const map: Record<string, string> = {
            locks: 'Замки',
            handles: 'Ручки',
            closers: 'Доводчики',
            glazing_pp: 'Остекление',
            addons: 'Доп. опции',
          }
          return <Tag color="purple">{map[cat] || cat}</Tag>
        },
      },
      {
        title: 'Ключ',
        dataIndex: 'key',
        key: 'key',
        width: 150,
        render: (key: string) => <Text code>{key}</Text>,
      },
      {
        title: 'Наименование',
        dataIndex: 'name',
        key: 'name',
        render: (name: string, rec: CustomDoorItem) => (
          <div>
            <Text strong>{name}</Text>
            {rec.description && (
              <div>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  {rec.description}
                </Text>
              </div>
            )}
          </div>
        ),
      },
      {
        title: 'Цена, ₽',
        dataIndex: 'price',
        key: 'price',
        width: 120,
        render: (price: number) => <Text strong>{price.toLocaleString('ru-RU')} ₽</Text>,
      },
      {
        title: 'Единица',
        dataIndex: 'unit',
        key: 'unit',
        width: 100,
        render: (u: string) => <Tag>{u}</Tag>,
      },
      {
        title: 'Действия',
        key: 'action',
        width: 100,
        render: (_: any, rec: CustomDoorItem) => (
          <Popconfirm
            title="Удалить пользовательскую позицию?"
            description={`Позиция «${rec.name}» будет удалена из каталога.`}
            onConfirm={() => handleDeleteCustomItem(rec.key)}
            okText="Да, удалить"
            cancelText="Отмена"
            okButtonProps={{ danger: true }}
          >
            <Button danger type="text" icon={<DeleteOutlined />}>
              Удалить
            </Button>
          </Popconfirm>
        ),
      },
    ]

    return (
      <Card
        title="⭐ Пользовательские позиции и добавленная фурнитура"
        extra={
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => setIsAddModalOpen(true)}
          >
            Добавить позицию
          </Button>
        }
      >
        <Paragraph type="secondary">
          Здесь отображаются позиции, добавленные вручную (новые замки, нестандартные ручки, доводчики и спец. опции).
          Они автоматически регистрируются в калькуляторе и базе данных.
        </Paragraph>
        <Table
          dataSource={customItems}
          columns={columns}
          rowKey="key"
          pagination={false}
          locale={{ emptyText: 'Пользовательские позиции пока не добавлены' }}
        />
      </Card>
    )
  }

  const tabItems = [
    ...categories.map((cat) => ({
      key: cat.id,
      label: cat.title,
      children: renderCategoryTable(cat),
    })),
    {
      key: 'custom_items',
      label: '⭐ Пользовательские опции',
      children: renderCustomItemsTable(),
    },
  ]

  return (
    <div style={{ padding: '24px', maxWidth: 1400, margin: '0 auto' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 20 }}>
        <div>
          <Title level={3} style={{ margin: 0 }}>
            <DollarOutlined /> Справочник и управление ценами на двери
          </Title>
          <Text type="secondary">
            Редактирование цен базовых конструкций, надбавок за остекление, фурнитуры и добавление новых опций.
            Все изменения мгновенно применяются в калькуляторах дверей и нарядах.
          </Text>
        </div>
        <Space>
          <Button icon={<ReloadOutlined />} onClick={loadPrices} loading={loading}>
            Обновить
          </Button>
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => setIsAddModalOpen(true)}
          >
            Добавить новую опцию
          </Button>
          <Popconfirm
            title="Сбросить все цены к исходным значениям?"
            description="Файл переопределений door_price_overrides.json будет удалён, калькулятор вернётся к заводскому прайсу."
            onConfirm={handleResetToDefaults}
            okText="Да, сбросить"
            cancelText="Отмена"
            okButtonProps={{ danger: true }}
          >
            <Button danger>
              Сброс к заводским ценам
            </Button>
          </Popconfirm>
        </Space>
      </div>

      <Tabs items={tabItems} defaultActiveKey="base_constructions" type="card" />

      {/* Модальное окно добавления кастомной опции */}
      <Modal
        title="➕ Добавление новой опции / позиции фурнитуры"
        open={isAddModalOpen}
        onCancel={() => setIsAddModalOpen(false)}
        footer={null}
        destroyOnHidden
      >
        <Form
          form={addForm}
          layout="vertical"
          onFinish={handleAddCustomItem}
          initialValues={{
            category: 'locks',
            unit: '₽/шт',
            price: 1500,
          }}
        >
          <Form.Item
            name="category"
            label="Категория"
            rules={[{ required: true, message: 'Выберите категорию' }]}
          >
            <Select>
              <Select.Option value="locks">🔐 Замки и цилиндры</Select.Option>
              <Select.Option value="handles">🚪 Ручки и антипаника</Select.Option>
              <Select.Option value="closers">🔩 Доводчики</Select.Option>
              <Select.Option value="glazing_pp">🪟 Остекление</Select.Option>
              <Select.Option value="addons">🛠 Дополнительные опции</Select.Option>
            </Select>
          </Form.Item>

          <Form.Item
            name="name"
            label="Наименование позиции"
            rules={[{ required: true, message: 'Введите название' }]}
          >
            <Input placeholder="Например: Замок электромеханический CISA" />
          </Form.Item>

          <Form.Item
            name="key"
            label="Системный идентификатор (ключ)"
            rules={[
              { required: true, message: 'Введите уникальный ключ латиницей' },
              { pattern: /^[a-zA-Z0-9_]+$/, message: 'Только английские буквы, цифры и _' },
            ]}
            extra="Используется в коде расчёта (например: cisa_12011)"
          >
            <Input placeholder="cisa_12011" />
          </Form.Item>

          <Space size={16} style={{ width: '100%' }}>
            <Form.Item
              name="price"
              label="Цена, ₽"
              rules={[{ required: true, message: 'Укажите цену' }]}
              style={{ width: 220 }}
            >
              <InputNumber min={0} step={50} style={{ width: '100%' }} />
            </Form.Item>

            <Form.Item
              name="unit"
              label="Единица измерения"
              rules={[{ required: true }]}
              style={{ width: 220 }}
            >
              <Select>
                <Select.Option value="₽/шт">₽/шт</Select.Option>
                <Select.Option value="₽/м²">₽/м²</Select.Option>
                <Select.Option value="₽/пог.м">₽/пог.м</Select.Option>
                <Select.Option value="₽/компл">₽/компл</Select.Option>
              </Select>
            </Form.Item>
          </Space>

          <Form.Item name="description" label="Описание / примечание">
            <Input.TextArea rows={2} placeholder="Краткое описание назначения опции" />
          </Form.Item>

          <Divider style={{ margin: '12px 0' }} />

          <Form.Item style={{ marginBottom: 0, textAlign: 'right' }}>
            <Space>
              <Button onClick={() => setIsAddModalOpen(false)}>Отмена</Button>
              <Button type="primary" htmlType="submit" icon={<PlusOutlined />}>
                Добавить позицию
              </Button>
            </Space>
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
