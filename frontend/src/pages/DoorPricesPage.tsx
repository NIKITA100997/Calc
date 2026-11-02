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
  Checkbox,
} from 'antd'
import {
  SaveOutlined,
  ReloadOutlined,
  PlusOutlined,
  DeleteOutlined,
  DollarOutlined,
  CheckCircleOutlined,
  TeamOutlined,
} from '@ant-design/icons'
import {
  doorPricesApi,
  authApi,
  type DoorPriceCategory,
  type DoorPriceItem,
  type CustomDoorItem,
  type User,
  type UserPermissions,
} from '../api'

const { Title, Text, Paragraph } = Typography

export default function DoorPricesPage() {
  const [loading, setLoading] = useState(false)
  const [categories, setCategories] = useState<DoorPriceCategory[]>([])
  const [customItems, setCustomItems] = useState<CustomDoorItem[]>([])
  const [editedPrices, setEditedPrices] = useState<Record<string, Record<string, number>>>({})
  const [savingCategory, setSavingCategory] = useState<string | null>(null)

  // Состояние вкладки «Роли и права доступа»
  const [usersList, setUsersList] = useState<User[]>([])
  const [loadingUsers, setLoadingUsers] = useState(false)
  const [permissionsMap, setPermissionsMap] = useState<Record<string, UserPermissions>>({})
  const [savingPermissions, setSavingPermissions] = useState(false)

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

  const loadUsersAndPermissions = async () => {
    setLoadingUsers(true)
    try {
      const [u, p] = await Promise.all([authApi.getUsers(), authApi.getPermissions()])
      setUsersList(u || [])
      setPermissionsMap(p || {})
    } catch (e: any) {
      console.error(e)
    } finally {
      setLoadingUsers(false)
    }
  }

  const handleRoleChange = async (userId: number, newRole: string) => {
    try {
      await authApi.updateUserRole(userId, newRole)
      message.success('Роль пользователя успешно обновлена!')
      await loadUsersAndPermissions()
    } catch (err: any) {
      message.error('Ошибка обновления роли: ' + (err.response?.data?.detail || err.message))
    }
  }

  const handleSavePermissions = async () => {
    setSavingPermissions(true)
    try {
      await authApi.savePermissions(permissionsMap)
      message.success('Права ролей успешно сохранены!')
    } catch (err: any) {
      message.error('Ошибка сохранения прав: ' + (err.response?.data?.detail || err.message))
    } finally {
      setSavingPermissions(false)
    }
  }

  useEffect(() => {
    loadPrices()
    loadUsersAndPermissions()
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

  const renderRolesTab = () => {
    const userColumns = [
      {
        title: 'ID',
        dataIndex: 'id',
        key: 'id',
        width: 60,
      },
      {
        title: 'Логин',
        dataIndex: 'username',
        key: 'username',
        width: 140,
        render: (u: string) => <Text strong>{u}</Text>,
      },
      {
        title: 'ФИО пользователя',
        dataIndex: 'full_name',
        key: 'full_name',
        render: (fn: string) => fn || '—',
      },
      {
        title: 'Текущая роль',
        dataIndex: 'role',
        key: 'role',
        width: 260,
        render: (role: string, user: User) => (
          <Select
            value={role}
            style={{ width: '100%' }}
            onChange={(val) => handleRoleChange(user.id, val)}
          >
            <Select.Option value="admin">👑 Администратор</Select.Option>
            <Select.Option value="production">🏭 Начальник производства</Select.Option>
            <Select.Option value="director">👔 Руководство / Директор</Select.Option>
            <Select.Option value="manager">💼 Менеджер по продажам</Select.Option>
          </Select>
        ),
      },
      {
        title: 'Контакты',
        key: 'contacts',
        render: (_: any, r: any) => (
          <Text type="secondary" style={{ fontSize: 12 }}>
            {r.phone || ''} {r.email ? `(${r.email})` : ''}
          </Text>
        ),
      },
    ]

    const rolesList = [
      { key: 'manager', title: '💼 Менеджер по продажам' },
      { key: 'production', title: '🏭 Начальник производства / Цех' },
      { key: 'admin', title: '👑 Администратор' },
      { key: 'director', title: '👔 Директор' },
    ]

    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
        <Card
          title={
            <Space>
              <TeamOutlined style={{ color: '#1677ff' }} />
              <span>Пользователи системы и назначение ролей</span>
              <Tag color="blue">{usersList.length} сотрудников</Tag>
            </Space>
          }
          extra={
            <Button icon={<ReloadOutlined />} onClick={loadUsersAndPermissions} loading={loadingUsers}>
              Обновить
            </Button>
          }
        >
          <Paragraph type="secondary">
            Назначьте роли сотрудникам компании. Менеджеры по продажам имеют доступ к приёму заказов и отправке заявок на остекление, но закрыты от внутренних цен, цеховой себестоимости стеклопакетов и прайсов.
          </Paragraph>
          <Table
            dataSource={usersList}
            columns={userColumns}
            rowKey="id"
            loading={loadingUsers}
            pagination={false}
          />
        </Card>

        <Card
          title={
            <Space>
              <CheckCircleOutlined style={{ color: '#52c41a' }} />
              <span>Матрица прав доступа для ролей</span>
            </Space>
          }
          extra={
            <Button
              type="primary"
              icon={<SaveOutlined />}
              onClick={handleSavePermissions}
              loading={savingPermissions}
            >
              Сохранить права ролей
            </Button>
          }
        >
          <Paragraph type="secondary">
            Настройте, какие модули и разделы видны каждой роли в системе.
          </Paragraph>
          <Table
            pagination={false}
            dataSource={rolesList}
            rowKey="key"
            columns={[
              {
                title: 'Роль',
                dataIndex: 'title',
                key: 'title',
                width: 250,
                render: (t: string) => <Text strong>{t}</Text>,
              },
              {
                title: 'Цеховой калькулятор стеклопакетов',
                key: 'view_prod_calc',
                render: (_: any, r: any) => {
                  const val = permissionsMap[r.key]?.view_prod_calc ?? (r.key !== 'manager')
                  return (
                    <Checkbox
                      checked={val}
                      onChange={(e) => {
                        setPermissionsMap({
                          ...permissionsMap,
                          [r.key]: {
                            ...permissionsMap[r.key],
                            view_prod_calc: e.target.checked,
                          },
                        })
                      }}
                    >
                      Калькулятор цеха
                    </Checkbox>
                  )
                },
              },
              {
                title: '2D-раскрой и столы триплекса',
                key: 'view_cutting_layout',
                render: (_: any, r: any) => {
                  const val = permissionsMap[r.key]?.view_cutting_layout ?? (r.key !== 'manager')
                  return (
                    <Checkbox
                      checked={val}
                      onChange={(e) => {
                        setPermissionsMap({
                          ...permissionsMap,
                          [r.key]: {
                            ...permissionsMap[r.key],
                            view_cutting_layout: e.target.checked,
                          },
                        })
                      }}
                    >
                      Раскрой и КИМ
                    </Checkbox>
                  )
                },
              },
              {
                title: 'Объединение заказов в партии',
                key: 'merge_orders',
                render: (_: any, r: any) => {
                  const val = permissionsMap[r.key]?.merge_orders ?? (r.key !== 'manager')
                  return (
                    <Checkbox
                      checked={val}
                      onChange={(e) => {
                        setPermissionsMap({
                          ...permissionsMap,
                          [r.key]: {
                            ...permissionsMap[r.key],
                            merge_orders: e.target.checked,
                          },
                        })
                      }}
                    >
                      Сводные партии
                    </Checkbox>
                  )
                },
              },
              {
                title: 'Архив и выгрузки Excel',
                key: 'view_history_archive',
                render: (_: any, r: any) => {
                  const val = permissionsMap[r.key]?.view_history_archive ?? (r.key !== 'manager')
                  return (
                    <Checkbox
                      checked={val}
                      onChange={(e) => {
                        setPermissionsMap({
                          ...permissionsMap,
                          [r.key]: {
                            ...permissionsMap[r.key],
                            view_history_archive: e.target.checked,
                          },
                        })
                      }}
                    >
                      История и архив
                    </Checkbox>
                  )
                },
              },
              {
                title: 'Редактирование прайсов дверей',
                key: 'edit_prices',
                render: (_: any, r: any) => {
                  const val = permissionsMap[r.key]?.edit_prices ?? (r.key === 'admin' || r.key === 'director')
                  return (
                    <Checkbox
                      checked={val}
                      onChange={(e) => {
                        setPermissionsMap({
                          ...permissionsMap,
                          [r.key]: {
                            ...permissionsMap[r.key],
                            edit_prices: e.target.checked,
                          },
                        })
                      }}
                    >
                      Прайсы и цены
                    </Checkbox>
                  )
                },
              },
            ]}
          />
        </Card>
      </div>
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
    {
      key: 'roles',
      label: (
        <span>
          <TeamOutlined /> 👥 Роли и права доступа
        </span>
      ),
      children: renderRolesTab(),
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
