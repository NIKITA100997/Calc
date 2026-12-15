import { useState, useEffect } from 'react'
import {
  Card,
  Tabs,
  Table,
  Button,
  Alert,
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
  Radio,
} from 'antd'
import {
  KeyOutlined,
  PlusOutlined,
  DeleteOutlined,
  SaveOutlined,
  PrinterOutlined,
  ReloadOutlined,
  TeamOutlined,
  SafetyCertificateOutlined,
  DollarOutlined,
  EyeOutlined,
  ApiOutlined,
  CheckCircleOutlined,
  SwapOutlined,
} from '@ant-design/icons'
import { api } from '../api' 
import { clearSavedAdminSession, saveAdminSessionForImpersonation } from '../impersonation'
import {
  authApi,
  doorPricesApi,
  type User,
  type UserPermissions,
  type DoorPriceCategory,
  type CustomDoorItem,
} from '../api'

const { Title, Text, Paragraph } = Typography

function getCurrentUser(): User | null {
  const str = localStorage.getItem('calc_dev_user')
  if (!str) return null
  try {
    return JSON.parse(str)
  } catch {
    return null
  }
}

const DOOR_TYPE_OPTIONS = [
  { value: 'dpm_ei60', label: 'ДПМ EI-60' },
  { value: 'dpm_eis60', label: 'ДПМ EIS-60' },
  { value: 'dpm_eiws60', label: 'ДПМ EIWS-60' },
  { value: 'dtm', label: 'ДТМ (утепл.)' },
  { value: 'dtm_single', label: 'ДТМ (1-лист)' },
  { value: 'lpm_ei60', label: 'ЛПМ (люк п/п)' },
  { value: 'ltm', label: 'ЛТМ (люк техн.)' },
  { value: 'framuga', label: 'Фрамуга' },
]

