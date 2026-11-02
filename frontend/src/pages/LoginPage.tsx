import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, Card, Form, Input, Typography, Alert, Tag, Divider } from 'antd'
import { UserOutlined, LockOutlined } from '@ant-design/icons'
import { login, authApi, type User } from '../api'

export default function LoginPage() {
  const navigate = useNavigate()
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [publicUsers, setPublicUsers] = useState<User[]>([])
  const [form] = Form.useForm()

  useEffect(() => {
    authApi
      .getPublicUsers()
      .then((users) => setPublicUsers(users))
      .catch((err) => console.error(err))
  }, [])

  const onFinish = async (values: { username: string; password: string }) => {
    setError(null)
    setLoading(true)
    try {
      const { access_token, user } = await login(values.username, values.password)
      localStorage.setItem('calc_dev_token', access_token)
      localStorage.setItem('calc_dev_user', JSON.stringify(user))
      navigate('/orders')
    } catch {
      setError('Неверный логин или пароль')
    } finally {
      setLoading(false)
    }
  }

  const handleSelectUser = (u: User) => {
    form.setFieldsValue({ username: u.username })
    if (u.username === 'admin') {
      form.setFieldsValue({ password: 'admin' }) // дефолтный пароль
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

        {publicUsers.length > 0 && (
          <div style={{ marginTop: 20 }}>
            <Divider style={{ margin: '12px 0' }}>
              <span style={{ fontSize: 12, color: '#8c8c8c' }}>Сотрудники в базе</span>
            </Divider>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, justifyContent: 'center' }}>
              {publicUsers.map((u) => (
                <Tag
                  key={u.id}
                  color={u.role === 'admin' ? 'gold' : u.role === 'production' ? 'purple' : 'blue'}
                  style={{ cursor: 'pointer', padding: '3px 8px' }}
                  onClick={() => handleSelectUser(u)}
                >
                  {u.role === 'admin' ? '👑' : u.role === 'production' ? '🏭' : '💼'} {u.full_name || u.username} ({u.username})
                </Tag>
              ))}
            </div>
            <div style={{ textAlign: 'center', marginTop: 10 }}>
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                Нажмите на имя сотрудника, чтобы автоматически подставить его логин.
              </Typography.Text>
            </div>
          </div>
        )}
      </Card>
    </div>
  )
}
