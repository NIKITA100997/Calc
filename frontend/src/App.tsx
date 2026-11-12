import { lazy, Suspense, useState, useEffect } from 'react'
import { Navigate, Route, Routes, Link, useLocation } from 'react-router-dom'
import { Typography, Tag, Select, message, Spin, Button, Alert } from 'antd'
import {
  FireOutlined,
  CalculatorOutlined,
  FileExcelOutlined,
  EditOutlined,
  LogoutOutlined,
  ShoppingOutlined,
  AppstoreOutlined,
  SettingOutlined,
  MenuOutlined,
  CloseOutlined,
  TagOutlined,
  CalendarOutlined,
  DollarOutlined,
  RocketOutlined,
} from '@ant-design/icons'
import { authApi, type User } from './api'

const ProductionPlanningPage = lazy(() => import('./pages/ProductionPlanningPage'))
const ProductionMonitorPage = lazy(() => import('./pages/ProductionMonitorPage'))
const DoorSchemeEditorPage = lazy(() => import('./pages/DoorSchemeEditorPage'))
const LoginPage = lazy(() => import('./pages/LoginPage'))
const NaryadEditorPage = lazy(() => import('./pages/NaryadEditorPage'))
const PPCalculatorPage = lazy(() => import('./pages/PPCalculatorPage'))
const EntranceCalculatorPage = lazy(() => import('./pages/EntranceCalculatorPage'))
const OrdersPage = lazy(() => import('./pages/OrdersPage'))
const StekloPage = lazy(() => import('./pages/StekloPage'))
const AdminPage = lazy(() => import('./pages/AdminPage'))
const AnalyticsPage = lazy(() => import('./pages/AnalyticsPage'))
const CompanyAccessPage = lazy(() => import('./pages/CompanyAccessPage'))
const QuickLabelsPage = lazy(() => import('./pages/QuickLabelsPage'))
const pageLoader = <div style={{ minHeight: '50vh', display: 'grid', placeItems: 'center' }}><Spin size="large" tip="Загрузка раздела..." /></div>

function isAuthed() {
  return !!localStorage.getItem('calc_dev_token')
}

export function getCurrentUser(): User | null {
  const str = localStorage.getItem('calc_dev_user')
  if (!str) return null
  try {
    return JSON.parse(str)
  } catch {
    return null
  }
}

function getFireAccess(user: User | null = getCurrentUser()) {
  return user?.companies?.find((company) => company.code === 'fire_doors')
}

function hasFirePermission(permission: string, user: User | null = getCurrentUser()) {
  if (user?.platform_admin || user?.role === 'admin' || user?.role === 'director') return true
  return !!getFireAccess(user)?.permissions?.[permission]
}

function hasEntrancePermission(permission: string, user: User | null = getCurrentUser()) {
  if (user?.platform_admin || user?.role === 'admin' || user?.role === 'director') return true
  return !!user?.companies?.find((company) => company.code === 'entrance_interior')?.permissions?.[permission]
}

function hasAnyFirePermission(permissions: string[], user: User | null = getCurrentUser()) {
  return permissions.some((permission) => hasFirePermission(permission, user))
}

function FirePermissionGate({ permission, children }: { permission: string; children: React.ReactNode }) {
  if (!hasFirePermission(permission)) {
    return <ProtectedLayout><div style={{ maxWidth: 680, margin: '10vh auto', padding: 24 }}><Alert type="warning" showIcon message="Нет доступа к разделу" description="Для этого раздела нет разрешения в вашей роли компании. Если доступ нужен для работы, обратитесь к системному администратору." /></div></ProtectedLayout>
  }
  return <ProtectedLayout>{children}</ProtectedLayout>
}

function EntrancePermissionGate({ permission, children }: { permission: string; children: React.ReactNode }) {
  if (!hasEntrancePermission(permission)) {
    return <ProtectedLayout><div style={{ maxWidth: 680, margin: '10vh auto', padding: 24 }}><Alert type="warning" showIcon message="Нет доступа к разделу" description="Для этого раздела нет разрешения в компании «Входные и межкомнатные двери». Если доступ нужен для работы, обратитесь к системному администратору." /></div></ProtectedLayout>
  }
  return <ProtectedLayout>{children}</ProtectedLayout>
}