export default function AdminPage() {
  const currentUser = getCurrentUser()
  // User accounts and global role definitions are platform-wide; company admin
  // roles must not see controls that the API correctly reserves for platform admins.
  const canManageUsers = !!currentUser?.platform_admin

  const firePermissions = currentUser?.companies?.find((company) => company.code === 'fire_doors')?.permissions
  const canEditSettings = canManageUsers || !!firePermissions?.['settings.edit']
  const canEditPrices = canManageUsers || !!firePermissions?.['prices.edit']

  const [printerAddress, setPrinterAddress] = useState('')
  const [printerLoading, setPrinterLoading] = useState(true)
  const [printerLoaded, setPrinterLoaded] = useState(false)
  const [printerSaving, setPrinterSaving] = useState(false)
  const [printerError, setPrinterError] = useState('')

  const [loading, setLoading] = useState(false)
  const [activeTab, setActiveTab] = useState(canManageUsers ? 'users' : canEditSettings ? 'general' : 'prices')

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
  const [editedNames, setEditedNames] = useState<Record<string, Record<string, string>>>({})
  const [editedDoorTypes, setEditedDoorTypes] = useState<Record<string, Record<string, string[]>>>({})
  const [editedLeafTypes, setEditedLeafTypes] = useState<Record<string, Record<string, string[]>>>({})
  const [editedLimits, setEditedLimits] = useState<Record<string, Record<string, { min_w?: number; max_w?: number; min_h?: number; max_h?: number; max_glass_pct?: number }>>>({})
  const [savingCategory, setSavingCategory] = useState<string | null>(null)
  const [selectedPriceCategory, setSelectedPriceCategory] = useState<string>('all')
  const [priceSearchQuery, setPriceSearchQuery] = useState<string>('')
  const [isAddCustomItemModalOpen, setIsAddCustomItemModalOpen] = useState(false)
  const [addCustomForm] = Form.useForm()

  const loadData = async () => {
    setLoading(true)
    try {
      // 1. Загрузка цен и каталога (доступна всем, кто может просматривать/редактировать прайс)
      if (canEditPrices) {
        try {
          const pricesData = await doorPricesApi.getAll()
          setCategories(pricesData.categories || [])
          setCustomItems(pricesData.custom_items || [])

          const initialPrices: Record<string, Record<string, number>> = {}
          const initialNames: Record<string, Record<string, string>> = {}
          const initialDoorTypes: Record<string, Record<string, string[]>> = {}
          const initialLeafTypes: Record<string, Record<string, string[]>> = {}
          const initialLimits: Record<string, Record<string, { min_w?: number; max_w?: number; min_h?: number; max_h?: number; max_glass_pct?: number }>> = {}
          for (const cat of pricesData.categories || []) {
            initialPrices[cat.id] = {}
            initialNames[cat.id] = {}
            initialDoorTypes[cat.id] = {}
            initialLeafTypes[cat.id] = {}
            initialLimits[cat.id] = {}
            for (const it of cat.items) {
              initialPrices[cat.id][it.key] = it.price
              initialNames[cat.id][it.key] = it.name
              initialDoorTypes[cat.id][it.key] = it.door_types || []
              initialLeafTypes[cat.id][it.key] = it.leaf_types || []
              initialLimits[cat.id][it.key] = {
                min_w: it.min_w,
                max_w: it.max_w,
                min_h: it.min_h,
                max_h: it.max_h,
                max_glass_pct: it.max_glass_pct,
              }
            }
          }
          setEditedPrices(initialPrices)
          setEditedNames(initialNames)
          setEditedDoorTypes(initialDoorTypes)
          setEditedLeafTypes(initialLeafTypes)
          setEditedLimits(initialLimits)
        } catch (priceErr: any) {
          console.error('Ошибка загрузки цен:', priceErr)
          message.error('Ошибка загрузки прайс-листа: ' + (priceErr.response?.data?.detail || priceErr.message))
        }
      }

      // 2. Загрузка пользователей и ролевых прав (только если есть доступ к управлению пользователями)
      if (canManageUsers) {
        try {
          const [users, perms] = await Promise.all([
            authApi.getUsers(),
            authApi.getPermissions(),
          ])
          setUsersList(users || [])
          setPermissionsMap(perms || {})
        } catch (userErr: any) {
          console.warn('Доступ к пользователям ограничен:', userErr)
        }

        // 3. Bitrix настройки
        api.get('/api/bitrix/settings').then((res) => {
          setBxWebhook(res.data?.webhook_url || '')
          setBxStage(res.data?.stage_id_proschet || '')
          setBxNotifyUser(res.data?.notify_user_id || '')
          setBxLastSync(res.data?.last_sync_at || '')
        }).catch(() => {})
      }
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
      saveAdminSessionForImpersonation()
      const res = await authApi.impersonateUser(user.id)
      localStorage.setItem('calc_dev_token', res.access_token)
      localStorage.setItem('calc_dev_user', JSON.stringify(res.user))
      message.success(`Вы переключились на аккаунт: ${user.full_name} (${user.role}). Страница обновится.`)
      setTimeout(() => {
        window.location.href = '/orders'
      }, 700)
    } catch (err: any) {
      clearSavedAdminSession()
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

  // Обработчики цен и наименований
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

  const handleNameChange = (categoryId: string, key: string, value: string) => {
    setEditedNames((prev) => ({
      ...prev,
      [categoryId]: {
        ...(prev[categoryId] || {}),
        [key]: value,
      },
    }))
  }

  const handleLimitChange = (
    categoryId: string,
    key: string,
    field: 'min_w' | 'max_w' | 'min_h' | 'max_h' | 'max_glass_pct',
    value: number | null
  ) => {
    setEditedLimits((prev) => ({
      ...prev,
      [categoryId]: {
        ...(prev[categoryId] || {}),
        [key]: {
          ...(prev[categoryId]?.[key] || {}),
          [field]: value !== null ? value : undefined,
        },
      },
    }))
  }

  const pricesForSave = (categoryId: string) => {
    const prices = editedPrices[categoryId] || {}
    if (categoryId !== 'base_constructions') return prices
    const items = categories.find((category) => category.id === categoryId)?.items ?? []
    return Object.fromEntries(Object.entries(prices).filter(([key, price]) =>
      !key.startsWith('eiws60_') || items.find((item) => item.key === key)?.price !== price))
  }

  const handleSaveCategoryPrices = async (categoryId: string) => {
    setSavingCategory(categoryId)
    try {
      const categoryPrices = pricesForSave(categoryId)
      const categoryNames = editedNames[categoryId] || {}
      const categoryLimits = editedLimits[categoryId] || {}
      await doorPricesApi.updateCategory(categoryId, categoryPrices, categoryNames, categoryLimits)
      message.success('Раздел успешно сохранён (цены, названия и габариты)!')
      const data = await doorPricesApi.getAll()
      setCategories(data.categories || [])
    } catch (err: any) {
      message.error('Ошибка сохранения: ' + (err.response?.data?.detail || err.message))
    } finally {
      setSavingCategory(null)
    }
  }

  const handleSaveAllCategories = async () => {
    setSavingCategory('all')
    try {
      for (const cat of categories) {
        const categoryPrices = pricesForSave(cat.id)
        const categoryNames = editedNames[cat.id] || {}
        const categoryLimits = editedLimits[cat.id] || {}
        await doorPricesApi.updateCategory(cat.id, categoryPrices, categoryNames, categoryLimits)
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

  const handleDoorTypesChange = async (catId: string, itemKey: string, vals: string[]) => {
    setEditedDoorTypes((prev) => ({
      ...prev,
      [catId]: {
        ...(prev[catId] || {}),
        [itemKey]: vals,
      },
    }))
    try {
      await doorPricesApi.updateItemDoorTypes(catId, itemKey, vals)
      message.success({ content: 'Типы дверей сохранены', key: `dt-${itemKey}`, duration: 1.5 })
    } catch (e: any) {
      message.error('Не удалось сохранить типы дверей: ' + (e.response?.data?.detail || e.message))
    }
  }

  const handleLeafTypesChange = async (catId: string, itemKey: string, vals: string[]) => {
    setEditedLeafTypes((prev) => ({
      ...prev,
      [catId]: {
        ...(prev[catId] || {}),
        [itemKey]: vals,
      },
    }))
    try {
      await doorPricesApi.updateItemLeafTypes(catId, itemKey, vals)
      message.success({ content: 'Польность сохранена', key: `lt-${itemKey}`, duration: 1.5 })
    } catch (e: any) {
      message.error('Не удалось сохранить польность: ' + (e.response?.data?.detail || e.message))
    }
  }

  const handleAddItem = async (values: any) => {
    try {
      const leafTypes =
        values.leaf_types_choice === '1p'
          ? ['1p']
          : values.leaf_types_choice === '2p'
          ? ['2p']
          : (values.leaf_types || [])
      await doorPricesApi.addItem({
        category: values.category,
        is_cylinder: values.category === 'locks' && values.hardware_kind === 'cylinder',
        name: values.name,
        price: Number(values.price),
        key: values.key?.trim() || undefined,
        price_2p: values.price_2p ? Number(values.price_2p) : undefined,
        unit: values.unit,
        desc: values.desc,
        door_types: values.door_types || [],
        leaf_types: leafTypes,
      })
      message.success(`Позиция «${values.name}» успешно добавлена в раздел!`)
      setIsAddCustomItemModalOpen(false)
      addCustomForm.resetFields()
      const data = await doorPricesApi.getAll()
      setCategories(data.categories || [])
      setSelectedPriceCategory(values.category)

      // Инициализируем новые значения
      const initialPrices: Record<string, Record<string, number>> = {}
      const initialNames: Record<string, Record<string, string>> = {}
      const initialDoorTypes: Record<string, Record<string, string[]>> = {}
      const initialLeafTypes: Record<string, Record<string, string[]>> = {}
      for (const cat of data.categories || []) {
        initialPrices[cat.id] = {}
        initialNames[cat.id] = {}
        initialDoorTypes[cat.id] = {}
        initialLeafTypes[cat.id] = {}
        for (const it of cat.items) {
          initialPrices[cat.id][it.key] = it.price
          initialNames[cat.id][it.key] = it.name
          initialDoorTypes[cat.id][it.key] = it.door_types || []
          initialLeafTypes[cat.id][it.key] = it.leaf_types || []
        }
      }
      setEditedPrices(initialPrices)
      setEditedNames(initialNames)
      setEditedDoorTypes(initialDoorTypes)
      setEditedLeafTypes(initialLeafTypes)
    } catch (err: any) {
      message.error('Ошибка добавления: ' + (err.response?.data?.detail || err.message))
    }
  }

  const handleDeleteItem = async (categoryId: string, key: string) => {
    try {
      await doorPricesApi.deleteItem(categoryId, key)
      message.success('Позиция удалена из раздела!')
      const data = await doorPricesApi.getAll()
      setCategories(data.categories || [])
    } catch (err: any) {
      message.error('Ошибка удаления: ' + (err.response?.data?.detail || err.message))
    }
  }

  const [moveModal, setMoveModal] = useState<{ open: boolean; fromCategory: string; key: string; name: string }>({
    open: false,
    fromCategory: '',
    key: '',
    name: '',
  })
  const [moveTargetCat, setMoveTargetCat] = useState<string>('')
  const [movingItem, setMovingItem] = useState(false)

  const handleMoveItem = async () => {
    if (!moveTargetCat || moveTargetCat === moveModal.fromCategory) {
      message.warning('Выберите целевую категорию')
      return
    }
    setMovingItem(true)
    try {
      await doorPricesApi.moveItem(moveModal.fromCategory, moveTargetCat, moveModal.key)
      message.success(`Позиция «${moveModal.name}» перенесена!`)
      setMoveModal({ open: false, fromCategory: '', key: '', name: '' })
      setMoveTargetCat('')
      const data = await doorPricesApi.getAll()
      setCategories(data.categories || [])
      const initialPrices: Record<string, Record<string, number>> = {}
      const initialNames: Record<string, Record<string, string>> = {}
      const initialDoorTypes: Record<string, Record<string, string[]>> = {}
      const initialLeafTypes: Record<string, Record<string, string[]>> = {}
      for (const cat of data.categories || []) {
        initialPrices[cat.id] = {}
        initialNames[cat.id] = {}
        initialDoorTypes[cat.id] = {}
        initialLeafTypes[cat.id] = {}
        for (const it of cat.items) {
          initialPrices[cat.id][it.key] = it.price
          initialNames[cat.id][it.key] = it.name
          initialDoorTypes[cat.id][it.key] = it.door_types || []
          initialLeafTypes[cat.id][it.key] = it.leaf_types || []
        }
      }
      setEditedPrices(initialPrices)
      setEditedNames(initialNames)
      setEditedDoorTypes(initialDoorTypes)
      setEditedLeafTypes(initialLeafTypes)
    } catch (err: any) {
      message.error('Ошибка переноса: ' + (err.response?.data?.detail || err.message))
    } finally {
      setMovingItem(false)
    }
  }

  const openAddItemModal = (categoryId?: string) => {
    const targetCat = categoryId && categoryId !== 'all' && categoryId !== 'custom' ? categoryId : 'locks'
    let defaultUnit = '₽/шт'
    if (targetCat === 'dobory') defaultUnit = '₽/мм'
    else if (targetCat === 'glazing_pp' || targetCat === 'glazing_tech' || targetCat === 'base_constructions') defaultUnit = '₽/м²'
    else if (targetCat === 'extra_solutions' || targetCat === 'raw_materials') defaultUnit = '₽/изд'

    addCustomForm.resetFields()
    addCustomForm.setFieldsValue({
      category: targetCat,
      unit: defaultUnit,
      price: 1000,
    })
    setIsAddCustomItemModalOpen(true)
  }

  const handleDeleteCustomItem = async (key: string) => {
    try {
      await doorPricesApi.deleteCustomItem(key)
      message.success('Позиция успешно удалена из прайса!')
      const data = await doorPricesApi.getAll()
      setCustomItems(data.custom_items || [])
      setCategories(data.categories || [])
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
            <Select.Option value="admin">👑 Администратор</Select.Option>
            <Select.Option value="director">👔 Директор</Select.Option>
            <Select.Option value="head_sales">💼👑 Начальник отдела продаж</Select.Option>
            <Select.Option value="manager">💼 Менеджер по продажам</Select.Option>
            <Select.Option value="production">🏭 Начальник производства / Цех</Select.Option>
            <Select.Option value="assembler">🔧 Сборщик (печать этикеток)</Select.Option>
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
      { key: 'head_sales', title: '💼👑 Начальник отдела продаж' },
      { key: 'manager', title: '💼 Менеджер по продажам' },
      { key: 'production', title: '🏭 Начальник производства / Цех' },
      { key: 'assembler', title: '🔧 Сборщик (печать этикеток)' },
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
                onClick={() => openAddItemModal(selectedPriceCategory)}
              >
                Добавить позицию в раздел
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
                <Space>
                  <Button
                    type="dashed"
                    size="small"
                    icon={<PlusOutlined />}
                    onClick={() => openAddItemModal(cat.id)}
                  >
                    Добавить позицию
                  </Button>
                  <Button
                    type="primary"
                    size="small"
                    icon={<SaveOutlined />}
                    loading={savingCategory === cat.id}
                    onClick={() => handleSaveCategoryPrices(cat.id)}
                  >
                    Сохранить раздел
                  </Button>
                </Space>
              }
            >
              <Table
                dataSource={cat.items}
                rowKey="key"
                pagination={false}
                size="small"
                tableLayout="fixed"
                scroll={{
                  x: ['base_constructions', 'framugi_grilles'].includes(cat.id)
                    ? 1420
                    : !['raw_materials', 'base_constructions'].includes(cat.id)
                    ? 1320
                    : 980,
                }}
                columns={[
                  {
                    title: 'Наименование позиции',
                    dataIndex: 'name',
                    key: 'name',
                    width: 380,
                    render: (_: string, item: any) => {
                      const val = editedNames[cat.id]?.[item.key] ?? item.name
                      const isCustom = item.is_custom
                      return (
                        <Space direction="vertical" size={2} style={{ width: '100%' }}>
                          <Input
                            value={val}
                            title={val}
                            onChange={(e) => handleNameChange(cat.id, item.key, e.target.value)}
                            style={{ width: '100%', fontWeight: 500 }}
                            placeholder="Наименование позиции"
                          />
                          {isCustom && (
                            <Tag color="green" style={{ fontSize: 10, lineHeight: '14px', margin: 0 }}>
                              Добавлено пользователем
                            </Tag>
                          )}
                        </Space>
                      )
                    },
                  },
                  {
                    title: 'Код (ID)',
                    dataIndex: 'key',
                    key: 'key',
                    width: 105,
                    render: (k: string) => <Tag style={{ fontFamily: 'monospace', margin: 0 }}>{k}</Tag>,
                  },
                  {
                    title: 'Цена',
                    dataIndex: 'price',
                    key: 'price',
                    width: 135,
                    render: (_: any, item: any) => (
                      <InputNumber
                        min={item.key === 'kl_none' ? undefined : 0}
                        step={50}
                        value={editedPrices[cat.id]?.[item.key] ?? item.price}
                        onChange={(v) => handlePriceChange(cat.id, item.key, v)}
                        style={{ width: 115 }}
                        addonAfter="₽"
                      />
                    ),
                  },
                  {
                    title: 'Ед.',
                    dataIndex: 'unit',
                    key: 'unit',
                    width: 80,
                    align: 'center' as const,
                    render: (u: string) => (
                      <span style={{ whiteSpace: 'nowrap', fontWeight: 500 }}>{u || 'шт.'}</span>
                    ),
                  },
                  ...(['base_constructions', 'framugi_grilles'].includes(cat.id)
                    ? [
                        {
                          title: (
                            <Tooltip title="Минимальная и максимальная ширина изделия по прайсу (мм)">
                              <span style={{ cursor: 'help' }}>Ширина W (мм)</span>
                            </Tooltip>
                          ),
                          key: 'dims_w',
                          width: 165,
                          render: (_: any, item: any) => {
                            const curMin =
                              editedLimits[cat.id]?.[item.key]?.min_w !== undefined
                                ? editedLimits[cat.id][item.key].min_w
                                : item.min_w
                            const curMax =
                              editedLimits[cat.id]?.[item.key]?.max_w !== undefined
                                ? editedLimits[cat.id][item.key].max_w
                                : item.max_w
                            return (
                              <Space size={3} style={{ whiteSpace: 'nowrap' }}>
                                <InputNumber
                                  size="small"
                                  placeholder="от"
                                  value={curMin}
                                  min={200}
                                  max={4000}
                                  step={50}
                                  style={{ width: 66 }}
                                  onChange={(v) => handleLimitChange(cat.id, item.key, 'min_w', v)}
                                />
                                <span>—</span>
                                <InputNumber
                                  size="small"
                                  placeholder="до"
                                  value={curMax}
                                  min={300}
                                  max={4000}
                                  step={50}
                                  style={{ width: 66 }}
                                  onChange={(v) => handleLimitChange(cat.id, item.key, 'max_w', v)}
                                />
                              </Space>
                            )
                          },
                        },
                        {
                          title: (
                            <Tooltip title="Минимальная и максимальная высота изделия по прайсу (мм)">
                              <span style={{ cursor: 'help' }}>Высота H (мм)</span>
                            </Tooltip>
                          ),
                          key: 'dims_h',
                          width: 165,
                          render: (_: any, item: any) => {
                            const curMin =
                              editedLimits[cat.id]?.[item.key]?.min_h !== undefined
                                ? editedLimits[cat.id][item.key].min_h
                                : item.min_h
                            const curMax =
                              editedLimits[cat.id]?.[item.key]?.max_h !== undefined
                                ? editedLimits[cat.id][item.key].max_h
                                : item.max_h
                            return (
                              <Space size={3} style={{ whiteSpace: 'nowrap' }}>
                                <InputNumber
                                  size="small"
                                  placeholder="от"
                                  value={curMin}
                                  min={200}
                                  max={3500}
                                  step={50}
                                  style={{ width: 66 }}
                                  onChange={(v) => handleLimitChange(cat.id, item.key, 'min_h', v)}
                                />
                                <span>—</span>
                                <InputNumber
                                  size="small"
                                  placeholder="до"
                                  value={curMax}
                                  min={300}
                                  max={3500}
                                  step={50}
                                  style={{ width: 66 }}
                                  onChange={(v) => handleLimitChange(cat.id, item.key, 'max_h', v)}
                                />
                              </Space>
                            )
                          },
                        },
                        {
                          title: (
                            <Tooltip title="Максимальная доля остекления от площади двери. Для EIWS-60 укажите лимит по сертификату изделия.">
                              <span style={{ cursor: 'help' }}>Макс. стекло</span>
                            </Tooltip>
                          ),
                          key: 'max_glass_pct',
                          width: 110,
                          render: (_: any, item: any) => {
                            const curPct =
                              editedLimits[cat.id]?.[item.key]?.max_glass_pct !== undefined
                                ? editedLimits[cat.id][item.key].max_glass_pct
                                : item.max_glass_pct
                            return (
                              <InputNumber
                                size="small"
                                min={0}
                                max={100}
                                step={1}
                                value={curPct}
                                addonAfter="%"
                                style={{ width: 95 }}
                                onChange={(v) => handleLimitChange(cat.id, item.key, 'max_glass_pct', v)}
                              />
                            )
                          },
                        },
                      ]
                    : []),
                  ...(!['raw_materials', 'base_constructions'].includes(cat.id)
                    ? [
                        {
                          title: 'Типы дверей',
                          key: 'door_types',
                          width: 180,
                          render: (_: any, item: any) => {
                            const currentTypes = editedDoorTypes[cat.id]?.[item.key] ?? item.door_types ?? []
                            return (
                              <Select
                                mode="multiple"
                                size="small"
                                placeholder="Все"
                                value={currentTypes}
                                onChange={(vals) => handleDoorTypesChange(cat.id, item.key, vals)}
                                options={DOOR_TYPE_OPTIONS}
                                style={{ width: '100%' }}
                                maxTagCount={1}
                                maxTagPlaceholder={(omitted) => `+${omitted.length}`}
                                popupMatchSelectWidth={false}
                                allowClear
                              />
                            )
                          },
                        },
                        {
                          title: (
                            <Tooltip title="Створки: 1 (только 1 створка), 2 (только 2 створки), 1/2 (любая)">
                              <span style={{ cursor: 'help' }}>Створки</span>
                            </Tooltip>
                          ),
                          key: 'leaf_types',
                          width: 130,
                          align: 'center' as const,
                          render: (_: any, item: any) => {
                            const currentLeaves = editedLeafTypes[cat.id]?.[item.key] ?? item.leaf_types ?? []
                            const currentVal =
                              currentLeaves.length === 1 && currentLeaves[0] === '1p'
                                ? '1p'
                                : currentLeaves.length === 1 && currentLeaves[0] === '2p'
                                ? '2p'
                                : 'all'

                            return (
                              <Radio.Group
                                size="small"
                                buttonStyle="solid"
                                value={currentVal}
                                onChange={(e) => {
                                  const val = e.target.value
                                  const newLeaves = val === '1p' ? ['1p'] : val === '2p' ? ['2p'] : []
                                  handleLeafTypesChange(cat.id, item.key, newLeaves)
                                }}
                                style={{ display: 'inline-flex', whiteSpace: 'nowrap' }}
                              >
                                <Tooltip title="Только 1-польные (1 створка)">
                                  <Radio.Button
                                    value="1p"
                                    style={{
                                      padding: '0 8px',
                                      fontWeight: currentVal === '1p' ? 700 : 400,
                                    }}
                                  >
                                    1
                                  </Radio.Button>
                                </Tooltip>
                                <Tooltip title="Только 2-польные (2 створки)">
                                  <Radio.Button
                                    value="2p"
                                    style={{
                                      padding: '0 8px',
                                      fontWeight: currentVal === '2p' ? 700 : 400,
                                    }}
                                  >
                                    2
                                  </Radio.Button>
                                </Tooltip>
                                <Tooltip title="Для любых дверей (1 и 2 створки)">
                                  <Radio.Button
                                    value="all"
                                    style={{
                                      padding: '0 7px',
                                      fontSize: 11,
                                      fontWeight: currentVal === 'all' ? 700 : 400,
                                    }}
                                  >
                                    1/2
                                  </Radio.Button>
                                </Tooltip>
                              </Radio.Group>
                            )
                          },
                        },
                      ]
                    : []),
                  {
                    title: 'Описание / Источник',
                    dataIndex: 'desc',
                    key: 'desc',
                    render: (d: string) => <Text type="secondary">{d || '—'}</Text>,
                  },
                  {
                    title: '',
                    key: 'action',
                    width: 84,
                    align: 'center' as const,
                    render: (_: any, item: any) => (
                      <Space size={2}>
                        <Tooltip title="Перенести в другую категорию">
                          <Button
                            type="text"
                            size="small"
                            icon={<SwapOutlined />}
                            onClick={() => {
                              setMoveModal({
                                open: true,
                                fromCategory: cat.id,
                                key: item.key,
                                name: editedNames[cat.id]?.[item.key] || item.name,
                              })
                              setMoveTargetCat('')
                            }}
                          />
                        </Tooltip>
                        <Popconfirm
                          title={`Удалить «${editedNames[cat.id]?.[item.key] || item.name}» из раздела?`}
                          onConfirm={() => handleDeleteItem(cat.id, item.key)}
                          okText="Удалить"
                          cancelText="Отмена"
                          okButtonProps={{ danger: true }}
                        >
                          <Tooltip title="Удалить позицию">
                            <Button danger type="text" size="small" icon={<DeleteOutlined />} />
                          </Tooltip>
                        </Popconfirm>
                      </Space>
                    ),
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

  useEffect(() => {
    if (!canEditSettings) return
    let active = true
    void api.get('/api/labels/batches/network-printer', { timeout: 5000 })
      .then(({ data }) => {
        if (!active) return
        if (!data.can_edit) {
          setPrinterError('Нет права менять настройки принтера')
          return
        }
        setPrinterAddress(data.ip_address ?? '')
        setPrinterLoaded(true)
      })
      .catch((error) => {
        if (active) setPrinterError(error.response?.data?.detail || 'Не удалось загрузить настройки принтера')
      })
      .finally(() => {
        if (active) setPrinterLoading(false)
      })
    return () => { active = false }
  }, [canEditSettings])

  const saveNetworkPrinter = async () => {
    if (!printerLoaded || printerSaving) return
    setPrinterSaving(true)
    setPrinterError('')
    try {
      const { data } = await api.put('/api/labels/batches/network-printer', { ip_address: printerAddress.trim() })
      setPrinterAddress(data.ip_address ?? '')
      message.success(data.configured ? 'Адрес GoDEX сохранён' : 'Сетевая печать отключена')
    } catch (error: any) {
      setPrinterError(error.response?.data?.detail || 'Не удалось сохранить настройки принтера')
    } finally {
      setPrinterSaving(false)
    }
  }

  const mainTabs = []
  if (canEditSettings) {
    mainTabs.push({
      key: 'general',
      label: 'Общие настройки',
      children: (
        <Card title={<Space><PrinterOutlined />Сетевой принтер GoDEX</Space>} loading={printerLoading}>
          <Form layout="vertical" onFinish={() => void saveNetworkPrinter()}>
            <Form.Item label="IP-адрес принтера" htmlFor="assembly-printer-ip"
              extra="Адрес общий для терминалов сборки. Пустое поле отключает прямую печать.">
              <Input id="assembly-printer-ip" value={printerAddress} placeholder="192.168.1.37"
                inputMode="decimal" autoComplete="off" disabled={!printerLoaded || printerSaving}
                onChange={(event) => setPrinterAddress(event.target.value)} />
            </Form.Item>
            {printerError && <Alert type="error" showIcon message={printerError} style={{ marginBottom: 12 }} />}
            <Button type="primary" htmlType="submit" icon={<SaveOutlined />} loading={printerSaving} disabled={!printerLoaded}>
              Сохранить
            </Button>
          </Form>
        </Card>
      ),
    })
  }
  if (canManageUsers) {
    mainTabs.push(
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
    )
  }
  if (canEditPrices) mainTabs.push(
    {
      key: 'prices',
      label: (
        <span>
          <DollarOutlined /> 💰 Прайс-лист дверей и фурнитуры
        </span>
      ),
      children: renderPricesTab(),
    },
  )
  if (canManageUsers) {
    mainTabs.push(
      {
        key: 'bitrix',
        label: (
          <span>
            <ApiOutlined /> 🔗 Интеграция с Bitrix24
          </span>
        ),
        children: renderBitrixTab(),
      },
    )
  }

  return (
    <div style={{ padding: '24px', maxWidth: 1400, margin: '0 auto' }}>
      <div style={{ marginBottom: 16 }}>
        <Title level={3} style={{ margin: 0 }}>
          {canManageUsers ? '⚙️ Панель администратора' : canEditSettings ? 'Настройки' : '💰 Прайс-лист дверей и фурнитуры'}
        </Title>
        <Text type="secondary">
          {canManageUsers
            ? 'Управление учётными записями, ролями доступа сотрудников, прайсами и правилами видимости калькуляторов.'
            : canEditSettings ? 'Настройки оборудования для производства.' : 'Управление ценами, наименованиями и типами дверей для позиций каталога фабрики.'}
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
              <Select.Option value="head_sales">💼👑 Начальник отдела продаж</Select.Option>
              <Select.Option value="production">🏭 Начальник производства / Цех</Select.Option>
              <Select.Option value="assembler">🔧 Сборщик (печать этикеток)</Select.Option>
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

      {/* Модальное окно добавления позиции в раздел прайса */}
      <Modal
        title="➕ Добавление позиции в раздел прайса"
        open={isAddCustomItemModalOpen}
        onCancel={() => setIsAddCustomItemModalOpen(false)}
        footer={null}
        destroyOnHidden
      >
        <Form
          form={addCustomForm}
          layout="vertical"
          onFinish={handleAddItem}
          initialValues={{ category: 'locks', unit: '₽/шт', price: 1000 }}
        >
          <Form.Item name="category" label="Раздел прайса" rules={[{ required: true, message: 'Выберите раздел' }]}>
            <Select>
              <Select.Option value="locks">🔐 Замки и цилиндры</Select.Option>
              <Select.Option value="handles">🚪 Ручки и антипаника</Select.Option>
              <Select.Option value="closers">🔩 Доводчики и фурнитура доп.</Select.Option>
              <Select.Option value="extra_solutions">⚡ Дополнительные решения (множественный выбор)</Select.Option>
              <Select.Option value="glazing_pp">🪟 Остекление противопожарное</Select.Option>
              <Select.Option value="glazing_tech">🪟 Остекление техническое</Select.Option>
              <Select.Option value="frames">🔲 Рамки под стекло</Select.Option>
              <Select.Option value="bumpers_thresholds">🛡️ Пороги, петли, отбойники</Select.Option>
              <Select.Option value="framugi_grilles">📐 Фрамуги, решетки и люки</Select.Option>
              <Select.Option value="dobory">📏 Доборы металлические</Select.Option>
              <Select.Option value="base_constructions">🚪 Базовые конструкции дверей</Select.Option>
              <Select.Option value="raw_materials">🧱 Себестоимость сырья и материалов</Select.Option>
            </Select>
          </Form.Item>

          <Form.Item noStyle shouldUpdate={(prev, next) => prev.category !== next.category}>
            {({ getFieldValue }) => getFieldValue('category') === 'locks' && (
              <Form.Item name="hardware_kind" label="Тип фурнитуры" initialValue="lock">
                <Radio.Group options={[
                  { label: 'Замок', value: 'lock' },
                  { label: 'Цилиндр', value: 'cylinder' },
                ]} />
              </Form.Item>
            )}
          </Form.Item>

          <Form.Item
            name="name"
            label="Наименование позиции"
            rules={[{ required: true, message: 'Введите название позиции' }]}
          >
            <Input placeholder="Например: Замок Cisa 12.011 или Подготовка под видеоглазок" />
          </Form.Item>

          <Row gutter={16}>
            <Col span={12}>
              <Form.Item
                name="price"
                label="Цена в расчёте, ₽"
                rules={[{ required: true, message: 'Укажите цену' }]}
              >
                <InputNumber min={0} step={50} style={{ width: '100%' }} placeholder="1000" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="unit" label="Единица измерения" rules={[{ required: true }]}>
                <Select>
                  <Select.Option value="₽/шт">₽/шт</Select.Option>
                  <Select.Option value="₽/изд">₽/изд</Select.Option>
                  <Select.Option value="₽/м²">₽/м²</Select.Option>
                  <Select.Option value="₽/компл">₽/компл</Select.Option>
                  <Select.Option value="₽/мм">₽/мм</Select.Option>
                  <Select.Option value="₽/кг">₽/кг</Select.Option>
                </Select>
              </Form.Item>
            </Col>
          </Row>

          <Form.Item
            noStyle
            shouldUpdate={(prev, cur) => prev.category !== cur.category}
          >
            {({ getFieldValue }) =>
              getFieldValue('category') === 'extra_solutions' ? (
                <Form.Item
                  name="price_2p"
                  label="Цена для 2-польной двери (необязательно, если отличается)"
                  tooltip="Если оставить пустым, будет использоваться основная цена"
                >
                  <InputNumber min={0} step={50} style={{ width: '100%' }} placeholder="Например: 2000" />
                </Form.Item>
              ) : null
            }
          </Form.Item>

          <Form.Item
            name="key"
            label="Код позиции (ID)"
            tooltip="Идентификатор латиницей. Если оставить пустым, сформируется автоматически из названия"
          >
            <Input placeholder="Оставьте пустым для автогенерации (например: cisa_12011)" />
          </Form.Item>

          <Form.Item name="desc" label="Описание / примечание">
            <Input placeholder="Краткое описание, артикул или примечание цеха" />
          </Form.Item>

          <Form.Item
            noStyle
            shouldUpdate={(prev, cur) => prev.category !== cur.category}
          >
            {({ getFieldValue }) => {
              const cat = getFieldValue('category')
              const isApp = !['raw_materials', 'base_constructions'].includes(cat)
              if (!isApp) return null
              return (
                <>
                  <Form.Item name="door_types" label="Применяется к типам дверей (пусто = ко всем)">
                    <Select
                      mode="multiple"
                      placeholder="Все типы дверей (по умолчанию)"
                      options={DOOR_TYPE_OPTIONS}
                      allowClear
                    />
                  </Form.Item>
                  <Form.Item name="leaf_types_choice" label="Створки / Польность" initialValue="all">
                    <Radio.Group buttonStyle="solid">
                      <Radio.Button value="all">1/2 (для любых)</Radio.Button>
                      <Radio.Button value="1p">1 (только 1 створка)</Radio.Button>
                      <Radio.Button value="2p">2 (только 2 створки)</Radio.Button>
                    </Radio.Group>
                  </Form.Item>
                </>
              )
            }}
          </Form.Item>

          <Form.Item style={{ marginBottom: 0, textAlign: 'right' }}>
            <Space>
              <Button onClick={() => setIsAddCustomItemModalOpen(false)}>Отмена</Button>
              <Button type="primary" htmlType="submit" icon={<PlusOutlined />}>
                Добавить позицию
              </Button>
            </Space>
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="Перенести позицию в другую категорию"
        open={moveModal.open}
        onCancel={() => setMoveModal({ open: false, fromCategory: '', key: '', name: '' })}
        onOk={handleMoveItem}
        okText="Перенести"
        cancelText="Отмена"
        confirmLoading={movingItem}
      >
        <Space direction="vertical" style={{ width: '100%' }} size="middle">
          <div>
            <Text type="secondary">Позиция: </Text>
            <Text strong>{moveModal.name}</Text>
          </div>
          <div>
            <div style={{ marginBottom: 6 }}>
              <Text>Целевая категория:</Text>
            </div>
            <Select
              value={moveTargetCat || undefined}
              onChange={setMoveTargetCat}
              placeholder="Выберите категорию..."
              style={{ width: '100%' }}
              options={categories
                .filter((c) => c.id !== moveModal.fromCategory)
                .map((c) => ({ value: c.id, label: c.title }))}
            />
          </div>
        </Space>
      </Modal>
    </div>
  )
}
