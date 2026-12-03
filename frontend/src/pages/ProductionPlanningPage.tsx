import React, { useState, useEffect, useCallback, useMemo } from 'react'
import {
  Button, Tag, Progress, InputNumber, Input, Modal,
  message, Spin, Tooltip, Empty
} from 'antd'
import {
  CalendarOutlined, LeftOutlined, RightOutlined, DownloadOutlined,
  ReloadOutlined, DeleteOutlined, EditOutlined,
  SearchOutlined, SettingOutlined, EyeOutlined
} from '@ant-design/icons'
import { api } from '../api'
import InteractiveNaryadModal from '../components/InteractiveNaryadModal'

interface UnassignedItem {
  order_item_id: number
  order_id: number
  item_number: number
  door_description: string
  width: number
  height: number
  panels: number
  total_quantity: number
  scheduled_quantity: number
  remaining_quantity: number
  order_title: string
  invoice_num: string
  client_name: string
  color_ral: string
  glazing_type: string
  has_glazing: boolean
  launch_date?: string
  ready_date?: string
}

interface ScheduledItem {
  schedule_id: number
  schedule_date: string
  quantity: number
  notes: string
  order_item_id: number
  item_number: number
  door_description: string
  width: number
  height: number
  panels: number
  item_total_quantity: number
  order_id: number
  order_title: string
  invoice_num: string
  client_name: string
  color_ral: string
  glazing_type: string
  has_glazing: boolean
}

