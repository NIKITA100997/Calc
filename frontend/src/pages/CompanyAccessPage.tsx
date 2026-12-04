import { useCallback, useEffect, useState } from 'react'
import { Alert, Button, Card, Checkbox, Form, Input, message, Modal, Select, Space, Table, Tag, Typography } from 'antd'
import { PlusOutlined, ReloadOutlined, SafetyCertificateOutlined } from '@ant-design/icons'
import { authApi, type CompanyAccess, type User } from '../api'

const { Title, Text } = Typography
const companies = [
  { code: 'fire_doors', name: 'Противопожарные двери' },
  { code: 'entrance_interior', name: 'Входные и межкомнатные двери' },
]
const roles = [
  { value: 'admin', label: 'Администратор компании' },
  { value: 'director', label: 'Руководитель' },
  { value: 'head_sales', label: 'Начальник отдела продаж' },
  { value: 'manager', label: 'Менеджер' },
  { value: 'production', label: 'Производство' },
  { value: 'assembler', label: 'Сборщик (печать этикеток)' },
]
const permissionGroups = [
  { title: 'Калькуляторы', entries: [
    ['calculator.pp.view', 'Просмотр калькулятора ПП'],
    ['calculator.pp.calculate', 'Расчёт ПП'],
    ['calculator.pp.history.view', 'История расчётов ПП'],
    ['calculator.entrance.view', 'Просмотр входного калькулятора'],
    ['calculator.entrance.calculate', 'Расчёт входных дверей'],
    ['calculator.interior.view', 'Просмотр межкомнатного калькулятора'],
    ['calculator.interior.calculate', 'Расчёт межкомнатных дверей'],
  ] },
  { title: 'Заказы и производство', entries: [
    ['orders.view', 'Просмотр заказов'], ['orders.edit', 'Изменение заказов'],
    ['orders.manage', 'Управление заказами'], ['production.view', 'Просмотр производства'],
    ['production.manage', 'Управление производством'], ['glass.request', 'Заказ стеклопакетов'],
    ['labels.assembly', 'Сборка (терминал печати этикеток)'],
  ] },
  { title: 'Настройки и документы', entries: [
    ['prices.view', 'Просмотр цен'], ['prices.edit', 'Изменение цен'],
    ['settings.view', 'Просмотр настроек'], ['settings.edit', 'Изменение настроек'],
    ['history.view', 'Просмотр истории'], ['documents.export', 'Экспорт документов'],
    ['analytics.view', 'Просмотр аналитики'], ['users.manage', 'Управление пользователями'],
  ] },
]

