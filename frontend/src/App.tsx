import { Navigate, Route, Routes, Link, useLocation } from 'react-router-dom'
import { Space, Typography } from 'antd'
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

function isAuthed() {
  return !!localStorage.getItem('calc_dev_token')
}

function ProtectedLayout({ children }: { children: React.ReactNode }) {
  const location = useLocation()
  if (!isAuthed()) return <Navigate to="/login" replace />

  const navItems = [
    { path: '/orders', label: 'Заказы и партии', icon: <ShoppingOutlined /> },
    { path: '/calculator', label: 'Калькулятор ПП', icon: <FireOutlined /> },
    { path: '/steklo', label: '🪟 Стеклопакеты', icon: <AppstoreOutlined /> },
    { path: '/prices', label: '💰 Цены и прайсы', icon: <DollarOutlined /> },
    { path: '/naryad', label: 'Макеты (Наряд / КП)', icon: <FileExcelOutlined /> },
    { path: '/door-scheme', label: 'Схема полотна', icon: <EditOutlined /> },
  ]

  const handleLogout = () => {
    localStorage.removeItem('calc_dev_token')
    window.location.href = '/login'
  }

  return (
    <div style={{ height: '100vh', display: 'flex', flexDirection: 'column' }}>
      {/* Верхняя панель навигации */}
      <div style={{
        background: '#001529', color: '#fff', padding: '0 20px', height: 48,
        display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexShrink: 0,
      }}>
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

        <Space size={16}>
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

      <div style={{ flex: 1, minHeight: 0, overflowY: 'auto' }}>
        {children}
      </div>
    </div>
  )
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/orders" element={<ProtectedLayout><OrdersPage /></ProtectedLayout>} />
      <Route path="/calculator" element={<ProtectedLayout><PPCalculatorPage /></ProtectedLayout>} />
      <Route path="/steklo" element={<ProtectedLayout><StekloPage /></ProtectedLayout>} />
      <Route path="/prices" element={<ProtectedLayout><DoorPricesPage /></ProtectedLayout>} />
      <Route path="/naryad" element={<ProtectedLayout><NaryadEditorPage /></ProtectedLayout>} />
      <Route path="/door-scheme" element={<ProtectedLayout><DoorSchemeEditorPage /></ProtectedLayout>} />
      <Route path="*" element={<Navigate to={isAuthed() ? '/orders' : '/login'} replace />} />
    </Routes>
  )
}
