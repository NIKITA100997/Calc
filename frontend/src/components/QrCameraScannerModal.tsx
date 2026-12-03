import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Modal, Space, Switch, Typography } from 'antd'
import { CameraOutlined, QrcodeOutlined } from '@ant-design/icons'
import jsQR from 'jsqr'

interface QrCameraScannerModalProps {
  open: boolean
  onClose: () => void
  onDetected: (code: string) => void
}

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
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const lastCodeRef = useRef<{ code: string; ts: number }>({ code: '', ts: 0 })

  const [cameraError, setCameraError] = useState<string>('')
  const [continuousMode, setContinuousMode] = useState(false)
  const [lastScanned, setLastScanned] = useState('')
  const [decodingPhoto, setDecodingPhoto] = useState(false)

  const stopStream = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop())
      streamRef.current = null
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
    if (!continuousMode) {
      stopStream()
      onClose()
    }
  }

  useEffect(() => {
    if (!open) {
      stopStream()
      setCameraError('')
      return
    }

    let cancelled = false
    let timerId: number | null = null

    const startCamera = async () => {
      setCameraError('')
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        setCameraError(
          window.isSecureContext
            ? 'Браузер не поддерживает доступ к камере.'
            : 'Для потоковой камеры по HTTP браузер требует HTTPS или исключение в chrome://flags (#unsafely-treat-insecure-origin-as-secure). Вы можете использовать кнопку «Сфотографировать QR-код» ниже.'
        )
        return
      }

      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 }, height: { ideal: 720 } },
          audio: false,
        })
        if (cancelled) {
          stream.getTracks().forEach((t) => t.stop())
          return
        }
        streamRef.current = stream
        const video = videoRef.current
        if (video) {
          video.srcObject = stream
          await video.play().catch(() => {})
        }

        const hasNativeDetector = 'BarcodeDetector' in window
        const detector = hasNativeDetector ? new (window as any).BarcodeDetector({ formats: ['qr_code'] }) : null
        const canvas = document.createElement('canvas')
        const ctx = canvas.getContext('2d', { willReadFrequently: true })

        const scanFrame = async () => {
          if (cancelled) return
          const v = videoRef.current
          if (v && v.readyState >= 2 && v.videoWidth > 0 && v.videoHeight > 0) {
            try {
              if (detector) {
                const codes = await detector.detect(v)
                if (codes && codes.length > 0 && codes[0].rawValue) {
                  handleCodeFound(codes[0].rawValue)
                }
              } else if (ctx) {
                const maxSide = 720
                const scale = Math.min(1, maxSide / Math.max(v.videoWidth, v.videoHeight))
                canvas.width = Math.round(v.videoWidth * scale)
                canvas.height = Math.round(v.videoHeight * scale)
                ctx.drawImage(v, 0, 0, canvas.width, canvas.height)
                const imgData = ctx.getImageData(0, 0, canvas.width, canvas.height)
                const qr = jsQR(imgData.data, imgData.width, imgData.height, { inversionAttempts: 'dontInvert' })
                if (qr && qr.data) {
                  handleCodeFound(qr.data)
                }
              }
            } catch {
              // ignore frame errors
            }
          }
          if (!cancelled) {
            timerId = window.setTimeout(scanFrame, 180)
          }
        }
        timerId = window.setTimeout(scanFrame, 250)
      } catch (err: any) {
        setCameraError(err?.message || 'Не удалось включить камеру. Проверьте разрешения браузера или используйте фото-режим ниже.')
      }
    }

    void startCamera()

    return () => {
      cancelled = true
      if (timerId !== null) window.clearTimeout(timerId)
      stopStream()
    }
  }, [open, continuousMode])

  const handlePhotoCapture = async (file: File | undefined) => {
    if (!file) return
    setDecodingPhoto(true)
    setCameraError('')
    try {
      const imgUrl = URL.createObjectURL(file)
      const img = new Image()
      await new Promise<void>((resolve, reject) => {
        img.onload = () => resolve()
        img.onerror = () => reject(new Error('Не удалось загрузить изображение'))
        img.src = imgUrl
      })
      const canvas = document.createElement('canvas')
      const maxSide = 1200
      const scale = Math.min(1, maxSide / Math.max(img.width, img.height))
      canvas.width = Math.round(img.width * scale)
      canvas.height = Math.round(img.height * scale)
      const ctx = canvas.getContext('2d')
      if (!ctx) throw new Error('Canvas недоступен')
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
      URL.revokeObjectURL(imgUrl)

      const imgData = ctx.getImageData(0, 0, canvas.width, canvas.height)
      const qr = jsQR(imgData.data, imgData.width, imgData.height, { inversionAttempts: 'attemptBoth' })
      if (qr && qr.data) {
        handleCodeFound(qr.data)
      } else {
        setCameraError('QR-код на фото не распознан. Попробуйте поднести камеру ближе и сфокусироваться на одном коде.')
      }
    } catch (err: any) {
      setCameraError(err?.message || 'Ошибка обработки фото')
    } finally {
      setDecodingPhoto(false)
    }
  }

  const renderPhotoCaptureButton = (label: string, primary: boolean = false, useCapture: boolean = true) => (
    <label
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        justifyContent: 'center',
        gap: 8,
        padding: primary ? '10px 18px' : '6px 14px',
        fontSize: primary ? 15 : 14,
        fontWeight: 500,
        borderRadius: 6,
        cursor: decodingPhoto ? 'wait' : 'pointer',
        background: primary ? '#1677ff' : '#ffffff',
        color: primary ? '#ffffff' : '#1f2937',
        border: primary ? '1px solid #1677ff' : '1px solid #d9d9d9',
        userSelect: 'none',
      }}
    >
      <CameraOutlined />
      <span>{decodingPhoto ? 'Распознаём...' : label}</span>
      <input
        type="file"
        accept="image/*"
        {...(useCapture ? { capture: 'environment' as const } : {})}
        disabled={decodingPhoto}
        onChange={(e) => {
          const f = e.target.files?.[0]
          e.target.value = ''
          void handlePhotoCapture(f)
        }}
        style={{
          position: 'fixed',
          left: -9999,
          top: -9999,
          width: 1,
          height: 1,
          opacity: 0,
        }}
      />
    </label>
  )

  return (
    <Modal
      open={open}
      onCancel={() => { stopStream(); onClose() }}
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
            {renderPhotoCaptureButton('Камера (фото)', false, true)}
            {renderPhotoCaptureButton('Из файла', false, false)}
            <Button onClick={() => { stopStream(); onClose() }}>Закрыть</Button>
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
          message="Потоковая камера недоступна"
          description={cameraError}
        />
      )}

      <div
        style={{
          position: 'relative',
          width: '100%',
          background: '#111827',
          borderRadius: 8,
          overflow: 'hidden',
          minHeight: 260,
          display: 'grid',
          placeItems: 'center',
        }}
      >
        <video
          ref={videoRef}
          playsInline
          muted
          style={{ width: '100%', maxHeight: 360, objectFit: 'cover', display: cameraError ? 'none' : 'block' }}
        />
        {!cameraError && (
          <div
            style={{
              position: 'absolute',
              width: 190,
              height: 190,
              border: '3px solid #52c41a',
              borderRadius: 12,
              boxShadow: '0 0 0 9999px rgba(0,0,0,0.35)',
              pointerEvents: 'none',
            }}
          />
        )}
        {cameraError && (
          <div style={{ padding: 24, textAlign: 'center', display: 'flex', flexDirection: 'column', gap: 10, alignItems: 'center' }}>
            {renderPhotoCaptureButton('Открыть камеру телефона (фото QR)', true, true)}
            {renderPhotoCaptureButton('Выбрать фото из галереи / файла', false, false)}
          </div>
        )}
      </div>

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
