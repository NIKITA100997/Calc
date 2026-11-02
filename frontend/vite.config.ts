import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // 2026-10-29 — "localhost" на этой машине резолвился в IPv6 (::1),
    // а backend (uvicorn) по умолчанию слушает только IPv4 (127.0.0.1) —
    // ловили "Network Error" в браузере. "0.0.0.0" слушает ВСЕ интерфейсы
    // (127.0.0.1 и LAN IP вроде 192.168.x.x) — на случай, если страница
    // открывается с другого устройства в локальной сети (обсуждалось в
    // начале сессии). API_BASE на фронте (src/api.ts) берёт хост СТРАНИЦЫ
    // динамически, так что backend на 0.0.0.0 корректно обслуживает оба
    // сценария без доп. настройки.
    host: '0.0.0.0',
  },
})