// Помощник для форматирования даты в YYYY-MM-DD
function formatDate(d: Date): string {
  const year = d.getFullYear()
  const month = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

// Помощник для получения понедельника текущей недели
function getMonday(d: Date): Date {
  const date = new Date(d)
  const day = date.getDay()
  const diff = date.getDate() - day + (day === 0 ? -6 : 1) // понедельник
  return new Date(date.setDate(diff))
}

const DAY_NAMES = ['Понедельник', 'Вторник', 'Среда', 'Четверг', 'Пятница', 'Суббота', 'Воскресенье']

export default function ProductionPlanningPage() {
  const firePermissions = (() => {
    try {
      const user = JSON.parse(localStorage.getItem('calc_dev_user') || '{}')
      return user.companies?.find((company: any) => company.code === 'fire_doors')?.permissions || {}
    } catch { return {} }
  })()
  const isPlatformAdmin = (() => { try { return !!JSON.parse(localStorage.getItem('calc_dev_user') || '{}').platform_admin } catch { return false } })()
  const canEditSchedule = isPlatformAdmin || !!firePermissions['orders.edit']
  const canManageCapacity = isPlatformAdmin || !!firePermissions['production.manage']
  const canExportDocuments = isPlatformAdmin || !!firePermissions['documents.export']
  const [currentMonday, setCurrentMonday] = useState<Date>(() => getMonday(new Date()))
  const [daysCount, setDaysCount] = useState<number>(5) // 5 рабочих дней (Пн-Пт)
  const [loading, setLoading] = useState(false)
  const [unassignedItems, setUnassignedItems] = useState<UnassignedItem[]>([])
  const [scheduledItems, setScheduledItems] = useState<ScheduledItem[]>([])
  const [capacities, setCapacities] = useState<Record<string, { capacity: number; notes: string }>>({})
  const [defaultCapacity, setDefaultCapacity] = useState<number>(45)
  const [searchFilter, setSearchFilter] = useState('')

  // Модальные окна
  const [editingSchedule, setEditingSchedule] = useState<ScheduledItem | null>(null)
  const [editQty, setEditQty] = useState<number>(1)
  const [editNotes, setEditNotes] = useState<string>('')
  const [naryadModalData, setNaryadModalData] = useState<{ open: boolean; order: any | null; itemId?: number }>({ open: false, order: null })

  const handleOpenNaryad = async (orderId: number, itemId?: number) => {
    try {
      const { data } = await api.get(`/api/orders/${orderId}`)
      setNaryadModalData({
        open: true,
        order: { ...data, items: data.items || [] },
        itemId,
      })
    } catch (e: any) {
      message.error('Ошибка загрузки данных заказа')
    }
  }

  // Модальное окно установки лимита на день
  const [dayCapacityModal, setDayCapacityModal] = useState<{ date: string; capacity: number } | null>(null)

  // Расчет дат отображаемой недели
  const weekDates = useMemo(() => {
    const dates: string[] = []
    for (let i = 0; i < daysCount; i++) {
      const d = new Date(currentMonday)
      d.setDate(d.getDate() + i)
      dates.push(formatDate(d))
    }
    return dates
  }, [currentMonday, daysCount])

  const startDate = weekDates[0]
  const endDate = weekDates[weekDates.length - 1]

  // Загрузка данных
  const loadData = useCallback(async () => {
    setLoading(true)
    try {
      const [unassignedRes, scheduleRes] = await Promise.all([
        api.get('/api/planning/unassigned'),
        api.get(`/api/planning/schedule?start_date=${startDate}&end_date=${endDate}`),
      ])

      if (unassignedRes.data.ok) {
        setUnassignedItems(unassignedRes.data.items || [])
      }
      if (scheduleRes.data.ok) {
        setScheduledItems(scheduleRes.data.schedule || [])
        setCapacities(scheduleRes.data.capacities || {})
        if (scheduleRes.data.default_capacity) {
          setDefaultCapacity(scheduleRes.data.default_capacity)
        }
      }
    } catch (e: any) {
      message.error('Ошибка загрузки плана: ' + (e?.response?.data?.detail || e.message))
    } finally {
      setLoading(false)
    }
  }, [startDate, endDate])

  useEffect(() => {
    loadData()
  }, [loadData])

  // Навигация по неделям
  const handlePrevWeek = () => {
    const prev = new Date(currentMonday)
    prev.setDate(prev.getDate() - 7)
    setCurrentMonday(prev)
  }

  const handleNextWeek = () => {
    const next = new Date(currentMonday)
    next.setDate(next.getDate() + 7)
    setCurrentMonday(next)
  }

  const handleToday = () => {
    setCurrentMonday(getMonday(new Date()))
  }

  // Расчёт загрузки дней
  const dayStats = useMemo(() => {
    const stats: Record<string, { total: number; capacity: number; items: ScheduledItem[] }> = {}
    for (const d of weekDates) {
      const items = scheduledItems.filter((it) => it.schedule_date === d)
      const total = items.reduce((sum, it) => sum + Number(it.quantity || 0), 0)
      const cap = capacities[d]?.capacity ?? defaultCapacity
      stats[d] = { total, capacity: cap, items }
    }
    return stats
  }, [weekDates, scheduledItems, capacities, defaultCapacity])

  // ==========================================================================
  // DRAG & DROP МЕХАНИКА С АВТО-ДОЗИРОВАНИЕМ
  // ==========================================================================
  const [draggedItem, setDraggedItem] = useState<UnassignedItem | null>(null)
  const [activeDropDate, setActiveDropDate] = useState<string | null>(null)

  const handleDragStart = (e: React.DragEvent, item: UnassignedItem) => {
    setDraggedItem(item)
    e.dataTransfer.setData('text/plain', JSON.stringify(item))
  }

  const handleDragOver = (e: React.DragEvent, dateStr: string) => {
    e.preventDefault()
    if (activeDropDate !== dateStr) {
      setActiveDropDate(dateStr)
    }
  }

  const handleDragLeave = () => {
    setActiveDropDate(null)
  }

  const handleDrop = async (e: React.DragEvent, targetDate: string) => {
    e.preventDefault()
    setActiveDropDate(null)

    if (!canEditSchedule || !draggedItem) return

    const dStats = dayStats[targetDate]
    const currentTotal = dStats ? dStats.total : 0
    const capacity = dStats ? dStats.capacity : defaultCapacity
    const availableCapacity = Math.max(0, capacity - currentTotal)

    let quantityToSchedule = draggedItem.remaining_quantity

    // Логика умного распределения по норме дня:
    // Если доступного лимита меньше, чем остаток в позиции, занимаем весь доступный лимит!
    if (availableCapacity > 0 && draggedItem.remaining_quantity > availableCapacity) {
      quantityToSchedule = availableCapacity
      message.info(
        `Дневная производительность ${capacity} шт: запланировано ${quantityToSchedule} шт, в остатке осталось ${draggedItem.remaining_quantity - quantityToSchedule} шт.`
      )
    } else if (availableCapacity === 0) {
      // День уже переполнен - уточняем
      quantityToSchedule = Math.min(draggedItem.remaining_quantity, 5)
      message.warning(`Внимание: день ${targetDate} уже полностью загружен (${currentTotal}/${capacity}). Добавлено ${quantityToSchedule} шт.`)
    }

    try {
      const res = await api.post('/api/planning/schedule', {
        order_id: draggedItem.order_id,
        order_item_id: draggedItem.order_item_id,
        schedule_date: targetDate,
        quantity: quantityToSchedule,
      })

      if (res.data.ok) {
        message.success(`Запланировано ${quantityToSchedule} шт на ${targetDate}`)
        loadData()
      }
    } catch (err: any) {
      message.error(err?.response?.data?.detail || 'Ошибка сохранения в график')
    } finally {
      setDraggedItem(null)
    }
  }

  // Удаление запланированной строчки
  const handleDeleteSchedule = async (scheduleId: number) => {
    if (!canEditSchedule) return
    try {
      const res = await api.delete(`/api/planning/schedule/${scheduleId}`)
      if (res.data.ok) {
        message.success('Строчка удалена из плана, двери возвращены в пул')
        loadData()
      }
    } catch (err: any) {
      message.error(err?.response?.data?.detail || 'Ошибка удаления')
    }
  }

  // Сохранение отредактированного количества
  const handleSaveEditSchedule = async () => {
    if (!canEditSchedule || !editingSchedule) return
    try {
      const res = await api.put(`/api/planning/schedule/${editingSchedule.schedule_id}`, {
        quantity: editQty,
        notes: editNotes,
      })
      if (res.data.ok) {
        message.success('Количество обновлено')
        setEditingSchedule(null)
        loadData()
      }
    } catch (err: any) {
      message.error(err?.response?.data?.detail || 'Ошибка сохранения')
    }
  }

  // Сохранение лимита мощности дня
  const handleSaveDayCapacity = async () => {
    if (!canManageCapacity || !dayCapacityModal) return
    try {
      const res = await api.post('/api/planning/capacity', {
        date: dayCapacityModal.date,
        capacity: dayCapacityModal.capacity,
      })
      if (res.data.ok) {
        message.success(`Лимит для ${dayCapacityModal.date} установлен: ${dayCapacityModal.capacity} шт`)
        setDayCapacityModal(null)
        loadData()
      }
    } catch (err: any) {
      message.error(err?.response?.data?.detail || 'Ошибка сохранения лимита')
    }
  }

  // Экспорт в Excel
  const handleExportExcel = () => {
    if (!canExportDocuments) return
    window.open(`/api/planning/export-excel?start_date=${startDate}&end_date=${endDate}`, '_blank')
  }

  // Фильтрация нераспределенных позиций
  const filteredUnassigned = useMemo(() => {
    const q = searchFilter.toLowerCase().trim()
    return unassignedItems.filter((it) => {
      if (it.remaining_quantity <= 0) return false
      if (!q) return true
      return (
        it.client_name.toLowerCase().includes(q) ||
        (it.invoice_num || '').toLowerCase().includes(q) ||
        (it.color_ral || '').toLowerCase().includes(q) ||
        it.door_description.toLowerCase().includes(q)
      )
    })
  }, [unassignedItems, searchFilter])

  return (
    <div className="production-planning-page" style={{ display: 'flex', flexDirection: 'column', height: '100%', background: '#f1f5f9', overflow: 'hidden' }}>

      {/* 1. ВЕРХНЯЯ ПАНЕЛЬ УПРАВЛЕНИЯ ПЛАНИРОВЩИКОМ */}
      <div className="production-planning-toolbar" style={{
        background: '#ffffff',
        borderBottom: '1px solid #e2e8f0',
        padding: '10px 16px',
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        flexShrink: 0,
      }}>
        {/* Заголовок и навигатор недель */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <CalendarOutlined style={{ fontSize: 20, color: '#2563eb' }} />
            <span style={{ fontSize: 16, fontWeight: 700, color: '#0f172a' }}>
              График производства (Планировщик)
            </span>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 4, marginLeft: 12, background: '#f8fafc', padding: '3px 8px', borderRadius: 6, border: '1px solid #e2e8f0' }}>
            <Button size="small" icon={<LeftOutlined />} onClick={handlePrevWeek} title="Предыдущая неделя" />
            <span style={{ fontSize: 13, fontWeight: 600, padding: '0 8px', color: '#1e293b' }}>
              {startDate} — {endDate}
            </span>
            <Button size="small" icon={<RightOutlined />} onClick={handleNextWeek} title="Следующая неделя" />
            <Button size="small" onClick={handleToday} style={{ marginLeft: 4 }}>Сегодня</Button>
          </div>

          {/* Переключатель 5 или 7 дней */}
          <div style={{ marginLeft: 8 }}>
            <Button
              size="small"
              type={daysCount === 5 ? 'primary' : 'default'}
              onClick={() => setDaysCount(5)}
              style={{ borderRadius: '4px 0 0 4px' }}
            >
              5 дней (Пн-Пт)
            </Button>
            <Button
              size="small"
              type={daysCount === 7 ? 'primary' : 'default'}
              onClick={() => setDaysCount(7)}
              style={{ borderRadius: '0 4px 4px 0' }}
            >
              7 дней
            </Button>
          </div>
        </div>

        {/* Правые кнопки действий */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginRight: 8, background: '#f8fafc', padding: '4px 10px', borderRadius: 6, border: '1px solid #e2e8f0' }}>
            <span style={{ fontSize: 12, color: '#64748b' }}>Норма дня:</span>
            <span style={{ fontSize: 13, fontWeight: 700, color: '#0f172a' }}>{defaultCapacity} шт</span>
          </div>

          {canExportDocuments && <Button
            type="primary"
            icon={<DownloadOutlined />}
            onClick={handleExportExcel}
            style={{ background: '#16a34a', borderColor: '#16a34a' }}
          >
            Скачать Excel (Планировщик.xlsx)
          </Button>}

          <Button icon={<ReloadOutlined />} onClick={loadData} loading={loading} title="Обновить" />
        </div>
      </div>

      {/* 2. ДВУХКОЛОНОЧНЫЙ РАБОЧИЙ ЭКРАН (КАЛЕНДАРЬ СЛЕВА + ОЧЕРЕДЬ СПРАВА) */}
      <div className="production-planning-workspace" style={{ flex: 1, minHeight: 0, display: 'flex', overflow: 'hidden' }}>

        {/* ЛЕВАЯ ЧАСТЬ (73%): СЕТКА КАЛЕНДАРЯ ПО ДНЯМ */}
        <div className="production-planning-calendar-pane" style={{
          flex: '0 0 73%',
          width: '73%',
          maxWidth: '73%',
          display: 'flex',
          flexDirection: 'column',
          background: '#f8fafc',
          borderRight: '1px solid #e2e8f0',
          overflow: 'hidden',
          padding: 10,
        }}>
          {loading ? (
            <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '100%' }}>
              <Spin size="large" tip="Загрузка производственного плана..." />
            </div>
          ) : (
            <div className="production-planning-calendar-grid" style={{
              display: 'grid',
              gridTemplateColumns: `repeat(${daysCount}, 1fr)`,
              gap: 8,
              height: '100%',
              minHeight: 0,
            }}>
              {weekDates.map((dateStr) => {
                const dt = new Date(dateStr)
                const dayName = DAY_NAMES[(dt.getDay() + 6) % 7]
                const stats = dayStats[dateStr] || { total: 0, capacity: defaultCapacity, items: [] }
                const isOver = stats.total > stats.capacity
                const isFull = stats.total === stats.capacity
                const pct = Math.min(100, Math.round((stats.total / (stats.capacity || 1)) * 100))
                const isDropTarget = activeDropDate === dateStr

                return (
                  <div
                    key={dateStr}
                    onDragOver={(e) => canEditSchedule && handleDragOver(e, dateStr)}
                    onDragLeave={handleDragLeave}
                    onDrop={(e) => canEditSchedule && handleDrop(e, dateStr)}
                    style={{
                      background: isDropTarget ? '#eff6ff' : '#ffffff',
                      border: isDropTarget ? '2px dashed #2563eb' : '1px solid #cbd5e1',
                      borderRadius: 8,
                      display: 'flex',
                      flexDirection: 'column',
                      overflow: 'hidden',
                      boxShadow: '0 1px 3px rgba(0,0,0,0.04)',
                      transition: 'all 0.15s ease',
                    }}
                  >
                    {/* Шапка дня */}
                    <div style={{
                      background: isOver ? '#fee2e2' : isFull ? '#dbeafe' : '#f8fafc',
                      borderBottom: '1px solid #e2e8f0',
                      padding: '8px 10px',
                    }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                        <div>
                          <div style={{ fontSize: 13, fontWeight: 700, color: '#0f172a' }}>
                            {dt.toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit' })} {dayName}
                          </div>
                        </div>
                        {canManageCapacity && <Tooltip title="Настроить лимит на этот день">
                          <Button
                            size="small"
                            type="text"
                            icon={<SettingOutlined style={{ fontSize: 11, color: '#94a3b8' }} />}
                            onClick={() => setDayCapacityModal({ date: dateStr, capacity: stats.capacity })}
                          />
                        </Tooltip>}
                      </div>

                      {/* Индикатор загрузки дня */}
                      <div style={{ marginTop: 4 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, marginBottom: 2 }}>
                          <span style={{ fontWeight: 600, color: isOver ? '#dc2626' : '#334155' }}>
                            Выпуск: {stats.total} шт
                          </span>
                          <span style={{ color: '#64748b' }}>
                            из {stats.capacity} шт
                          </span>
                        </div>
                        <Progress
                          percent={pct}
                          size="small"
                          showInfo={false}
                          strokeColor={isOver ? '#ef4444' : isFull ? '#2563eb' : '#16a34a'}
                        />
                      </div>
                    </div>

                    {/* Список запланированных строчек (скроллируемый) */}
                    <div style={{
                      flex: 1,
                      overflowY: 'auto',
                      padding: 6,
                      display: 'flex',
                      flexDirection: 'column',
                      gap: 6,
                    }}>
                      {stats.items.length === 0 ? (
                        <div style={{
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                          height: '100%',
                          color: '#94a3b8',
                          fontSize: 11,
                          textAlign: 'center',
                          padding: 10,
                        }}>
                          {canEditSchedule ? 'Перетащите заказ сюда' : 'Нет доступа к изменению графика'}
                        </div>
                      ) : (
                        stats.items.map((item) => (
                          <div
                            key={item.schedule_id}
                            style={{
                              background: '#f8fafc',
                              border: '1px solid #e2e8f0',
                              borderRadius: 6,
                              padding: '6px 8px',
                              position: 'relative',
                            }}
                          >
                            {/* Верхняя строка: Клиент + счёт */}
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                              <div
                                onClick={() => handleOpenNaryad(item.order_id, item.order_item_id)}
                                title="Кликните, чтобы открыть интерактивную карту наряда"
                                style={{ fontWeight: 700, fontSize: 12, color: '#1e3a8a', lineHeight: 1.2, cursor: 'pointer' }}
                              >
                                {item.client_name}
                              </div>
                              <div style={{ display: 'flex', alignItems: 'center', gap: 2 }}>
                                <Button
                                  size="small"
                                  type="text"
                                  icon={<EyeOutlined style={{ fontSize: 11, color: '#2563eb' }} />}
                                  onClick={() => handleOpenNaryad(item.order_id, item.order_item_id)}
                                  title="Открыть карту наряда"
                                  style={{ width: 18, height: 18, minWidth: 18, padding: 0 }}
                                />
                                {canEditSchedule && <Button
                                  size="small"
                                  type="text"
                                  danger
                                  icon={<DeleteOutlined style={{ fontSize: 11 }} />}
                                  onClick={() => handleDeleteSchedule(item.schedule_id)}
                                  title="Удалить из дня (вернуть в пул)"
                                  style={{ width: 18, height: 18, minWidth: 18, padding: 0 }}
                                />}
                              </div>
                            </div>

                            <div style={{ fontSize: 11, color: '#64748b', marginTop: 1 }}>
                              сч. {item.invoice_num || `#${item.order_id}`}
                            </div>

                            {/* Кол-во на день и общее кол-во */}
                            <div style={{
                              display: 'flex',
                              justifyContent: 'space-between',
                              alignItems: 'center',
                              marginTop: 4,
                              background: '#ffffff',
                              padding: '2px 6px',
                              borderRadius: 4,
                              border: '1px solid #e2e8f0',
                            }}>
                              <span style={{ fontSize: 13, fontWeight: 800, color: '#1e3a8a' }}>
                                {item.quantity} шт
                              </span>
                              <span style={{ fontSize: 10, color: '#94a3b8' }}>
                                всего: {item.item_total_quantity}
                              </span>
                              {canEditSchedule && <Button
                                size="small"
                                type="link"
                                icon={<EditOutlined style={{ fontSize: 11 }} />}
                                onClick={() => {
                                  setEditingSchedule(item)
                                  setEditQty(item.quantity)
                                  setEditNotes(item.notes || '')
                                }}
                                style={{ padding: 0, height: 16 }}
                                title="Изменить количество"
                              />}
                            </div>

                            {/* Теги RAL и Остекление */}
                            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 4 }}>
                              {item.color_ral && (
                                <Tag color="default" style={{ margin: 0, fontSize: 10, padding: '0 4px', fontWeight: 600 }}>
                                  RAL {item.color_ral}
                                </Tag>
                              )}
                              {item.has_glazing ? (
                                <Tag color="blue" style={{ margin: 0, fontSize: 10, padding: '0 4px' }}>
                                  🪟 Стекло
                                </Tag>
                              ) : (
                                <Tag style={{ margin: 0, fontSize: 10, padding: '0 4px', color: '#64748b' }}>
                                  Глухая
                                </Tag>
                              )}
                            </div>

                            {/* Комментарий */}
                            {item.notes && (
                              <div style={{ fontSize: 10, color: '#c2410c', marginTop: 3, fontStyle: 'italic' }}>
                                💬 {item.notes}
                              </div>
                            )}
                          </div>
                        ))
                      )}
                    </div>

                    {/* Подвал дня: ИТОГО */}
                    <div style={{
                      background: '#f1f5f9',
                      borderTop: '1px solid #e2e8f0',
                      padding: '6px 10px',
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      fontSize: 12,
                      fontWeight: 700,
                    }}>
                      <span style={{ color: '#475569' }}>ИТОГО:</span>
                      <span style={{ color: isOver ? '#dc2626' : '#0f172a', fontSize: 13 }}>
                        {stats.total} шт
                      </span>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>

        {/* ПРАВАЯ ЧАСТЬ (27%): ПУЛ НЕРАСПРЕДЕЛЁННЫХ ЗАКАЗОВ В ПРОИЗВОДСТВЕ */}
        <div className="production-planning-queue" style={{
          flex: '0 0 27%',
          width: '27%',
          maxWidth: '27%',
          display: 'flex',
          flexDirection: 'column',
          background: '#ffffff',
          overflow: 'hidden',
        }}>
          {/* Шапка очереди */}
          <div style={{ padding: '10px 12px', borderBottom: '1px solid #e2e8f0', background: '#ffffff' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
              <span style={{ fontSize: 13, fontWeight: 700, color: '#0f172a' }}>
                📋 Очередь в производство
              </span>
              <Tag color="blue" style={{ margin: 0, fontWeight: 600 }}>
                {filteredUnassigned.length} поз.
              </Tag>
            </div>

            <Input
              size="small"
              placeholder="Поиск по клиенту, счёту, RAL..."
              prefix={<SearchOutlined style={{ color: '#94a3b8' }} />}
              value={searchFilter}
              onChange={(e) => setSearchFilter(e.target.value)}
              allowClear
            />
          </div>

          {/* Список карточек для перетаскивания */}
          <div className="production-planning-queue-list" style={{ flex: 1, overflowY: 'auto', padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: 8 }}>
            {filteredUnassigned.length === 0 ? (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description={
                  unassignedItems.length === 0
                    ? 'Нет нераспределённых заказов. Все запущенные в производство двери уже в графике!'
                    : 'Ничего не найдено по фильтру'
                }
                style={{ margin: '40px 0' }}
              />
            ) : (
              filteredUnassigned.map((item) => {
                const schedPct = Math.round((item.scheduled_quantity / (item.total_quantity || 1)) * 100)

                return (
                  <div
                    key={item.order_item_id}
                    draggable={canEditSchedule}
                    onDragStart={(e) => handleDragStart(e, item)}
                    style={{
                      background: '#f8fafc',
                      border: '1px solid #cbd5e1',
                      borderRadius: 8,
                      padding: 10,
                      cursor: 'grab',
                      boxShadow: '0 1px 2px rgba(0,0,0,0.03)',
                      transition: 'transform 0.1s ease, box-shadow 0.1s ease',
                    }}
                    onMouseEnter={(e) => (e.currentTarget.style.boxShadow = '0 4px 8px rgba(0,0,0,0.08)')}
                    onMouseLeave={(e) => (e.currentTarget.style.boxShadow = '0 1px 2px rgba(0,0,0,0.03)')}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                      <span style={{ fontWeight: 700, fontSize: 13, color: '#0f172a' }}>
                        {item.client_name}
                      </span>
                      <Tag color="blue" style={{ margin: 0, fontSize: 11, fontWeight: 600 }}>
                        сч. {item.invoice_num || `#${item.order_id}`}
                      </Tag>
                    </div>

                    <div style={{ fontSize: 11, color: '#475569', marginTop: 3 }}>
                      {item.door_description} ({item.width}×{item.height})
                    </div>

                    {/* Индикатор остатка */}
                    <div style={{ marginTop: 6, background: '#ffffff', padding: '6px 8px', borderRadius: 6, border: '1px solid #e2e8f0' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 11, marginBottom: 2 }}>
                        <span style={{ color: '#64748b' }}>Осталось распределить:</span>
                        <span style={{ fontWeight: 800, fontSize: 13, color: '#dc2626' }}>
                          {item.remaining_quantity} шт
                        </span>
                      </div>
                      <div style={{ fontSize: 10, color: '#94a3b8', display: 'flex', justifyContent: 'space-between' }}>
                        <span>Всего в заказе: {item.total_quantity} шт</span>
                        <span>В плане: {item.scheduled_quantity} шт</span>
                      </div>
                      <Progress percent={schedPct} size="small" showInfo={false} strokeColor="#16a34a" />
                    </div>

                    {/* Теги характеристик */}
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 6 }}>
                      {item.color_ral && (
                        <Tag color="default" style={{ margin: 0, fontSize: 10, fontWeight: 600 }}>
                          RAL {item.color_ral}
                        </Tag>
                      )}
                      {item.has_glazing ? (
                        <Tag color="blue" style={{ margin: 0, fontSize: 10 }}>
                          🪟 Стекло
                        </Tag>
                      ) : (
                        <Tag style={{ margin: 0, fontSize: 10, color: '#64748b' }}>
                          Глухая
                        </Tag>
                      )}
                    </div>

                    <div style={{ marginTop: 6, fontSize: 10, color: '#64748b', textAlign: 'center', background: '#eff6ff', padding: '3px 0', borderRadius: 4 }}>
                      ✋ Перетащите карточку на день недели
                    </div>
                  </div>
                )
              })
            )}
          </div>
        </div>

      </div>

      {/* МОДАЛЬНОЕ ОКНО РЕДАКТИРОВАНИЯ КОЛИЧЕСТВА В ДНЕ */}
      <Modal
        title="Редактирование партии в графике"
        open={!!editingSchedule}
        onCancel={() => setEditingSchedule(null)}
        onOk={handleSaveEditSchedule}
        okText="Сохранить"
        cancelText="Отмена"
      >
        {editingSchedule && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12, marginTop: 12 }}>
            <div>
              <span style={{ color: '#64748b', fontSize: 12 }}>Клиент / Счёт:</span>
              <div style={{ fontWeight: 600, fontSize: 14 }}>
                {editingSchedule.client_name} (сч. {editingSchedule.invoice_num || `#${editingSchedule.order_id}`})
              </div>
            </div>

            <div>
              <span style={{ color: '#64748b', fontSize: 12 }}>Дата в графике:</span>
              <div style={{ fontWeight: 600 }}>{editingSchedule.schedule_date}</div>
            </div>

            <div>
              <span style={{ color: '#64748b', fontSize: 12 }}>Количество дверей на этот день:</span>
              <InputNumber
                min={1}
                max={editingSchedule.item_total_quantity}
                value={editQty}
                onChange={(v) => setEditQty(v || 1)}
                style={{ width: '100%', marginTop: 4 }}
                addonAfter="шт"
              />
            </div>

            <div>
              <span style={{ color: '#64748b', fontSize: 12 }}>Комментарий (для цеха):</span>
              <Input
                value={editNotes}
                onChange={(e) => setEditNotes(e.target.value)}
                placeholder="Например: Конструктор ОС, глухая ств."
                style={{ marginTop: 4 }}
              />
            </div>
          </div>
        )}
      </Modal>

      {/* МОДАЛЬНОЕ ОКНО НАСТРОЙКИ ЛИМИТА ПРОИЗВОДИТЕЛЬНОСТИ ДНЯ */}
      <Modal
        title={`Лимит производительности на ${dayCapacityModal?.date}`}
        open={!!dayCapacityModal}
        onCancel={() => setDayCapacityModal(null)}
        onOk={handleSaveDayCapacity}
        okButtonProps={{ disabled: !canManageCapacity }}
        okText="Применить"
        cancelText="Отмена"
      >
        {dayCapacityModal && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12, marginTop: 12 }}>
            <div>
              <span style={{ color: '#64748b', fontSize: 12 }}>
                Укажите плановую производительность цеха на этот день:
              </span>
              <InputNumber
                min={0}
                max={200}
                value={dayCapacityModal.capacity}
                onChange={(v) => setDayCapacityModal({ ...dayCapacityModal, capacity: v || 0 })}
                style={{ width: '100%', marginTop: 6 }}
                addonAfter="дверей/день"
              />
            </div>
            <div style={{ fontSize: 12, color: '#64748b' }}>
              Базовая норма по умолчанию: <b>{defaultCapacity} дверей</b>. Вы можете установить для субботы 0 или 20 дверей, для авральных дней — 60.
            </div>
          </div>
        )}
      </Modal>

      {/* Интерактивная карточка наряда */}
      <InteractiveNaryadModal
        open={naryadModalData.open}
        onClose={() => setNaryadModalData({ open: false, order: null })}
        order={naryadModalData.order}
        initialItemId={naryadModalData.itemId}
        canExportDocuments={canExportDocuments}
      />
    </div>
  )
}
