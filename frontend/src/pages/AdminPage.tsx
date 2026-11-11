import { useState, useEffect } from 'react'
import {
  Card,
  Tabs,
  Table,
  Button,
  Space,
  Typography,
  message,
  Modal,
  Form,
  Input,
  Select,
  Tag,
  Popconfirm,
  Checkbox,
  InputNumber,
  Row,
  Col,
  Tooltip,
} from 'antd'
import {
  KeyOutlined,
  PlusOutlined,
  DeleteOutlined,
  SaveOutlined,
  ReloadOutlined,
  TeamOutlined,
  SafetyCertificateOutlined,
  DollarOutlined,
  EyeOutlined,
  ApiOutlined,
  CheckCircleOutlined,
} from '@ant-design/icons'
import { api } from '../api' 
import {
  authApi,
  doorPricesApi,
  type User,
  type UserPermissions,
  type DoorPriceCategory,
  type CustomDoorItem,
} from '../api'

const { Title, Text, Paragraph } = Typography

export default function AdminPage() {
  const [loading, setLoading] = useState(false)
  const [activeTab, setActiveTab] = useState('users')

  // --- Раздел 1: Пользователи ---
  const [usersList, setUsersList] = useState<User[]>([])
  const [isAddUserModalOpen, setIsAddUserModalOpen] = useState(false)
  const [isChangePassModalOpen, setIsChangePassModalOpen] = useState(false)
  const [selectedUserForPass, setSelectedUserForPass] = useState<User | null>(null)
  const [addUserForm] = Form.useForm()
  const [changePassForm] = Form.useForm()

  // --- Раздел 2: Права ролей ---
  const [permissionsMap, setPermissionsMap] = useState<Record<string, UserPermissions>>({})
  const [savingPermissions, setSavingPermissions] = useState(false)

  // --- Раздел 4: Интеграция Bitrix24 ---
  const [bxWebhook, setBxWebhook] = useState('')
  const [bxStage, setBxStage] = useState('')
  const [bxNotifyUser, setBxNotifyUser] = useState('')
  const [bxLastSync, setBxLastSync] = useState('')
  const [bxTesting, setBxTesting] = useState(false)
  const [bxSaving, setBxSaving] = useState(false)
  const [bxProfile, setBxProfile] = useState<any>(null)
  const [bxRecentDeals, setBxRecentDeals] = useState<any[]>([])
  const [bxLoadingDeals, setBxLoadingDeals] = useState(false)

  // --- Раздел 3: Прайсы дверей ---
  const [categories, setCategories] = useState<DoorPriceCategory[]>([])
  const [customItems, setCustomItems] = useState<CustomDoorItem[]>([])
  const [editedPrices, setEditedPrices] = useState<Record<string, Record<string, number>>>({})
  const [savingCategory, setSavingCategory] = useState<string | null>(null)
  const [selectedPriceCategory, setSelectedPriceCategory] = useState<string>('all')
  const [priceSearchQuery, setPriceSearchQuery] = useState<string>('')
  const [isAddCustomItemModalOpen, setIsAddCustomItemModalOpen] = useState(false)
  const [addCustomForm] = Form.useForm()

  const loadData = async () => {
    setLoading(true)
    try {
      const [users, perms, pricesData] = await Promise.all([
        authApi.getUsers(),
        authApi.getPermissions(),
        doorPricesApi.getAll(),
      ])
      setUsersList(users || [])
      setPermissionsMap(perms || {})
      setCategories(pricesData.categories || [])
      setCustomItems(pricesData.custom_items || [])

      const initial: Record<string, Record<string, number>> = {}
      for (const cat of pricesData.categories || []) {
        initial[cat.id] = {}
        for (const it of cat.items) {
          initial[cat.id][it.key] = it.price
        }
      }
      setEditedPrices(initial)
      api.get('/api/bitrix/settings').then((res) => {
        setBxWebhook(res.data?.webhook_url || '')
        setBxStage(res.data?.stage_id_proschet || '')
        setBxNotifyUser(res.data?.notify_user_id || '')
        setBxLastSync(res.data?.last_sync_at || '')
      }).catch(console.error)
    } catch (err: any) {
      message.error('Ошибка загрузки данных администратора: ' + (err.response?.data?.detail || err.message))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadData()
  }, [])

  // Обработчики пользователей
  const handleRoleChange = async (userId: number, newRole: string) => {
    try {
      await authApi.updateUserRole(userId, newRole)
      message.success('Роль пользователя успешно обновлена!')
      const users = await authApi.getUsers()
      setUsersList(users || [])
    } catch (err: any) {
      message.error('Ошибка обновления роли: ' + (err.response?.data?.detail || err.message))
    }
  }

  const handleCreateUser = async (values: any) => {
    try {
      await authApi.createUser(values)
      message.success(`Пользователь «${values.username}» успешно создан!`)
      setIsAddUserModalOpen(false)
      addUserForm.resetFields()
      const users = await authApi.getUsers()
      setUsersList(users || [])
    } catch (err: any) {
      message.error('Ошибка создания пользователя: ' + (err.response?.data?.detail || err.message))
    }
  }

  const handleChangePassword = async (values: any) => {
    if (!selectedUserForPass) return
    try {
      await authApi.changePassword(selectedUserForPass.id, values.new_password)
      message.success(`Пароль для «${selectedUserForPass.username}» успешно изменён!`)
      setIsChangePassModalOpen(false)
      changePassForm.resetFields()
    } catch (err: any) {
      message.error('Ошибка смены пароля: ' + (err.response?.data?.detail || err.message))
    }
  }

  const handleDeleteUser = async (userId: number) => {
    try {
      await authApi.deleteUser(userId)
      message.success('Пользователь удалён!')
      const users = await authApi.getUsers()
      setUsersList(users || [])
    } catch (err: any) {
      message.error('Ошибка удаления: ' + (err.response?.data?.detail || err.message))
    }
  }

  const handleImpersonate = async (user: User) => {
    try {
      const res = await authApi.impersonateUser(user.id)
      localStorage.setItem('calc_dev_token', res.access_token)
      localStorage.setItem('calc_dev_user', JSON.stringify(res.user))
      message.success(`Вы переключились на аккаунт: ${user.full_name} (${user.role}). Страница обновится.`)
      setTimeout(() => {
        window.location.href = '/orders'
      }, 700)
    } catch (err: any) {
      message.error('Ошибка переключения: ' + (err.response?.data?.detail || err.message))
    }
  }

  const handleSavePermissions = async () => {
    setSavingPermissions(true)
    try {
      await authApi.savePermissions(permissionsMap)
      message.success('Права доступа ролей успешно сохранены!')
    } catch (err: any) {
      message.error('Ошибка сохранения прав: ' + (err.response?.data?.detail || err.message))
    } finally {
      setSavingPermissions(false)
    }
  }

  // Обработчики цен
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

  const handleSaveCategoryPrices = async (categoryId: string) => {
    setSavingCategory(categoryId)
    try {
      const categoryOverrides = editedPrices[categoryId] || {}
      await doorPricesApi.updateCategory(categoryId, categoryOverrides)
      message.success('Цены успешно сохранены!')
      const data = await doorPricesApi.getAll()
      setCategories(data.categories || [])
    } catch (err: any) {
      message.error('Ошибка сохранения цен: ' + (err.response?.data?.detail || err.message))
    } finally {
      setSavingCategory(null)
    }
  }

  const handleSaveAllCategories = async () => {
    setSavingCategory('all')
    try {
      for (const cat of categories) {
        const categoryOverrides = editedPrices[cat.id] || {}
        await doorPricesApi.updateCategory(cat.id, categoryOverrides)
      }
      message.success('Все разделы прайс-листа успешно сохранены!')
      const data = await doorPricesApi.getAll()
      setCategories(data.categories || [])
    } catch (err: any) {
      message.error('Ошибка сохранения цен: ' + (err.response?.data?.detail || err.message))
    } finally {
      setSavingCategory(null)
    }
  }

  const handleAddCustomItem = async (values: any) => {
    try {
      await doorPricesApi.addCustomItem(values)
      message.success(`Позиция «${values.name}» успешно добавлена в прайс!`)
      setIsAddCustomItemModalOpen(false)
      addCustomForm.resetFields()
      const data = await doorPricesApi.getAll()
      setCustomItems(data.custom_items || [])
    } catch (err: any) {
      message.error('Ошибка добавления: ' + (err.response?.data?.detail || err.message))
    }
  }

  const handleDeleteCustomItem = async (key: string) => {
    try {
      await doorPricesApi.deleteCustomItem(key)
      message.success('Позиция успешно удалена из прайса!')
      const data = await doorPricesApi.getAll()
      setCustomItems(data.custom_items || [])
    } catch (err: any) {
      message.error('Ошибка удаления: ' + (err.response?.data?.detail || err.message))
    }
  }

  // --- Вкладка 1: Пользователи и роли ---
  const renderUsersTab = () => {
    const columns = [
      {
        title: 'ID',
        dataIndex: 'id',
        key: 'id',
        width: 50,
      },
      {
        title: 'Логин',
        dataIndex: 'username',
        key: 'username',
        width: 140,
        render: (u: string) => <Text strong>{u}</Text>,
      },
      {
        title: 'ФИО сотрудника',
        dataIndex: 'full_name',
        key: 'full_name',
        render: (fn: string) => <Text strong>{fn || '—'}</Text>,
      },
      {
        title: 'Роль в системе',
        dataIndex: 'role',
        key: 'role',
        width: 240,
        render: (role: string, user: User) => (
          <Select
            value={role}
            style={{ width: '100%' }}
            onChange={(val) => handleRoleChange(user.id, val)}
          >
            <Select.Option value="admin">👑 Администратор / Руководитель</Select.Option>
            <Select.Option value="production">🏭 Начальник производства / Цех</Select.Option>
            <Select.Option value="director">👔 Директор</Select.Option>
            <Select.Option value="manager">💼 Менеджер по продажам</Select.Option>
          </Select>
        ),
      },
      {
        title: 'Контакты',
        key: 'contacts',
        render: (_: any, r: any) => (
          <div style={{ fontSize: 13 }}>
            <div>{r.phone || '—'}</div>
            <div style={{ color: '#8c8c8c' }}>{r.email || ''}</div>
          </div>
        ),
      },
      {
        title: 'Действия',
        key: 'actions',
        width: 320,
        render: (_: any, user: User) => (
          <Space>
            <Button
              size="small"
              icon={<KeyOutlined />}
              onClick={() => {
                setSelectedUserForPass(user)
                setIsChangePassModalOpen(true)
              }}
            >
              Пароль
            </Button>
            <Button
              size="small"
              type="dashed"
              icon={<EyeOutlined />}
              onClick={() => handleImpersonate(user)}
            >
              Войти как
            </Button>
            {user.id !== 1 && (
              <Popconfirm
                title={`Удалить пользователя ${user.username}?`}
                onConfirm={() => handleDeleteUser(user.id)}
                okText="Удалить"
                cancelText="Отмена"
                okButtonProps={{ danger: true }}
              >
                <Button size="small" danger icon={<DeleteOutlined />} />
              </Popconfirm>
            )}
          </Space>
        ),
      },
    ]

    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
        <Card
          title={
            <Space>
              <TeamOutlined style={{ color: '#1677ff' }} />
              <span>Сотрудники компании и разграничение ролей</span>
              <Tag color="blue">{usersList.length} пользователей в ng_calc.db</Tag>
            </Space>
          }
          extra={
            <Space>
              <Button icon={<ReloadOutlined />} onClick={loadData} loading={loading}>
                Обновить
              </Button>
              <Button
                type="primary"
                icon={<PlusOutlined />}
                onClick={() => setIsAddUserModalOpen(true)}
              >
                Добавить сотрудника
              </Button>
            </Space>
          }
        >
          <Paragraph type="secondary">
            Управляйте учётными записями, ролями и паролями. Роль <b>«Менеджер по продажам»</b> изолирует сотрудника от цеховой себестоимости, 2D-раскроя и базовых прайсов. Роль <b>«Начальник производства»</b> открывает сводный раскрой, объединение партий и расчёт материалов.
          </Paragraph>
          <Table
            dataSource={usersList}
            columns={columns}
            rowKey="id"
            loading={loading}
            pagination={false}
          />
        </Card>
      </div>
    )
  }

  // --- Вкладка 2: Матрица прав ролей ---
  const renderPermissionsTab = () => {
    const rolesList = [
      { key: 'manager', title: '💼 Менеджер по продажам' },
      { key: 'production', title: '🏭 Начальник производства / Цех' },
      { key: 'admin', title: '👑 Администратор' },
      { key: 'director', title: '👔 Директор' },
    ]

    return (
      <Card
        title={
          <Space>
            <SafetyCertificateOutlined style={{ color: '#52c41a' }} />
            <span>Матрица прав доступа для ролей системы</span>
          </Space>
        }
        extra={
          <Button
            type="primary"
            icon={<SaveOutlined />}
            onClick={handleSavePermissions}
            loading={savingPermissions}
          >
            Сохранить настройки доступа
          </Button>
        }
      >
        <Paragraph type="secondary">
          Отметьте галочками, какие модули и производственные инструменты разрешены для каждой роли. Настройки сохраняются в <code>role_permissions.json</code> и действуют моментально.
        </Paragraph>
        <Table
          pagination={false}
          dataSource={rolesList}
          rowKey="key"
          columns={[
            {
              title: 'Роль сотрудника',
              dataIndex: 'title',
              key: 'title',
              width: 240,
              render: (t: string) => <Text strong>{t}</Text>,
            },
            {
              title: 'Калькулятор стеклопакетов',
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
                    Себестоимость цеха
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
                    История отчётов
                  </Checkbox>
                )
              },
            },
            {
              title: 'Редактирование цен и прайсов',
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
                    Прайсы дверей
                  </Checkbox>
                )
              },
            },
          ]}
        />
      </Card>
    )
  }

  // --- Вкладка 3: Прайс-лист дверей ---
  const renderPricesTab = () => {
    // Фильтрация категорий по вкладке и поисковому запросу
    const q = priceSearchQuery.trim().toLowerCase()
    const filteredCategories = categories
      .filter((cat) => selectedPriceCategory === 'all' || cat.id === selectedPriceCategory)
      .map((cat) => {
        if (!q) return cat
        const filteredItems = cat.items.filter(
          (it) =>
            it.name.toLowerCase().includes(q) ||
            it.key.toLowerCase().includes(q) ||
            (it.desc && it.desc.toLowerCase().includes(q))
        )
        return { ...cat, items: filteredItems }
      })
      .filter((cat) => cat.items.length > 0 || !q)

    const categoryTabItems = [
      { key: 'all', label: `Все категории (${categories.length})` },
      ...categories.map((cat) => ({
        key: cat.id,
        label: `${cat.title.split(' ')[0]} ${cat.title.split(' ').slice(1, 3).join(' ')} (${cat.items.length})`,
      })),
      ...(customItems.length > 0 ? [{ key: 'custom', label: `➕ Пользовательские (${customItems.length})` }] : []),
    ]

    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        <Card size="small" style={{ background: '#f8fafc', border: '1px solid #e2e8f0' }}>
          <Row gutter={[12, 12]} align="middle" justify="space-between">
            <Col xs={24} md={10}>
              <Input.Search
                placeholder="🔍 Поиск по прайсам (замок, остекление, металл, доборы)..."
                value={priceSearchQuery}
                onChange={(e) => setPriceSearchQuery(e.target.value)}
                allowClear
                style={{ width: '100%' }}
              />
            </Col>
            <Col xs={24} md={14} style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
              <Button
                type="primary"
                icon={<SaveOutlined />}
                loading={savingCategory === 'all'}
                onClick={handleSaveAllCategories}
                style={{ background: '#16a34a', borderColor: '#16a34a' }}
              >
                Сохранить все разделы
              </Button>
              <Button
                type="default"
                icon={<PlusOutlined />}
                onClick={() => setIsAddCustomItemModalOpen(true)}
              >
                Добавить новую опцию
              </Button>
              <Button
                icon={<ReloadOutlined />}
                onClick={loadData}
                loading={loading}
              >
                Обновить
              </Button>
            </Col>
          </Row>
        </Card>

        {/* Быстрый переключатель категорий прайса */}
        <Tabs
          type="card"
          size="small"
          activeKey={selectedPriceCategory}
          onChange={setSelectedPriceCategory}
          items={categoryTabItems}
          style={{ marginBottom: 0 }}
        />

        {selectedPriceCategory !== 'custom' &&
          filteredCategories.map((cat) => (
            <Card
              key={cat.id}
              title={
                <Space>
                  <span>{cat.title}</span>
                  <Tag color="blue">{cat.items.length} поз.</Tag>
                </Space>
              }
              size="small"
              extra={
                <Button
                  type="primary"
                  size="small"
                  icon={<SaveOutlined />}
                  loading={savingCategory === cat.id}
                  onClick={() => handleSaveCategoryPrices(cat.id)}
                >
                  Сохранить раздел
                </Button>
              }
            >
              <Table
                dataSource={cat.items}
                rowKey="key"
                pagination={false}
                size="small"
                columns={[
                  {
                    title: 'Наименование позиции',
                    dataIndex: 'name',
                    key: 'name',
                    render: (t: string) => <span style={{ fontWeight: 500 }}>{t}</span>,
                  },
                  {
                    title: 'Код (ID)',
                    dataIndex: 'key',
                    key: 'key',
                    width: 160,
                    render: (k: string) => <Tag style={{ fontFamily: 'monospace' }}>{k}</Tag>,
                  },
                  {
                    title: 'Цена в расчёте',
                    dataIndex: 'price',
                    key: 'price',
                    width: 170,
                    render: (_: any, item: any) => (
                      <InputNumber
                        min={0}
                        step={50}
                        value={editedPrices[cat.id]?.[item.key] ?? item.price}
                        onChange={(v) => handlePriceChange(cat.id, item.key, v)}
                        style={{ width: 140 }}
                        addonAfter="₽"
                      />
                    ),
                  },
                  { title: 'Ед.', dataIndex: 'unit', key: 'unit', width: 90 },
                  {
                    title: 'Описание / Прайс-источник',
                    dataIndex: 'desc',
                    key: 'desc',
                    render: (d: string) => <Text type="secondary">{d || '—'}</Text>,
                  },
                ]}
              />
            </Card>
          ))}

        {(selectedPriceCategory === 'all' || selectedPriceCategory === 'custom') && customItems.length > 0 && (
          <Card
            title={
              <Space>
                <PlusOutlined style={{ color: '#1890ff' }} />
                <span>Пользовательские дополнительные позиции и опции</span>
                <Tag color="cyan">{customItems.length} поз.</Tag>
              </Space>
            }
            size="small"
          >
            <Table
              dataSource={customItems}
              rowKey="key"
              pagination={false}
              size="small"
              columns={[
                { title: 'Наименование позиции', dataIndex: 'name', key: 'name' },
                { title: 'Код', dataIndex: 'key', key: 'key', width: 140, render: (k) => <Tag color="blue">{k}</Tag> },
                { title: 'Цена', dataIndex: 'price', key: 'price', width: 140, render: (p) => `${Number(p).toLocaleString('ru-RU')} ₽` },
                { title: 'Ед.', dataIndex: 'unit', key: 'unit', width: 90 },
                {
                  title: 'Действие',
                  key: 'action',
                  width: 100,
                  render: (_: any, r: any) => (
                    <Popconfirm
                      title="Удалить эту опцию из прайса?"
                      onConfirm={() => handleDeleteCustomItem(r.key)}
                      okText="Удалить"
                      cancelText="Отмена"
                    >
                      <Button danger size="small" icon={<DeleteOutlined />} />
                    </Popconfirm>
                  ),
                },
              ]}
            />
          </Card>
        )}
      </div>
    )
  }

  const handleTestBitrixConnection = async () => {
    setBxTesting(true)
    try {
      const res = await api.post('/api/bitrix/test-connection')
      setBxProfile(res.data?.profile || {})
      message.success('Соединение с Bitrix24 успешно подтверждено!')
      loadRecentBitrixDeals()
    } catch (e: any) {
      message.error(`Ошибка проверки связи: ${e.response?.data?.detail || e.message || e}`)
      setBxProfile(null)
    } finally {
      setBxTesting(false)
    }
  }

  const loadRecentBitrixDeals = async () => {
    setBxLoadingDeals(true)
    try {
      const res = await api.get('/api/bitrix/recent-deals?limit=15')
      setBxRecentDeals(res.data?.deals || [])
    } catch (e) {
      console.error(e)
    } finally {
      setBxLoadingDeals(false)
    }
  }

  const handleSaveBitrixSettings = async () => {
    setBxSaving(true)
    try {
      await api.post('/api/bitrix/settings', {
        webhook_url: bxWebhook,
        stage_id_proschet: bxStage,
        notify_user_id: bxNotifyUser,
      })
      message.success('Настройки интеграции с Bitrix24 сохранены')
    } catch (e: any) {
      message.error(`Ошибка сохранения: ${e.response?.data?.detail || e.message || e}`)
    } finally {
      setBxSaving(false)
    }
  }

  const renderBitrixTab = () => {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        <Card
          title={
            <Space>
              <ApiOutlined style={{ color: '#ea580c' }} />
              <span>Параметры входящего вебхука Bitrix24</span>
            </Space>
          }
          extra={
            <Space>
              <Button icon={<CheckCircleOutlined />} onClick={handleTestBitrixConnection} loading={bxTesting}>
                Проверить соединение
              </Button>
              <Button type="primary" icon={<SaveOutlined />} onClick={handleSaveBitrixSettings} loading={bxSaving}>
                Сохранить настройки
              </Button>
            </Space>
          }
        >
          <Paragraph type="secondary" style={{ fontSize: 13 }}>
            Интеграция работает через защищенный входящий вебхук Bitrix24 (без необходимости платных тарифов и сложных приложений).
            При нажатии «Загрузить из Bitrix24» система опрашивает сделки в стадии просчёта и создает заказы в калькуляторе.
          </Paragraph>

          <Row gutter={16}>
            <Col span={14}>
              <Form layout="vertical">
                <Form.Item label="Входящий вебхук Bitrix24 (URL):" help="Формат: https://ваш-портал.bitrix24.ru/rest/1/ключ/">
                  <Input.Password
                    value={bxWebhook}
                    onChange={(e) => setBxWebhook(e.target.value)}
                    placeholder="https://bdk31.bitrix24.ru/rest/1/xxxxxxxxxxxx/"
                  />
                </Form.Item>
                <Row gutter={12}>
                  <Col span={12}>
                    <Form.Item label="STAGE_ID стадии «Просчёт»:" help="ID стадии в Bitrix (например: PREPARATION или C6:NEW)">
                      <Input
                        value={bxStage}
                        onChange={(e) => setBxStage(e.target.value)}
                        placeholder="PREPARATION"
                      />
                    </Form.Item>
                  </Col>
                  <Col span={12}>
                    <Form.Item label="ID пользователя для уведомлений:" help="ID сотрудника в Bitrix24 (например: 1)">
                      <Input
                        value={bxNotifyUser}
                        onChange={(e) => setBxNotifyUser(e.target.value)}
                        placeholder="1"
                      />
                    </Form.Item>
                  </Col>
                </Row>
              </Form>
            </Col>

            <Col span={10}>
              <Card size="small" style={{ background: '#f8fafc', height: '100%' }}>
                <Title level={5} style={{ marginTop: 0 }}>Статус подключения</Title>
                {bxProfile ? (
                  <Space orientation="vertical" size={4}>
                    <div><Tag color="green">Соединение активно</Tag></div>
                    <div>Пользователь: <b>{bxProfile.NAME} {bxProfile.LAST_NAME}</b> (ID: {bxProfile.ID})</div>
                    <div>Администратор: {bxProfile.ADMIN ? 'Да (полные права)' : 'Нет'}</div>
                    {bxLastSync && <div style={{ fontSize: 12, color: '#64748b' }}>Посл. синхронизация: {bxLastSync}</div>}
                  </Space>
                ) : (
                  <Text type="secondary">Нажмите «Проверить соединение», чтобы запросить профиль владельца вебхука из Bitrix24.</Text>
                )}
              </Card>
            </Col>
          </Row>
        </Card>

        {/* Таблица последних сделок из Bitrix24 для быстрой настройки стадии */}
        <Card
          size="small"
          title={
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span>Последние сделки из CRM Bitrix24 (подсказка для выбора STAGE_ID)</span>
              <Button size="small" icon={<ReloadOutlined />} onClick={loadRecentBitrixDeals} loading={bxLoadingDeals}>
                Обновить список сделок
              </Button>
            </div>
          }
        >
          <Table
            dataSource={bxRecentDeals}
            rowKey="ID"
            size="small"
            pagination={{ pageSize: 8 }}
            loading={bxLoadingDeals}
            columns={[
              { title: 'ID', dataIndex: 'ID', width: 80, render: (id: string) => <Tag color="orange">#{id}</Tag> },
              { title: 'Название сделки', dataIndex: 'TITLE', render: (t: string) => <b>{t}</b> },
              {
                title: 'Стадия (STAGE_ID)',
                dataIndex: 'STAGE_ID',
                width: 170,
                render: (st: string) => (
                  <Tooltip title="Нажмите, чтобы подставить этот STAGE_ID в настройку выше">
                    <Tag
                      color="blue"
                      style={{ cursor: 'pointer' }}
                      onClick={() => {
                        setBxStage(st)
                        message.info(`Подставлен STAGE_ID: ${st}`)
                      }}
                    >
                      {st}
                    </Tag>
                  </Tooltip>
                ),
              },
              { title: 'Воронка (CATEGORY_ID)', dataIndex: 'CATEGORY_ID', width: 140, render: (c: string) => c ? `Воронка №${c}` : 'Основная' },
              { title: 'ID Компании', dataIndex: 'COMPANY_ID', width: 110, render: (cid: string) => cid ? `Комп. #${cid}` : <span style={{ color: '#cbd5e1' }}>—</span> },
              { title: 'Изменена', dataIndex: 'DATE_MODIFY', width: 150, render: (d: string) => d ? d.replace('T', ' ').substring(0, 16) : '—' },
            ]}
          />
        </Card>
      </div>
    )
  }

  const mainTabs = [
    {
      key: 'users',
      label: (
        <span>
          <TeamOutlined /> 👤 Пользователи и роли ({usersList.length})
        </span>
      ),
      children: renderUsersTab(),
    },
    {
      key: 'permissions',
      label: (
        <span>
          <SafetyCertificateOutlined /> 🔐 Права доступа ролей
        </span>
      ),
      children: renderPermissionsTab(),
    },
    {
      key: 'prices',
      label: (
        <span>
          <DollarOutlined /> 💰 Прайс-лист дверей и фурнитуры
        </span>
      ),
      children: renderPricesTab(),
    },
    {
      key: 'bitrix',
      label: (
        <span>
          <ApiOutlined /> 🔗 Интеграция с Bitrix24
        </span>
      ),
      children: renderBitrixTab(),
    },
  ]

  return (
    <div style={{ padding: '24px', maxWidth: 1400, margin: '0 auto' }}>
      <div style={{ marginBottom: 16 }}>
        <Title level={3} style={{ margin: 0 }}>
          ⚙️ Панель администратора
        </Title>
        <Text type="secondary">
          Управление учётными записями, ролями доступа сотрудников, прайсами и правилами видимости калькуляторов.
        </Text>
      </div>

      <Tabs items={mainTabs} activeKey={activeTab} onChange={setActiveTab} type="card" />

      {/* Модальное окно добавления пользователя */}
      <Modal
        title="➕ Добавление нового сотрудника"
        open={isAddUserModalOpen}
        onCancel={() => setIsAddUserModalOpen(false)}
        footer={null}
        destroyOnHidden
      >
        <Form form={addUserForm} layout="vertical" onFinish={handleCreateUser} initialValues={{ role: 'manager' }}>
          <Form.Item name="username" label="Логин (латиницей)" rules={[{ required: true, message: 'Укажите логин' }]}>
            <Input placeholder="Например: ivanov" />
          </Form.Item>
          <Form.Item name="password" label="Пароль" rules={[{ required: true, message: 'Укажите пароль' }]}>
            <Input.Password placeholder="Пароль для входа" />
          </Form.Item>
          <Form.Item name="full_name" label="ФИО сотрудника" rules={[{ required: true, message: 'Укажите ФИО' }]}>
            <Input placeholder="Иванов Иван Иванович" />
          </Form.Item>
          <Form.Item name="role" label="Роль" rules={[{ required: true }]}>
            <Select>
              <Select.Option value="manager">💼 Менеджер по продажам</Select.Option>
              <Select.Option value="production">🏭 Начальник производства / Цех</Select.Option>
              <Select.Option value="admin">👑 Администратор</Select.Option>
              <Select.Option value="director">👔 Директор</Select.Option>
            </Select>
          </Form.Item>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="phone" label="Телефон">
                <Input placeholder="+7 (900) 000-00-00" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="email" label="Email">
                <Input placeholder="name@domain.ru" />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item style={{ marginBottom: 0, textAlign: 'right' }}>
            <Space>
              <Button onClick={() => setIsAddUserModalOpen(false)}>Отмена</Button>
              <Button type="primary" htmlType="submit">
                Создать сотрудника
              </Button>
            </Space>
          </Form.Item>
        </Form>
      </Modal>

      {/* Модальное окно смены пароля */}
      <Modal
        title={`🔑 Смена пароля для ${selectedUserForPass?.full_name || selectedUserForPass?.username}`}
        open={isChangePassModalOpen}
        onCancel={() => setIsChangePassModalOpen(false)}
        footer={null}
        destroyOnHidden
      >
        <Form form={changePassForm} layout="vertical" onFinish={handleChangePassword}>
          <Form.Item
            name="new_password"
            label="Новый пароль"
            rules={[{ required: true, min: 3, message: 'Минимум 3 символа' }]}
          >
            <Input.Password placeholder="Введите новый пароль" />
          </Form.Item>
          <Form.Item style={{ marginBottom: 0, textAlign: 'right' }}>
            <Space>
              <Button onClick={() => setIsChangePassModalOpen(false)}>Отмена</Button>
              <Button type="primary" htmlType="submit">
                Сохранить пароль
              </Button>
            </Space>
          </Form.Item>
        </Form>
      </Modal>

      {/* Модальное окно добавления опции прайса */}
      <Modal
        title="➕ Добавление позиции прайса"
        open={isAddCustomItemModalOpen}
        onCancel={() => setIsAddCustomItemModalOpen(false)}
        footer={null}
        destroyOnHidden
      >
        <Form form={addCustomForm} layout="vertical" onFinish={handleAddCustomItem} initialValues={{ category: 'locks', unit: '₽/шт', price: 1000 }}>
          <Form.Item name="category" label="Категория" rules={[{ required: true }]}>
            <Select>
              <Select.Option value="locks">🔐 Замки и цилиндры</Select.Option>
              <Select.Option value="handles">🚪 Ручки и антипаника</Select.Option>
              <Select.Option value="closers">🔩 Доводчики</Select.Option>
              <Select.Option value="glazing_pp">🪟 Остекление</Select.Option>
              <Select.Option value="addons">🛠 Дополнительные опции</Select.Option>
            </Select>
          </Form.Item>
          <Form.Item name="name" label="Наименование" rules={[{ required: true }]}>
            <Input placeholder="Название фурнитуры или работы" />
          </Form.Item>
          <Form.Item name="key" label="Код латиницей" rules={[{ required: true, pattern: /^[a-zA-Z0-9_]+$/ }]}>
            <Input placeholder="например: lock_cisa_12011" />
          </Form.Item>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="price" label="Цена, ₽" rules={[{ required: true }]}>
                <InputNumber min={0} step={50} style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="unit" label="Ед. изм." rules={[{ required: true }]}>
                <Select>
                  <Select.Option value="₽/шт">₽/шт</Select.Option>
                  <Select.Option value="₽/м²">₽/м²</Select.Option>
                  <Select.Option value="₽/пог.м">₽/пог.м</Select.Option>
                  <Select.Option value="₽/компл">₽/компл</Select.Option>
                </Select>
              </Form.Item>
            </Col>
          </Row>
          <Form.Item style={{ marginBottom: 0, textAlign: 'right' }}>
            <Space>
              <Button onClick={() => setIsAddCustomItemModalOpen(false)}>Отмена</Button>
              <Button type="primary" htmlType="submit">
                Добавить позицию
              </Button>
            </Space>
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
