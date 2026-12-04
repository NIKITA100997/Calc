import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Modal, Space, Switch, Typography } from 'antd'
import { PictureOutlined, QrcodeOutlined } from '@ant-design/icons'
import { Html5Qrcode } from 'html5-qrcode'

interface QrCameraScannerModalProps {
  open: boolean
  onClose: () => void
  onDetected: (code: string) => void
}

const QR_REGION_ID = 'calc-dev-html5qr-region'

function playBeep() {
  try {
    const AudioCtx = window.AudioContext || (window as any).webkitAudioContext
    if (!AudioCtx) return
    const ctx = new AudioCtx()
    const osc = ctx.createOscillator()
    const gain = ctx.createGain()
    osc.type = 'sine'
    osc.frequency.value = 1100
    gain.gain.value = 0.08
    osc.connect(gain)
    gain.connect(ctx.destination)
    osc.start()
    osc.stop(ctx.currentTime + 0.12)
  } catch {
    // ignore audio errors
  }
}

export default function QrCameraScannerModal({ open, onClose, onDetected }: QrCameraScannerModalProps) {
  const scannerRef = useRef<Html5Qrcode | null>(null)
  const lastCodeRef = useRef<{ code: string; ts: number }>({ code: '', ts: 0 })
  const continuousRef = useRef(false)

  const [cameraError, setCameraError] = useState<string>('')
  const [continuousMode, setContinuousMode] = useState(false)
  const [lastScanned, setLastScanned] = useState('')
  const [decodingPhoto, setDecodingPhoto] = useState(false)

  useEffect(() => {
    continuousRef.current = continuousMode
  }, [continuousMode])

  const stopScanner = async () => {
    const instance = scannerRef.current
    scannerRef.current = null
    if (!instance) return
    try {
      if (instance.isScanning) {
        await instance.stop()
      }
    } catch {
      // ignore stop errors
    }
    try {
      instance.clear()
    } catch {
      // ignore clear errors
    }
  }

  const handleCodeFound = (rawCode: string) => {
    const code = (rawCode || '').trim()
    if (!code) return
    const now = Date.now()
    if (lastCodeRef.current.code === code && now - lastCodeRef.current.ts < 1800) {
      return
    }
    lastCodeRef.current = { code, ts: now }
    setLastScanned(code)
    playBeep()
    if (navigator.vibrate) {
      navigator.vibrate(100)
    }
    onDetected(code)
    if (!continuousRef.current) {
      void stopScanner()
      onClose()
    }
  }

  const startScanner = () => {
    setCameraError('')
    const el = document.getElementById(QR_REGION_ID)
    if (!el) return

    void stopScanner().then(() => {
      const html5Qrcode = new Html5Qrcode(QR_REGION_ID)
      scannerRef.current = html5Qrcode

      const config = {
        fps: 10,
        qrbox: { width: 240, height: 240 },
      }

      html5Qrcode
        .start({ facingMode: 'environment' }, config, handleCodeFound, () => {})
        .catch(() => {
          html5Qrcode
            .start({ facingMode: 'user' }, config, handleCodeFound, () => {})
            .catch((err) => {
              const msg = err?.message || String(err || '')
              setCameraError(
                msg
                  ? `Не удалось включить камеру (${msg}). Проверьте разрешение на камеру в браузере.`
                  : 'Не удалось включить камеру. Проверьте разрешение на камеру в браузере.'
              )
            })
        })
    })
  }

  const handleFileScan = async (file: File | undefined) => {
    if (!file) return
    setDecodingPhoto(true)
    setCameraError('')
    try {
      await stopScanner()
      const fileScanner = new Html5Qrcode(QR_REGION_ID)
      const decoded = await fileScanner.scanFile(file, false)
      try {
        fileScanner.clear()
      } catch {
        // ignore clear errors
      }
      if (decoded) {
        handleCodeFound(decoded)
      }
    } catch {
      setCameraError('QR-код на изображении не распознан. Попробуйте выбрать более чёткое фото.')
    } finally {
      setDecodingPhoto(false)
    }
  }

  useEffect(() => {
    if (!open) {
      void stopScanner()
      setCameraError('')
    }
    return () => {
      void stopScanner()
    }
  }, [open])

  return (
    <Modal
      open={open}
      onCancel={() => {
        void stopScanner()
        onClose()
      }}
      afterOpenChange={(isOpen) => {
        if (isOpen) {
          startScanner()
        } else {
          void stopScanner()
        }
      }}
      title={
        <Space>
          <QrcodeOutlined style={{ color: '#1677ff' }} />
          <span>Сканирование QR-кода камерой</span>
        </Space>
      }
      footer={
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
          <Space>
            <Switch checked={continuousMode} onChange={setContinuousMode} size="small" />
            <Typography.Text style={{ fontSize: 13 }}>Непрерывный режим</Typography.Text>
          </Space>
          <Space wrap>
            <label
              style={{
                position: 'relative',
                overflow: 'hidden',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '5px 12px',
                fontSize: 13,
                borderRadius: 6,
                border: '1px solid #d9d9d9',
                background: '#fff',
                color: '#1f2937',
                cursor: decodingPhoto ? 'wait' : 'pointer',
                userSelect: 'none',
              }}
            >
              <PictureOutlined />
              <span>{decodingPhoto ? 'Распознаём...' : 'Из файла'}</span>
              <input
                type="file"
                accept="image/*"
                disabled={decodingPhoto}
                onChange={(e) => {
                  const f = e.target.files?.[0]
                  e.target.value = ''
                  void handleFileScan(f)
                }}
                style={{
                  position: 'absolute',
                  inset: 0,
                  width: '100%',
                  height: '100%',
                  opacity: 0,
                  margin: 0,
                  cursor: decodingPhoto ? 'wait' : 'pointer',
                }}
              />
            </label>
            <Button
              onClick={() => {
                void stopScanner()
                onClose()
              }}
            >
              Закрыть
            </Button>
          </Space>
        </div>
      }
      width={520}
      destroyOnHidden
    >
      {cameraError && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message="Камера недоступна"
          description={cameraError}
        />
      )}

      <div
        id={QR_REGION_ID}
        style={{
          width: '100%',
          minHeight: 280,
          background: '#111827',
          borderRadius: 8,
          overflow: 'hidden',
        }}
      />

      {lastScanned && (
        <Alert
          style={{ marginTop: 10 }}
          type="success"
          showIcon
          message={`Последний скан: ${lastScanned}`}
        />
      )}
    </Modal>
  )
}