function ProtectedLayout({ children }: { children: React.ReactNode }) {
  const location = useLocation()
  const [currentUser, setCurrentUser] = useState<User | null>(getCurrentUser())
  const [publicUsers, setPublicUsers] = useState<User[]>([])
  const [mobileNavOpen, setMobileNavOpen] = useState(false)

  useEffect(() => {
    if (!isAuthed()) return
    authApi
      .getMe()
      .then((u) => {
        setCurrentUser(u)
        localStorage.setItem('calc_dev_user', JSON.stringify(u))
      })
      .catch((e) => console.error(e))

    // Список сотрудников доступен только системному администратору.
    if (getCurrentUser()?.platform_admin) {
      authApi
        .getPublicUsers()
        .then((users) => setPublicUsers(users || []))
        .catch(() => {})
    }
  }, [])

  useEffect(() => {
    setMobileNavOpen(false)
  }, [location.pathname])

  if (!isAuthed()) return <Navigate to="/login" replace />

  if (Array.isArray(currentUser?.companies) && currentUser.companies.length === 0 && !currentUser.platform_admin) {
    return (
      <div style={{ maxWidth: 720, margin: '10vh auto', padding: 24 }}>
        <Alert
          type="info"
          showIcon
          message="Нет доступа к рабочим разделам"
          description="Для этой учётной записи не назначено членство ни в одной компании. Обратитесь к системному администратору."
        />
        <Button style={{ marginTop: 16 }} onClick={() => {
          localStorage.removeItem('calc_dev_token')
          localStorage.removeItem('calc_dev_user')
          window.location.href = '/login'
        }}>
          Выйти
        </Button>
      </div>
    )
  }

  const fireAccess = getFireAccess(currentUser)
  const userRole = fireAccess?.role || currentUser?.role || 'manager'
  const isManager = userRole === 'manager'
  const isAdminOrDirector = !!currentUser?.platform_admin

  const canEditPrices = currentUser?.platform_admin || userRole === 'admin' || userRole === 'director' || userRole === 'head_sales' || !!currentUser?.permissions?.edit_prices || hasFirePermission('prices.edit', currentUser)

  // Show only modules permitted by the active Fire company membership.
  let navItems: { path: string; label: string; icon: React.ReactNode }[] = []
  if (hasFirePermission('orders.view', currentUser)) navItems.push({ path: '/orders', label: isManager ? '📁 Заказы клиентов' : 'Заказы и партии', icon: <ShoppingOutlined /> })
  if (hasFirePermission('orders.view', currentUser) || hasFirePermission('production.view', currentUser)) {
    navItems.push({ path: '/production-monitor', label: '🏭 Монитор цеха', icon: <RocketOutlined /> })
    navItems.push({ path: '/planning', label: '📅 График цеха', icon: <CalendarOutlined /> })
  }
  if (hasFirePermission('calculator.pp.view', currentUser)) navItems.push({ path: '/calculator', label: 'Калькулятор ПП', icon: <FireOutlined /> })
  if (hasFirePermission('calculator.pp.view', currentUser)) navItems.push({ path: '/quick-labels', label: 'Быстрые этикетки', icon: <TagOutlined /> })
  if (hasEntrancePermission('calculator.entrance.view', currentUser)) navItems.push({ path: '/calculator/entrance', label: 'Калькулятор входных дверей', icon: <CalculatorOutlined /> })
  if (hasAnyFirePermission(['glass.request', 'production.view', 'history.view', 'settings.view'], currentUser)) navItems.push({ path: '/steklo', label: isManager ? '🪟 Заказ стеклопакетов' : '🪟 Стеклопакеты', icon: <AppstoreOutlined /> })
  if (hasFirePermission('settings.view', currentUser) || hasFirePermission('calculator.pp.view', currentUser)) navItems.push({ path: '/naryad', label: 'Макеты и документы', icon: <FileExcelOutlined /> })
  if (hasFirePermission('production.view', currentUser)) navItems.push({ path: '/door-scheme', label: 'Схема полотна', icon: <EditOutlined /> })
  if (currentUser?.platform_admin) {
    navItems.push({ path: '/admin', label: '⚙️ Администрирование', icon: <SettingOutlined /> })
  } else if (canEditPrices) {
    navItems.push({ path: '/admin', label: '💰 Прайс-лист', icon: <DollarOutlined /> })
  }
  if (hasFirePermission('analytics.view', currentUser)) navItems.push({ path: '/analytics', label: '📊 Аналитика', icon: <AppstoreOutlined /> })
  if (currentUser?.platform_admin) navItems.push({ path: '/company-access', label: 'Доступ к компаниям', icon: <SettingOutlined /> })
  if (!currentUser?.companies?.some((company) => company.code === 'fire_doors') && !currentUser?.platform_admin) {
    navItems = navItems.filter((item) => item.path === '/calculator/entrance')
  }

  const handleLogout = () => {
    localStorage.removeItem('calc_dev_token')
    localStorage.removeItem('calc_dev_user')
    window.location.href = '/login'
  }

  const handleQuickSwitchUser = async (targetUserId: number) => {
    try {
      const res = await authApi.impersonateUser(targetUserId)
      localStorage.setItem('calc_dev_token', res.access_token)
      localStorage.setItem('calc_dev_user', JSON.stringify(res.user))
      message.success(`Переключение на «${res.user.full_name || res.user.username}» (${res.user.role})`)
      window.location.reload()
    } catch (e: any) {
      message.error('Не удалось переключить аккаунт: ' + (e.response?.data?.detail || e.message))
    }
  }

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="app-header-main">
          <Typography.Text strong className="app-brand">
            <FireOutlined /> <span>Doors CRM</span>
          </Typography.Text>
          <nav className="app-desktop-nav" aria-label="Основная навигация">
            {navItems.map((item) => {
              const isActive = location.pathname.startsWith(item.path)
              return (
                <Link
                  key={item.path}
                  to={item.path}
                  className={`app-nav-link${isActive ? ' is-active' : ''}`}
                  aria-current={isActive ? 'page' : undefined}
                >
                  {item.icon}<span>{item.label}</span>
                </Link>
              )
            })}
          </nav>
        </div>

        <div className="app-header-actions">
          {/* Быстрый переключатель ролей для тестирования */}
          {isAdminOrDirector && publicUsers.length > 0 && (
            <Select
              size="small"
              value={currentUser?.id}
              className="app-user-switcher"
              popupMatchSelectWidth={260}
              onChange={handleQuickSwitchUser}
              aria-label="Просмотр от имени пользователя"
              title="Быстрый просмотр системы глазами разных сотрудников"
            >
              {publicUsers.map((u) => (
                <Select.Option key={u.id} value={u.id}>
                  {u.role === 'admin' || u.role === 'director' ? '👑' : u.role === 'head_sales' ? '💼👑' : u.role === 'production' ? '🏭' : '💼'} {u.full_name || u.username} ({u.role === 'head_sales' ? 'Нач. ОП' : u.role})
                </Select.Option>
              ))}
            </Select>
          )}

          {currentUser && (
            <Tag className="app-user-tag" color={userRole === 'admin' || userRole === 'director' ? 'gold' : userRole === 'head_sales' ? 'cyan' : userRole === 'production' ? 'purple' : 'blue'}>
              👤 {currentUser.full_name || currentUser.username} (
              {currentUser.permissions?.label || (userRole === 'head_sales' ? 'Начальник отдела продаж' : isManager ? 'Менеджер' : 'Администратор')})
            </Tag>
          )}

          <Button className="app-logout" type="text" icon={<LogoutOutlined />} onClick={handleLogout}>
            Выйти
          </Button>
          <Button
            className="app-mobile-menu-button"
            type="text"
            aria-label={mobileNavOpen ? 'Закрыть меню' : 'Открыть меню'}
            aria-expanded={mobileNavOpen}
            icon={mobileNavOpen ? <CloseOutlined /> : <MenuOutlined />}
            onClick={() => setMobileNavOpen((open) => !open)}
          />
        </div>
        {mobileNavOpen && (
          <nav className="app-mobile-nav" aria-label="Основная навигация">
            {navItems.map((item) => {
              const isActive = location.pathname.startsWith(item.path)
              return (
                <Link
                  key={item.path}
                  to={item.path}
                  className={`app-mobile-nav-link${isActive ? ' is-active' : ''}`}
                  aria-current={isActive ? 'page' : undefined}
                  onClick={() => setMobileNavOpen(false)}
                >
                  {item.icon}<span>{item.label}</span>
                </Link>
              )
            })}
          </nav>
        )}
      </header>

      <div style={{ flex: 1, minHeight: 0, overflowY: 'auto' }}><Suspense fallback={pageLoader}>{children}</Suspense></div>
    </div>
  )
}