export default function CompanyAccessPage() {
  const [users, setUsers] = useState<User[]>([])
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState<number | null>(null)
  const [createOpen, setCreateOpen] = useState(false)
  const [creating, setCreating] = useState(false)
  const [savingPermission, setSavingPermission] = useState<string | null>(null)
  const [createForm] = Form.useForm()
  const [permissionsTarget, setPermissionsTarget] = useState<{ userId: number; companyCode: string } | null>(null)

  const loadUsers = useCallback(async () => {
    setLoading(true)
    try {
      setUsers(await authApi.getCompanyUsers())
    } catch (error: any) {
      message.error(error.response?.data?.detail || 'Не удалось загрузить пользователей')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { void loadUsers() }, [loadUsers])

  const updateMembership = async (user: User, company: typeof companies[number], value: string) => {
    setSaving(user.id)
    try {
      if (value === 'none') {
        await authApi.revokeCompanyMembership(user.id, company.code)
        message.success(`Доступ ${user.full_name || user.username} отозван`)
      } else {
        await authApi.setCompanyMembership(user.id, company.code, value)
        message.success(`Роль для ${user.full_name || user.username} обновлена`)
      }
      await loadUsers()
    } catch (error: any) {
      message.error(error.response?.data?.detail || 'Не удалось изменить доступ')
    } finally {
      setSaving(null)
    }
  }

  const createUser = async (values: { username: string; password: string; full_name: string; role: string; company_code: string }) => {
    setCreating(true)
    try {
      await authApi.createUser(values)
      message.success(`Сотрудник «${values.full_name}» создан`)
      setCreateOpen(false)
      createForm.resetFields()
      await loadUsers()
    } catch (error: any) {
      message.error(error.response?.data?.detail || 'Не удалось создать сотрудника')
    } finally {
      setCreating(false)
    }
  }

  const savePermission = async (access: CompanyAccess, userId: number, permission: string, allowed: boolean) => {
    const inherited = !!access.role_permissions?.[permission]
    setSavingPermission(permission)
    try {
      if (allowed === inherited) {
        await authApi.clearCompanyPermission(userId, access.code, permission)
      } else {
        await authApi.setCompanyPermission(userId, access.code, permission, allowed)
      }
      await loadUsers()
      message.success('Разрешение обновлено')
    } catch (error: any) {
      message.error(error.response?.data?.detail || 'Не удалось изменить разрешение')
    } finally {
      setSavingPermission(null)
    }
  }

  const resetAllOverrides = async (access: CompanyAccess, userId: number) => {
    setSavingPermission('reset')
    try {
      for (const permission of Object.keys(access.permission_overrides || {})) {
        await authApi.clearCompanyPermission(userId, access.code, permission)
      }
      await loadUsers()
      message.success('Все индивидуальные разрешения сброшены к роли')
    } catch (error: any) {
      message.error(error.response?.data?.detail || 'Не удалось сбросить разрешения')
    } finally {
      setSavingPermission(null)
    }
  }

  const membershipColumn = (company: typeof companies[number]) => ({
    title: company.name,
    key: company.code,
    width: 270,
    render: (_: unknown, user: User) => {
      const access = user.companies?.find((entry: CompanyAccess) => entry.code === company.code)
      return (
        <Space direction="vertical" style={{ width: '100%' }} size={5}>
          <Select
            aria-label={`Доступ ${user.full_name || user.username}: ${company.name}`}
            value={access?.role || 'none'}
            disabled={saving === user.id}
            loading={saving === user.id}
            style={{ width: '100%' }}
            onChange={(value) => void updateMembership(user, company, value)}
            options={[{ value: 'none', label: 'Нет доступа' }, ...roles]}
          />
          {access && <Button type="link" size="small" style={{ padding: 0, height: 'auto' }} onClick={() => setPermissionsTarget({ userId: user.id, companyCode: company.code })}>
            Разрешения {Object.keys(access.permission_overrides || {}).length > 0 && <Tag color="orange">индивидуальные</Tag>}
          </Button>}
        </Space>
      )
    },
  })

  return (
    <div style={{ maxWidth: 1200, margin: '0 auto', padding: 24 }}>
      <Space align="center" style={{ marginBottom: 16 }}>
        <SafetyCertificateOutlined style={{ fontSize: 24, color: '#1677ff' }} />
        <div>
          <Title level={3} style={{ margin: 0 }}>Доступ к компаниям</Title>
          <Text type="secondary">Назначайте отдельную роль в каждой компании. Совместный доступ выдаётся добавлением второй роли.</Text>
        </div>
      </Space>

      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 16 }}
        message="Права каждой компании настраиваются отдельно"
        description="Роль задаёт базовые разрешения в выбранной компании. Чтобы точечно открыть или закрыть отдельные действия, используйте ссылку „Разрешения“. Для совместной работы сотрудника в двух контурах назначьте ему членство в обеих компаниях."
      />

      <Card
        title={<Space><Tag color="blue">Системный администратор</Tag><span>Участники и роли по компаниям</span></Space>}
        extra={<Space>
          <Button icon={<ReloadOutlined />} onClick={() => void loadUsers()} loading={loading}>Обновить</Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreateOpen(true)}>Новый сотрудник</Button>
        </Space>}
      >
        <Table<User>
          rowKey="id"
          loading={loading}
          dataSource={users}
          pagination={{ pageSize: 15, showSizeChanger: false }}
          columns={[
            { title: 'Сотрудник', key: 'employee', render: (_: unknown, user) => <><strong>{user.full_name || user.username}</strong><br /><Text type="secondary">{user.username}</Text></> },
            { title: 'Системный администратор', dataIndex: 'platform_admin', key: 'platform_admin', width: 180, render: (value: boolean) => value ? <Tag color="gold">Да</Tag> : <Text type="secondary">Нет</Text> },
            membershipColumn(companies[0]),
            membershipColumn(companies[1]),
          ]}
        />
      </Card>

      <Modal
        title="Новый сотрудник"
        open={createOpen}
        onCancel={() => setCreateOpen(false)}
        onOk={() => createForm.submit()}
        confirmLoading={creating}
        destroyOnHidden
      >
        <Form form={createForm} layout="vertical" initialValues={{ role: 'manager', company_code: 'fire_doors' }} onFinish={createUser}>
          <Form.Item name="full_name" label="ФИО" rules={[{ required: true, message: 'Укажите ФИО' }]}><Input autoComplete="name" /></Form.Item>
          <Form.Item name="username" label="Логин" rules={[{ required: true, message: 'Укажите логин' }]}><Input autoComplete="username" /></Form.Item>
          <Form.Item name="password" label="Пароль" rules={[{ required: true, min: 3, message: 'Введите пароль длиной не менее 3 символов' }]}><Input.Password autoComplete="new-password" /></Form.Item>
          <Form.Item name="company_code" label="Компания" rules={[{ required: true }]}>
            <Select options={companies.map(({ code, name }) => ({ value: code, label: name }))} />
          </Form.Item>
          <Form.Item name="role" label="Роль в компании" rules={[{ required: true }]}>
            <Select options={roles} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={`Разрешения: ${users.find((user) => user.id === permissionsTarget?.userId)?.full_name || ''} · ${companies.find((company) => company.code === permissionsTarget?.companyCode)?.name || ''}`}
        open={!!permissionsTarget}
        onCancel={() => setPermissionsTarget(null)}
        footer={<Space>
          <Button onClick={() => setPermissionsTarget(null)}>Закрыть</Button>
          {permissionsTarget && (() => {
            const targetUser = users.find((user) => user.id === permissionsTarget.userId)
            const access = targetUser?.companies?.find((entry) => entry.code === permissionsTarget.companyCode)
            return access && Object.keys(access.permission_overrides || {}).length > 0
              ? <Button loading={savingPermission === 'reset'} disabled={!!savingPermission && savingPermission !== 'reset'} onClick={() => void resetAllOverrides(access, permissionsTarget.userId)}>Сбросить к роли</Button>
              : null
          })()}
        </Space>}
        width={680}
        destroyOnHidden
      >
        {permissionsTarget && (() => {
          const targetUser = users.find((user) => user.id === permissionsTarget.userId)
          const access = targetUser?.companies?.find((entry) => entry.code === permissionsTarget.companyCode)
          if (!targetUser || !access) return <Alert type="info" message="Членство отозвано" />
          return <Space direction="vertical" size="large" style={{ width: '100%' }}>
            <Alert type="info" showIcon message={`Базовая роль: ${roles.find((role) => role.value === access.role)?.label || access.role}`} description="Переключатель меняет только индивидуальное право. Если значение совпадает с правом роли, настройка автоматически сбрасывается к наследованию." />
            {permissionGroups.map((group) => <div key={group.title}>
              <Typography.Title level={5}>{group.title}</Typography.Title>
              <Space direction="vertical" style={{ width: '100%' }}>
                {group.entries.map(([permission, label]) => {
                  const hasOverride = Object.prototype.hasOwnProperty.call(access.permission_overrides || {}, permission)
                  return <Space key={permission} style={{ width: '100%', justifyContent: 'space-between' }}>
                    <Checkbox
                      checked={!!access.permissions[permission]}
                      disabled={!!savingPermission}
                      onChange={(event) => void savePermission(access, targetUser.id, permission, event.target.checked)}
                    >{label}</Checkbox>
                    <Tag color={hasOverride ? 'orange' : 'default'}>{hasOverride ? 'Индивидуально' : 'По роли'}</Tag>
                  </Space>
                })}
              </Space>
            </div>)}
          </Space>
        })()}
      </Modal>
    </div>
  )
}
