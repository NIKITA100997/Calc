import { useState, useEffect } from 'react'
import { Navigate, Route, Routes, Link, useLocation } from 'react-router-dom'
import { Space, Typography, Tag, Select, message } from 'antd'
import {
  FireOutlined,
  FileExcelOutlined,
  EditOutlined,
  LogoutOutlined,
  ShoppingOutlined,
  AppstoreOutlined,
  SettingOutlined,
} from '@ant-design/icons'
import DoorSchemeEditorPage from './pages/DoorSchemeEditorPage'
import LoginPage from './pages/LoginPage'
import NaryadEditorPage from './pages/NaryadEditorPage'
import PPCalculatorPage from './pages/PPCalculatorPage'
import OrdersPage from './pages/OrdersPage'
import StekloPage from './pages/StekloPage'
import AdminPage from './pages/AdminPage'
import { authApi, type User } from './api'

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

function ProtectedLayout({ children }: { children: React.ReactNode }) {
  const location = useLocation()
  const [currentUser, setCurrentUser] = useState<User | null>(getCurrentUser())
  const [publicUsers, setPublicUsers] = useState<User[]>([])

  useEffect(() => {
    if (!isAuthed()) return
    authApi
      .getMe()
      .then((u) => {
        setCurrentUser(u)
        localStorage.setItem('calc_dev_user', JSON.stringify(u))
      })
      .catch((e) => console.error(e))

    // Загружаем список пользователей для быстрого переключения ролей администратором
    authApi
      .getPublicUsers()
      .then((users) => setPublicUsers(users || []))
      .catch(() => {})
  }, [])

  if (!isAuthed()) return <Navigate to="/login" replace />

  const userRole = currentUser?.role || 'manager'
  const isManager = userRole === 'manager'
  const isAdminOrDirector = userRole === 'admin' || userRole === 'director'

  // Адаптивное и понятное меню под конкретную роль сотрудника
  let navItems: { path: string; label: string; icon: React.ReactNode }[] = []

  if (isManager) {
    // 💼 Менеджер по продажам: только клиентские функции, ничего лишнего
    navItems = [
      { path: '/orders', label: '📁 Заказы клиентов', icon: <ShoppingOutlined /> },
      { path: '/calculator', label: '🚪 Калькулятор дверей', icon: <FireOutlined /> },
      { path: '/steklo', label: '🪟 Заказ стеклопакетов', icon: <AppstoreOutlined /> },
      { path: '/naryad', label: '📄 Макеты и КП', icon: <FileExcelOutlined /> },
    ]
  } else if (userRole === 'production') {
    // 🏭 Начальник производства / Цех: только производственные процессы
    navItems = [
      { path: '/orders', label: '🏭 Заказы в цехе', icon: <ShoppingOutlined /> },
      { path: '/steklo', label: '🪟 Цех стеклопакетов', icon: <AppstoreOutlined /> },
      { path: '/naryad', label: '📋 Наряды на двери', icon: <FileExcelOutlined /> },
      { path: '/door-scheme', label: '📐 Схема полотна', icon: <EditOutlined /> },
    ]
  } else {
    // 👑 Администратор / Руководитель: полный доступ ко всем инструментам
    navItems = [
      { path: '/orders', label: 'Заказы и партии', icon: <ShoppingOutlined /> },
      { path: '/calculator', label: 'Калькулятор ПП', icon: <FireOutlined /> },
      { path: '/steklo', label: '🪟 Стеклопакеты', icon: <AppstoreOutlined /> },
      { path: '/naryad', label: 'Макеты и КП', icon: <FileExcelOutlined /> },
      { path: '/door-scheme', label: 'Схема полотна', icon: <EditOutlined /> },
      { path: '/admin', label: '⚙️ Администрирование', icon: <SettingOutlined /> },
    ]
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
    <div style={{ height: '100vh', display: 'flex', flexDirection: 'column' }}>
      {/* Верхняя панель навигации */}
      <div
        style={{
          background: '#001529',
          color: '#fff',
          padding: '0 20px',
          height: 48,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexShrink: 0,
        }}
      >
        <Space size={20} align="center">
          <Typography.Text strong style={{ color: '#fff', fontSize: 16 }}>
            🚪 Doors CRM
          </Typography.Text>
          <Space size={4}>
            {navItems.map((item) => {
              const isActive = location.pathname.startsWith(item.path)
              return (
                <Link
                  key={item.path}
                  to={item.path}
                  style={{
                    color: isActive ? '#fff' : 'rgba(255,255,255,0.75)',
                    background: isActive ? '#1677ff' : 'transparent',
                    padding: '6px 14px',
                    borderRadius: 4,
                    display: 'flex',
                    alignItems: 'center',
                    gap: 6,
                    fontSize: 13,
                    textDecoration: 'none',
                    fontWeight: isActive ? 600 : 400,
                  }}
                >
                  {item.icon} {item.label}
                </Link>
              )
            })}
          </Space>
        </Space>

        <Space size={14} align="center">
          {/* Быстрый переключатель ролей для тестирования */}
          {isAdminOrDirector && publicUsers.length > 0 && (
            <Select
              size="small"
              value={currentUser?.id}
              style={{ width: 170 }}
              popupMatchSelectWidth={260}
              onChange={handleQuickSwitchUser}
              title="Быстрый просмотр системы глазами разных сотрудников"
            >
              {publicUsers.map((u) => (
                <Select.Option key={u.id} value={u.id}>
                  {u.role === 'admin' ? '👑' : u.role === 'production' ? '🏭' : '💼'} {u.full_name || u.username} ({u.role})
                </Select.Option>
              ))}
            </Select>
          )}

          {currentUser && (
            <Tag color={isManager ? 'blue' : userRole === 'production' ? 'purple' : 'gold'}>
              👤 {currentUser.full_name || currentUser.username} (
              {currentUser.permissions?.label || (isManager ? 'Менеджер' : 'Администратор')})
            </Tag>
          )}

          <a
            href="http://localhost:8502"
            target="_blank"
            rel="noreferrer"
            style={{ color: '#ffa940', fontSize: 12, textDecoration: 'none' }}
          >
            ↩️ Streamlit (8502)
          </a>
          <span
            onClick={handleLogout}
            style={{ color: 'rgba(255,255,255,0.7)', cursor: 'pointer', fontSize: 13 }}
          >
            <LogoutOutlined /> Выйти
          </span>
        </Space>
      </div>

      <div style={{ flex: 1, minHeight: 0, overflowY: 'auto' }}>{children}</div>
    </div>
  )
}

export default function App() {
  const currentUser = getCurrentUser()
  const isManager = currentUser?.role === 'manager' && !currentUser?.permissions?.edit_prices

  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/orders" element={<ProtectedLayout><OrdersPage /></ProtectedLayout>} />
      <Route path="/calculator" element={<ProtectedLayout><PPCalculatorPage /></ProtectedLayout>} />
      <Route path="/steklo" element={<ProtectedLayout><StekloPage /></ProtectedLayout>} />
      <Route
        path="/admin"
        element={
          <ProtectedLayout>
            {isManager ? <Navigate to="/orders" replace /> : <AdminPage />}
          </ProtectedLayout>
        }
      />
      <Route path="/prices" element={<Navigate to="/admin" replace />} />
      <Route path="/naryad" element={<ProtectedLayout><NaryadEditorPage /></ProtectedLayout>} />
      <Route path="/door-scheme" element={<ProtectedLayout><DoorSchemeEditorPage /></ProtectedLayout>} />
      <Route path="*" element={<Navigate to={isAuthed() ? '/orders' : '/login'} replace />} />
    </Routes>
  )
}
