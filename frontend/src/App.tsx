import { useState, useEffect } from 'react'
import { Navigate, Route, Routes, Link, useLocation } from 'react-router-dom'
import { Space, Typography, Tag } from 'antd'
import {
  FireOutlined,
  FileExcelOutlined,
  EditOutlined,
  LogoutOutlined,
  ShoppingOutlined,
  AppstoreOutlined,
  DollarOutlined,
} from '@ant-design/icons'
import DoorSchemeEditorPage from './pages/DoorSchemeEditorPage'
import LoginPage from './pages/LoginPage'
import NaryadEditorPage from './pages/NaryadEditorPage'
import PPCalculatorPage from './pages/PPCalculatorPage'
import OrdersPage from './pages/OrdersPage'
import StekloPage from './pages/StekloPage'
import DoorPricesPage from './pages/DoorPricesPage'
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

  useEffect(() => {
    if (!isAuthed()) return
    authApi
      .getMe()
      .then((u) => {
        setCurrentUser(u)
        localStorage.setItem('calc_dev_user', JSON.stringify(u))
      })
      .catch((e) => console.error(e))
  }, [])

  if (!isAuthed()) return <Navigate to="/login" replace />

  const userRole = currentUser?.role || 'manager'
  const isManager = userRole === 'manager'
  const canEditPrices = currentUser?.permissions?.edit_prices ?? !isManager

  const allNavItems = [
    { path: '/orders', label: 'Заказы и партии', icon: <ShoppingOutlined />, visible: true },
    { path: '/calculator', label: 'Калькулятор ПП', icon: <FireOutlined />, visible: true },
    {
      path: '/steklo',
      label: isManager ? '🪟 Заказ стеклопакетов' : '🪟 Стеклопакеты',
      icon: <AppstoreOutlined />,
      visible: true,
    },
    { path: '/prices', label: '💰 Цены и прайсы', icon: <DollarOutlined />, visible: canEditPrices },
    { path: '/naryad', label: 'Макеты (Наряд / КП)', icon: <FileExcelOutlined />, visible: true },
    { path: '/door-scheme', label: 'Схема полотна', icon: <EditOutlined />, visible: true },
  ]
  const navItems = allNavItems.filter((i) => i.visible)

  const handleLogout = () => {
    localStorage.removeItem('calc_dev_token')
    localStorage.removeItem('calc_dev_user')
    window.location.href = '/login'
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
        <Space size={24} align="center">
          <Typography.Text strong style={{ color: '#fff', fontSize: 16 }}>
            🚪 Doors CRM (FastAPI + React)
          </Typography.Text>
          <Space size={4}>
            {navItems.map((item) => {
              const isActive = location.pathname.startsWith(item.path)
              return (
                <Link
                  key={item.path}
                  to={item.path}
                  style={{
                    color: isActive ? '#fff' : 'rgba(255,255,255,0.7)',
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

        <Space size={16} align="center">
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
            ↩️ Открыть Streamlit (8502)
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
        path="/prices"
        element={
          <ProtectedLayout>
            {isManager ? <Navigate to="/orders" replace /> : <DoorPricesPage />}
          </ProtectedLayout>
        }
      />
      <Route path="/naryad" element={<ProtectedLayout><NaryadEditorPage /></ProtectedLayout>} />
      <Route path="/door-scheme" element={<ProtectedLayout><DoorSchemeEditorPage /></ProtectedLayout>} />
      <Route path="*" element={<Navigate to={isAuthed() ? '/orders' : '/login'} replace />} />
    </Routes>
  )
}