export default function App() {
  // Re-read the session user after navigation (including successful login).
  useLocation()
  const currentUser = getCurrentUser()
  const userRole = getFireAccess(currentUser)?.role || currentUser?.role || 'manager'
  const canEditPrices = currentUser?.platform_admin || userRole === 'admin' || userRole === 'director' || userRole === 'head_sales' || !!currentUser?.permissions?.edit_prices || hasFirePermission('prices.edit', currentUser)
  const defaultPath = currentUser?.platform_admin && !getFireAccess(currentUser) && !hasEntrancePermission('calculator.entrance.view', currentUser)
    ? '/company-access'
    : hasFirePermission('orders.view', currentUser) ? '/orders'
      : hasFirePermission('calculator.pp.view', currentUser) ? '/calculator'
        : hasEntrancePermission('calculator.entrance.view', currentUser) ? '/calculator/entrance'
          : hasAnyFirePermission(['glass.request', 'production.view', 'history.view', 'settings.view'], currentUser) ? '/steklo'
          : hasFirePermission('settings.view', currentUser) ? '/naryad'
            : hasFirePermission('production.view', currentUser) ? '/door-scheme'
              : hasFirePermission('analytics.view', currentUser) ? '/analytics'
                : currentUser?.platform_admin ? '/company-access' : '/no-access'

  return (
    <Routes>
      <Route path="/login" element={<Suspense fallback={pageLoader}><LoginPage /></Suspense>} />
      <Route path="/orders" element={<FirePermissionGate permission="orders.view"><OrdersPage /></FirePermissionGate>} />
      <Route path="/production-monitor" element={<FirePermissionGate permission="orders.view"><Suspense fallback={pageLoader}><ProductionMonitorPage /></Suspense></FirePermissionGate>} />
      <Route path="/planning" element={<FirePermissionGate permission="orders.view"><Suspense fallback={pageLoader}><ProductionPlanningPage /></Suspense></FirePermissionGate>} />
      <Route path="/calculator" element={<FirePermissionGate permission="calculator.pp.view"><PPCalculatorPage /></FirePermissionGate>} />
      <Route path="/quick-labels" element={<FirePermissionGate permission="calculator.pp.view"><QuickLabelsPage /></FirePermissionGate>} />
      <Route path="/calculator/entrance" element={<EntrancePermissionGate permission="calculator.entrance.view"><EntranceCalculatorPage /></EntrancePermissionGate>} />
      <Route path="/steklo" element={hasAnyFirePermission(['glass.request', 'production.view', 'history.view', 'settings.view'], currentUser) ? <ProtectedLayout><StekloPage /></ProtectedLayout> : <ProtectedLayout><Alert type="warning" showIcon message="Нет доступа к разделу" /></ProtectedLayout>} />
      <Route
        path="/admin"
        element={
          <ProtectedLayout>
            {currentUser?.platform_admin || canEditPrices ? <AdminPage /> : <Navigate to={defaultPath} replace />}
          </ProtectedLayout>
        }
      />
      <Route path="/company-access" element={<ProtectedLayout>{currentUser?.platform_admin ? <CompanyAccessPage /> : <Navigate to="/orders" replace />}</ProtectedLayout>} />
      <Route path="/analytics" element={<FirePermissionGate permission="analytics.view"><AnalyticsPage /></FirePermissionGate>} />
      <Route path="/prices" element={<Navigate to="/admin" replace />} />
      <Route path="/naryad" element={hasFirePermission('settings.view', currentUser) || hasFirePermission('calculator.pp.view', currentUser) ? <ProtectedLayout><NaryadEditorPage /></ProtectedLayout> : <Navigate to={defaultPath} replace />} />
      <Route path="/door-scheme" element={<FirePermissionGate permission="production.view"><DoorSchemeEditorPage /></FirePermissionGate>} />
      <Route path="/no-access" element={<ProtectedLayout><div style={{ maxWidth: 680, margin: '10vh auto', padding: 24 }}><Alert type="warning" showIcon message="Нет доступных разделов" description="Для этой учётной записи пока не назначены права ни в одном подключённом рабочем разделе." /></div></ProtectedLayout>} />
      <Route path="*" element={<Navigate to={isAuthed() ? defaultPath : '/login'} replace />} />
    </Routes>
  )
}
