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
  RollbackOutlined,
} from '@ant-design/icons'
import { authApi, type User } from './api'
import { clearSavedAdminSession, hasSavedAdminSession, restoreAdminSession, saveAdminSessionForImpersonation } from './impersonation'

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
const AssemblyTerminalPage = lazy(() => import('./pages/AssemblyTerminalPage'))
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
  if (user?.platform_admin) return true
  return !!getFireAccess(user)?.permissions?.[permission]
}

function hasEntrancePermission(permission: string, user: User | null = getCurrentUser()) {
  if (user?.platform_admin) return true
  return !!user?.companies?.find((company) => company.code === 'entrance_interior')?.permissions?.[permission]
}

function hasAnyFirePermission(permissions: string[], user: User | null = getCurrentUser()) {
  return permissions.some((permission) => hasFirePermission(permission, user))
}

const quickLabelPermissions = ['calculator.pp.view', 'production.manage']

function FirePermissionGate({ permission, children }: { permission: string | string[]; children: React.ReactNode }) {
  if (!hasAnyFirePermission(Array.isArray(permission) ? permission : [permission])) {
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

function ProtectedLayout({ children, verifyAssemblyAccess = false }: { children: React.ReactNode; verifyAssemblyAccess?: boolean }) {
  const location = useLocation()
  const [currentUser, setCurrentUser] = useState<User | null>(getCurrentUser())
  const [accessCheck, setAccessCheck] = useState<'pending' | 'ready' | 'failed'>('pending')
  const [publicUsers, setPublicUsers] = useState<User[]>([])
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const [desktopSidebarVisible, setDesktopSidebarVisible] = useState(() => localStorage.getItem('calc_sidebar_hidden') !== '1')

  useEffect(() => {
    if (!isAuthed()) return
    authApi
      .getMe(verifyAssemblyAccess ? 5000 : undefined)
      .then((u) => {
        setCurrentUser(u)
        localStorage.setItem('calc_dev_user', JSON.stringify(u))
        setAccessCheck('ready')
      })
      .catch((e) => {
        console.error(e)
        setAccessCheck(verifyAssemblyAccess && !e.response && hasFirePermission('labels.assembly') ? 'ready' : 'failed')
      })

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

  let content = children
  if (verifyAssemblyAccess) {
    if (accessCheck === 'pending') content = pageLoader
    else if (accessCheck === 'failed') {
      content = <Alert type="error" showIcon message="Не удалось проверить доступ к терминалу" action={<Button onClick={() => window.location.reload()}>Повторить</Button>} />
    } else if (!hasFirePermission('labels.assembly', currentUser)) {
      content = <Alert type="warning" showIcon message="Нет доступа к терминалу сборщика" description="Нужно разрешение «Сборка (терминал печати этикеток)» в компании «Противопожарные двери»." />
    }
  }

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

  const canEditPrices = currentUser?.platform_admin || hasFirePermission('prices.edit', currentUser)

  // Keep navigation grouped by work task; visibility still follows company permissions.
  const ordersItems: { path: string; label: string; icon: React.ReactNode }[] = []
  const glassItems: { path: string; label: string; icon: React.ReactNode }[] = []
  const productionItems: { path: string; label: string; icon: React.ReactNode }[] = []
  const calculatorItems: { path: string; label: string; icon: React.ReactNode }[] = []
  const documentItems: { path: string; label: string; icon: React.ReactNode }[] = []
  const analyticsItems: { path: string; label: string; icon: React.ReactNode }[] = []
  const settingsItems: { path: string; label: string; icon: React.ReactNode }[] = []
  if (hasFirePermission('orders.view', currentUser)) ordersItems.push({ path: '/orders', label: isManager ? 'Заказы клиентов' : 'Заказы и партии', icon: <ShoppingOutlined /> })
  if (hasAnyFirePermission(['glass.request', 'production.view', 'history.view', 'settings.view'], currentUser)) {
    glassItems.push({ path: '/steklo', label: isManager && hasFirePermission('glass.request', currentUser) ? 'Заявки на стеклопакеты' : 'Стеклопакеты', icon: <AppstoreOutlined /> })
  }
  if (hasFirePermission('orders.view', currentUser)) {
    productionItems.push({ path: '/production-monitor', label: 'Монитор цеха', icon: <RocketOutlined /> })
    productionItems.push({ path: '/planning', label: 'График цеха', icon: <CalendarOutlined /> })
  }
  if (hasFirePermission('production.view', currentUser)) productionItems.push({ path: '/door-scheme', label: 'Схема полотна', icon: <EditOutlined /> })
  if (hasFirePermission('labels.assembly', currentUser)) productionItems.push({ path: '/assembly', label: 'Сборка (этикетки)', icon: <TagOutlined /> })
  if (hasFirePermission('calculator.pp.view', currentUser)) calculatorItems.push({ path: '/calculator', label: 'Противопожарные двери', icon: <FireOutlined /> })
  if (hasAnyFirePermission(quickLabelPermissions, currentUser)) calculatorItems.push({ path: '/quick-labels', label: 'Быстрые этикетки', icon: <TagOutlined /> })
  if (hasEntrancePermission('calculator.entrance.view', currentUser)) calculatorItems.push({ path: '/calculator/entrance', label: 'Входные и межкомнатные', icon: <CalculatorOutlined /> })
  if (hasFirePermission('settings.view', currentUser) && hasFirePermission('calculator.pp.view', currentUser)) documentItems.push({ path: '/naryad', label: 'Макеты и документы', icon: <FileExcelOutlined /> })
  if (hasFirePermission('analytics.view', currentUser)) analyticsItems.push({ path: '/analytics', label: 'Аналитика', icon: <AppstoreOutlined /> })
  if (currentUser?.platform_admin) {
    settingsItems.push({ path: '/admin', label: 'Настройки и прайсы', icon: <SettingOutlined /> })
  } else if (hasFirePermission('settings.edit', currentUser)) {
    settingsItems.push({ path: '/admin', label: 'Общие настройки', icon: <SettingOutlined /> })
  } else if (canEditPrices) {
    settingsItems.push({ path: '/admin', label: 'Прайс-лист', icon: <DollarOutlined /> })
  }
  if (currentUser?.platform_admin) settingsItems.push({ path: '/company-access', label: 'Доступ к компаниям', icon: <SettingOutlined /> })
  const navGroups = [
    { id: 'orders', title: 'Заказы', items: ordersItems },
    { id: 'glass', title: 'Стеклопакеты', items: glassItems },
    { id: 'production', title: 'Производство', items: productionItems },
    { id: 'calculators', title: 'Калькуляторы', items: calculatorItems },
    { id: 'documents', title: 'Документы', items: documentItems },
    { id: 'analytics', title: 'Аналитика', items: analyticsItems },
    { id: 'settings', title: 'Настройки', items: settingsItems },
  ].filter((group) => group.items.length > 0)
  const isEntranceOnly = !currentUser?.companies?.some((company) => company.code === 'fire_doors') && !currentUser?.platform_admin
  const visibleNavGroups = isEntranceOnly
    ? navGroups.map((group) => ({ ...group, items: group.items.filter((item) => item.path === '/calculator/entrance') })).filter((group) => group.items.length)
    : navGroups
  const activeCompanyLabel = location.pathname.startsWith('/company-access') || location.pathname.startsWith('/admin')
    ? 'Управление доступом'
    : (location.pathname.startsWith('/calculator/entrance') && hasEntrancePermission('calculator.entrance.view', currentUser)) || isEntranceOnly
    ? 'Входные и межкомнатные двери'
      : 'Противопожарные двери'
  const matchesNavPath = (item: { path: string; label: string; icon: React.ReactNode }) =>
    location.pathname === item.path || (item.path !== '/' && location.pathname.startsWith(`${item.path}/`))
  const activeNavItem = visibleNavGroups
    .flatMap((group) => group.items)
    .filter(matchesNavPath)
    .sort((a, b) => b.path.length - a.path.length)[0]
  const renderNavigation = (mobile = false) => visibleNavGroups.map((group) => (
    <section className="app-nav-group" key={group.id} aria-label={group.title}>
      <div className="app-nav-group-title">{group.title}</div>
      {group.items.map((item) => {
        const isActive = activeNavItem?.path === item.path
        return <Link key={item.path} to={item.path} className={`app-nav-link${isActive ? ' is-active' : ''}`} aria-current={isActive ? 'page' : undefined} onClick={mobile ? () => setMobileNavOpen(false) : undefined}>
          {item.icon}<span>{item.label}</span>
        </Link>
      })}
    </section>
  ))

  const handleLogout = () => {
    localStorage.removeItem('calc_dev_token')
    localStorage.removeItem('calc_dev_user')
    clearSavedAdminSession()
    window.location.href = '/login'
  }

  const toggleNavigation = () => {
    if (window.matchMedia('(max-width: 820px)').matches) {
      setMobileNavOpen((open) => !open)
      return
    }
    setDesktopSidebarVisible((visible) => {
      localStorage.setItem('calc_sidebar_hidden', visible ? '1' : '0')
      return !visible
    })
  }
  const isMobileViewport = window.matchMedia('(max-width: 820px)').matches
  const navigationIsOpen = isMobileViewport ? mobileNavOpen : desktopSidebarVisible

  const handleQuickSwitchUser = async (targetUserId: number) => {
    try {
      saveAdminSessionForImpersonation()
      const res = await authApi.impersonateUser(targetUserId)
      localStorage.setItem('calc_dev_token', res.access_token)
      localStorage.setItem('calc_dev_user', JSON.stringify(res.user))
      message.success(`Переключение на «${res.user.full_name || res.user.username}» (${res.user.role})`)
      window.location.reload()
    } catch (e: any) {
      clearSavedAdminSession()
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
          <Button
            className="app-nav-toggle"
            type="text"
            aria-label={navigationIsOpen ? 'Скрыть боковую панель' : 'Показать боковую панель'}
            aria-expanded={navigationIsOpen}
            title={navigationIsOpen ? 'Скрыть боковую панель' : 'Показать боковую панель'}
            icon={isMobileViewport && mobileNavOpen ? <CloseOutlined /> : <MenuOutlined />}
            onClick={toggleNavigation}
          >
            {navigationIsOpen ? 'Скрыть меню' : 'Показать меню'}
          </Button>
          <div className="app-header-page-title">{activeNavItem?.label || 'Рабочий раздел'}</div>
          {verifyAssemblyAccess && <div id="assembly-header-status" />}
        </div>

        <div className="app-header-actions">
          {hasSavedAdminSession() && (
            <Button
              className="app-return-admin"
              type="primary"
              icon={<RollbackOutlined />}
              onClick={restoreAdminSession}
              aria-label="Вернуться к администратору"
              title="Вернуться в исходную сессию системного администратора"
            >
              Вернуться к администратору
            </Button>
          )}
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
            <Tag className="app-user-tag" color={userRole === 'admin' || userRole === 'director' ? 'gold' : userRole === 'head_sales' ? 'cyan' : userRole === 'production' ? 'purple' : userRole === 'assembler' ? 'green' : 'blue'}>
              👤 {currentUser.full_name || currentUser.username} (
              {currentUser.permissions?.label || (userRole === 'head_sales' ? 'Начальник отдела продаж' : userRole === 'assembler' ? 'Сборщик' : isManager ? 'Менеджер' : 'Администратор')})
            </Tag>
          )}

          <Button className="app-logout" type="text" icon={<LogoutOutlined />} onClick={handleLogout}>
            Выйти
          </Button>
        </div>
      </header>
      <div className="app-body">
        {mobileNavOpen && <button className="app-nav-backdrop" aria-label="Закрыть меню" onClick={() => setMobileNavOpen(false)} />}
        <aside className={`app-sidebar${desktopSidebarVisible && userRole !== 'assembler' ? '' : ' is-hidden'}${mobileNavOpen ? ' is-open' : ''}`}>
          <div className="app-company-context">{activeCompanyLabel}</div>
          <nav className="app-sidebar-nav" aria-label="Основная навигация">{renderNavigation(mobileNavOpen)}</nav>
        </aside>
        <main className="app-main-content"><Suspense fallback={pageLoader}>{content}</Suspense></main>
      </div>
    </div>
  )
}

export default function App() {
  // Re-read the session user after navigation (including successful login).
  useLocation()
  const currentUser = getCurrentUser()
  const canEditPrices = currentUser?.platform_admin || hasFirePermission('prices.edit', currentUser)
  const fireRole = getFireAccess(currentUser)?.role ?? currentUser?.role
  const defaultPath = fireRole === 'assembler' && hasFirePermission('labels.assembly', currentUser)
    ? '/assembly'
    : currentUser?.platform_admin && !getFireAccess(currentUser) && !hasEntrancePermission('calculator.entrance.view', currentUser)
    ? '/company-access'
    : hasFirePermission('orders.view', currentUser) ? '/orders'
      : hasFirePermission('calculator.pp.view', currentUser) ? '/calculator'
        : hasEntrancePermission('calculator.entrance.view', currentUser) ? '/calculator/entrance'
          : hasAnyFirePermission(['glass.request', 'production.view', 'history.view', 'settings.view'], currentUser) ? '/steklo'
          : hasFirePermission('settings.view', currentUser) ? '/naryad'
            : hasFirePermission('production.view', currentUser) ? '/door-scheme'
              : hasFirePermission('labels.assembly', currentUser) ? '/assembly'
                : hasFirePermission('analytics.view', currentUser) ? '/analytics'
                  : currentUser?.platform_admin ? '/company-access' : '/no-access'

  return (
    <Routes>
      <Route path="/login" element={<Suspense fallback={pageLoader}><LoginPage /></Suspense>} />
      <Route path="/orders" element={<FirePermissionGate permission="orders.view"><OrdersPage /></FirePermissionGate>} />
      <Route path="/production-monitor" element={<FirePermissionGate permission="orders.view"><Suspense fallback={pageLoader}><ProductionMonitorPage /></Suspense></FirePermissionGate>} />
      <Route path="/planning" element={<FirePermissionGate permission="orders.view"><Suspense fallback={pageLoader}><ProductionPlanningPage /></Suspense></FirePermissionGate>} />
      <Route path="/calculator" element={<FirePermissionGate permission="calculator.pp.view"><PPCalculatorPage /></FirePermissionGate>} />
      <Route path="/quick-labels" element={<FirePermissionGate permission={quickLabelPermissions}><QuickLabelsPage /></FirePermissionGate>} />
      <Route path="/assembly" element={<ProtectedLayout verifyAssemblyAccess><AssemblyTerminalPage /></ProtectedLayout>} />
      <Route path="/calculator/entrance" element={<EntrancePermissionGate permission="calculator.entrance.view"><EntranceCalculatorPage /></EntrancePermissionGate>} />
      <Route path="/steklo" element={hasAnyFirePermission(['glass.request', 'production.view', 'history.view', 'settings.view'], currentUser) ? <ProtectedLayout><StekloPage /></ProtectedLayout> : <ProtectedLayout><Alert type="warning" showIcon message="Нет доступа к разделу" /></ProtectedLayout>} />
      <Route
        path="/admin"
        element={
          <ProtectedLayout>
            {canEditPrices || hasFirePermission('settings.edit', currentUser) ? <AdminPage /> : <Navigate to={defaultPath} replace />}
          </ProtectedLayout>
        }
      />
      <Route path="/company-access" element={<ProtectedLayout>{currentUser?.platform_admin ? <CompanyAccessPage /> : <Navigate to={defaultPath} replace />}</ProtectedLayout>} />
      <Route path="/analytics" element={<FirePermissionGate permission="analytics.view"><AnalyticsPage /></FirePermissionGate>} />
      <Route path="/prices" element={<Navigate to="/admin" replace />} />
      <Route path="/naryad" element={hasFirePermission('settings.view', currentUser) && hasFirePermission('calculator.pp.view', currentUser) ? <ProtectedLayout><NaryadEditorPage /></ProtectedLayout> : <Navigate to={defaultPath} replace />} />
      <Route path="/door-scheme" element={<FirePermissionGate permission="production.view"><DoorSchemeEditorPage /></FirePermissionGate>} />
      <Route path="/no-access" element={<ProtectedLayout><div style={{ maxWidth: 680, margin: '10vh auto', padding: 24 }}><Alert type="warning" showIcon message="Нет доступных разделов" description="Для этой учётной записи пока не назначены права ни в одном подключённом рабочем разделе." /></div></ProtectedLayout>} />
      <Route path="*" element={<Navigate to={isAuthed() ? defaultPath : '/login'} replace />} />
    </Routes>
  )
}
