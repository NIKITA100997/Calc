import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, Card, Form, Input, Typography, Alert } from 'antd'
import { UserOutlined, LockOutlined } from '@ant-design/icons'
import { login } from '../api'

export default function LoginPage() {
  const navigate = useNavigate()
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [form] = Form.useForm()

  const onFinish = async (values: { username: string; password: string }) => {
    setError(null)
    setLoading(true)
    try {
      const { access_token, user } = await login(values.username, values.password)
      localStorage.setItem('calc_dev_token', access_token)
      localStorage.setItem('calc_dev_user', JSON.stringify(user))
      const companyPermissions = user.companies || []
      const fire = companyPermissions.find((company) => company.code === 'fire_doors')
      const entrance = companyPermissions.find((company) => company.code === 'entrance_interior')
      const landingPath = fire?.permissions?.['orders.view'] ? '/orders'
        : fire?.permissions?.['calculator.pp.view'] ? '/calculator'
          : entrance?.permissions?.['calculator.entrance.view'] ? '/calculator/entrance'
            : user.platform_admin ? '/company-access' : '/no-access'
      navigate(landingPath)
    } catch {
      setError('Неверный логин или пароль')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div
      style={{
        display: 'flex',
        justifyContent: 'center',
        alignItems: 'center',
        minHeight: '100vh',
        background: '#f0f2f5',
        padding: 20,
      }}
    >
      <Card style={{ width: 420, boxShadow: '0 4px 12px rgba(0,0,0,0.1)' }}>
        <div style={{ textAlign: 'center', marginBottom: 20 }}>
          <Typography.Title level={3} style={{ margin: 0 }}>
            🚪 Doors CRM (FastAPI + React)
          </Typography.Title>
          <Typography.Text type="secondary">
            Единая база пользователей и паролей (синхронизирована с ng_calc.db)
          </Typography.Text>
        </div>

        {error && <Alert type="error" message={error} style={{ marginBottom: 16 }} showIcon />}

        <Form form={form} onFinish={onFinish} layout="vertical">
          <Form.Item
            name="username"
            label="Логин"
            rules={[{ required: true, message: 'Введите логин' }]}
          >
            <Input prefix={<UserOutlined />} placeholder="admin / oksana / maksim" autoFocus />
          </Form.Item>
          <Form.Item
            name="password"
            label="Пароль"
            rules={[{ required: true, message: 'Введите пароль' }]}
          >
            <Input.Password prefix={<LockOutlined />} placeholder="Ваш пароль" />
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={loading} block size="large">
            Войти в систему
          </Button>
        </Form>

      </Card>
    </div>
  )
}
