import { useEffect, useState, useCallback, useMemo } from 'react'

import { useNavigate, useSearchParams } from 'react-router-dom'

import {

  Alert, Button, Card, Checkbox, Col, Divider, Dropdown, Form, Input, InputNumber,

  Row, Select, Space, Spin, Switch, Table, Tag, Typography, message,

  Segmented, Tabs, Modal, Progress

} from 'antd'

import {

  FireOutlined, SaveOutlined, ReloadOutlined, FileTextOutlined,

  FileExcelOutlined, BookOutlined, DownloadOutlined, CheckCircleOutlined,

  WarningOutlined, EyeOutlined, ClearOutlined, ShoppingOutlined, PictureOutlined, TagOutlined,
  ArrowRightOutlined, ArrowLeftOutlined

} from '@ant-design/icons'

import { api } from '../api'
import { applyItemAdjustment, applyOrderAdjustment } from '../utils/orderPricing'
import LabelPrintModal from '../components/LabelPrintModal'
import GlazingPositionDialog, { type GlassPositionSettings } from '../components/GlazingPositionDialog'



// ============================================================================

// ИНТЕРАКТИВНЫЙ ЧЕРТЁЖ ДВЕРИ (SVG BLUEPRINT)

// Всегда виден в правой колонке: отображает размеры, открывание, петли,

// остекление, вент. решётки, отбойники и фрамугу в реальном времени.

// ============================================================================

interface BlueprintProps {

  width: number

  height: number

  panels: number

  isFramuga?: boolean

  workingLeafWidth: number

  opening: string

  openingSide: string

  colorRal: string

  hasGlazing: boolean

  glazingType: string

  glassWidth: number

  glassHeight: number

  extraHinges: number

  ventGrilles: number

  ventWidth: number

  ventHeight: number

  ventPosBottom: number

  ventAnchor: string

  bumper: string

  framugaType: string

  framugaHeight: number

  withNalichnik: boolean

  hasNizhnik: boolean

  glazing2Type?: string

  glass2Width?: number

  glass2Height?: number

  glassPosBottom?: number

  glass2PosBottom?: number

  g2Same?: boolean

  onSelectSection?: (section: 'dimensions' | 'finishing' | 'glazing' | 'hardware' | 'base_items') => void

  activeTab?: string

}

const RAL_HEX_MAP: Record<string, string> = {
  '7035': '#d2d6d9',
  '7040': '#9da3a6',
  '7024': '#474a51',
  '7016': '#383e42',
  '9005': '#2c2d30',
  '8017': '#4a2f26',
  '9016': '#f4f5f5',
  '9006': '#a5a8a6',
  '5005': '#1b4f72',
  '3000': '#922b21',
}

function DoorBlueprint({

  width = 900,

  height = 2100,

  panels = 1,

  workingLeafWidth = 900,

  opening = 'outer',

  openingSide = 'right',

  colorRal = '7035',

  hasGlazing = false,

  glazingType = 'none',

  glassWidth = 300,

  glassHeight = 500,

  glassPosBottom,

  extraHinges = 0,

  ventGrilles = 0,

  ventWidth = 300,

  ventHeight = 150,

  ventPosBottom = 150,

  ventAnchor = 'center',

  bumper = 'none',

  framugaType = 'none',

  framugaHeight = 300,

  glazing2Type = 'none',

  glass2Width = 300,

  glass2Height = 500,

  glass2PosBottom,

  g2Same = true,

  isFramuga = false,

  onSelectSection,

  activeTab,

}: BlueprintProps) {

  if (isFramuga) {
    const fw = Math.max(width || 900, 200)
    const fh = Math.max(height || 400, 150)
    const fScale = Math.min(180 / fw, 170 / fh)
    const sW = Math.round(fw * fScale)
    const sH = Math.round(fh * fScale)
    const pad = 24
    const ralKey = (colorRal || '7035').replace(/[^\d]/g, '')
    const fillColor = RAL_HEX_MAP[ralKey] || '#94a3b8'

    const hasVentFramuga = ventGrilles > 0
    const fgW = Math.max(8, Math.min(sW - 12, Math.round((glassWidth || 150) * fScale)))
    const fgH = Math.max(8, Math.min(sH - 12, Math.round((glassHeight || 150) * fScale)))
    const fgX = pad + (sW - fgW) / 2
    const fgY = pad + (sH - fgH) / 2

    const fvW = Math.max(12, Math.min(sW - 12, Math.round((ventWidth || 300) * fScale)))
    const fvH = Math.max(8, Math.min(sH - 12, Math.round((ventHeight || 150) * fScale)))
    const fvX = pad + (sW - fvW) / 2
    const fvY = pad + (sH - fvH) / 2

    return (
      <div style={{ textAlign: 'center', padding: '10px 0' }}>
        <svg
          width={sW + pad * 2}
          height={sH + pad * 2}
          style={{ overflow: 'visible' }}
        >
          <g stroke="#94a3b8" strokeWidth={1} fill="none">
            <line x1={pad} y1={pad - 6} x2={pad + sW} y2={pad - 6} />
            <line x1={pad} y1={pad - 10} x2={pad} y2={pad - 2} />
            <line x1={pad + sW} y1={pad - 10} x2={pad + sW} y2={pad - 2} />
            <line x1={pad - 6} y1={pad} x2={pad - 6} y2={pad + sH} />
            <line x1={pad - 10} y1={pad} x2={pad - 2} y2={pad} />
            <line x1={pad - 10} y1={pad + sH} x2={pad - 2} y2={pad + sH} />
          </g>
          <text x={pad + sW / 2} y={pad - 9} fill="#64748b" fontSize={9} textAnchor="middle">{fw} мм</text>
          <text x={pad - 9} y={pad + sH / 2} fill="#64748b" fontSize={9} textAnchor="middle" transform={`rotate(-90 ${pad - 9} ${pad + sH / 2})`}>{fh} мм</text>

          {/* Рама фрамуги */}
          <rect x={pad} y={pad} width={sW} height={sH} fill="#334155" rx={1} />
          {/* Полотно фрамуги */}
          <rect x={pad + 3} y={pad + 3} width={Math.max(6, sW - 6)} height={Math.max(6, sH - 6)} fill={fillColor} />
          
          {hasGlazing ? (
            <g>
              <rect x={fgX} y={fgY} width={fgW} height={fgH} fill="#bae6fd" stroke="#0284c7" strokeWidth={1.5} rx={1} />
              <text x={fgX + fgW / 2} y={fgY + fgH / 2 + 3} fill="#0369a1" fontSize={8} textAnchor="middle" fontWeight="bold">
                {glassWidth || 150}×{glassHeight || 150}
              </text>
            </g>
          ) : hasVentFramuga ? (
            <g>
              <rect x={fvX} y={fvY} width={fvW} height={fvH} fill="#334155" stroke="#0f172a" strokeWidth={1} rx={1} />
              {Array.from({ length: 3 }).map((_, li) => (
                <line
                  key={li}
                  x1={fvX + 2}
                  y1={fvY + 2 + (li * (fvH - 4)) / 2}
                  x2={fvX + fvW - 2}
                  y2={fvY + 2 + (li * (fvH - 4)) / 2}
                  stroke="#94a3b8"
                  strokeWidth={1}
                />
              ))}
              <text x={fvX + fvW / 2} y={fvY + fvH / 2 + 3} fill="#ffffff" fontSize={8} textAnchor="middle" fontWeight="bold">
                {ventWidth || 300}×{ventHeight || 150}
              </text>
            </g>
          ) : (
            <text x={pad + sW / 2} y={pad + sH / 2 + 3} fill="#ffffff" fontSize={8} textAnchor="middle">
              Фрамуга глухая {fw}×{fh}
            </text>
          )}
        </svg>
      </div>
    )
  }

  const isDouble = panels === 2

  const hasFramuga = framugaType && framugaType !== 'none'

  const totalPhysicalH = height + (hasFramuga ? (framugaHeight || 300) : 0)

  const totalPhysicalW = width



  // Масштабирование под блок 230 x 220 px

  const maxW = 180

  const maxH = 170

  const scale = Math.min(maxW / Math.max(totalPhysicalW, 600), maxH / Math.max(totalPhysicalH, 1400))

  const boxW = Math.round(width * scale)

  const boxH = Math.round(height * scale)

  const framugaH = hasFramuga ? Math.round((framugaHeight || 300) * scale) : 0

  const pad = 24



  // Полотно

  const leafW = boxW - 8

  const leafH = boxH - 8

  const workW = isDouble ? Math.round((workingLeafWidth || width * 0.6) * scale) : leafW

  const secW = isDouble ? leafW - workW : 0



  // Петли и расположение створок (при правом открывании двупольной двери
  // рабочая створка — СПРАВА, при левом — СЛЕВА; ручка — на внутренней
  // (притворной) части рабочей створки)

  const hingeCount = 2 + (extraHinges || 0)

  const isRight = openingSide === 'right'

  const workX = isDouble ? (isRight ? pad + 4 + secW : pad + 4) : pad + 4

  const secX = isDouble ? (isRight ? pad + 4 : pad + 4 + workW) : pad + 4



  // Цвет полотна по RAL
  const leafColor = RAL_HEX_MAP[colorRal] || '#e2e8f0'



  // Остекление
  const showGlass = hasGlazing && glazingType && glazingType !== 'none'
  const gW = Math.max(6, Math.round((glassWidth || 300) * scale))
  const gH = Math.max(6, Math.round((glassHeight || 500) * scale))

  const isG2Active = (g2Same ?? true)
    ? showGlass
    : (hasGlazing && glazing2Type && glazing2Type !== 'none')
  const showGlass2 = isDouble && isG2Active
  const actualG2W = (g2Same ?? true) ? (glassWidth || 300) : (glass2Width || 300)
  const actualG2H = (g2Same ?? true) ? (glassHeight || 500) : (glass2Height || 500)
  const g2W = Math.max(6, Math.round(actualG2W * scale))
  const g2H = Math.max(6, Math.round(actualG2H * scale))



  // Вент. решётка (с точной привязкой по высоте и ширине - требование 1)

  const hasVent = ventGrilles > 0

  const vW = Math.max(8, Math.round((ventWidth || 300) * scale))

  const vH = Math.max(6, Math.round((ventHeight || 150) * scale))

  const vBottomOffset = Math.round((ventPosBottom || 150) * scale)

  const leafBottomY = pad + framugaH + 4 + leafH

  const vY = Math.max(pad + framugaH + 6, Math.min(leafBottomY - vH - 4, leafBottomY - vBottomOffset - vH))

  const gY = glassPosBottom !== undefined
    ? Math.max(pad + framugaH + 6, Math.min(leafBottomY - gH - 4, leafBottomY - Math.round(glassPosBottom * scale) - gH))
    : (pad + framugaH + 16)

  const g2Y = (glass2PosBottom ?? glassPosBottom) !== undefined
    ? Math.max(pad + framugaH + 6, Math.min(leafBottomY - g2H - 4, leafBottomY - Math.round(((glass2PosBottom ?? glassPosBottom) as number) * scale) - g2H))
    : (pad + framugaH + 16)



  const leafStartX = isDouble ? workX : pad + 4

  const leafActiveW = isDouble ? workW : leafW

  let vX = leafStartX + (leafActiveW - vW) / 2

  if (ventAnchor === 'lock_side') {

    // При правом открывании замок слева, при левом — справа

    vX = isRight ? (leafStartX + 10) : (leafStartX + leafActiveW - vW - 10)

  } else if (ventAnchor === 'hinge_side') {

    // При правом открывании петли справа, при левом — слева

    vX = isRight ? (leafStartX + leafActiveW - vW - 10) : (leafStartX + 10)

  }



  // Отбойник

  const hasBumper = bumper && bumper !== 'none'

  const bumperH = Math.max(8, Math.round(300 * scale))



  return (

    <div style={{

      background: '#f8fafc',

      border: '1px solid #e2e8f0',

      borderRadius: 8,

      padding: '10px 12px',

      display: 'flex',

      flexDirection: 'column',

      alignItems: 'center',

      justifyContent: 'center',

    }}>

      <div style={{

        fontSize: 11,

        fontWeight: 600,

        color: '#475569',

        marginBottom: 6,

        display: 'flex',

        alignItems: 'center',

        justifyContent: 'space-between',

        width: '100%'

      }}>

        <span style={{ display: 'flex', alignItems: 'center', gap: 5 }}>

          <EyeOutlined style={{ color: '#2563eb' }} /> Эскиз изделия ({width} × {height} мм)

        </span>

        <Tag color="geekblue" style={{ fontSize: 10, padding: '0 4px', margin: 0 }}>

          {isDouble ? '2-польная' : '1-польная'}

        </Tag>

      </div>



      <svg

        width={boxW + pad * 2}

        height={boxH + framugaH + pad * 2}

        style={{ overflow: 'visible' }}

      >

        {/* Стрелки габаритов (Интерактивно) */}
        <g
          style={{ cursor: onSelectSection ? 'pointer' : 'default' }}
          onClick={() => onSelectSection?.('dimensions')}
          opacity={activeTab === 'dimensions' ? 1 : 0.85}
        >
          <title>📐 Габариты изделия: клик для изменения ширины и высоты</title>
          <g stroke={activeTab === 'dimensions' ? '#2563eb' : '#94a3b8'} strokeWidth={activeTab === 'dimensions' ? 1.5 : 1} fill="none">
            {/* Ширина верх */}
            <line x1={pad} y1={pad - 6} x2={pad + boxW} y2={pad - 6} />
            <line x1={pad} y1={pad - 10} x2={pad} y2={pad - 2} />
            <line x1={pad + boxW} y1={pad - 10} x2={pad + boxW} y2={pad - 2} />
            {/* Высота бок */}
            <line x1={pad - 6} y1={pad} x2={pad - 6} y2={pad + boxH + framugaH} />
            <line x1={pad - 10} y1={pad} x2={pad - 2} y2={pad} />
            <line x1={pad - 10} y1={pad + boxH + framugaH} x2={pad - 2} y2={pad + boxH + framugaH} />
          </g>
          <text x={pad + boxW / 2} y={pad - 9} fill={activeTab === 'dimensions' ? '#2563eb' : '#64748b'} fontSize={9} textAnchor="middle" fontWeight={activeTab === 'dimensions' ? 'bold' : 'normal'}>{width} мм</text>
          <text
            x={pad - 9}
            y={pad + (boxH + framugaH) / 2}
            fill={activeTab === 'dimensions' ? '#2563eb' : '#64748b'}
            fontSize={9}
            textAnchor="middle"
            fontWeight={activeTab === 'dimensions' ? 'bold' : 'normal'}
            transform={`rotate(-90 ${pad - 9} ${pad + (boxH + framugaH) / 2})`}
          >
            {totalPhysicalH} мм
          </text>
        </g>

        {/* Фрамуга над дверью (если выбрана) */}
        {hasFramuga && (
          <g
            style={{ cursor: onSelectSection ? 'pointer' : 'default' }}
            onClick={() => onSelectSection?.('dimensions')}
          >
            <title>📐 Фрамуга: клик для настройки высоты и остекления</title>
            <rect
              x={pad}
              y={pad}
              width={boxW}
              height={framugaH}
              fill="#94a3b8"
              stroke="#334155"
              strokeWidth={1.5}
            />
            {framugaType === 'with_glass' && (
              <rect
                x={pad + 8}
                y={pad + 6}
                width={boxW - 16}
                height={Math.max(10, framugaH - 12)}
                fill="#bae0ff"
                stroke="#0958d9"
                strokeWidth={1}
                rx={1}
              />
            )}
            <text x={pad + boxW / 2} y={pad + framugaH / 2 + 3} fill="#ffffff" fontSize={8} textAnchor="middle">
              Фрамуга {framugaHeight} мм
            </text>
          </g>
        )}

        {/* Коробка двери (внешний контур) */}
        <rect
          x={pad}
          y={pad + framugaH}
          width={boxW}
          height={boxH}
          fill="#cbd5e1"
          stroke="#475569"
          strokeWidth={2}
          rx={2}
        />

        {/* Створки полотна (Интерактивно -> вкладка Покрытие и наличники) */}
        <g
          style={{ cursor: onSelectSection ? 'pointer' : 'default' }}
          onClick={() => onSelectSection?.('finishing')}
        >
          <title>🎨 Полотно: клик для смены цвета RAL ({colorRal}) и наличников</title>
          {/* Створка 1 (основная / рабочая) */}
          <rect
            x={workX}
            y={pad + framugaH + 4}
            width={isDouble ? workW : leafW}
            height={leafH}
            fill={leafColor}
            stroke={activeTab === 'finishing' ? '#2563eb' : '#334155'}
            strokeWidth={activeTab === 'finishing' ? 2 : 1.5}
          />
          {/* Створка 2 (притворная для двупольной) */}
          {isDouble && secW > 0 && (
            <rect
              x={secX}
              y={pad + framugaH + 4}
              width={secW}
              height={leafH}
              fill={leafColor}
              stroke={activeTab === 'finishing' ? '#2563eb' : '#334155'}
              strokeWidth={activeTab === 'finishing' ? 2 : 1.5}
              strokeDasharray="2,2"
            />
          )}
        </g>



        {/* Отбойник внизу створки (если выбран) */}

        {hasBumper && (

          <rect

            x={workX}

            y={pad + framugaH + 4 + leafH - bumperH}

            width={isDouble ? workW : leafW}

            height={bumperH}

            fill="#94a3b8"

            stroke="#475569"

            strokeWidth={1}

            opacity={0.85}

          />

        )}



        {/* Петли */}

        {Array.from({ length: Math.min(hingeCount, 4) }).map((_, i) => {

          const hingeY = pad + framugaH + 16 + (i * (leafH - 32)) / Math.max(hingeCount - 1, 1)

          const hingeX = isRight ? pad + boxW - 5 : pad + 1

          return (

            <g key={i}>
              <rect
                x={hingeX}
                y={hingeY - 6}
                width={4}
                height={12}
                fill="#0f172a"
                rx={1}
              />
              {isDouble && (
                <rect
                  x={isRight ? pad + 1 : pad + boxW - 5}
                  y={hingeY - 6}
                  width={4}
                  height={12}
                  fill="#0f172a"
                  rx={1}
                />
              )}
            </g>

          )

        })}



        {/* Ручка, замок и петли (Интерактивно -> Фурнитура и замки) */}
        {(() => {
          const handleY = pad + framugaH + leafH * 0.52
          const handleX = isDouble
            ? (isRight ? workX + 8 : workX + workW - 8)
            : (isRight ? pad + 12 : pad + leafW - 12)
          const leverEndX = isRight ? handleX + 9 : handleX - 9
          return (
            <g
              style={{ cursor: onSelectSection ? 'pointer' : 'default' }}
              onClick={() => onSelectSection?.('hardware')}
            >
              <title>🔐 Замок и ручка: клик для выбора фурнитуры</title>
              <circle
                cx={handleX}
                cy={handleY}
                r={4}
                fill={activeTab === 'hardware' ? '#2563eb' : '#0f172a'}
              />
              <line
                x1={handleX}
                y1={handleY}
                x2={leverEndX}
                y2={handleY}
                stroke={activeTab === 'hardware' ? '#2563eb' : '#0f172a'}
                strokeWidth={2.5}
                strokeLinecap="round"
              />
            </g>
          )
        })()}

        {/* Остекление створки 1 (Интерактивно -> Остекление) */}
        {showGlass && (
          <g
            style={{ cursor: onSelectSection ? 'pointer' : 'default' }}
            onClick={() => onSelectSection?.('glazing')}
          >
            <title>🪟 Стеклопакет: клик для изменения размеров и типа стекла</title>
            <rect
              x={workX + (workW - gW) / 2}
              y={gY}
              width={gW}
              height={gH}
              fill="#bae0ff"
              stroke={activeTab === 'glazing' ? '#2563eb' : '#0958d9'}
              strokeWidth={activeTab === 'glazing' ? 2.5 : 1.5}
              rx={glazingType === 'pp_round_d400' ? gW / 2 : 2}
            />
            <text
              x={workX + workW / 2}
              y={gY + gH / 2 + 3}
              fill="#0958d9"
              fontSize={8}
              textAnchor="middle"
              fontWeight="bold"
            >
              {glassWidth || 300}×{glassHeight || 500}
            </text>
          </g>
        )}

        {/* Остекление створки 2 (притворная / нерабочая створка двупольной двери) */}
        {isDouble && showGlass2 && (
          <g
            style={{ cursor: onSelectSection ? 'pointer' : 'default' }}
            onClick={() => onSelectSection?.('glazing')}
          >
            <title>🪟 Стеклопакет створки 2: клик для настройки</title>
            <rect
              x={secX + (secW - g2W) / 2}
              y={g2Y}
              width={g2W}
              height={g2H}
              fill="#bae0ff"
              stroke={activeTab === 'glazing' ? '#2563eb' : '#0958d9'}
              strokeWidth={activeTab === 'glazing' ? 2.5 : 1.5}
              rx={glazing2Type === 'pp_round_d400' ? g2W / 2 : 2}
            />
            <text
              x={secX + secW / 2}
              y={g2Y + g2H / 2 + 3}
              fill="#0958d9"
              fontSize={8}
              textAnchor="middle"
              fontWeight="bold"
            >
              {actualG2W}×{actualG2H}
            </text>
          </g>
        )}

        {/* Вент. решётка (если включена) */}
        {hasVent && (
          <g
            style={{ cursor: onSelectSection ? 'pointer' : 'default' }}
            onClick={() => onSelectSection?.('dimensions')}
          >
            <title>🌬 Вентрешётка: клик для настройки габаритов и привязки</title>
            <rect
              x={vX}
              y={vY}
              width={vW}
              height={vH}
              fill="#334155"
              stroke={activeTab === 'dimensions' ? '#2563eb' : '#0f172a'}
              strokeWidth={1.5}
              rx={1}
            />
            {/* Ламели жалюзи */}
            {Array.from({ length: 3 }).map((_, li) => (
              <line
                key={li}
                x1={vX + 2}
                y1={vY + 2 + (li * (vH - 4)) / 2}
                x2={vX + vW - 2}
                y2={vY + 2 + (li * (vH - 4)) / 2}
                stroke="#94a3b8"
                strokeWidth={1}
              />
            ))}
            <text
              x={vX + vW / 2}
              y={vY + vH / 2 + 3}
              fill="#ffffff"
              fontSize={7}
              textAnchor="middle"
              fontWeight="bold"
            >
              {ventWidth || 300}×{ventHeight || 150}
            </text>
            <text
              x={vX + vW / 2}
              y={vY - 3}
              fill="#475569"
              fontSize={7}
              textAnchor="middle"
              fontWeight="600"
            >
              Вент ({ventPosBottom} мм от низа)
            </text>
          </g>
        )}
      </svg>

      {/* Интерактивные быстрые вкладки-подсказки под чертежом */}
      {onSelectSection && !isFramuga && (
        <div style={{
          marginTop: 8,
          padding: '6px 8px',
          background: '#eff6ff',
          border: '1px dashed #93c5fd',
          borderRadius: 6,
          width: '100%',
          textAlign: 'center',
          fontSize: 10,
          color: '#1d4ed8',
        }}>
          <div style={{ fontWeight: 600, marginBottom: 4 }}>
            ⚡ Кликните на чертёж или выберите раздел:
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, justifyContent: 'center' }}>
            <Tag
              color={activeTab === 'dimensions' ? 'blue' : 'default'}
              style={{ cursor: 'pointer', margin: 0, fontSize: 10 }}
              onClick={() => onSelectSection('dimensions')}
            >
              📐 Размеры
            </Tag>
            <Tag
              color={activeTab === 'finishing' ? 'blue' : 'default'}
              style={{ cursor: 'pointer', margin: 0, fontSize: 10 }}
              onClick={() => onSelectSection('finishing')}
            >
              🎨 Цвет RAL
            </Tag>
            {hasGlazing && (
              <Tag
                color={activeTab === 'glazing' ? 'blue' : 'default'}
                style={{ cursor: 'pointer', margin: 0, fontSize: 10 }}
                onClick={() => onSelectSection('glazing')}
              >
                🪟 Стекло
              </Tag>
            )}
            <Tag
              color={activeTab === 'hardware' ? 'blue' : 'default'}
              style={{ cursor: 'pointer', margin: 0, fontSize: 10 }}
              onClick={() => onSelectSection('hardware')}
            >
              🔐 Фурнитура
            </Tag>
          </div>
        </div>
      )}

      {/* Быстрые параметры чертежа */}

      <div style={{ marginTop: 6, fontSize: 11, color: '#64748b', display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'center' }}>

        <span>Открывание: <b>{openingSide === 'right' ? 'Правое' : 'Левое'}</b></span>

        <span>•</span>

        <span><b>{opening === 'outer' ? 'Наружное' : 'Внутреннее'}</b></span>

        <span>•</span>

        <span>RAL <b>{colorRal}</b></span>

      </div>

    </div>

  )

}



// ============================================================================
// ОСНОВНОЙ КОМПОНЕНТ СТРАНИЦЫ КАЛЬКУЛЯТОРА ПП ДВЕРЕЙ
// ============================================================================

// Элементы базовой комплектации полотна/коробки двери, которые физически отсутствуют во фрамуге
const FRAMUGA_EXCLUDED_BASE_KEYS = new Set([
  'usilenie_dovodchik',
  'uteplenie_korobki',
  'zaglushki_anker',
  'otvetnaya_planka',
  'kontur_korobka',
  'protivosjem',
  'zaklepki',
])

export default function PPCalculatorPage() {

    const navigate = useNavigate()

  const [searchParams] = useSearchParams()

  const queryOrderId = searchParams.get('order_id')
  const queryItemId = searchParams.get('item_id')

  const [editingItem, setEditingItem] = useState<any | null>(null)
  const [editingOrder, setEditingOrder] = useState<any | null>(null)
  const [editingOrderItems, setEditingOrderItems] = useState<any[]>([])

  const [isAddToOrderOpen, setIsAddToOrderOpen] = useState(false)

  const [orderList, setOrderList] = useState<any[]>([])

  const [targetOrderId, setTargetOrderId] = useState<number | null>(queryOrderId ? Number(queryOrderId) : null)

  const [doorQuantity, setDoorQuantity] = useState(1)

  const [doorCustomPrice, setDoorCustomPrice] = useState<number | undefined>(undefined)

  const [doorItemNotes, setDoorItemNotes] = useState('')
  const [doorClientMarking, setDoorClientMarking] = useState('')

  const [addingToOrder, setAddingToOrder] = useState(false)
  const [isLabelModalOpen, setIsLabelModalOpen] = useState(false)



const [activeTab, setActiveTab] = useState('dimensions')

  const [loading, setLoading] = useState(false)

  const [loadingSchema, setLoadingSchema] = useState(true)

  const [schemaError, setSchemaError] = useState<string | null>(null)

  // eslint-disable-next-line @typescript-eslint/no-explicit-any

  const [schema, setSchema] = useState<any>(null)

  // eslint-disable-next-line @typescript-eslint/no-explicit-any

  const [params, setParams] = useState<Record<string, any>>({})

  // eslint-disable-next-line @typescript-eslint/no-explicit-any

  const [calcResult, setCalcResult] = useState<Record<string, any> | null>(null)
  const [glazingDialogOpen, setGlazingDialogOpen] = useState(false)

  // Цена позиции с наценками/скидками по двери и по заказу — теми же правилами,
  // что и на сервере (order_pricing.py). Нужна, чтобы прибыль учитывала наценки.
  const pricePreview = useMemo(() => {
    if (!calcResult) return null
    const basePrice = Number(calcResult.selling_price || 0)
    const totalCost = Number(calcResult.total_cost || 0)
    const backendProfit = Number(calcResult.profit || 0)
    if (!queryItemId || !editingItem) {
      return { basePrice, finalPrice: basePrice, hasMarkups: false, profit: backendProfit }
    }
    const itemPct = Number(editingItem.markup_pct || 0)
    const itemRub = Number(editingItem.markup_rub || 0)
    const orderPct = Number(editingOrder?.markup_pct || 0)
    const orderRub = Number(editingOrder?.markup_rub || 0)
    const hasMarkups = itemPct !== 0 || itemRub !== 0 || orderPct !== 0 || orderRub !== 0
    if (!hasMarkups) {
      return { basePrice, finalPrice: basePrice, hasMarkups: false, profit: backendProfit }
    }
    const sourceItems = editingOrderItems.length ? editingOrderItems : [editingItem]
    const rows = sourceItems.map((it: any) => {
      const isCurrent = String(it.id) === String(queryItemId)
      const itemBase = isCurrent ? basePrice : Number(it.base_unit_price ?? it.unit_price ?? 0)
      const rawQty = isCurrent ? (doorQuantity || it.quantity || 1) : (it.quantity || 1)
      const qty = Math.max(1, Math.round(Number(rawQty) || 1))
      const pct = isCurrent ? itemPct : Number(it.markup_pct || 0)
      const rub = isCurrent ? itemRub : Number(it.markup_rub || 0)
      return { id: it.id, qty, price: applyItemAdjustment(itemBase, pct, rub) }
    })
    const units = applyOrderAdjustment(
      rows.map((r: any) => [r.price, r.qty] as [number, number]),
      orderPct,
      orderRub,
    )
    const idx = rows.findIndex((r: any) => String(r.id) === String(queryItemId))
    const finalPrice = idx >= 0 ? units[idx] : applyItemAdjustment(basePrice, itemPct, itemRub)
    return { basePrice, finalPrice, hasMarkups: true, profit: Math.round(finalPrice - totalCost) }
  }, [calcResult, queryItemId, editingItem, editingOrder, editingOrderItems, doorQuantity])
  // Загрузка позиции заказа при редактировании/пересчёте (?order_id=...&item_id=...)
  useEffect(() => {
    if (queryOrderId && queryItemId) {
      const loadItemForEdit = async () => {
        try {
          const { data } = await api.get(`/api/orders/${queryOrderId}/items/${queryItemId}`)
          const it = data.item
          if (it) {
            setEditingItem(it)
            if (it.params && Object.keys(it.params).length > 0) {
              const restored = { ...it.params }
              delete restored.glass_pos_bottom_mm
              delete restored.glass2_pos_bottom_mm
              if (!['pritvornaya', 'petlevaya'].includes(restored.frame_position)) restored.frame_position = 'petlevaya'
              if (!['pritvornaya', 'petlevaya'].includes(restored.frame2_position)) restored.frame2_position = 'petlevaya'
              setParams(restored)
            }
            if (it.quantity) setDoorQuantity(it.quantity)
            // Цена до наценок: наценка позиции и заказа применяется поверх неё на сервере.
            const itemBasePrice = it.base_unit_price ?? it.unit_price
            if (itemBasePrice) setDoorCustomPrice(itemBasePrice)
            if (it.client_marking) setDoorClientMarking(it.client_marking)
            if (it.notes) setDoorItemNotes(it.notes)
          }
          const ordResp = await api.get(`/api/orders/${queryOrderId}`)
          if (ordResp.data?.order) {
            setEditingOrder(ordResp.data.order)
          }
          setEditingOrderItems(ordResp.data?.items || [])
        } catch (e: any) {
          message.error(`Ошибка загрузки позиции заказа: ${e?.message || e}`)
        }
      }
      loadItemForEdit()
    }
  }, [queryOrderId, queryItemId])


  useEffect(() => {
    if (params && Object.keys(params).length > 0) {
      try {
        localStorage.setItem('calc_last_params', JSON.stringify(params))
      } catch {
        // ignore
      }
    }
  }, [params])



  // Загрузка схемы параметров

  const loadSchema = useCallback(async () => {

    setLoadingSchema(true)

    setSchemaError(null)

    try {

      const { data } = await api.get('/api/calc/pp/schema')

      setSchema(data)

      const initialParams: Record<string, any> = {
        ...data.default_params,
        width: undefined,
        height: undefined,
        working_leaf_width: undefined,
        opening: null,
        opening_side: null,
        box_metal_thickness: null,
        leaf_metal_thickness: null,
        metal_thickness: null,
        paint_type: null,
        color_ral: '',
        threshold: null,
        lock: null,
        handle: null,
        cylinder: null,
        with_nalichnik: false,
        nalichnik_width_zamkovaya: 0,
        nalichnik_width_verhniy: 0,
        nalichnik_width_petlevaya: 0,
        nalichnik_width_nizhniy: 0,
      }
      if (searchParams.get('variant') === 'framuga' || searchParams.get('class') === 'framuga') {
        initialParams.pp_class = 'framuga'
        initialParams.pp_variant = 'framuga_blind'
        initialParams.width = 900
        initialParams.height = 400
      }
      if (!queryItemId) setParams(initialParams)

    } catch (e: any) {

      console.error('Ошибка загрузки схемы калькулятора:', e)

      const errDetail = e?.response?.data?.detail || e?.message || 'Сервер не отвечает'

      setSchemaError(errDetail)

      message.error(`Не удалось загрузить параметры: ${errDetail}`)

    } finally {

      setLoadingSchema(false)

    }

  }, [queryItemId])



  useEffect(() => {

    loadSchema()

  }, [loadSchema])



  // Пересчёт себестоимости при каждом изменении параметров (debounce 150ms)

  useEffect(() => {

    if (schema && !schema.can_calculate) {
      setCalcResult(null)
      return
    }

    if (!schema) return

    if (!params.width || !params.height || !params.pp_class) return



    const timer = setTimeout(async () => {

      try {

        const { data } = await api.post('/api/calc/pp/calculate', { params })

        if (data.success) {

          setCalcResult(data.result)

        }

      } catch (e) {

        console.warn('Ошибка автоматического пересчета:', e)

      }

    }, 150)



    return () => clearTimeout(timer)

  }, [params, schema?.can_calculate])



  const filterOptionsByDoorType = useCallback((options: any[]) => {
    if (!options) return []
    const currentClass = params.pp_class
    const isDoubleDoor = (schema?.variants?.[params.pp_variant]?.panels || params.panels || 1) === 2
    const currentLeaf = isDoubleDoor ? '2p' : '1p'

    return options.filter((opt) => {
      // 1. Фильтрация по типам дверей (ДПМ, ДТМ и т.д.)
      if (opt.door_types && Array.isArray(opt.door_types) && opt.door_types.length > 0 && !opt.door_types.includes('all')) {
        if (!opt.door_types.includes(currentClass)) {
          return false
        }
      }
      // 2. Фильтрация по польности (1-польные / 2-польные)
      if (opt.leaf_types && Array.isArray(opt.leaf_types) && opt.leaf_types.length > 0 && !opt.leaf_types.includes('all')) {
        if (!opt.leaf_types.includes(currentLeaf)) {
          return false
        }
      }
      return true
    })
  }, [params.pp_class, params.pp_variant, params.panels, schema?.variants])

  const frameOptions = (options: any[], includedAvailable = true, replacement = true) => filterOptionsByDoorType(options || []).map((frame: any) => {
    const isIncluded = includedAvailable && replacement && frame.included
    const amount = replacement && includedAvailable ? (frame.surcharge ?? 0) : (frame.price ?? 0)
    return {
      value: frame.key,
      label: isIncluded ? `${frame.label} — комплектная, включена` : `${frame.label} — доплата ${Number(amount).toLocaleString()} ₽`,
    }
  })

  const glazingOptionsForClass = useCallback(() => {
    if (!schema) return []
    const cls = params.pp_class
    const isTech = cls === 'dtm' || cls === 'dtm_single' || cls === 'ltm'
    const raw = cls === 'framuga'
      ? [...(schema.glazing_pp || []), ...(schema.glazing_tech || [])]
      : (isTech ? (schema.glazing_tech || []) : (schema.glazing_pp || []))
    return filterOptionsByDoorType(raw)
  }, [schema, params.pp_class, filterOptionsByDoorType])

  // Варианты стекла фрамуги — ставки ₽/м² из прайс-листа НГ-ГРУПП, по семейству
  // двери: противопожарные и отдельная фрамуга — пожарный стеклопакет (ПП),
  // технические — технический. Раньше цену стекла фрамуги вводили вручную,
  // и в разных расчётах она отличалась (часто брали цену маленького
  // остекления «за изделие» и применяли её к м²).
  const framugaGlassOptions = useMemo(() => {
    const pp = schema?.framuga_glass_options?.pp || []
    const tech = schema?.framuga_glass_options?.tech || []
    const cls = params.pp_class
    const isTech = cls === 'dtm' || cls === 'dtm_single' || cls === 'ltm'
    const base: any[] = isTech ? tech : pp
    const cur = Number(params.framuga_glass_price || 0)
    if (cur > 0 && !base.some((o: any) => o.price === cur)) {
      return [...base, { key: '__custom__', label: 'Своя цена', price: cur }]
    }
    return base
  }, [schema, params.pp_class, params.framuga_glass_price])

  const framugaGlassKey = useMemo(() => {
    const cur = Number(params.framuga_glass_price || 0)
    const found = framugaGlassOptions.find((o: any) => o.price === cur)
    return found?.key || framugaGlassOptions[0]?.key
  }, [framugaGlassOptions, params.framuga_glass_price])

  // Автоматическая очистка несовместимых доп. решений при смене типа двери или польности
  useEffect(() => {
    if (!schema?.extra_solutions) return
    const allowed = new Set(filterOptionsByDoorType(schema.extra_solutions).map((s: any) => s.key))
    if (params.extra_solutions && params.extra_solutions.some((k: string) => !allowed.has(k))) {
      setParams((prev) => ({
        ...prev,
        extra_solutions: (prev.extra_solutions || []).filter((k: string) => allowed.has(k)),
      }))
    }
  }, [params.pp_class, params.pp_variant, params.panels, schema?.extra_solutions, filterOptionsByDoorType])

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const updateParam = (key: string, val: any) => {

    setParams((prev) => {

      const next = { ...prev, [key]: val }

      // Ограничение наличников до 40 мм при внутреннем открывании (требование 3)

      if (key === 'opening' && val === 'inner') {

        if (Number(next.nalichnik_width_zamkovaya || 0) > 40) next.nalichnik_width_zamkovaya = 40

        if (Number(next.nalichnik_width_verhniy || 0) > 40) next.nalichnik_width_verhniy = 40

        if (Number(next.nalichnik_width_petlevaya || 0) > 40) next.nalichnik_width_petlevaya = 40

        if (Number(next.nalichnik_width_nizhniy || 0) > 40) next.nalichnik_width_nizhniy = 40

      }

      return next

    })

  }



  const isFramuga = params.pp_class === 'framuga'
  const isDouble = !isFramuga && ((schema?.variants?.[params.pp_variant]?.panels || 1) === 2)
  const hasGlazing = schema?.variants?.[params.pp_variant]?.has_glazing ?? false

  const isEiws = params.pp_class === 'dpm_eiws60'
  const isFireDoor =
    params.pp_class === 'dpm_ei60' ||
    params.pp_class === 'dpm_eis60' ||
    params.pp_class === 'dpm_eiws60' ||
    params.pp_class === 'lpm_ei60' ||
    params.door_type === 'ei60' ||
    params.door_type === 'eis60'

  const doorAreaM2 = ((params.width || 0) * (params.height || 0)) / 1000000
  const glass1AreaM2 = ((params.glass_width || 0) * (params.glass_height || 0)) / 1000000
  // Вторая створка остекляется вместе с первой: при включённом «одинаковое со
  // створкой 1» её площадь равна первой (иначе лимит остекления считался бы
  // по одной створке, а цена — по двум).
  const isG2Same = params._g2_same ?? true
  const hasGlass2 = isG2Same
    ? !!params.glazing_type && params.glazing_type !== 'none'
    : !!params.glazing2_type && params.glazing2_type !== 'none'
  const glass2AreaM2 =
    isDouble && hasGlass2
      ? isG2Same
        ? glass1AreaM2
        : ((params.glass2_width || 0) * (params.glass2_height || 0)) / 1000000
      : 0
  const totalGlassAreaM2 = glass1AreaM2 + glass2AreaM2
  const glassPercentage = doorAreaM2 > 0 ? (totalGlassAreaM2 / doorAreaM2) * 100 : 0
  const isEiwsStandard = (params.width || 0) <= (isDouble ? 1300 : 900) && (params.height || 0) <= 2130
  const eiwsPriceKey = `eiws60_${isDouble ? 2 : 1}p_${isEiwsStandard ? 'std' : 'm2'}`
  const maxAllowedGlassPct: number | null = isEiws
    ? schema?.dimension_limits?.[eiwsPriceKey]?.max_glass_pct ?? null
    : 25
  const isGlassPctValid = !hasGlazing || !isFireDoor || maxAllowedGlassPct === null ||
    glassPercentage <= maxAllowedGlassPct + 0.05

  // Габариты полотна и расчет отступов стекла
  const leaf1W = isFramuga
    ? params.width || 900
    : isDouble
    ? (params.working_leaf_width || 900) - 50
    : (params.width || 900) - 70
  const leafH = isFramuga ? params.height || 400 : (params.height || 2100) - 50

  // Границы диапазонов малого стекла с фиксированной ценой (где размер — это максимум диапазона)
  const smallGlassBounds = useMemo(() => {
    const t = params.glazing_type
    if (t === 'pp_small_300x400' || t === 'tech_small_300x400') {
      return {
        type: '300x400',
        maxLonger: 400,
        maxShorter: 300,
        label: 'до 400×300 / 300×400 мм',
        priceDesc: t.startsWith('pp_') ? '3 500 ₽/шт' : '3 000 ₽/шт',
      }
    }
    if (t === 'pp_small_600x400' || t === 'tech_small_600x400') {
      return {
        type: '600x400',
        maxLonger: 600,
        maxShorter: 400,
        label: 'до 600×400 / 400×600 мм',
        priceDesc: t.startsWith('pp_') ? '5 000 ₽/шт' : '3 500 ₽/шт',
      }
    }
    return null
  }, [params.glazing_type])

  const curGlassMinSide = Math.min(params.glass_width || 0, params.glass_height || 0)
  const curGlassMaxSide = Math.max(params.glass_width || 0, params.glass_height || 0)
  const isWithinSmallGlass = useMemo(() => {
    if (!smallGlassBounds) return true
    if ((params.glass_width || 0) < 150 || (params.glass_height || 0) < 150) return false
    return curGlassMinSide <= smallGlassBounds.maxShorter && curGlassMaxSide <= smallGlassBounds.maxLonger
  }, [smallGlassBounds, curGlassMinSide, curGlassMaxSide, params.glass_width, params.glass_height])

  const maxGlass1W = isFramuga
    ? (smallGlassBounds
        ? Math.min(Math.max(150, leaf1W - 200), smallGlassBounds.maxLonger)
        : Math.max(150, leaf1W - 200))
    : (smallGlassBounds
        ? Math.min(Math.max(150, leaf1W - 140), smallGlassBounds.maxLonger)
        : Math.max(150, leaf1W - 140))

  const maxGlass1H = isFramuga
    ? (smallGlassBounds
        ? Math.min(Math.max(150, leafH - 200), smallGlassBounds.maxLonger)
        : Math.max(150, leafH - 200))
    : (smallGlassBounds
        ? Math.min(Math.max(150, leafH - 140), smallGlassBounds.maxLonger)
        : Math.max(150, leafH - 140))

  const sideMargin1 = Math.round((leaf1W - (params.glass_width || 150)) / 2)
  const topBottomMargin1 = Math.round((leafH - (params.glass_height || 150)) / 2)
  // Для фрамуги отступ строго ≥ 100 мм от каждого края; для дверей проверяем размещение в полотне (≥ 70 мм)
  const minRequiredMargin = isFramuga ? 100 : 70
  const isMargin1Valid = !hasGlazing || (sideMargin1 >= minRequiredMargin && topBottomMargin1 >= minRequiredMargin)

  const leaf2W = isDouble ? (params.width || 1200) - (params.working_leaf_width || 900) - 20 : 0
  const maxGlass2W = Math.max(150, leaf2W - 140)
  const sideMargin2 = isDouble
    ? Math.round(
        (leaf2W -
          ((params._g2_same ?? true)
            ? params.glass_width || 150
            : params.glass2_width || 150)) /
          2
      )
    : 100
  const isMargin2Valid =
    !hasGlazing ||
    !isDouble ||
    ((params._g2_same ?? true)
      ? isMargin1Valid
      : sideMargin2 >= minRequiredMargin && topBottomMargin1 >= minRequiredMargin)

  // При переключении на фрамугу автоматически исключаем 7 элементов, которых нет во фрамуге
  useEffect(() => {
    if (isFramuga && params.base_items) {
      let changed = false
      const updated = { ...params.base_items }
      for (const k of FRAMUGA_EXCLUDED_BASE_KEYS) {
        if (updated[k] !== false) {
          updated[k] = false
          changed = true
        }
      }
      if (changed) {
        setParams((prev: any) => ({ ...prev, base_items: updated }))
      }
    }
  }, [isFramuga])

  const handleFramugaGlazingTypeChange = (v: string) => {
    updateParam('glazing_type', v)
    if (v === 'none') {
      updateParam('glass_width', 0)
      updateParam('glass_height', 0)
      return
    }
    let b: { maxLonger: number; maxShorter: number } | null = null
    if (v === 'pp_small_300x400' || v === 'tech_small_300x400') {
      b = { maxLonger: 400, maxShorter: 300 }
    } else if (v === 'pp_small_600x400' || v === 'tech_small_600x400') {
      b = { maxLonger: 600, maxShorter: 400 }
    }

    const curW = params.glass_width || 0
    const curH = params.glass_height || 0
    if (b) {
      const curMin = Math.min(curW, curH)
      const curMax = Math.max(curW, curH)
      if (curW < 150 || curH < 150 || curMin > b.maxShorter || curMax > b.maxLonger) {
        const isHoriz = (params.width || 900) >= (params.height || 400)
        const targetW = isHoriz ? b.maxLonger : b.maxShorter
        const targetH = isHoriz ? b.maxShorter : b.maxLonger
        updateParam('glass_width', Math.min(Math.max(150, leaf1W - 200), targetW))
        updateParam('glass_height', Math.min(Math.max(150, leafH - 200), targetH))
      }
    } else {
      if (curW < 150) updateParam('glass_width', Math.min(300, Math.max(150, leaf1W - 200)))
      if (curH < 150) updateParam('glass_height', Math.min(300, Math.max(150, leafH - 200)))
    }
  }



  // Автоматический перенос с вкладки остекления, если дверь глухая (требование 2)

  useEffect(() => {

    if (!hasGlazing && activeTab === 'glazing') {

      setActiveTab('dimensions')

    }

  }, [hasGlazing, activeTab])



  // Автоматический перенос с вкладки фурнитуры, если выбрана фрамуга (для фрамуги фурнитура не нужна)

  useEffect(() => {

    if (isFramuga && activeTab === 'hardware') {

      setActiveTab('dimensions')

    }

  }, [isFramuga, activeTab])



  // Автоматический контроль наличников при внутреннем открывании (не более 40 мм)

  useEffect(() => {

    if (params.opening === 'inner') {

      let needsFix = false

      const updates: any = {}

      for (const k of ['nalichnik_width_zamkovaya', 'nalichnik_width_verhniy', 'nalichnik_width_petlevaya', 'nalichnik_width_nizhniy']) {

        if (Number(params[k] || 0) > 40) {

          needsFix = true

          updates[k] = 40

        }

      }

      if (needsFix) {

        setParams((prev) => ({ ...prev, ...updates }))

      }

    }

  }, [params.opening, params.nalichnik_width_zamkovaya, params.nalichnik_width_verhniy, params.nalichnik_width_petlevaya, params.nalichnik_width_nizhniy])



  // ============================================================================

  // ПРОВЕРКА ПРОХОДИМОСТИ ВСЕХ ПОЛЕЙ МЕНЕДЖЕРОМ (ЧЕК-ЛИСТ)

  // ============================================================================

  const checklist = useMemo(() => {

    const items: Array<{ key: string; label: string; tab: string; tabKey: string; ok: boolean }> = isFramuga
      ? [
          { key: 'size_w', label: 'Ширина фрамуги (>0 мм)', tab: 'Параметры фрамуги', tabKey: 'dimensions', ok: Number(params.width) > 0 },
          { key: 'size_h', label: 'Высота фрамуги (>0 мм)', tab: 'Параметры фрамуги', tabKey: 'dimensions', ok: Number(params.height) > 0 },
          { key: 'leaf_metal', label: 'Толщина металла фрамуги', tab: 'Параметры фрамуги', tabKey: 'dimensions', ok: Boolean(params.leaf_metal_thickness || params.metal_thickness) },
          { key: 'paint_type', label: 'Тип покрытия', tab: 'Параметры фрамуги', tabKey: 'dimensions', ok: Boolean(params.paint_type) },
          { key: 'color_ral', label: 'Цвет по RAL', tab: 'Параметры фрамуги', tabKey: 'dimensions', ok: Boolean((params.color_ral || '').trim()) },
        ]
      : [
          { key: 'size_w', label: 'Ширина двери (>0 мм)', tab: 'Размеры', tabKey: 'dimensions', ok: Number(params.width) > 0 },
          { key: 'size_h', label: 'Высота двери (>0 мм)', tab: 'Размеры', tabKey: 'dimensions', ok: Number(params.height) > 0 },
          { key: 'opening', label: 'Тип открывания', tab: 'Размеры', tabKey: 'dimensions', ok: Boolean(params.opening) },
          { key: 'opening_side', label: 'Позиционирование', tab: 'Размеры', tabKey: 'dimensions', ok: Boolean(params.opening_side) },
          { key: 'box_metal', label: 'Толщина стали короба', tab: 'Размеры', tabKey: 'dimensions', ok: Boolean(params.box_metal_thickness) },
          { key: 'leaf_metal', label: 'Толщина стали полотна', tab: 'Размеры', tabKey: 'dimensions', ok: Boolean(params.leaf_metal_thickness) },
          { key: 'paint_type', label: 'Тип покрытия', tab: 'Покрытие', tabKey: 'finishing', ok: Boolean(params.paint_type) },
          { key: 'color_ral', label: 'Цвет по RAL', tab: 'Покрытие', tabKey: 'finishing', ok: Boolean((params.color_ral || '').trim()) },
          { key: 'threshold', label: 'Тип порога', tab: 'Размеры', tabKey: 'dimensions', ok: Boolean(params.threshold) },
          { key: 'lock', label: 'Основной замок', tab: 'Фурнитура', tabKey: 'hardware', ok: Boolean(params.lock) },
          { key: 'handle', label: 'Ручка (нажимной гарнитур)', tab: 'Фурнитура', tabKey: 'hardware', ok: Boolean(params.handle) },
          { key: 'cylinder', label: 'Цилиндровый механизм', tab: 'Фурнитура', tabKey: 'hardware', ok: Boolean(params.cylinder) },
        ]

    // Для 2-польных дверей
    if (isDouble) {
      items.push({
        key: 'work_leaf',
        label: 'Ширина рабочей створки',
        tab: 'Размеры',
        tabKey: 'dimensions',
        ok: Number(params.working_leaf_width) > 0 && Number(params.working_leaf_width) < Number(params.width),
      })
    }

    // Для заказного цвета RAL
    if (params.paint_type === 'ral_custom') {
      items.push({
        key: 'custom_paint_price',
        label: 'Цена краски за заказной цвет (₽)',
        tab: isFramuga ? 'Параметры фрамуги' : 'Покрытие',
        tabKey: isFramuga ? 'dimensions' : 'finishing',
        ok: Number(params.custom_paint_price) > 0,
      })
    }

    // Для разных цветов короба и полотна (только для обычных дверей)
    if (!isFramuga && params.diff_colors) {
      items.push({
        key: 'box_ral',
        label: 'RAL короба',
        tab: 'Покрытие',
        tabKey: 'finishing',
        ok: Boolean((params.box_ral || '').trim()),
      })
      items.push({
        key: 'box_area',
        label: 'Площадь короба (м²)',
        tab: 'Покрытие',
        tabKey: 'finishing',
        ok: Number(params.box_area_m2) > 0,
      })
    }

    // Остекление
    if (isFramuga && hasGlazing) {
      items.push({
        key: 'glass_type',
        label: 'Тип стекла фрамуги',
        tab: 'Параметры фрамуги',
        tabKey: 'dimensions',
        ok: Boolean(params.glazing_type) && params.glazing_type !== 'none',
      })
      items.push({
        key: 'glass_sizes',
        label: !isMargin1Valid
          ? `Отступ стекла фрамуги (${Math.min(sideMargin1, topBottomMargin1)} мм < 100 мм!)`
          : 'Размеры стеклопакета фрамуги (отступ ≥ 100 мм)',
        tab: 'Параметры фрамуги',
        tabKey: 'dimensions',
        ok: Number(params.glass_width) >= 150 && Number(params.glass_height) >= 150 && isMargin1Valid,
      })
      if (smallGlassBounds) {
        items.push({
          key: 'framuga_glass_bounds',
          label: isWithinSmallGlass
            ? `Размер стекла в лимите диапазона (${smallGlassBounds.label})`
            : `Размер стекла (${params.glass_width}×${params.glass_height}) превышает диапазон ${smallGlassBounds.label}!`,
          tab: 'Параметры фрамуги',
          tabKey: 'dimensions',
          ok: isWithinSmallGlass,
        })
      }
    } else if (!isFramuga && hasGlazing) {
      items.push({
        key: 'glass_type',
        label: 'Тип противопожарного стекла',
        tab: 'Остекление',
        tabKey: 'glazing',
        ok: Boolean(params.glazing_type) && params.glazing_type !== 'none',
      })
      items.push({
        key: 'glass_sizes',
        label: (!isMargin1Valid || !isMargin2Valid)
          ? `Размеры стекла (не помещается в полотно)`
          : 'Размеры стеклопакета в свету',
        tab: 'Остекление',
        tabKey: 'glazing',
        ok: Number(params.glass_width) >= 150 && Number(params.glass_height) >= 150 && isMargin1Valid && isMargin2Valid,
      })
      if (smallGlassBounds) {
        items.push({
          key: 'door_glass_bounds',
          label: isWithinSmallGlass
            ? `Размер стекла в лимите диапазона (${smallGlassBounds.label})`
            : `Размер стекла (${params.glass_width}×${params.glass_height}) превышает диапазон ${smallGlassBounds.label}!`,
          tab: 'Остекление',
          tabKey: 'glazing',
          ok: isWithinSmallGlass,
        })
      }
      if (isFireDoor && maxAllowedGlassPct !== null) {
        items.push({
          key: 'glass_pct_limit',
          label: isGlassPctValid
            ? `Остекление в пределах лимита (${glassPercentage.toFixed(1)}% ≤ ${maxAllowedGlassPct}%)`
            : `Превышение лимита остекления (${glassPercentage.toFixed(1)}% > ${maxAllowedGlassPct}%)`,
          tab: 'Остекление',
          tabKey: 'glazing',
          ok: isGlassPctValid,
        })
      }
    }



    // Для вент. решётки (обязательная высота от низа + размеры если нестандарт)

    if (Number(params.vent_grilles) > 0) {

      items.push({

        key: 'vent_pos_bottom',

        label: 'Высота решётки от низа полотна (мм)',

        tab: 'Фурнитура',

        tabKey: 'hardware',

        ok: Number(params.vent_pos_bottom_mm) > 0,

      })

      if (params.vent_grille_type === 'vent_nonstand') {

        items.push({

          key: 'vent_sizes',

          label: 'Размеры нестандартной вент. решётки',

          tab: 'Фурнитура',

          tabKey: 'hardware',

          ok: Number(params.vent_width_mm) > 0 && Number(params.vent_height_mm) > 0,

        })

      }

    }



    // Для своего замка

    if (params.lock === 'own_entry') {

      items.push({

        key: 'lock_custom_name',

        label: 'Название своего замка',

        tab: 'Фурнитура',

        tabKey: 'hardware',

        ok: Boolean((params.lock_custom_name || '').trim()),

      })

    }



    const missing = items.filter((it) => !it.ok)

    const filledCount = items.length - missing.length

    const pct = Math.round((filledCount / items.length) * 100)



    return { items, missing, filledCount, total: items.length, pct, isComplete: missing.length === 0 }

  }, [params, isDouble, hasGlazing])

  const requiredLabel = (key: string, label: string) => {
    const item = checklist.items.find((entry) => entry.key === key)
    if (!item) return label
    return <span className={`pp-required-indicator ${item.ok ? 'is-complete' : 'is-missing'}`}>{label}</span>
  }

  const requiredFieldClass = (key: string) => {
    const item = checklist.items.find((entry) => entry.key === key)
    return item ? `pp-required-field ${item.ok ? 'is-complete' : 'is-missing'}` : undefined
  }



  // Сохранение в общую БД

  const handleSaveCalculation = async () => {

    if (!schema?.can_calculate) {
      message.info('У вашей роли нет права сохранять расчёты.')
      return
    }

    if (!checklist.isComplete) {

      message.error(`Необходимо заполнить все обязательные поля (${checklist.filledCount} из ${checklist.total}) перед сохранением!`)

      return

    }

    setLoading(true)

    try {

      const { data } = await api.post('/api/calc/pp/save', {

        params,

        notes: `Расчет ПП: ${schema?.classes?.[params.pp_class]?.label || ''} ${params.width}x${params.height}`

      })

      if (data.ok) {

        message.success(`Расчет сохранён под №${data.calculation_id}! Цена: ${data.selling_price.toLocaleString()} ₽`)

      }

    } catch (e: any) {

      message.error(`Ошибка сохранения: ${e?.response?.data?.detail || e.message}`)

    } finally {

      setLoading(false)

    }

  }



  // Переход в редактор макетов Univer

  const openDocument = (docType: 'naryad' | 'kp') => {

    if (!checklist.isComplete) {

      message.error(`Необходимо заполнить все обязательные поля (${checklist.filledCount} из ${checklist.total}) перед открытием наряда!`)

      return

    }

    localStorage.setItem('calc_active_door_params', JSON.stringify(params))

    window.open(`/naryad?doc=${docType}`, '_blank')

  }



    // Открытие модалки добавления двери в заказ

  const handleOpenAddToOrder = async () => {

    if (!schema?.can_edit_orders || (!schema?.can_calculate && !queryItemId)) {
      message.info('Недостаточно прав для изменения этой позиции заказа.')
      return
    }

    if (!checklist.isComplete) {

      message.error(`Заполните все обязательные поля (${checklist.filledCount} из ${checklist.total}) перед добавлением в заказ!`)

      return

    }

    try {

      const { data } = await api.get('/api/orders')

      const orders = data.orders || []

      setOrderList(orders)

      if (!targetOrderId && orders.length > 0) {

        setTargetOrderId(orders[0].id)

      }

      setDoorCustomPrice(calcResult?.selling_price || 0)

      setIsAddToOrderOpen(true)

    } catch (e: any) {

      message.error(`Ошибка загрузки заказов: ${e?.message || e}`)

    }

  }



  // Подтверждение добавления в заказ

  const handleConfirmAddToOrder = async () => {

    if (!targetOrderId) {

      message.warning('Выберите заказ')

      return

    }

    setAddingToOrder(true)

    try {
      if (queryItemId) {
        // Режим обновления существующей позиции в заказе
        const { data } = await api.put(`/api/orders/${targetOrderId}/items/${queryItemId}`, {
          params,
          quantity: doorQuantity,
          unit_price: doorCustomPrice || calcResult?.selling_price,
          notes: doorItemNotes,
          client_marking: doorClientMarking,
        })
        if (data.ok) {
          message.success(`Позиция #${editingItem?.item_number || queryItemId} заказа #${targetOrderId} успешно обновлена и пересчитана!`)
          setIsAddToOrderOpen(false)
          navigate('/orders')
        }
      } else {
        // Режим добавления новой позиции
        const { data } = await api.post(`/api/orders/${targetOrderId}/items`, {
          params,
          quantity: doorQuantity,
          unit_price: doorCustomPrice,
          notes: doorItemNotes,
          client_marking: doorClientMarking,
        })
        if (data.ok) {
          message.success(`Дверь успешно добавлена в Заказ #${targetOrderId} (${doorQuantity} шт.)!`)
          setIsAddToOrderOpen(false)
          Modal.confirm({
            title: 'Позиция добавлена в заказ / КП',
            content: `Дверь успешно добавлена в Заказ #${targetOrderId} (${doorQuantity} шт.). Выберите следующее действие:`,
            okText: '📄 Перейти в заказ / КП',
            cancelText: '➕ Просчитать ещё позицию',
            okButtonProps: { type: 'primary' },
            onOk: () => {
              navigate('/orders')
            },
            onCancel: () => {
              handleResetForNewOrder()
            },
          })
        }
      }
    } catch (e: any) {

      message.error(`Ошибка добавления в заказ: ${e?.message || e}`)

    } finally {

      setAddingToOrder(false)

    }

  }



// Скачивание паспорта Word (.docx)

  const handleDownloadPasportDocx = async () => {

    if (!checklist.isComplete) {

      message.error(`Необходимо заполнить все обязательные поля (${checklist.filledCount} из ${checklist.total}) перед скачиванием паспорта!`)

      return

    }

    setLoading(true)

    try {

      const response = await api.post('/api/pasport/download', {

        params,

        factory_number: '0001',

      }, { responseType: 'blob' })

      const blob = new Blob([response.data], {

        type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',

      })

      const link = document.createElement('a')

      link.href = URL.createObjectURL(blob)

      link.download = `Паспорт_${calcResult?.designation || params.pp_class}_${params.width}x${params.height}.docx`

      link.click()

      URL.revokeObjectURL(link.href)

      message.success('Паспорт Word (.docx) успешно сформирован и скачан!')

    } catch (e: any) {

      message.error(`Ошибка паспорта: ${e?.message || e}`)

    } finally {

      setLoading(false)

    }

  }



  // Скачивание спецификации в Excel (.xlsx)

  const handleDownloadExcel = async () => {

    if (!checklist.isComplete) {

      message.error(`Необходимо заполнить все обязательные поля (${checklist.filledCount} из ${checklist.total}) перед экспортом спецификации!`)

      return

    }

    setLoading(true)

    try {

      const response = await api.post('/api/calc/pp/export-excel', { params }, { responseType: 'blob' })

      const blob = new Blob([response.data], {

        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',

      })

      const link = document.createElement('a')

      link.href = URL.createObjectURL(blob)

      link.download = `Спецификация_ПП_${params.width}x${params.height}.xlsx`

      link.click()

      URL.revokeObjectURL(link.href)

      message.success('Спецификация Excel успешно сформирована!')

    } catch (e: any) {

      message.error(`Ошибка выгрузки Excel: ${e?.message || e}`)

    } finally {

      setLoading(false)

    }

  }



  // Скачивание Наряд-заказа в Excel (.xlsx) с отрисованным эскизом изделия

  const handleDownloadNaryadExcel = async () => {

    if (!checklist.isComplete) {

      message.error(`Необходимо заполнить все обязательные поля (${checklist.filledCount} из ${checklist.total}) перед скачиванием наряда!`)

      return

    }

    if ((params.glazing_type && params.glazing_type !== 'none') || (params.glazing2_type && params.glazing2_type !== 'none')) setGlazingDialogOpen(true)
    else void confirmNaryadGlazingPosition({ current: {} })
  }

  const confirmNaryadGlazingPosition = async (settingsById: Record<string, GlassPositionSettings>) => {
    const naryadParams = { ...params, ...(settingsById.current || {}) }
    setGlazingDialogOpen(false)
    setLoading(true)

    try {

      const response = await api.post('/api/naryad/download', { params: naryadParams }, { responseType: 'blob' })

      const blob = new Blob([response.data], {

        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',

      })

      const link = document.createElement('a')

      link.href = URL.createObjectURL(blob)

      link.download = `Наряд_${calcResult?.designation || params.pp_class}_${params.width || 900}x${params.height || 2100}.xlsx`

      link.click()

      URL.revokeObjectURL(link.href)

      message.success('Наряд-заказ Excel с эскизом сформирован!')

    } catch (e: any) {

      message.error(`Ошибка скачивания наряда: ${e?.message || e}`)

    } finally {

      setLoading(false)

    }

  }



  // Скачивание КП в Excel (.xlsx)

  const handleDownloadKpExcel = async () => {

    if (!checklist.isComplete) {

      message.error(`Необходимо заполнить все обязательные поля (${checklist.filledCount} из ${checklist.total}) перед скачиванием КП!`)

      return

    }

    setLoading(true)

    try {

      const response = await api.post('/api/kp/download', { params }, { responseType: 'blob' })

      const blob = new Blob([response.data], {

        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',

      })

      const link = document.createElement('a')

      link.href = URL.createObjectURL(blob)

      link.download = `КП_${calcResult?.designation || params.pp_class}_${params.width || 900}x${params.height || 2100}.xlsx`

      link.click()

      URL.revokeObjectURL(link.href)

      message.success('КП Excel успешно сформировано!')

    } catch (e: any) {

      message.error(`Ошибка скачивания КП: ${e?.message || e}`)

    } finally {

      setLoading(false)

    }

  }



  // Сброс параметров: очищает ВСЕ обязательные поля, чтобы менеджер обязательно заполнил их (требование 4)

  const handleResetForNewOrder = () => {

    setParams({

      pp_class: params.pp_class || 'ei60',

      pp_variant: params.pp_variant || 'dpm01_deaf',

      door_type: params.door_type || 'dpm01',

      width: undefined as any,

      height: undefined as any,

      working_leaf_width: undefined as any,

      opening: null as any,

      opening_side: null as any,

      metal_thickness: null as any,

      paint_type: null as any,

      color_ral: '',

      custom_paint_price: 0,

      diff_colors: false,

      box_ral: '',

      box_area_m2: 0,

      with_nalichnik: false,

      nalichnik_zinc: false,

      has_nizhnik: false,

      nalichnik_width_zamkovaya: 0,

      nalichnik_width_verhniy: 0,

      nalichnik_width_petlevaya: 0,

      nalichnik_width_nizhniy: 0,

      threshold: null as any,

      lock: null as any,

      lock_custom_name: '',

      handle: null as any,

      handle_custom_name: '',

      cylinder: null as any,

      closer: 'none',

      extra_hinges: 0,

      vent_grilles: 0,

      vent_grille_type: 'standard',

      vent_width_mm: 300,

      vent_height_mm: 150,

      vent_pos_bottom_mm: 150,

      vent_anchor: 'center',

      bumper: 'none',

      framuga_type: 'none',

      framuga_width_mm: 900,

      framuga_height_mm: 300,

      framuga_glass_price: 0,

      glazing_type: 'none',

      glass_width: 300,

      glass_height: 500,

      glass_formula: '',

      base_items: {},

      extra_solutions: [],

    })

    setCalcResult(null)

    message.info('Форма сброшена. Заполните обязательные поля.')

  }



  // Опции выбора класса двери

  const classOptions = useMemo(() => {

    if (!schema?.classes) return []

    return Object.entries(schema.classes).map(([key, info]: [string, any]) => ({

      value: key,

      label: info.label,

    }))

  }, [schema])



  // Опции выбора варианта исполнения
  const variantOptions = useMemo(() => {
    if (!schema?.variants) return []
    const isFramuga = params.pp_class === 'framuga'
    return Object.entries(schema.variants)
      .filter(([_, info]: [string, any]) => {
        if (isFramuga) return info.for_class === 'framuga'
        return info.for_class !== 'framuga' && (params.pp_class !== 'dpm_eiws60' || info.has_glazing)
      })
      .map(([key, info]: [string, any]) => ({
        value: key,
        label: info.label,
      }))
  }, [schema, params.pp_class])



  if (loadingSchema) {

    return (

      <div style={{ height: '100%', display: 'flex', flexDirection: 'column', justifyContent: 'center', alignItems: 'center', background: '#f8fafc' }}>

        <Spin size="large" />

        <Typography.Text type="secondary" style={{ marginTop: 16 }}>

          Загрузка структуры и каталогов калькулятора ПП дверей...

        </Typography.Text>

      </div>

    )

  }



  if (schemaError || !schema) {

    return (

      <div style={{ height: '100%', display: 'flex', justifyContent: 'center', alignItems: 'center', background: '#f8fafc', padding: 24 }}>

        <Card style={{ maxWidth: 500, textAlign: 'center' }}>

          <Alert

            type="error"

            showIcon

            title="Ошибка загрузки схемы калькулятора"

            description={schemaError || 'Бэкенд не вернул конфигурацию параметров'}

            style={{ marginBottom: 20, textAlign: 'left' }}

          />

          <Space>

            <Button type="primary" icon={<ReloadOutlined />} onClick={loadSchema}>

              Повторить попытку

            </Button>

            <Button onClick={() => window.location.reload()}>

              Перезагрузить страницу

            </Button>

          </Space>

        </Card>

      </div>

    )

  }

  const documentMenuItems = [
    {
      key: 'kp_group',
      type: 'group' as const,
      label: 'Коммерческое предложение (КП)',
      children: [
        {
          key: 'kp_excel',
          icon: <FileExcelOutlined style={{ color: '#16a34a' }} />,
          label: 'Скачать КП (.xlsx)',
          onClick: handleDownloadKpExcel,
        },
        {
          key: 'kp_editor',
          icon: <FileTextOutlined style={{ color: '#16a34a' }} />,
          label: 'Редактор макета КП',
          onClick: () => openDocument('kp'),
        },
      ],
    },
    { type: 'divider' as const },
    {
      key: 'naryad_group',
      type: 'group' as const,
      label: 'Наряд-заказ в цех',
      children: [
        {
          key: 'naryad_excel',
          icon: <DownloadOutlined style={{ color: '#0284c7' }} />,
          label: 'Скачать наряд с эскизом (.xlsx)',
          onClick: handleDownloadNaryadExcel,
        },
        {
          key: 'naryad_editor',
          icon: <FileTextOutlined style={{ color: '#0284c7' }} />,
          label: 'Редактор макета наряда',
          onClick: () => openDocument('naryad'),
        },
      ],
    },
    { type: 'divider' as const },
    {
      key: 'other_docs',
      type: 'group' as const,
      label: 'Паспорта и спецификации',
      children: [
        {
          key: 'pasport_docx',
          icon: <BookOutlined style={{ color: '#2563eb' }} />,
          label: 'Паспорт качества (.docx)',
          onClick: handleDownloadPasportDocx,
        },
        {
          key: 'spec_excel',
          icon: <DownloadOutlined style={{ color: '#d97706' }} />,
          label: 'Спецификация изделия (.xlsx)',
          onClick: handleDownloadExcel,
        },
      ],
    },
  ]

  return (

    <div className="pp-calculator-page" style={{

      height: '100%',

      width: '100%',

      display: 'flex',

      flexDirection: 'column',

      background: '#f1f5f9',

      overflow: 'hidden',

      boxSizing: 'border-box'

    }}>

      {editingItem && (
        <Alert
          type="warning"
          showIcon
          style={{ margin: '8px 16px 0 16px', flexShrink: 0 }}
          message={
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <div>
                <span>✏️ <b>Режим корректировки и пересчёта позиции #{editingItem.item_number} заказа #{queryOrderId} ({editingOrder?.title || 'Заказ'})</b></span>
                <span style={{ marginLeft: 12, fontSize: 12, color: '#475569' }}>
                  {editingItem.door_description}
                </span>
              </div>
              <Space>
                <Button size="small" onClick={() => navigate('/orders')}>
                  Отмена
                </Button>
                <Button
                  size="small"
                  type="primary"
                  style={{ background: '#10b981', borderColor: '#10b981' }}
                  icon={<SaveOutlined />}
                  loading={addingToOrder}
                  disabled={!schema?.can_edit_orders || (!schema?.can_calculate && !queryItemId)}
                  onClick={handleConfirmAddToOrder}
                >
                  Сохранить изменения в заказе
                </Button>
              </Space>
            </div>
          }
        />
      )}




      {/* 1. КОМПАКТНАЯ ШАПКА КАЛЬКУЛЯТОРА */}

      <div className="pp-calculator-header" style={{

        background: '#ffffff',

        padding: '0 16px',

        height: 50,

        borderBottom: '1px solid #e2e8f0',

        display: 'flex',

        justifyContent: 'space-between',

        alignItems: 'center',

        flexShrink: 0,

        gap: 12,

      }}>

        {/* Левая часть: заголовок и основные селекторы */}

        <div style={{ display: 'flex', alignItems: 'center', gap: 10, overflow: 'hidden' }}>

          <div style={{ display: 'flex', alignItems: 'center', gap: 6, whiteSpace: 'nowrap' }}>

            <FireOutlined style={{ fontSize: 20, color: '#ef4444' }} />

            <Typography.Text strong style={{ fontSize: 15, color: '#0f172a' }}>

              Калькулятор ПП дверей

            </Typography.Text>

          </div>



          <Divider type="vertical" style={{ margin: '0 4px', height: 20 }} />



          {/* Класс двери */}
          <Select
            value={params.pp_class}
            onChange={(val) => {
              updateParam('pp_class', val)
              if (schema.classes[val]) {
                updateParam('door_type', schema.classes[val].door_type)
              }
              if (val === 'framuga') {
                updateParam('panels', 1)
                updateParam('lock', 'none')
                updateParam('handle', 'none')
                updateParam('closer', 'none')
                updateParam('cylinder', 'none')
                updateParam('threshold', 'none')
                updateParam('pp_variant', 'framuga_deaf')
                updateParam('height', 400)
                updateParam('width', 900)
                if (activeTab === 'hardware') {
                  setActiveTab('dimensions')
                }
              } else {
                if (val === 'dpm_eiws60' && !['single_glazed', 'double_glazed'].includes(params.pp_variant)) {
                  const panels = params.pp_variant === 'double' ? 2 : 1
                  updateParam('panels', panels)
                  updateParam('pp_variant', panels === 2 ? 'double_glazed' : 'single_glazed')
                }
                if (params.pp_variant && params.pp_variant.startsWith('framuga_')) {
                  updateParam('pp_variant', val === 'dpm_eiws60' ? 'single_glazed' : 'single')
                  updateParam('height', 2100)
                  updateParam('width', 900)
                }
              }
            }}
            style={{ width: 175 }}
            size="middle"
            options={classOptions}
          />

          {/* Вариант исполнения */}
          <Select
            value={params.pp_variant}
            onChange={(val) => {
              updateParam('pp_variant', val)
              const v = schema.variants[val]
              if (v) {
                updateParam('panels', v.panels)
                if (val === 'framuga_glazed') {
                  updateParam('glazing_type', 'pp_small_300x400')
                  updateParam('glass_width', Math.min(params.width - 150, 400))
                  updateParam('glass_height', Math.min(params.height - 150, 300))
                  updateParam('vent_grilles', 0)
                } else if (val === 'framuga_vent') {
                  updateParam('glazing_type', 'none')
                  updateParam('glazing2_type', 'none')
                  updateParam('glass_width', 0)
                  updateParam('glass_height', 0)
                  updateParam('vent_grilles', 1)
                  updateParam('vent_width_mm', Math.min(params.width - 150, 400))
                  updateParam('vent_height_mm', Math.min(params.height - 100, 200))
                } else if (!v.has_glazing) {
                  updateParam('glazing_type', 'none')
                  updateParam('glazing2_type', 'none')
                  updateParam('glass_width', 0)
                  updateParam('glass_height', 0)
                  if (val === 'framuga_deaf') {
                    updateParam('vent_grilles', 0)
                  }
                } else if (params.glazing_type === 'none') {
                  updateParam('glazing_type', 'ei60_24')
                  updateParam('glass_width', 300)
                  updateParam('glass_height', 500)
                }
              }
            }}
            style={{ width: 220 }}
            size="middle"
            options={variantOptions}
          />

        </div>



        {/* Правая часть: статус проверки заполненности и быстрые теги */}

        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>

          {checklist.isComplete ? (

            <Tag color="success" icon={<CheckCircleOutlined />} style={{ fontSize: 12, padding: '2px 8px' }}>

              Заполнено: 100%

            </Tag>

          ) : (

            <Tag color="warning" icon={<WarningOutlined />} style={{ fontSize: 12, padding: '2px 8px' }}>

              Не заполнено: {checklist.missing.length}

            </Tag>

          )}



          <Button

            size="small"

            icon={<ClearOutlined />}

            onClick={handleResetForNewOrder}

            title="Очистить для нового заказа"

          >

            Сброс

          </Button>



          <Tag color="blue" style={{ fontSize: 12, padding: '2px 8px', margin: 0 }}>

            {params.width && params.height ? `${params.width} × ${params.height} мм` : 'Габариты не заданы'}

          </Tag>

        </div>

      </div>



      {/* 2. ДВУХКОЛОНОЧНЫЙ РАБОЧИЙ ЭКРАН */}

      <div className="pp-calculator-workspace" style={{ flex: 1, minHeight: 0, display: 'flex', overflow: 'hidden' }}>



        {/* ЛЕВАЯ КОЛОНКА (50% ЭКРАНА): ВКЛАДКИ КОНФИГУРАТОРА */}

        <div className="pp-configurator-pane" style={{

          flex: '0 0 50%',

          width: '50%',

          maxWidth: '50%',

          display: 'flex',

          flexDirection: 'column',

          background: '#ffffff',

          borderRight: '1px solid #e2e8f0',

          overflow: 'hidden'

        }}>

          {!isFramuga ? (
            <Tabs
              activeKey={activeTab}
              onChange={setActiveTab}
              tabBarStyle={{
                padding: '0 16px',
                margin: 0,
                background: '#f8fafc',
                borderBottom: '1px solid #e2e8f0',
                fontWeight: 500,
              }}
              items={[
                { key: 'dimensions', label: '📐 Размеры и открывание' },
                { key: 'finishing', label: '🎨 Покрытие и наличники' },
                ...(hasGlazing ? [{ key: 'glazing', label: '🪟 Остекление' }] : []),
                { key: 'hardware', label: '🔐 Фурнитура и замки' },
                { key: 'base_items', label: '📋 База наряда' },
              ]}
            />
          ) : (
            <div
              style={{
                padding: '10px 18px',
                background: '#f8fafc',
                borderBottom: '1px solid #e2e8f0',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
              }}
            >
              <Space>
                <span style={{ fontWeight: 600, fontSize: 13, color: '#1e293b' }}>
                  📐 Параметры фрамуги (все настройки на одной странице)
                </span>
                <Tag color="blue">Одностраничный просчёт</Tag>
              </Space>
              <span style={{ fontSize: 12, color: '#64748b' }}>
                Исключены элементы дверей (короб, доборы, пороги, фурнитура)
              </span>
            </div>
          )}



          <div style={{ flex: 1, minHeight: 0, padding: '16px 20px', overflowY: 'auto' }}>

            <Form layout="vertical" size="middle">
              {isFramuga ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                  {/* 1. Габариты фрамуги */}
                  <Card size="small" title="Габариты фрамуги">
                    <Row gutter={12}>
                      <Col span={12}>
                        <Form.Item className={requiredFieldClass('size_h')} label={requiredLabel('size_h', 'Высота фрамуги, мм')} style={{ marginBottom: 6 }}>
                          <InputNumber
                            min={200}
                            max={1500}
                            step={10}
                            value={params.height}
                            onChange={(v) => updateParam('height', v || 400)}
                            style={{ width: '100%' }}
                          />
                        </Form.Item>
                      </Col>
                      <Col span={12}>
                        <Form.Item className={requiredFieldClass('size_w')} label={requiredLabel('size_w', 'Ширина фрамуги, мм')} style={{ marginBottom: 6 }}>
                          <InputNumber
                            min={300}
                            max={3000}
                            step={10}
                            value={params.width}
                            onChange={(v) => updateParam('width', v || 900)}
                            style={{ width: '100%' }}
                          />
                        </Form.Item>
                      </Col>
                    </Row>
                    <div style={{ fontSize: 12, color: '#64748b' }}>
                      Площадь фрамуги: <b>{(((params.width || 0) * (params.height || 0)) / 1000000).toFixed(2)} м²</b>
                    </div>
                  </Card>

                  {/* Параметры вентиляционной решётки (если вариант с вентрешеткой) */}
                  {params.pp_variant === 'framuga_vent' && (
                    <Card size="small" title="Параметры вентиляционной решётки">
                      <Row gutter={12}>
                        <Col span={12}>
                          <Form.Item label="Ширина решётки, мм" style={{ marginBottom: 6 }}>
                            <InputNumber
                              min={100}
                              max={Math.max((params.width || 900) - 80, 200)}
                              step={10}
                              value={params.vent_width_mm || 300}
                              onChange={(v) => updateParam('vent_width_mm', v !== null && v !== undefined ? v : 100)}
                              style={{ width: '100%' }}
                            />
                          </Form.Item>
                        </Col>
                        <Col span={12}>
                          <Form.Item label="Высота решётки, мм" style={{ marginBottom: 6 }}>
                            <InputNumber
                              min={100}
                              max={Math.max((params.height || 400) - 60, 150)}
                              step={10}
                              value={params.vent_height_mm || 150}
                              onChange={(v) => updateParam('vent_height_mm', v !== null && v !== undefined ? v : 100)}
                              style={{ width: '100%' }}
                            />
                          </Form.Item>
                        </Col>
                      </Row>
                      <div style={{ fontSize: 12, color: '#64748b' }}>
                        Площадь решётки: <b>{(((params.vent_width_mm || 300) * (params.vent_height_mm || 150)) / 1000000).toFixed(3)} м²</b>
                      </div>
                    </Card>
                  )}

                  {/* 2. Металл фрамуги (БЕЗ толщины короба!) */}
                  <Card size="small" title="Металл и утепление фрамуги">
                    <Row gutter={12} align="middle">
                      <Col span={12}>
                        <Form.Item className={requiredFieldClass('leaf_metal')} label={requiredLabel('leaf_metal', 'Толщина металла фрамуги')} style={{ marginBottom: 6 }}>
                          <Select
                            placeholder="Толщина металла"
                            value={params.leaf_metal_thickness || params.metal_thickness || 1.2}
                            onChange={(v) => {
                              updateParam('leaf_metal_thickness', v)
                              updateParam('metal_thickness', v)
                              updateParam('box_metal_thickness', v)
                            }}
                            options={(schema.metal_thickness_options || [1.0, 1.2, 1.4, 1.5]).map((t: number) => ({
                              value: t,
                              label: `${t} мм ${t === 1.2 ? '(база)' : t === 1.0 ? '(-500 ₽)' : '(+надбавка)'}`,
                            }))}
                            style={{ width: '100%' }}
                          />
                        </Form.Item>
                      </Col>
                      <Col span={12}>
                        <Form.Item label="Оцинкованная сталь" style={{ marginBottom: 6 }}>
                          <div style={{ display: 'flex', alignItems: 'center', height: 32, gap: 8 }}>
                            <Switch
                              checked={params.galvanized_steel}
                              onChange={(v) => updateParam('galvanized_steel', v)}
                            />
                            <span style={{ fontSize: 13 }}>Оцинковка фрамуги</span>
                          </div>
                        </Form.Item>
                      </Col>
                    </Row>
                    <div style={{ background: '#f8fafc', padding: '6px 12px', borderRadius: 6, fontSize: 12, color: '#475569' }}>
                      Наполнитель: <b>Минплита 125 кг/м³ (НГ ГОСТ)</b>
                    </div>
                  </Card>

                  {/* 3. Порошковая окраска и наличники */}
                  <Card size="small" title="Порошковая окраска и наличники">
                    <Row gutter={12}>
                      <Col span={8}>
                        <Form.Item className={requiredFieldClass('paint_type')} label={requiredLabel('paint_type', 'Тип покрытия')}>
                          <Select
                            value={params.paint_type}
                            onChange={(v) => updateParam('paint_type', v)}
                            options={(schema.paint_types || []).map((p: any) => ({ value: p.key, label: p.label }))}
                            style={{ width: '100%' }}
                          />
                        </Form.Item>
                      </Col>
                      <Col span={8}>
                        <Form.Item className={requiredFieldClass('color_ral')} label={requiredLabel('color_ral', 'Цвет RAL')}>
                          <Input
                            value={params.color_ral}
                            onChange={(e) => updateParam('color_ral', e.target.value)}
                            placeholder="7035, 9005, 8017"
                          />
                        </Form.Item>
                      </Col>
                      <Col span={8}>
                        <Form.Item label="Доплата за цвет (%)">
                          <InputNumber
                            min={0}
                            max={100}
                            step={0.5}
                            addonAfter="%"
                            value={params.paint_surcharge_pct}
                            onChange={(v) => updateParam('paint_surcharge_pct', v || 0)}
                            style={{ width: '100%' }}
                          />
                        </Form.Item>
                      </Col>
                    </Row>

                    {params.paint_type === 'ral_custom' && (
                      <div style={{ background: '#fff7ed', padding: '10px 14px', borderRadius: 6, border: '1px solid #fed7aa', marginBottom: 10 }}>
                        <Row gutter={12} align="middle">
                          <Col span={12}>
                            <Typography.Text className={requiredFieldClass('custom_paint_price')} strong style={{ color: '#c2410c' }}>
                              {requiredLabel('custom_paint_price', 'Цена нестандартной краски')}:
                            </Typography.Text>
                            <div style={{ fontSize: 11, color: '#9a3412' }}>Фиксированная сумма вместо процентной надбавки</div>
                          </Col>
                          <Col span={12}>
                            <InputNumber
                              className={requiredFieldClass('custom_paint_price')}
                              min={0}
                              step={100}
                              addonAfter="₽"
                              value={params.custom_paint_price}
                              onChange={(v) => updateParam('custom_paint_price', v || 0)}
                              style={{ width: '100%' }}
                            />
                          </Col>
                        </Row>
                      </div>
                    )}

                    <Divider style={{ margin: '10px 0' }} />

                    <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 8 }}>Наличники фрамуги</div>
                    <Row gutter={12} align="middle" style={{ marginBottom: 10 }}>
                      <Col span={8}>
                        <Space>
                          <Switch
                            checked={params.with_nalichnik}
                            onChange={(v) => updateParam('with_nalichnik', v)}
                          />
                          <Typography.Text strong>С наличником</Typography.Text>
                        </Space>
                      </Col>
                      <Col span={8}>
                        <Space>
                          <Switch
                            checked={params.has_nizhnik}
                            disabled={!params.with_nalichnik}
                            onChange={(v) => updateParam('has_nizhnik', v)}
                          />
                          <Typography.Text>Нижний наличник</Typography.Text>
                        </Space>
                      </Col>
                      <Col span={8}>
                        <Space>
                          <Switch
                            checked={params.nalichnik_zinc}
                            disabled={!params.with_nalichnik}
                            onChange={(v) => updateParam('nalichnik_zinc', v)}
                          />
                          <Typography.Text>Оцинкованный</Typography.Text>
                          <Tag color="cyan">+800 ₽</Tag>
                        </Space>
                      </Col>
                    </Row>

                    {params.with_nalichnik && (
                      <Row gutter={8}>
                        <Col span={6}>
                          <Form.Item label="Левая полка, мм" style={{ marginBottom: 0 }}>
                            <InputNumber
                              min={0}
                              max={100}
                              step={5}
                              value={params.nalichnik_width_zamkovaya}
                              onChange={(v) => updateParam('nalichnik_width_zamkovaya', Number(v || 0))}
                              style={{ width: '100%' }}
                            />
                          </Form.Item>
                        </Col>
                        <Col span={6}>
                          <Form.Item label="Верхняя, мм" style={{ marginBottom: 0 }}>
                            <InputNumber
                              min={0}
                              max={100}
                              step={5}
                              value={params.nalichnik_width_verhniy}
                              onChange={(v) => updateParam('nalichnik_width_verhniy', Number(v || 0))}
                              style={{ width: '100%' }}
                            />
                          </Form.Item>
                        </Col>
                        <Col span={6}>
                          <Form.Item label="Правая полка, мм" style={{ marginBottom: 0 }}>
                            <InputNumber
                              min={0}
                              max={100}
                              step={5}
                              value={params.nalichnik_width_petlevaya}
                              onChange={(v) => updateParam('nalichnik_width_petlevaya', Number(v || 0))}
                              style={{ width: '100%' }}
                            />
                          </Form.Item>
                        </Col>
                        <Col span={6}>
                          <Form.Item label="Нижняя, мм" style={{ marginBottom: 0 }}>
                            <InputNumber
                              min={0}
                              max={100}
                              step={5}
                              disabled={!params.has_nizhnik}
                              value={params.nalichnik_width_nizhniy}
                              onChange={(v) => updateParam('nalichnik_width_nizhniy', Number(v || 0))}
                              style={{ width: '100%' }}
                            />
                          </Form.Item>
                        </Col>
                      </Row>
                    )}
                  </Card>

                  {/* 4. Остекление фрамуги (если со стеклом) */}
                  {hasGlazing && (
                    <Card size="small" title="Остекление фрамуги">
                      <Row gutter={12}>
                        <Col span={12}>
                          <Form.Item className={requiredFieldClass('glass_type')} label={requiredLabel('glass_type', 'Предел огнестойкости / Стекло')}>
                            <Select
                              value={params.glazing_type}
                              onChange={(v) => handleFramugaGlazingTypeChange(v)}
                              options={[
                                { value: 'none', label: '❌ Без стекла (глухое)' },
                                ...(glazingOptionsForClass().map((g: any) => ({ value: g.key, label: g.label }))),
                              ]}
                              style={{ width: '100%' }}
                            />
                          </Form.Item>
                        </Col>
                        <Col span={6}>
                          <Form.Item className={requiredFieldClass('glass_sizes')} label={requiredLabel('glass_sizes', 'Ширина стекла, мм')}>
                            <InputNumber
                              min={150}
                              max={maxGlass1W}
                              step={10}
                              value={params.glass_width}
                              onChange={(v) => updateParam('glass_width', v !== null && v !== undefined ? v : 150)}
                              style={{ width: '100%' }}
                            />
                          </Form.Item>
                        </Col>
                        <Col span={6}>
                          <Form.Item className={requiredFieldClass('glass_sizes')} label={requiredLabel('glass_sizes', 'Высота стекла, мм')}>
                            <InputNumber
                              min={150}
                              max={maxGlass1H}
                              step={10}
                              value={params.glass_height}
                              onChange={(v) => updateParam('glass_height', v !== null && v !== undefined ? v : 150)}
                              style={{ width: '100%' }}
                            />
                          </Form.Item>
                        </Col>
                      </Row>

                      {/* Индикатор диапазона малого стекла фрамуги */}
                      {smallGlassBounds && (
                        <div style={{
                          marginTop: 2,
                          marginBottom: 8,
                          padding: '6px 12px',
                          borderRadius: 6,
                          fontSize: 12,
                          background: isWithinSmallGlass ? '#f0fdf4' : '#fef2f2',
                          border: `1px solid ${isWithinSmallGlass ? '#86efac' : '#fca5a5'}`,
                          color: isWithinSmallGlass ? '#166534' : '#991b1b',
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                        }}>
                          <div>
                            <div>
                              {isWithinSmallGlass ? '✓' : '⚠️'} <b>Малое стекло ({smallGlassBounds.priceDesc}):</b> размер {smallGlassBounds.label} — это <b>максимальный размер диапазона</b>.
                            </div>
                            <div style={{ fontSize: 11, marginTop: 2, color: isWithinSmallGlass ? '#15803d' : '#b91c1c' }}>
                              {isWithinSmallGlass
                                ? `Текущий размер ${params.glass_width}×${params.glass_height} мм входит в диапазон (мин. 150×150 мм). Фиксированная цена за штуку.`
                                : `Размер ${params.glass_width}×${params.glass_height} мм превышает лимит диапазона (${smallGlassBounds.label})! Выберите «ПП малое 600×400» или заказное остекление (за м²).`}
                            </div>
                          </div>
                          <Tag color={isWithinSmallGlass ? 'green' : 'error'} style={{ fontSize: 12, padding: '3px 8px' }}>
                            {isWithinSmallGlass ? 'В диапазоне (фикс. цена)' : 'Превышение диапазона'}
                          </Tag>
                        </div>
                      )}

                      {/* Индикатор отступов от краев фрамуги (правило: отступ ≥ 100 мм со всех сторон) */}
                      <div style={{
                        marginTop: 2,
                        marginBottom: 10,
                        padding: '6px 10px',
                        borderRadius: 6,
                        fontSize: 12,
                        background: isMargin1Valid ? '#f0fdf4' : '#fef2f2',
                        border: `1px solid ${isMargin1Valid ? '#bbf7d0' : '#fecaca'}`,
                        color: isMargin1Valid ? '#15803d' : '#b91c1c',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                      }}>
                        <span>
                          {isMargin1Valid ? '✓' : '⚠️'} Отступы стекла от края фрамуги: слева/справа <b>{sideMargin1} мм</b>, сверху/снизу <b>{topBottomMargin1} мм</b>
                        </span>
                        <span style={{ fontWeight: 600 }}>
                          {isMargin1Valid ? 'Норма (отступ ≥ 100 мм)' : 'Ошибка: отступ менее 100 мм!'}
                        </span>
                      </div>

                      {params.glazing_type !== 'none' && (
                        <Row gutter={12} style={{ marginTop: 6 }}>
                          <Col span={12}>
                            <Form.Item label="Тип рамки">
                              <Select
                                value={params.frame}
                                onChange={(v) => updateParam('frame', v)}
                                options={frameOptions(schema.frames || [])}
                                style={{ width: '100%' }}
                              />
                            </Form.Item>
                            <Checkbox
                              checked={!!params.has_extra_frame}
                              onChange={(e) => {
                                const checked = e.target.checked
                                updateParam('has_extra_frame', checked)
                                if (checked && (!params.extra_frame || params.extra_frame === 'none')) {
                                  updateParam('extra_frame', params.frame || 'volume_no_zinc')
                                }
                              }}
                              style={{ marginBottom: 6 }}
                            >
                              Доп. рамка
                            </Checkbox>
                            {params.has_extra_frame && (
                              <Select
                                value={params.extra_frame || params.frame}
                                onChange={(v) => updateParam('extra_frame', v)}
                                options={frameOptions(schema.frames || [], true, false)}
                                style={{ width: '100%', marginBottom: 6 }}
                              />
                            )}
                          </Col>
                          <Col span={12}>
                            <Form.Item label="Позиционирование">
                              <Select
                                value={params.frame_position}
                                onChange={(v) => updateParam('frame_position', v)}
                                options={(schema.frame_positions || []).map((fp: any) => ({ value: fp.key, label: fp.label }))}
                                style={{ width: '100%' }}
                              />
                            </Form.Item>
                          </Col>
                        </Row>
                      )}
                    </Card>
                  )}

                  {/* 5. База наряда фрамуги (ИСКЛЮЧЕНЫ 7 ПУНКТОВ, КОТОРЫХ НЕТ ВО ФРАМУГЕ) */}
                  <Card size="small" title="База наряда фрамуги">
                    <div style={{ fontSize: 13, color: '#64748b', marginBottom: 10 }}>
                      Базовая комплектация фрамуги. Элементы полотна и коробки (усиление под доводчик, утепление коробки, заглушки, ответная планка, контур коробки, ригели, заклёпки) исключены.
                    </div>
                    <Row gutter={[12, 12]}>
                      {(schema.base_items || [])
                        .filter((item: any) => !FRAMUGA_EXCLUDED_BASE_KEYS.has(item.key))
                        .map((item: any) => {
                          const isChecked = params.base_items?.[item.key] ?? true
                          return (
                            <Col span={12} key={item.key}>
                              <div style={{
                                background: isChecked ? '#f0fdf4' : '#f8fafc',
                                border: `1px solid ${isChecked ? '#86efac' : '#e2e8f0'}`,
                                padding: '8px 12px',
                                borderRadius: 6,
                              }}>
                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                                  <Typography.Text strong={isChecked} delete={!isChecked} style={{ fontSize: 13 }}>
                                    {item.label}
                                  </Typography.Text>
                                  <Switch
                                    size="small"
                                    checked={isChecked}
                                    onChange={(checked) => {
                                      const newBase = { ...(params.base_items || {}), [item.key]: checked }
                                      updateParam('base_items', newBase)
                                    }}
                                  />
                                </div>
                                {isChecked && item.field && (
                                  <div style={{ marginTop: 6, display: 'flex', alignItems: 'center', gap: 8 }}>
                                    <span style={{ fontSize: 12, color: '#64748b' }}>{item.field_label}:</span>
                                    <Input
                                      size="small"
                                      style={{ width: 110 }}
                                      value={params[item.field] ?? item.default}
                                      onChange={(e) => updateParam(item.field, e.target.value)}
                                    />
                                  </div>
                                )}
                              </div>
                            </Col>
                          )
                        })}
                    </Row>
                  </Card>

                  {/* Кнопка добавления в заказ прямо на одной странице */}
                  <div style={{
                    display: 'flex',
                    justifyContent: 'flex-end',
                    paddingTop: 14,
                    borderTop: '1px solid #e2e8f0',
                  }}>
                    <Button
                      type="primary"
                      size="middle"
                      icon={<ShoppingOutlined />}
                      onClick={handleOpenAddToOrder}
                      disabled={!checklist.isComplete}
                      style={{
                        borderRadius: 6,
                        fontWeight: 600,
                        background: checklist.isComplete ? '#10b981' : undefined,
                        borderColor: checklist.isComplete ? '#10b981' : undefined,
                      }}
                    >
                      {queryItemId ? '💾 Сохранить изменения в заказе' : (queryOrderId ? `➕ Сохранить в Заказ #${queryOrderId}` : '➕ Добавить фрамугу в заказ')}
                    </Button>
                  </div>
                </div>
              ) : (
                <>
                  {/* ВКЛАДКА 1: РАЗМЕРЫ И КОНСТРУКЦИЯ */}

              {activeTab === 'dimensions' && (

                <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>

                  <Card size="small" title={isFramuga ? "Габариты фрамуги" : "Габариты коробки (проема)"}>
                    <Row gutter={12}>
                      <Col span={isDouble ? 8 : 12}>
                        <Form.Item className={requiredFieldClass('size_h')} label={requiredLabel('size_h', isFramuga ? 'Высота фрамуги, мм' : 'Высота двери, мм')} style={{ marginBottom: 6 }}>
                          <InputNumber
                            min={isFramuga ? 200 : 1200}
                            max={isFramuga ? 1500 : 2400}
                            step={10}
                            value={params.height}
                            onChange={(v) => updateParam('height', v || (isFramuga ? 400 : 2100))}
                            style={{ width: '100%' }}
                          />
                        </Form.Item>
                      </Col>
                      <Col span={isDouble ? 8 : 12}>
                        <Form.Item className={requiredFieldClass('size_w')} label={requiredLabel('size_w', isFramuga ? 'Ширина фрамуги, мм' : 'Ширина двери, мм')} style={{ marginBottom: 6 }}>
                          <InputNumber
                            min={isFramuga ? 300 : 600}
                            max={isFramuga ? 3000 : 2500}
                            step={10}
                            value={params.width}
                            onChange={(v) => updateParam('width', v || 900)}
                            style={{ width: '100%' }}
                          />
                        </Form.Item>
                      </Col>
                      {!isFramuga && isDouble && (
                        <Col span={8}>
                          <Form.Item className={requiredFieldClass('work_leaf')} label={requiredLabel('work_leaf', 'Рабочая створка, мм')} style={{ marginBottom: 6 }}>
                            <InputNumber
                              min={300}
                              max={Math.max((params.width || 1200) - 200, 300)}
                              step={10}
                              value={params.working_leaf_width}
                              onChange={(v) => updateParam('working_leaf_width', v || 900)}
                              style={{ width: '100%' }}
                            />
                          </Form.Item>
                        </Col>
                      )}
                    </Row>
                    <div style={{ fontSize: 12, color: '#64748b' }}>
                      Площадь {isFramuga ? 'фрамуги' : 'полотна'}: <b>{(((params.width || 0) * (params.height || 0)) / 1000000).toFixed(2)} м²</b>
                    </div>
                  </Card>

                  {isFramuga && params.pp_variant === 'framuga_vent' && (
                    <Card size="small" title="Параметры вентиляционной решётки">
                      <Row gutter={12}>
                        <Col span={12}>
                          <Form.Item label="Ширина решётки, мм" style={{ marginBottom: 6 }}>
                            <InputNumber
                              min={100}
                              max={Math.max((params.width || 900) - 80, 200)}
                              step={10}
                              value={params.vent_width_mm || 300}
                              onChange={(v) => updateParam('vent_width_mm', v !== null && v !== undefined ? v : 100)}
                              style={{ width: '100%' }}
                            />
                          </Form.Item>
                        </Col>
                        <Col span={12}>
                          <Form.Item label="Высота решётки, мм" style={{ marginBottom: 6 }}>
                            <InputNumber
                              min={100}
                              max={Math.max((params.height || 400) - 60, 150)}
                              step={10}
                              value={params.vent_height_mm || 150}
                              onChange={(v) => updateParam('vent_height_mm', v !== null && v !== undefined ? v : 100)}
                              style={{ width: '100%' }}
                            />
                          </Form.Item>
                        </Col>
                      </Row>
                      <div style={{ fontSize: 12, color: '#64748b' }}>
                        Площадь решётки: <b>{(((params.vent_width_mm || 300) * (params.vent_height_mm || 150)) / 1000000).toFixed(3)} м²</b>
                      </div>
                    </Card>
                  )}

                  {!isFramuga && (
                    <Card className="pp-opening-threshold-card" size="small" title="Тип открывания, позиционирование и порог">
                      <Row gutter={12}>
                        <Col span={8}>
                          <Form.Item className={requiredFieldClass('opening')} label={requiredLabel('opening', 'Тип открывания')} style={{ marginBottom: 6 }}>
                            <Segmented
                              value={params.opening}
                              onChange={(v) => updateParam('opening', v)}
                              options={[
                                { label: 'Наружное (0 ₽)', value: 'outer' },
                                { label: 'Внутреннее (+доплата)', value: 'inner' },
                              ]}
                            />
                          </Form.Item>
                        </Col>
                        <Col span={8}>
                          <Form.Item className={requiredFieldClass('opening_side')} label={requiredLabel('opening_side', 'Позиционирование')} style={{ marginBottom: 6 }}>
                            <Segmented
                              value={params.opening_side}
                              onChange={(v) => updateParam('opening_side', v)}
                              options={[
                                { label: 'Правое', value: 'right' },
                                { label: 'Левое', value: 'left' },
                              ]}
                            />
                          </Form.Item>
                        </Col>
                        <Col span={8}>
                          <Form.Item className={requiredFieldClass('threshold')} label={requiredLabel('threshold', 'Тип порога')} style={{ marginBottom: 6 }}>
                            <Select
                              size="small"
                              placeholder="Выберите порог"
                              value={params.threshold}
                              onChange={(v) => updateParam('threshold', v)}
                              options={filterOptionsByDoorType(isDouble ? (schema.thresholds_2p || schema.thresholds || []) : (schema.thresholds_1p || schema.thresholds || [])).map((t: any) => ({ value: t.key, label: t.label }))}
                              style={{ width: '100%' }}
                            />
                          </Form.Item>
                        </Col>
                      </Row>

                      <Row gutter={12} style={{ marginTop: 6 }}>
                        <Col span={12}>
                          <Form.Item label="Дополнительные петли" style={{ marginBottom: 0 }}>
                            <InputNumber
                              min={0}
                              max={6}
                              value={params.extra_hinges}
                              onChange={(v) => updateParam('extra_hinges', v || 0)}
                              addonAfter="шт"
                              style={{ width: '100%' }}
                            />
                          </Form.Item>
                        </Col>
                        <Col span={12}>
                          <Form.Item label="Толщина полотна" style={{ marginBottom: 0 }}>
                            <Select
                              value={params.leaf_depth}
                              onChange={(v) => updateParam('leaf_depth', v)}
                              disabled={params.with_nalichnik || isDouble}
                              options={[
                                { value: 63, label: '63 мм (стандарт)' },
                                { value: 53, label: '53 мм (без наличника)' },
                              ]}
                              style={{ width: '100%' }}
                            />
                          </Form.Item>
                        </Col>
                      </Row>
                    </Card>
                  )}



                  <Card className="pp-metal-insulation-card" size="small" title="Металл и утепление">

                    <Row gutter={12} align="middle">

                      <Col span={6}>

                        <Form.Item className={requiredFieldClass('box_metal')} label={requiredLabel('box_metal', 'Толщина короба')} style={{ marginBottom: 6 }}>

                          <Select

                            placeholder="Короб"

                            value={params.box_metal_thickness}

                            onChange={(v) => {

                              updateParam('box_metal_thickness', v)

                              if (!params.metal_thickness) updateParam('metal_thickness', v)

                            }}

                            options={(schema.metal_thickness_options || [1.0, 1.2, 1.4, 1.5]).map((t: number) => ({

                              value: t,

                              label: `${t} мм ${t === 1.2 ? '(база)' : t === 1.0 ? '(-500 ₽)' : '(+надбавка)'}`,

                            }))}

                            style={{ width: '100%' }}

                          />

                        </Form.Item>

                      </Col>

                      <Col span={6}>

                        <Form.Item className={requiredFieldClass('leaf_metal')} label={requiredLabel('leaf_metal', 'Толщина полотна')} style={{ marginBottom: 6 }}>

                          <Select

                            placeholder="Полотно"

                            value={params.leaf_metal_thickness}

                            onChange={(v) => {

                              updateParam('leaf_metal_thickness', v)

                              updateParam('metal_thickness', v)

                            }}

                            options={(schema.metal_thickness_options || [1.0, 1.2, 1.4, 1.5]).map((t: number) => ({

                              value: t,

                              label: `${t} мм ${t === 1.2 ? '(база)' : t === 1.0 ? '(-500 ₽)' : '(+надбавка)'}`,

                            }))}

                            style={{ width: '100%' }}

                          />

                        </Form.Item>

                      </Col>

                      <Col span={12}>

                        <Form.Item label="Оцинкованная сталь" style={{ marginBottom: 6 }}>

                          <div style={{ display: 'flex', alignItems: 'center', height: 32, gap: 8 }}>

                            <Switch

                              checked={params.galvanized_steel}

                              onChange={(v) => updateParam('galvanized_steel', v)}

                            />

                            <span style={{ fontSize: 13 }}>Оцинковка полотна и короба</span>

                          </div>

                        </Form.Item>

                      </Col>

                    </Row>

                    <div style={{ background: '#f8fafc', padding: '6px 12px', borderRadius: 6, fontSize: 12, color: '#475569' }}>

                      Наполнитель: <b>{params.door_type === 'tech_single' ? 'Без наполнителя' : params.door_type === 'tech_insulated' ? 'Минплита 125 кг/м³ (НГ ГОСТ)' : 'Минплита 125 кг/м³ (НГ ГОСТ)'}</b>

                    </div>

                  </Card>

                  {!isFramuga && (
                    <Card size="small" title="Фрамуга над дверью">
                      <Row gutter={12}>
                        <Col span={8}>
                          <Form.Item label="Тип фрамуги">
                            <Select
                              value={params.framuga_type}
                              onChange={(v) => updateParam('framuga_type', v)}
                              options={filterOptionsByDoorType(schema.framugas || []).map((fr: any) => ({ value: fr.key, label: fr.label }))}
                              style={{ width: '100%' }}
                            />
                          </Form.Item>
                        </Col>
                        {params.framuga_type !== 'none' && params.framuga_type !== 'deaf_up_to_06' && (
                          <>
                            <Col span={8}>
                              <Form.Item label="Ширина фрамуги (мм)">
                                <InputNumber
                                  min={0}
                                  max={3000}
                                  step={10}
                                  value={params.framuga_width_mm}
                                  onChange={(v) => updateParam('framuga_width_mm', v || 0)}
                                  style={{ width: '100%' }}
                                />
                              </Form.Item>
                            </Col>
                            <Col span={8}>
                              <Form.Item label="Высота фрамуги (мм)">
                                <InputNumber
                                  min={0}
                                  max={1500}
                                  step={10}
                                  value={params.framuga_height_mm}
                                  onChange={(v) => updateParam('framuga_height_mm', v || 0)}
                                  style={{ width: '100%' }}
                                />
                              </Form.Item>
                            </Col>
                          </>
                        )}
                      </Row>
                      {params.framuga_type !== 'none' && params.framuga_type !== 'deaf_up_to_06' && (
                        <div style={{ fontSize: 12, color: '#475569' }}>
                          Площадь фрамуги: <b>{(((params.framuga_width_mm || 0) / 1000) * ((params.framuga_height_mm || 0) / 1000)).toFixed(3)} м²</b>
                        </div>
                      )}
                      {params.framuga_type === 'with_glass' && (
                        <Row gutter={12} style={{ marginTop: 8 }}>
                          <Col span={14}>
                            <Form.Item
                              label="Стекло фрамуги (ставка из прайса)"
                              tooltip="Ставка за м² из прайс-листа НГ-ГРУПП: у противопожарных дверей — пожарный стеклопакет, у технических — технический"
                              style={{ marginBottom: 6 }}
                            >
                              <Select
                                value={framugaGlassKey}
                                onChange={(v) => {
                                  const opt = framugaGlassOptions.find((o: any) => o.key === v)
                                  if (opt) updateParam('framuga_glass_price', opt.price)
                                }}
                                options={framugaGlassOptions.map((o: any) => ({
                                  value: o.key,
                                  label: o.key === '__custom__' ? o.label : (o.label + ' — ' + o.price + ' ₽/м²'),
                                }))}
                                style={{ width: '100%' }}
                              />
                            </Form.Item>
                          </Col>
                          <Col span={10}>
                            <Form.Item label="Цена стекла фрамуги, ₽/м²" tooltip="Ставка выбранного стекла из прайса — при необходимости измените вручную" style={{ marginBottom: 6 }}>
                              <InputNumber
                                min={0}
                                step={100}
                                value={params.framuga_glass_price ?? 0}
                                onChange={(v) => updateParam('framuga_glass_price', v || 0)}
                                style={{ width: '100%' }}
                              />
                            </Form.Item>
                          </Col>
                        </Row>
                      )}
                    </Card>
                  )}

                  {/* Кнопка перехода к следующему шагу */}
                  <div style={{
                    display: 'flex',
                    justifyContent: 'flex-end',
                    paddingTop: 12,
                    borderTop: '1px solid #e2e8f0',
                  }}>
                    <Button
                      type="primary"
                      size="middle"
                      icon={<ArrowRightOutlined />}
                      onClick={() => setActiveTab('finishing')}
                      style={{ borderRadius: 6, fontWeight: 500 }}
                    >
                      Далее: Покрытие и наличники →
                    </Button>
                  </div>

                </div>

              )}



              {/* ВКЛАДКА 2: ПОКРЫТИЕ И НАЛИЧНИКИ */}

              {activeTab === 'finishing' && (

                <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>

                  <Card size="small" title="Порошковая окраска">

                    <Row gutter={12}>

                      <Col span={8}>

                        <Form.Item className={requiredFieldClass('paint_type')} label={requiredLabel('paint_type', 'Тип покрытия')}>

                          <Select

                            value={params.paint_type}

                            onChange={(v) => updateParam('paint_type', v)}

                            options={(schema.paint_types || []).map((p: any) => ({ value: p.key, label: p.label }))}

                            style={{ width: '100%' }}

                          />

                        </Form.Item>

                      </Col>

                      <Col span={8}>

                        <Form.Item className={requiredFieldClass('color_ral')} label={requiredLabel('color_ral', 'Цвет RAL')}>

                          <Input

                            value={params.color_ral}

                            onChange={(e) => updateParam('color_ral', e.target.value)}

                            placeholder="7035, 9005, 8017"

                          />

                        </Form.Item>

                      </Col>

                      <Col span={8}>

                        <Form.Item label="Доплата за цвет (%)">

                          <InputNumber

                            min={0}

                            max={100}

                            step={0.5}

                            addonAfter="%"

                            value={params.paint_surcharge_pct}

                            onChange={(v) => updateParam('paint_surcharge_pct', v || 0)}

                            style={{ width: '100%' }}

                          />

                        </Form.Item>

                      </Col>

                    </Row>



                    {/* Поле ввода цены при нестандартном цвете краске (ТРЕБОВАНИЕ 3) */}

                    {params.paint_type === 'ral_custom' && (

                      <div style={{ background: '#fff7ed', padding: '10px 14px', borderRadius: 6, border: '1px solid #fed7aa', marginBottom: 10 }}>

                        <Row gutter={12} align="middle">

                          <Col span={12}>

                            <Typography.Text className={requiredFieldClass('custom_paint_price')} strong style={{ color: '#c2410c' }}>

                              {requiredLabel('custom_paint_price', 'Цена нестандартной краски')}:

                            </Typography.Text>

                            <div style={{ fontSize: 11, color: '#9a3412' }}>

                              Фиксированная сумма вместо процентной надбавки

                            </div>

                          </Col>

                          <Col span={12}>

                            <InputNumber
                              className={requiredFieldClass('custom_paint_price')}

                              min={0}

                              step={100}

                              addonAfter="₽"

                              value={params.custom_paint_price}

                              onChange={(v) => updateParam('custom_paint_price', v || 0)}

                              style={{ width: '100%' }}

                            />

                          </Col>

                        </Row>

                      </div>

                    )}



                    {!isFramuga && (
                      <div style={{ background: '#f8fafc', padding: 10, borderRadius: 6, border: '1px solid #e2e8f0' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: params.diff_colors ? 10 : 0 }}>
                          <Switch
                            checked={params.diff_colors}
                            onChange={(v) => updateParam('diff_colors', v)}
                          />
                          <Typography.Text strong>Короб и полотно разных цветов</Typography.Text>
                          <Tag color="blue">+2 500 / 3 500 ₽</Tag>
                        </div>

                        {params.diff_colors && (
                          <Row gutter={10} style={{ marginTop: 8 }}>
                            <Col span={8}>
                              <Form.Item className={requiredFieldClass('box_ral')} label={requiredLabel('box_ral', 'RAL короба')} style={{ marginBottom: 0 }}>
                                <Input
                                  value={params.box_ral}
                                  onChange={(e) => updateParam('box_ral', e.target.value)}
                                  placeholder="напр. 7035"
                                />
                              </Form.Item>
                            </Col>
                            <Col span={8}>
                              <Form.Item className={requiredFieldClass('box_area')} label={requiredLabel('box_area', 'Площадь короба (м²)')} style={{ marginBottom: 0 }}>
                                <InputNumber
                                  min={0}
                                  step={0.05}
                                  value={params.box_area_m2}
                                  onChange={(v) => updateParam('box_area_m2', v || 0)}
                                  style={{ width: '100%' }}
                                />
                              </Form.Item>
                            </Col>
                            <Col span={8}>
                              <Form.Item label="RAL полотна" style={{ marginBottom: 0 }}>
                                <Input
                                  value={params.leaf_ral}
                                  onChange={(e) => updateParam('leaf_ral', e.target.value)}
                                  placeholder="напр. 9005"
                                />
                              </Form.Item>
                            </Col>
                          </Row>
                        )}
                      </div>
                    )}

                  </Card>



                  {/* НАЛИЧНИКИ КОРОБКИ (ТРЕБОВАНИЕ 4: нижний выключен по умолчанию + оцинкованный) */}

                  <Card size="small" title="Наличники коробки">

                    <Row gutter={12} align="middle" style={{ marginBottom: 10 }}>

                      <Col span={8}>

                        <Space>

                          <Switch

                            checked={params.with_nalichnik}

                            onChange={(v) => updateParam('with_nalichnik', v)}

                          />

                          <Typography.Text strong>С наличником</Typography.Text>

                        </Space>

                      </Col>



                      {/* Нижний наличник выключен по умолчанию */}

                      <Col span={8}>

                        <Space>

                          <Switch

                            checked={params.has_nizhnik}

                            disabled={!params.with_nalichnik}

                            onChange={(v) => updateParam('has_nizhnik', v)}

                          />

                          <Typography.Text>Нижний (у порога)</Typography.Text>

                        </Space>

                      </Col>



                      {/* Оцинкованный наличник с ценой */}

                      <Col span={8}>

                        <Space>

                          <Switch

                            checked={params.nalichnik_zinc}

                            disabled={!params.with_nalichnik}

                            onChange={(v) => updateParam('nalichnik_zinc', v)}

                          />

                          <Typography.Text>Оцинкованный</Typography.Text>

                          <Tag color="cyan">+{isDouble ? 1200 : 800} ₽</Tag>

                        </Space>

                      </Col>

                    </Row>



                    {params.with_nalichnik && (

                      <>

                        <Row gutter={8}>

                          <Col span={6}>

                            <Form.Item label="Замковая, мм" style={{ marginBottom: 0 }}>

                              <InputNumber

                                min={0}

                                max={params.opening === 'inner' ? 40 : 100}

                                step={5}

                                value={params.nalichnik_width_zamkovaya}

                                onChange={(v) => updateParam('nalichnik_width_zamkovaya', Math.min(Number(v || 0), params.opening === 'inner' ? 40 : 100))}

                                style={{ width: '100%' }}

                              />

                            </Form.Item>

                          </Col>

                          <Col span={6}>

                            <Form.Item label="Верхний, мм" style={{ marginBottom: 0 }}>

                              <InputNumber

                                min={0}

                                max={params.opening === 'inner' ? 40 : 100}

                                step={5}

                                value={params.nalichnik_width_verhniy}

                                onChange={(v) => updateParam('nalichnik_width_verhniy', Math.min(Number(v || 0), params.opening === 'inner' ? 40 : 100))}

                                style={{ width: '100%' }}

                              />

                            </Form.Item>

                          </Col>

                          <Col span={6}>

                            <Form.Item label="Петлевая, мм" style={{ marginBottom: 0 }}>

                              <InputNumber

                                min={0}

                                max={params.opening === 'inner' ? 40 : 100}

                                step={5}

                                value={params.nalichnik_width_petlevaya}

                                onChange={(v) => updateParam('nalichnik_width_petlevaya', Math.min(Number(v || 0), params.opening === 'inner' ? 40 : 100))}

                                style={{ width: '100%' }}

                              />

                            </Form.Item>

                          </Col>

                          <Col span={6}>

                            <Form.Item label="Нижний, мм" style={{ marginBottom: 0 }}>

                              <InputNumber

                                min={0}

                                max={params.opening === 'inner' ? 40 : 100}

                                step={5}

                                disabled={!params.has_nizhnik}

                                value={params.nalichnik_width_nizhniy}

                                onChange={(v) => updateParam('nalichnik_width_nizhniy', Math.min(Number(v || 0), params.opening === 'inner' ? 40 : 100))}

                                style={{ width: '100%' }}

                              />

                            </Form.Item>

                          </Col>

                        </Row>

                        {params.opening === 'inner' && (

                          <div style={{ marginTop: 6, fontSize: 11, color: '#d97706', fontWeight: 500 }}>

                            ⚠️ При внутреннем открывании ширина наличника строго ограничена: максимум 40 мм!

                          </div>

                        )}

                      </>

                    )}

                  </Card>



                  <Card size="small" title="Доборная планка и нержавеющий порог">

                    <Row gutter={12}>

                      <Col span={12}>

                        <Form.Item label="Ширина добора, мм">

                          <InputNumber

                            min={0}

                            max={500}

                            step={10}

                            value={params.dobor_mm}

                            onChange={(v) => updateParam('dobor_mm', v || 0)}

                            addonAfter="мм"

                            style={{ width: '100%' }}

                          />

                        </Form.Item>

                      </Col>

                      <Col span={12}>

                        <Form.Item label="Нержавеющий порог">

                          <div style={{ display: 'flex', alignItems: 'center', height: 32, gap: 6 }}>

                            <Switch

                              checked={params.stainless_threshold}

                              onChange={(v) => updateParam('stainless_threshold', v)}

                            />

                            <Tag color="geekblue">+1 000 ₽</Tag>

                          </div>

                        </Form.Item>

                      </Col>

                    </Row>

                  </Card>

                  {/* Навигационные кнопки внизу вкладки */}
                  <div style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    paddingTop: 12,
                    borderTop: '1px solid #e2e8f0',
                  }}>
                    <Button
                      size="middle"
                      icon={<ArrowLeftOutlined />}
                      onClick={() => setActiveTab('dimensions')}
                      style={{ borderRadius: 6 }}
                    >
                      ← Назад: Размеры
                    </Button>
                    <Button
                      type="primary"
                      size="middle"
                      icon={<ArrowRightOutlined />}
                      onClick={() => setActiveTab(hasGlazing ? 'glazing' : 'hardware')}
                      style={{ borderRadius: 6, fontWeight: 500 }}
                    >
                      Далее: {hasGlazing ? 'Остекление' : 'Фурнитура и замки'} →
                    </Button>
                  </div>

                </div>

              )}



              {/* ВКЛАДКА 3: ОСТЕКЛЕНИЕ (вкладка скрывается для глухих дверей) */}

              {hasGlazing && activeTab === 'glazing' && (

                <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>

                  <Card size="small" title="Остекление основного полотна">

                      <Row gutter={12}>

                        <Col span={12}>

                          <Form.Item className={requiredFieldClass('glass_type')} label={requiredLabel('glass_type', 'Предел огнестойкости / Стекло')}>

                            <Select

                              value={params.glazing_type}

                              onChange={(v) => updateParam('glazing_type', v)}

                              options={[

                                { value: 'none', label: '❌ Без стекла (глухое)' },

                                ...(glazingOptionsForClass().map((g: any) => ({ value: g.key, label: g.label }))),

                              ]}

                              style={{ width: '100%' }}

                            />

                          </Form.Item>

                        </Col>

                        <Col span={6}>

                          <Form.Item className={requiredFieldClass('glass_sizes')} label={requiredLabel('glass_sizes', 'Ширина в свету, мм')}>

                            <InputNumber

                              min={150}

                              max={maxGlass1W}

                              step={10}

                              value={params.glass_width}

                              onChange={(v) => updateParam('glass_width', v !== null && v !== undefined ? v : 150)}

                              style={{ width: '100%' }}

                            />

                          </Form.Item>

                        </Col>

                        <Col span={6}>

                          <Form.Item className={requiredFieldClass('glass_sizes')} label={requiredLabel('glass_sizes', 'Высота в свету, мм')}>

                            <InputNumber

                              min={150}

                              max={maxGlass1H}

                              step={10}

                              value={params.glass_height}

                              onChange={(v) => updateParam('glass_height', v !== null && v !== undefined ? v : 150)}

                              style={{ width: '100%' }}

                            />

                          </Form.Item>

                        </Col>

                      </Row>

                      {/* Индикатор отступов от краев полотна */}
                      <div style={{
                        marginTop: 2,
                        marginBottom: 8,
                        padding: '6px 10px',
                        borderRadius: 6,
                        fontSize: 12,
                        background: isMargin1Valid ? '#f0fdf4' : '#fef2f2',
                        border: `1px solid ${isMargin1Valid ? '#bbf7d0' : '#fecaca'}`,
                        color: isMargin1Valid ? '#15803d' : '#b91c1c',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                      }}>
                        <span>
                          {isMargin1Valid ? '✓' : '⚠️'} Отступы стекла от края створки: слева/справа <b>{sideMargin1} мм</b>, сверху/снизу <b>{topBottomMargin1} мм</b>
                        </span>
                        <span style={{ fontWeight: 600 }}>
                          {isMargin1Valid ? 'Размещается в полотне' : 'Ошибка: не помещается в полотно!'}
                        </span>
                      </div>

                      {/* Индикатор диапазона малого стекла */}
                      {smallGlassBounds && (
                        <div style={{
                          marginTop: 2,
                          marginBottom: 8,
                          padding: '6px 12px',
                          borderRadius: 6,
                          fontSize: 12,
                          background: isWithinSmallGlass ? '#f0fdf4' : '#fef2f2',
                          border: `1px solid ${isWithinSmallGlass ? '#86efac' : '#fca5a5'}`,
                          color: isWithinSmallGlass ? '#166534' : '#991b1b',
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                        }}>
                          <div>
                            <div>
                              {isWithinSmallGlass ? '✓' : '⚠️'} <b>Малое стекло ({smallGlassBounds.priceDesc}):</b> размер {smallGlassBounds.label} — это <b>максимальный размер диапазона</b>.
                            </div>
                            <div style={{ fontSize: 11, marginTop: 2, color: isWithinSmallGlass ? '#15803d' : '#b91c1c' }}>
                              {isWithinSmallGlass
                                ? `Текущий размер ${params.glass_width}×${params.glass_height} мм входит в диапазон (мин. 150×150 мм). Цена фиксированная за штуку.`
                                : `Размер ${params.glass_width}×${params.glass_height} мм превышает лимит диапазона (${smallGlassBounds.label})! Выберите «ПП малое 600×400» или заказное остекление (за м²).`}
                            </div>
                          </div>
                          <Tag color={isWithinSmallGlass ? 'green' : 'error'} style={{ fontSize: 12, padding: '3px 8px' }}>
                            {isWithinSmallGlass ? 'В диапазоне (фикс. цена)' : 'Превышение диапазона'}
                          </Tag>
                        </div>
                      )}

                      {/* Доля остекления и лимит выбранной конструкции. */}
                      {isFireDoor && (
                        <div style={{
                          marginTop: 4,
                          marginBottom: 10,
                          padding: '8px 12px',
                          borderRadius: 6,
                          fontSize: 12,
                          background: isGlassPctValid ? '#f0fdf4' : '#fef2f2',
                          border: `1px solid ${isGlassPctValid ? '#86efac' : '#fca5a5'}`,
                          color: isGlassPctValid ? '#166534' : '#991b1b',
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                        }}>
                          <div>
                            <div>
                              {isGlassPctValid ? '✓' : '⚠️'} Площадь остекления: <b>{totalGlassAreaM2.toFixed(3)} м²</b> (<b>{glassPercentage.toFixed(1)}%</b> от площади двери <b>{doorAreaM2.toFixed(2)} м²</b>)
                            </div>
                            <div style={{ fontSize: 11, marginTop: 2 }}>
                              {maxAllowedGlassPct === null
                                ? 'Лимит EIWS-60 не задан в прайсе. Сверьте допустимое остекление с сертификатом изделия.'
                                : `Лимит остекления: ${maxAllowedGlassPct}% площади двери.`}
                            </div>
                          </div>
                          <Tag color={isGlassPctValid ? 'green' : 'error'} style={{ fontSize: 12, padding: '4px 8px' }}>
                            {maxAllowedGlassPct === null ? 'Лимит не задан' : isGlassPctValid ? `Лимит ≤ ${maxAllowedGlassPct}%` : `Превышение (${glassPercentage.toFixed(1)}%)`}
                          </Tag>
                        </div>
                      )}



                      {params.glazing_type !== 'none' && (

                        <>

                          <Row gutter={12} style={{ marginTop: 6 }}>

                            <Col span={8}>

                              <Form.Item label="Тип рамки">

                                <Select

                                  value={params.frame}

                                  onChange={(v) => updateParam('frame', v)}

                                  options={frameOptions(schema.frames || [])}

                                  style={{ width: '100%' }}

                                />

                              </Form.Item>

                              <Checkbox
                                checked={!!params.has_extra_frame}
                                onChange={(e) => {
                                  const checked = e.target.checked
                                  updateParam('has_extra_frame', checked)
                                  if (checked && (!params.extra_frame || params.extra_frame === 'none')) {
                                    updateParam('extra_frame', params.frame || 'volume_no_zinc')
                                  }
                                }}
                                style={{ marginBottom: 6 }}
                              >
                                Доп. рамка
                              </Checkbox>
                              {params.has_extra_frame && (
                                <Select
                                  value={params.extra_frame || params.frame}
                                  onChange={(v) => updateParam('extra_frame', v)}
                                  options={frameOptions(schema.frames || [], true, false)}
                                  style={{ width: '100%', marginBottom: 6 }}
                                />
                              )}

                            </Col>

                            <Col span={8}>

                              <Form.Item label="Позиционирование">

                                <Select

                                  value={params.frame_position}

                                  onChange={(v) => updateParam('frame_position', v)}

                                  options={(schema.frame_positions || []).map((fp: any) => ({ value: fp.key, label: fp.label }))}

                                  style={{ width: '100%' }}

                                />

                              </Form.Item>

                            </Col>

                          </Row>



                          {calcResult?.glass_order_info && (

                            <div style={{ background: '#e0f2fe', padding: '8px 12px', borderRadius: 6, fontSize: 13, color: '#0369a1', marginTop: 4 }}>

                              📦 <b>Размеры для заказа стекла (+30 мм):</b> {calcResult.glass_order_info.order_w} × {calcResult.glass_order_info.order_h} мм · Площадь: <b>{calcResult.glass_order_info.order_area_m2} м²</b>

                            </div>

                          )}

                        </>

                      )}

                    </Card>



                  {/* Вторая створка для 2-польных */}

                  {isDouble && hasGlazing && (

                    <Card size="small" title="Остекление второй створки">

                      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>

                        <Switch

                          checked={params._g2_same ?? true}

                          onChange={(checked) => {

                            updateParam('_g2_same', checked)

                            if (checked) {

                              updateParam('glazing2_type', params.glazing_type)

                              updateParam('glass2_width', params.glass_width)

                              updateParam('glass2_height', params.glass_height)

                            }

                          }}

                        />

                        <Typography.Text strong>Одинаковое со створкой 1</Typography.Text>

                      </div>



                      {!params._g2_same && (
                        <>
                          <Row gutter={12}>

                          <Col span={12}>

                            <Form.Item label="Стекло 2-й створки">

                              <Select

                                value={params.glazing2_type}

                                onChange={(v) => updateParam('glazing2_type', v)}

                                options={[

                                  { value: 'none', label: '❌ Без стекла' },

                                  ...(glazingOptionsForClass().map((g: any) => ({ value: g.key, label: g.label }))),

                                ]}

                                style={{ width: '100%' }}

                              />

                            </Form.Item>

                          </Col>

                          <Col span={6}>

                            <Form.Item label="Ширина (мм)">

                              <InputNumber

                                min={150}

                                max={maxGlass2W}

                                value={params.glass2_width}

                                onChange={(v) => updateParam('glass2_width', v !== null && v !== undefined ? v : 150)}

                                style={{ width: '100%' }}

                              />

                            </Form.Item>

                          </Col>

                          <Col span={6}>

                            <Form.Item label="Высота (мм)">

                              <InputNumber

                                min={150}

                                max={maxGlass1H}

                                value={params.glass2_height}

                                onChange={(v) => updateParam('glass2_height', v !== null && v !== undefined ? v : 150)}

                                style={{ width: '100%' }}

                              />

                            </Form.Item>

                          </Col>

                        </Row>

                        {params.glazing2_type !== 'none' && (
                          <Row gutter={12} style={{ marginTop: 4, marginBottom: 6 }}>
                            <Col span={12}>
                              <Form.Item label="Тип рамки (ств. 2)" style={{ marginBottom: 6 }}>
                                <Select
                                  value={params.frame2 || params.frame}
                                  onChange={(v) => updateParam('frame2', v)}
                                  options={frameOptions(schema.frames || [])}
                                  style={{ width: '100%' }}
                                />
                              </Form.Item>
                              <Checkbox
                                checked={!!params.has_extra_frame2}
                                onChange={(e) => {
                                  const checked = e.target.checked
                                  updateParam('has_extra_frame2', checked)
                                  if (checked && (!params.extra_frame2 || params.extra_frame2 === 'none')) {
                                    updateParam('extra_frame2', params.frame2 || params.frame || 'round_no_zinc')
                                  }
                                }}
                              >
                                Доп. рамка (ств. 2)
                              </Checkbox>
                              {params.has_extra_frame2 && (
                                <Select
                                  value={params.extra_frame2 || params.frame2 || params.frame}
                                  onChange={(v) => updateParam('extra_frame2', v)}
                                  options={frameOptions(schema.frames || [], true, false)}
                                  style={{ width: '100%', marginTop: 4 }}
                                />
                              )}
                            </Col>
                          </Row>
                        )}

                        <div style={{
                          marginTop: 2,
                          marginBottom: 6,
                          padding: '6px 10px',
                          borderRadius: 6,
                          fontSize: 12,
                          background: (sideMargin2 >= 100) ? '#f0fdf4' : '#fef2f2',
                          border: `1px solid ${(sideMargin2 >= 100) ? '#bbf7d0' : '#fecaca'}`,
                          color: (sideMargin2 >= 100) ? '#15803d' : '#b91c1c',
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between'
                        }}>
                          <span>
                            {(sideMargin2 >= 100) ? '✓' : '⚠️'} Отступы 2-й створки: боковые <b>{sideMargin2} мм</b>, верх/низ <b>{topBottomMargin1} мм</b>
                          </span>
                          <span style={{ fontWeight: 600 }}>
                            {(sideMargin2 >= 100) ? 'Норма (отступ ≥ 100 мм)' : 'Ошибка: отступ менее 100 мм!'}
                          </span>
                        </div>
                      </>
                    )}

                    </Card>

                  )}




                  {/* Навигационные кнопки внизу вкладки */}
                  <div style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    paddingTop: 12,
                    borderTop: '1px solid #e2e8f0',
                  }}>
                    <Button
                      size="middle"
                      icon={<ArrowLeftOutlined />}
                      onClick={() => setActiveTab('finishing')}
                      style={{ borderRadius: 6 }}
                    >
                      ← Назад: Покрытие
                    </Button>
                    <Button
                      type="primary"
                      size="middle"
                      icon={<ArrowRightOutlined />}
                      onClick={() => setActiveTab('hardware')}
                      style={{ borderRadius: 6, fontWeight: 500 }}
                    >
                      Далее: Фурнитура и замки →
                    </Button>
                  </div>

                </div>

              )}



              {/* ВКЛАДКА 4: ФУРНИТУРА И ЗАМКИ (ТРЕБОВАНИЕ 2: нестандартная вент решётка с размерами и привязкой) */}

              {activeTab === 'hardware' && (

                <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>

                  <Card size="small" title="Основной замок и цилиндр">

                    <Row gutter={12}>

                      <Col span={14}>

                        <Form.Item className={requiredFieldClass('lock')} label={requiredLabel('lock', 'Замок')}>

                          <Select

                            value={params.lock}

                            onChange={(v) => updateParam('lock', v)}

                            options={filterOptionsByDoorType(schema.locks).map((l: any) => ({ value: l.key, label: l.label }))}

                            style={{ width: '100%' }}

                          />

                        </Form.Item>

                        {params.lock === 'own_entry' && (

                          <Row gutter={8} style={{ marginTop: 6 }}>

                            <Col span={14}>

                              <div className={requiredFieldClass('lock_custom_name')} style={{ marginBottom: 6 }}>
                                {requiredLabel('lock_custom_name', 'Название своего замка')}
                              </div>
                              <Input
                                className={requiredFieldClass('lock_custom_name')}
                                value={params.lock_custom_name}

                                onChange={(e) => updateParam('lock_custom_name', e.target.value)}

                                placeholder="Название своего замка"

                              />

                            </Col>

                            <Col span={10}>

                              <InputNumber

                                min={0}

                                step={100}

                                addonAfter="₽"

                                value={params.lock_custom_price}

                                onChange={(v) => updateParam('lock_custom_price', v || 0)}

                                style={{ width: '100%' }}

                              />

                            </Col>

                          </Row>

                        )}

                      </Col>

                      <Col span={10}>

                        <Form.Item className={requiredFieldClass('cylinder')} label={requiredLabel('cylinder', 'Цилиндр')}>

                          <Select

                            value={params.cylinder}

                            onChange={(v) => updateParam('cylinder', v)}

                            options={filterOptionsByDoorType(schema.cylinders).map((c: any) => ({ value: c.key, label: c.label }))}

                            style={{ width: '100%' }}

                          />

                        </Form.Item>

                      </Col>

                    </Row>

                  </Card>



                  <Card size="small" title="Ручки и доводчик">

                    <Row gutter={12}>

                      <Col span={12}>

                        <Form.Item className={requiredFieldClass('handle')} label={requiredLabel('handle', 'Нажимной гарнитур (ручки)')}>

                          <Select

                            value={params.handle}

                            onChange={(v) => updateParam('handle', v)}

                            options={filterOptionsByDoorType(schema.handles).map((h: any) => ({ value: h.key, label: h.label }))}

                            style={{ width: '100%' }}

                          />

                        </Form.Item>

                        {params.handle === 'own_entry' && (

                          <Row gutter={8} style={{ marginTop: 6 }}>

                            <Col span={14}>

                              <Input

                                value={params.handle_custom_name}

                                onChange={(e) => updateParam('handle_custom_name', e.target.value)}

                                placeholder="Модель ручки"

                              />

                            </Col>

                            <Col span={10}>

                              <InputNumber

                                min={0}

                                addonAfter="₽"

                                value={params.handle_custom_price}

                                onChange={(v) => updateParam('handle_custom_price', v || 0)}

                                style={{ width: '100%' }}

                              />

                            </Col>

                          </Row>

                        )}

                      </Col>

                      <Col span={12}>

                        <Form.Item label={isDouble ? 'Доводчик (основная створка)' : 'Доводчик'}>

                          <Select

                            value={params.closer}

                            onChange={(v) => {
                              updateParam('closer', v)
                              if (v === 'own_entry') {
                                updateParam('closer_custom_price', 0)
                              } else if (v && v !== 'none') {
                                const found = (schema?.closers || []).find((c: any) => c.key === v)
                                if (found && found.price) {
                                  updateParam('closer_custom_price', found.price)
                                }
                              } else {
                                updateParam('closer_custom_price', null)
                              }
                            }}

                            options={filterOptionsByDoorType(schema.closers).map((c: any) => ({ value: c.key, label: c.label }))}

                            style={{ width: '100%' }}

                          />

                        </Form.Item>

                        {params.closer && params.closer !== 'none' && (

                          <Row gutter={8} style={{ marginTop: 6 }}>

                            <Col span={14}>

                              <Input

                                value={params.closer_custom_name}

                                onChange={(e) => updateParam('closer_custom_name', e.target.value)}

                                placeholder={params.closer === 'own_entry' ? 'Название своего доводчика *' : 'Модель (Notedo, Geze)'}

                              />

                            </Col>

                            <Col span={10}>

                              <InputNumber

                                min={0}

                                step={100}

                                addonAfter="₽"

                                value={params.closer_custom_price}

                                onChange={(v) => updateParam('closer_custom_price', v || 0)}

                                style={{ width: '100%' }}

                              />

                            </Col>

                          </Row>

                        )}

                        {isDouble && (
                          <div style={{ marginTop: 10 }}>
                            <Checkbox
                              checked={!!params.closer_on_both}
                              onChange={(e) => {
                                const checked = e.target.checked
                                updateParam('closer_on_both', checked)
                                if (checked && (!params.closer2 || params.closer2 === 'none') && params.closer && params.closer !== 'none') {
                                  updateParam('closer2', params.closer)
                                  updateParam('closer2_custom_name', params.closer_custom_name || '')
                                  updateParam('closer2_custom_price', params.closer_custom_price ?? null)
                                }
                              }}
                            >
                              Доводчик на вторую (притворную) створку
                            </Checkbox>
                            {params.closer_on_both && (
                              <div style={{ marginTop: 6 }}>
                                <Select
                                  value={params.closer2 || 'none'}
                                  onChange={(v) => {
                                    updateParam('closer2', v)
                                    if (v === 'own_entry') {
                                      updateParam('closer2_custom_price', 0)
                                    } else if (v && v !== 'none') {
                                      const found = (schema?.closers || []).find((c: any) => c.key === v)
                                      if (found && found.price) {
                                        updateParam('closer2_custom_price', found.price)
                                      }
                                    } else {
                                      updateParam('closer2_custom_price', null)
                                    }
                                  }}
                                  options={filterOptionsByDoorType(schema.closers).map((c: any) => ({ value: c.key, label: c.label }))}
                                  style={{ width: '100%' }}
                                />
                                {params.closer2 && params.closer2 !== 'none' && (
                                  <Row gutter={8} style={{ marginTop: 6 }}>
                                    <Col span={14}>
                                      <Input
                                        value={params.closer2_custom_name}
                                        onChange={(e) => updateParam('closer2_custom_name', e.target.value)}
                                        placeholder={params.closer2 === 'own_entry' ? 'Название своего доводчика *' : 'Модель (Notedo, Geze)'}
                                      />
                                    </Col>
                                    <Col span={10}>
                                      <InputNumber
                                        min={0}
                                        step={100}
                                        addonAfter="₽"
                                        value={params.closer2_custom_price}
                                        onChange={(v) => updateParam('closer2_custom_price', v || 0)}
                                        style={{ width: '100%' }}
                                      />
                                    </Col>
                                  </Row>
                                )}
                              </div>
                            )}
                          </div>
                        )}

                      </Col>

                    </Row>

                  </Card>



                  {/* ВЕНТ. РЕШЁТКА И ОТБОЙНИК */}

                  <Card size="small" title="Вент. решётки и отбойники">

                    <Row gutter={12}>

                      <Col span={6}>

                        <Form.Item label="Вент. решётки">

                          <InputNumber

                            min={0}

                            max={5}

                            addonAfter="шт"

                            value={params.vent_grilles}

                            onChange={(v) => updateParam('vent_grilles', v || 0)}

                            style={{ width: '100%' }}

                          />

                        </Form.Item>

                      </Col>

                      <Col span={10}>

                        <Form.Item label="Тип решётки">

                          <Select

                            value={params.vent_grille_type}

                            onChange={(v) => updateParam('vent_grille_type', v)}

                            disabled={!params.vent_grilles}

                            options={[

                              { label: 'Стандарт (2 000 ₽)', value: 'standard' },

                              { label: 'Нестандарт (8 100 ₽/м²)', value: 'vent_nonstand' },

                            ]}

                            style={{ width: '100%' }}

                          />

                        </Form.Item>

                      </Col>

                      <Col span={8}>

                        <Form.Item label="Отбойная пластина">

                          <Select

                            value={params.bumper}

                            onChange={(v) => updateParam('bumper', v)}

                            options={filterOptionsByDoorType(schema.bumpers || []).map((b: any) => ({ value: b.key, label: b.label }))}

                            style={{ width: '100%' }}

                          />

                        </Form.Item>

                      </Col>

                    </Row>



                    {/* Размеры и привязка для вент. решётки */}

                    {params.vent_grilles > 0 && (

                      <div style={{ background: '#f8fafc', padding: '10px 12px', borderRadius: 6, border: '1px solid #e2e8f0', marginTop: 4 }}>

                        <Typography.Text strong style={{ fontSize: 12, display: 'block', marginBottom: 8, color: '#334155' }}>

                          📐 Размеры и привязка вентиляционной решётки:

                        </Typography.Text>

                        <Row gutter={10}>

                          <Col span={6}>

                            <Form.Item className={requiredFieldClass('vent_sizes')} label={requiredLabel('vent_sizes', 'Ширина, мм')} style={{ marginBottom: 0 }}>

                              <InputNumber

                                min={100}

                                max={1000}

                                step={10}

                                value={params.vent_width_mm}

                                onChange={(v) => updateParam('vent_width_mm', v || 300)}

                                style={{ width: '100%' }}

                              />

                            </Form.Item>

                          </Col>

                          <Col span={6}>

                            <Form.Item className={requiredFieldClass('vent_sizes')} label={requiredLabel('vent_sizes', 'Высота, мм')} style={{ marginBottom: 0 }}>

                              <InputNumber

                                min={100}

                                max={800}

                                step={10}

                                value={params.vent_height_mm}

                                onChange={(v) => updateParam('vent_height_mm', v || 150)}

                                style={{ width: '100%' }}

                              />

                            </Form.Item>

                          </Col>

                          <Col span={6}>

                            <Form.Item className={requiredFieldClass('vent_pos_bottom')} label={requiredLabel('vent_pos_bottom', 'От низа (пола), мм')} style={{ marginBottom: 0 }}>

                              <InputNumber

                                min={50}

                                max={1500}

                                step={10}

                                value={params.vent_pos_bottom_mm}

                                onChange={(v) => updateParam('vent_pos_bottom_mm', v || 150)}

                                style={{ width: '100%' }}

                              />

                            </Form.Item>

                          </Col>

                          <Col span={6}>

                            <Form.Item label="Привязка по ширине" style={{ marginBottom: 0 }}>

                              <Select

                                value={params.vent_anchor || 'center'}

                                onChange={(v) => updateParam('vent_anchor', v)}

                                options={[

                                  { label: 'По центру', value: 'center' },

                                  { label: 'Со стороны замка', value: 'lock_side' },

                                  { label: 'Со стороны петель', value: 'hinge_side' },

                                ]}

                                style={{ width: '100%' }}

                              />

                            </Form.Item>

                          </Col>

                        </Row>

                      </div>

                    )}

                  </Card>

                  {/* ДОПОЛНИТЕЛЬНЫЕ РЕШЕНИЯ (МНОЖЕСТВЕННЫЙ ВЫБОР) */}
                  <Card
                    size="small"
                    title={
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                        <Space>
                          <span style={{ fontSize: 14, fontWeight: 600 }}>⚡ Дополнительные решения (из прайса)</span>
                          <Tag color="blue">Множественный выбор</Tag>
                        </Space>
                        {((params.extra_solutions || []).length + (params.custom_extras || []).length) > 0 && (
                          <Tag color="cyan" style={{ fontWeight: 600 }}>
                            Выбрано: {(params.extra_solutions || []).length + (params.custom_extras || []).length}
                          </Tag>
                        )}
                      </div>
                    }
                    style={{ border: '1px solid #bfdbfe', background: '#f8fafc' }}
                  >
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                      <Row gutter={[10, 10]}>
                        {(filterOptionsByDoorType(schema?.extra_solutions) || []).map((sol: any) => {
                          const isSelected = (params.extra_solutions || []).includes(sol.key)
                          const solPrice = isDouble ? sol.price_2p : sol.price_1p
                          const solQty = (isDouble && isSelected && (params.extra_solutions_qty || {})[sol.key] === 2) ? 2 : 1
                          const displayPrice = solPrice * solQty
                          return (
                            <Col span={12} key={sol.key}>
                              <div
                                onClick={() => {
                                  const current = params.extra_solutions || []
                                  const next = isSelected
                                    ? current.filter((k: string) => k !== sol.key)
                                    : [...current, sol.key]
                                  updateParam('extra_solutions', next)
                                }}
                                style={{
                                  display: 'flex',
                                  alignItems: 'center',
                                  justifyContent: 'space-between',
                                  gap: 6,
                                  padding: '8px 12px',
                                  borderRadius: 6,
                                  border: isSelected ? '1.5px solid #2563eb' : '1px solid #e2e8f0',
                                  background: isSelected ? '#eff6ff' : '#ffffff',
                                  cursor: 'pointer',
                                  transition: 'all 0.15s ease',
                                  userSelect: 'none',
                                }}
                              >
                                <Space>
                                  <input
                                    type="checkbox"
                                    checked={isSelected}
                                    onChange={() => {}}
                                    style={{ cursor: 'pointer', accentColor: '#2563eb' }}
                                  />
                                  <span style={{ fontSize: 13, fontWeight: isSelected ? 600 : 400, color: isSelected ? '#1e40af' : '#1e293b' }}>
                                    {sol.name}
                                  </span>
                                </Space>
                                <Space size={6} onClick={(e) => e.stopPropagation()}>
                                  {isDouble && isSelected && (
                                    <Segmented
                                      size="small"
                                      value={solQty}
                                      options={[
                                        { label: '1', value: 1 },
                                        { label: '2', value: 2 },
                                      ]}
                                      onChange={(val) => {
                                        updateParam('extra_solutions_qty', {
                                          ...(params.extra_solutions_qty || {}),
                                          [sol.key]: val,
                                        })
                                      }}
                                    />
                                  )}
                                  {displayPrice === 0 ? (
                                    <Tag color="default" style={{ margin: 0 }}>В базе (0 ₽)</Tag>
                                  ) : (
                                    <Tag color={isSelected ? 'blue' : 'geekblue'} style={{ margin: 0, fontWeight: 500 }}>
                                      +{displayPrice.toLocaleString('ru-RU')} ₽
                                    </Tag>
                                  )}
                                </Space>
                              </div>
                            </Col>
                          )
                        })}
                      </Row>

                      <Divider style={{ margin: '8px 0 4px' }} />
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                        <span style={{ fontSize: 13, fontWeight: 600, color: '#334155' }}>
                          ✏️ Свои дополнительные решения (вписать вручную)
                        </span>
                        <Button
                          size="small"
                          type="dashed"
                          onClick={() => {
                            const list = [...(params.custom_extras || [])]
                            list.push({ name: '', price: 0, qty: 1 })
                            updateParam('custom_extras', list)
                          }}
                        >
                          + Добавить своё решение
                        </Button>
                      </div>
                      {(params.custom_extras || []).length > 0 && (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                          {(params.custom_extras || []).map((ce: any, idx: number) => (
                            <Row key={idx} gutter={8} align="middle">
                              <Col span={12}>
                                <Input
                                  size="small"
                                  value={ce.name}
                                  placeholder="Название (напр. Ограничитель открывания)"
                                  onChange={(e) => {
                                    const list = [...(params.custom_extras || [])]
                                    list[idx] = { ...list[idx], name: e.target.value }
                                    updateParam('custom_extras', list)
                                  }}
                                />
                              </Col>
                              <Col span={6}>
                                <InputNumber
                                  size="small"
                                  min={0}
                                  step={100}
                                  addonAfter="₽"
                                  value={ce.price}
                                  onChange={(v) => {
                                    const list = [...(params.custom_extras || [])]
                                    list[idx] = { ...list[idx], price: v || 0 }
                                    updateParam('custom_extras', list)
                                  }}
                                  style={{ width: '100%' }}
                                />
                              </Col>
                              <Col span={4}>
                                <InputNumber
                                  size="small"
                                  min={1}
                                  max={99}
                                  addonBefore="×"
                                  value={ce.qty || 1}
                                  onChange={(v) => {
                                    const list = [...(params.custom_extras || [])]
                                    list[idx] = { ...list[idx], qty: v || 1 }
                                    updateParam('custom_extras', list)
                                  }}
                                  style={{ width: '100%' }}
                                />
                              </Col>
                              <Col span={2} style={{ textAlign: 'right' }}>
                                <Button
                                  size="small"
                                  danger
                                  type="text"
                                  onClick={() => {
                                    const list = [...(params.custom_extras || [])]
                                    list.splice(idx, 1)
                                    updateParam('custom_extras', list)
                                  }}
                                >
                                  ✕
                                </Button>
                              </Col>
                            </Row>
                          ))}
                        </div>
                      )}
                    </div>
                  </Card>

                  {/* Навигационные кнопки внизу вкладки */}
                  <div style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    paddingTop: 12,
                    borderTop: '1px solid #e2e8f0',
                  }}>
                    <Button
                      size="middle"
                      icon={<ArrowLeftOutlined />}
                      onClick={() => setActiveTab(hasGlazing ? 'glazing' : 'finishing')}
                      style={{ borderRadius: 6 }}
                    >
                      ← Назад: {hasGlazing ? 'Остекление' : 'Покрытие'}
                    </Button>
                    <Button
                      type="primary"
                      size="middle"
                      icon={<ArrowRightOutlined />}
                      onClick={() => setActiveTab('base_items')}
                      style={{ borderRadius: 6, fontWeight: 500 }}
                    >
                      Далее: Базовая комплектация наряда →
                    </Button>
                  </div>

                </div>

              )}



              {/* ВКЛАДКА 5: БАЗОВАЯ КОМПЛЕКТАЦИЯ НАРЯДА */}

              {activeTab === 'base_items' && (

                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>

                  <div style={{ fontSize: 13, color: '#64748b' }}>

                    Базовая комплектация полотна и коробки. Снятые пункты отмечаются в наряде как «НЕ входит».

                  </div>

                  <Row gutter={[12, 12]}>

                    {(schema.base_items || []).map((item: any) => {

                      const isChecked = params.base_items?.[item.key] ?? true

                      return (

                        <Col span={12} key={item.key}>

                          <div style={{

                            background: isChecked ? '#f0fdf4' : '#f8fafc',

                            border: `1px solid ${isChecked ? '#86efac' : '#e2e8f0'}`,

                            padding: '8px 12px',

                            borderRadius: 6,

                          }}>

                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>

                              <Typography.Text strong={isChecked} delete={!isChecked} style={{ fontSize: 13 }}>

                                {item.label}

                              </Typography.Text>

                              <Switch

                                size="small"

                                checked={isChecked}

                                onChange={(checked) => {

                                  const newBase = { ...(params.base_items || {}), [item.key]: checked }

                                  updateParam('base_items', newBase)

                                }}

                              />

                            </div>

                            {isChecked && item.field && (

                              <div style={{ marginTop: 6, display: 'flex', alignItems: 'center', gap: 8 }}>

                                <span style={{ fontSize: 12, color: '#64748b' }}>{item.field_label}:</span>

                                <Input

                                  size="small"

                                  style={{ width: 110 }}

                                  value={params[item.field] ?? item.default}

                                  onChange={(e) => updateParam(item.field, e.target.value)}

                                />

                              </div>

                            )}

                            {isChecked && item.key === 'zaklepki' && (

                              <div style={{ marginTop: 6, display: 'flex', gap: 10 }}>

                                <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>

                                  <span style={{ fontSize: 12, color: '#64748b' }}>Маляру:</span>

                                  <InputNumber

                                    size="small"

                                    min={0}

                                    style={{ width: 80 }}

                                    value={params.zaklepki_painter_qty ?? 8}

                                    onChange={(v) => updateParam('zaklepki_painter_qty', v || 0)}

                                    addonAfter="шт"

                                  />

                                </div>

                                <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>

                                  <span style={{ fontSize: 12, color: '#64748b' }}>Сборщику:</span>

                                  <InputNumber

                                    size="small"

                                    min={0}

                                    style={{ width: 80 }}

                                    value={params.zaklepki_assembler_qty ?? 2}

                                    onChange={(v) => updateParam('zaklepki_assembler_qty', v || 0)}

                                    addonAfter="шт"

                                  />

                                </div>

                              </div>

                            )}

                          </div>

                        </Col>

                      )

                    })}

                  </Row>

                  {/* Навигационные кнопки внизу вкладки */}
                  <div style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    paddingTop: 14,
                    borderTop: '1px solid #e2e8f0',
                  }}>
                    <Button
                      size="middle"
                      icon={<ArrowLeftOutlined />}
                      onClick={() => setActiveTab('hardware')}
                      style={{ borderRadius: 6 }}
                    >
                      ← Назад: Фурнитура и замки
                    </Button>
                    <Button
                      type="primary"
                      size="middle"
                      icon={<ShoppingOutlined />}
                      onClick={handleOpenAddToOrder}
                      disabled={!checklist.isComplete}
                      style={{
                        borderRadius: 6,
                        fontWeight: 600,
                        background: checklist.isComplete ? '#10b981' : undefined,
                        borderColor: checklist.isComplete ? '#10b981' : undefined,
                      }}
                    >
                      {queryItemId ? '💾 Сохранить изменения в заказе' : (queryOrderId ? `➕ Сохранить в Заказ #${queryOrderId}` : '➕ Добавить дверь в заказ')}
                    </Button>
                  </div>

                </div>

              )}
            </>
          )}

            </Form>

          </div>

        </div>



        {/* ПРАВАЯ КОЛОНКА (50% ЭКРАНА): ИТОГИ, ПАНЕЛЬ КНОПОК, ЧЕРТЁЖ И СЕБЕСТОИМОСТЬ */}
        <div className="pp-results-pane" style={{
          flex: '0 0 50%',
          width: '50%',
          maxWidth: '50%',
          display: 'flex',
          flexDirection: 'column',
          background: '#f8fafc',
          borderLeft: '1px solid #e2e8f0',
          height: '100%',
          overflow: 'hidden',
        }}>

          {/* 1. ВЕРХНЯЯ ЗАКРЕПЛЁННАЯ КОНСОЛЬ: ИТОГОВАЯ ЦЕНА + ЕДИНЫЙ БЛОК ВСЕХ КНОПОК */}
          <div style={{
            padding: '10px 14px',
            background: '#ffffff',
            borderBottom: '1px solid #e2e8f0',
            flexShrink: 0,
            boxShadow: '0 2px 6px rgba(0,0,0,0.03)',
          }}>
            {/* Карточка цены и маржи */}
            <div style={{
              background: 'linear-gradient(135deg, #0f172a 0%, #1e3a8a 100%)',
              padding: '10px 14px',
              borderRadius: 8,
              color: '#ffffff',
              boxShadow: '0 4px 12px rgba(15, 23, 42, 0.15)',
              marginBottom: 10,
            }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                <div>
                  <div style={{ fontSize: 11, textTransform: 'uppercase', letterSpacing: 0.8, color: 'rgba(255,255,255,0.75)' }}>
                    {schema?.can_calculate ? 'Итоговая цена клиенту' : 'Стоимость недоступна для этой роли'}
                  </div>
                  <div style={{ fontSize: 28, fontWeight: 800, lineHeight: 1.15, margin: '2px 0 4px', color: '#ffffff' }}>
                    {!schema?.can_calculate ? '—' : calcResult ? `${calcResult.selling_price.toLocaleString()} ₽` : '...'}
                  </div>
                  {pricePreview?.hasMarkups && (
                    <div style={{ fontSize: 12, fontWeight: 600, color: '#fde68a', marginBottom: 4 }}>
                      С наценками двери и заказа: {pricePreview.finalPrice.toLocaleString()} ₽
                    </div>
                  )}
                </div>

                {calcResult?.designation && (
                  <div style={{
                    background: 'rgba(56, 189, 248, 0.2)',
                    border: '1px solid rgba(56, 189, 248, 0.45)',
                    borderRadius: 6,
                    padding: '4px 10px',
                    fontSize: 12,
                    fontWeight: 600,
                    color: '#38bdf8',
                    letterSpacing: 0.5,
                  }}>
                    🏷️ {calcResult.designation}
                  </div>
                )}
              </div>

              {/* Метрики в 1 строку (Себестоимость, Маржа, Вес, Площадь) */}
              <div style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(4, 1fr)',
                gap: 8,
                marginTop: 6,
                paddingTop: 8,
                borderTop: '1px solid rgba(255,255,255,0.15)',
                fontSize: 11,
              }}>
                <div>
                  <div style={{ color: 'rgba(255,255,255,0.7)' }}>Себестоимость:</div>
                  <div style={{ fontSize: 13, fontWeight: 700, color: '#ffffff' }}>
                    {calcResult ? `${calcResult.total_cost.toLocaleString()} ₽` : '—'}
                  </div>
                </div>
                <div>
                  <div style={{ color: 'rgba(255,255,255,0.7)' }}>Прибыль / маржа:</div>
                  <div style={{ fontSize: 13, fontWeight: 700, color: (pricePreview?.profit ?? 0) < 0 ? '#f87171' : '#4ade80' }}>
                    {calcResult && pricePreview ? `${pricePreview.profit < 0 ? '−' : '+'}${Math.abs(pricePreview.profit).toLocaleString()} ₽` : '—'}
                  </div>
                </div>
                <div>
                  <div style={{ color: 'rgba(255,255,255,0.7)' }}>Вес изделия:</div>
                  <div style={{ fontSize: 12, fontWeight: 600, color: '#ffffff' }}>
                    {calcResult?.weight_kg ? `${calcResult.weight_kg} кг` : '—'}
                  </div>
                </div>
                <div>
                  <div style={{ color: 'rgba(255,255,255,0.7)' }}>Площадь:</div>
                  <div style={{ fontSize: 12, fontWeight: 600, color: '#ffffff' }}>
                    {calcResult?.area_m2 ? `${calcResult.area_m2} м²` : '—'}
                  </div>
                </div>
              </div>
            </div>

            {/* ЕДИНЫЙ ЦЕНТР ДЕЙСТВИЙ (ВСЕ КНОПКИ В ОДНОМ МЕСТЕ) */}
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              {/* Главная кнопка действия */}
              <Button
                type="primary"
                size="middle"
                icon={<ShoppingOutlined />}
                onClick={handleOpenAddToOrder}
                loading={loading}
                disabled={!checklist.isComplete || !schema?.can_edit_orders || (!schema?.can_calculate && !queryItemId)}
                style={{
                  flex: 2,
                  height: 38,
                  fontWeight: 600,
                  fontSize: 13,
                  background: checklist.isComplete ? '#10b981' : undefined,
                  borderColor: checklist.isComplete ? '#10b981' : undefined,
                  borderRadius: 6,
                }}
              >
                {queryItemId ? `💾 Сохранить изменения в поз. #${editingItem?.item_number || ''}` : (queryOrderId ? `➕ Сохранить в Заказ #${queryOrderId}` : '➕ Добавить дверь в заказ')}
              </Button>

              {/* Выпадающее меню документов */}
              <Dropdown menu={{ items: documentMenuItems }} trigger={['click']} disabled={!checklist.isComplete || !schema?.can_export_documents}>
                <Button
                  size="middle"
                  icon={<FileExcelOutlined style={{ color: checklist.isComplete ? '#16a34a' : '#94a3b8' }} />}
                  disabled={!checklist.isComplete || !schema?.can_export_documents}
                  style={{
                    height: 38,
                    fontSize: 12,
                    fontWeight: 500,
                    display: 'flex',
                    alignItems: 'center',
                    gap: 4,
                    borderRadius: 6,
                  }}
                >
                  <span>Документы ▾</span>
                </Button>
              </Dropdown>

              {/* Этикетка Godex */}
              <Button
                size="middle"
                icon={<TagOutlined style={{ color: checklist.isComplete ? '#d97706' : '#94a3b8' }} />}
                onClick={() => setIsLabelModalOpen(true)}
                disabled={!checklist.isComplete}
                style={{ height: 38, fontSize: 12, fontWeight: 500, borderRadius: 6 }}
                title="Печать термоэтикетки 100x40 для наклеивания на дверь"
              >
                Этикетка 100×40
              </Button>

              {/* Черновик */}
              <Button
                size="middle"
                icon={<SaveOutlined />}
                onClick={handleSaveCalculation}
                loading={loading}
                disabled={!checklist.isComplete || !schema?.can_calculate}
                style={{ height: 38, fontSize: 12, color: '#475569', borderRadius: 6 }}
                title="Сохранить расчет в базу расчетов"
              >
                Черновик
              </Button>

              {/* Сброс */}
              <Button
                size="middle"
                icon={<ClearOutlined />}
                onClick={handleResetForNewOrder}
                style={{ height: 38, fontSize: 12, borderRadius: 6 }}
                title="Очистить для нового заказа"
              >
                Сброс
              </Button>
            </div>

            {/* НОРМАЛЬНОЕ ВИДЕНИЕ НЕЗАПОЛНЕННЫХ ПОЛЕЙ */}
            {!checklist.isComplete ? (
              <div style={{
                marginTop: 8,
                background: '#fef2f2',
                border: '1px solid #fecaca',
                borderRadius: 6,
                padding: '8px 10px',
              }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span style={{ fontWeight: 600, color: '#dc2626', fontSize: 12 }}>
                    ⚠️ Не заполнено обязательных полей: {checklist.missing.length} из {checklist.total}
                  </span>
                  <Progress percent={checklist.pct} size="small" style={{ width: 120, margin: 0 }} strokeColor="#ef4444" />
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 6 }}>
                  {checklist.missing.map((item) => (
                    <Tag
                      key={item.key}
                      color="error"
                      style={{
                        cursor: 'pointer',
                        padding: '2px 7px',
                        borderRadius: 4,
                        fontSize: 11,
                        fontWeight: 500,
                        margin: 0,
                      }}
                      onClick={() => setActiveTab(item.tabKey)}
                    >
                      • {item.label} <span style={{ opacity: 0.75 }}>({item.tab}) →</span>
                    </Tag>
                  ))}
                </div>
              </div>
            ) : (
              <div style={{
                marginTop: 8,
                background: '#f0fdf4',
                border: '1px solid #bbf7d0',
                borderRadius: 6,
                padding: '6px 10px',
                fontSize: 12,
                color: '#15803d',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
              }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 600 }}>
                  <CheckCircleOutlined />
                  <span>Все обязательные параметры заполнены ({checklist.filledCount} из {checklist.total}) — готово к заказу</span>
                </div>
                <Tag color="success" style={{ margin: 0, fontWeight: 600, fontSize: 11 }}>100% заполнено</Tag>
              </div>
            )}
          </div>

          {/* 2. ОСНОВНАЯ РАБОЧАЯ ОБЛАСТЬ: ЧЕРТЁЖ СЛЕВА, СЕБЕСТОИМОСТЬ СПРАВА (ВСЕГДА НА ВИДУ!) */}
          <div style={{ flex: 1, minHeight: 0, overflowY: 'auto', padding: '10px 14px' }}>
            <Row gutter={10} style={{ minHeight: '100%' }}>

              {/* ЛЕВАЯ ПОЛОВИНА ИТОГОВ: ЧЕРТЁЖ ДВЕРИ И НАЦЕНКИ */}
              <Col xs={24} lg={11} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>

                {/* ЧЕРТЁЖ ДВЕРИ */}
                <div style={{ background: '#ffffff', borderRadius: 8, padding: 8, border: '1px solid #e2e8f0' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                    <span style={{ fontSize: 11, fontWeight: 600, color: '#475569', textTransform: 'uppercase', letterSpacing: 0.5 }}>
                      📐 Чертёж изделия
                    </span>
                    <Button
                      size="small"
                      icon={<PictureOutlined style={{ color: '#2563eb' }} />}
                      onClick={() => {
                        localStorage.setItem('calc_last_params', JSON.stringify(params))
                        navigate(`/door-scheme?context=calc_preview&params=${encodeURIComponent(JSON.stringify(params))}`)
                      }}
                      style={{ fontSize: 11 }}
                    >
                      Интерактивный чертёж
                    </Button>
                  </div>

                  <DoorBlueprint
                    width={params.width}
                    height={params.height}
                    panels={params.panels || 1}
                    isFramuga={isFramuga}
                    workingLeafWidth={params.working_leaf_width}
                    opening={params.opening}
                    openingSide={params.opening_side}
                    colorRal={params.color_ral || '7035'}
                    hasGlazing={hasGlazing}
                    glazingType={params.glazing_type}
                    glassWidth={params.glass_width || 150}
                    glassHeight={params.glass_height || 150}
                    glassPosBottom={params.glass_pos_bottom_mm ?? 1000}
                    extraHinges={params.extra_hinges}
                    ventGrilles={params.vent_grilles || (params.pp_variant === 'framuga_vent' ? 1 : 0)}
                    ventWidth={params.vent_width_mm || 300}
                    ventHeight={params.vent_height_mm || 150}
                    ventPosBottom={params.vent_pos_bottom_mm || 150}
                    ventAnchor={params.vent_anchor || 'center'}
                    bumper={params.bumper || 'none'}
                    framugaType={params.framuga_type || 'none'}
                    framugaHeight={params.framuga_height_mm || 300}
                    withNalichnik={params.with_nalichnik ?? true}
                    hasNizhnik={params.has_nizhnik ?? false}
                    glazing2Type={params._g2_same ? params.glazing_type : params.glazing2_type}
                    glass2Width={params._g2_same ? params.glass_width : (params.glass2_width || params.glass_width || 300)}
                    glass2Height={params._g2_same ? params.glass_height : (params.glass2_height || params.glass_height || 500)}
                    glass2PosBottom={params._g2_same ? (params.glass_pos_bottom_mm ?? 1000) : (params.glass2_pos_bottom_mm ?? 1000)}
                    g2Same={params._g2_same ?? true}
                    onSelectSection={(sec) => setActiveTab(sec)}
                    activeTab={activeTab}
                  />
                </div>

                {/* База полотна и наценки */}
                <div style={{ background: '#ffffff', borderRadius: 8, padding: 10, border: '1px solid #e2e8f0', display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <div>
                    <div style={{ fontSize: 11, fontWeight: 600, color: '#334155', marginBottom: 3 }}>
                      База полотна:
                    </div>
                    <Segmented
                      block
                      size="small"
                      value={params.use_pricelist_base ? 'price' : 'calc'}
                      onChange={(val) => updateParam('use_pricelist_base', val === 'price')}
                      options={[
                        { label: '💰 По прайсу НГ', value: 'price' },
                        { label: '🧮 По калькулятору', value: 'calc' },
                      ]}
                    />
                  </div>

                  <Row gutter={8}>
                    <Col span={12}>
                      <div style={{ fontSize: 11, color: '#334155', marginBottom: 2 }}>Наценка к с/с:</div>
                      <InputNumber
                        size="small"
                        min={0}
                        max={100}
                        value={params.margin_percent}
                        onChange={(v) => updateParam('margin_percent', v || 15)}
                        addonAfter="%"
                        style={{ width: '100%' }}
                      />
                    </Col>
                    <Col span={12}>
                      <div style={{ fontSize: 11, color: '#334155', marginBottom: 2 }}>Доп. наценка:</div>
                      <InputNumber
                        size="small"
                        min={0}
                        max={50}
                        value={params.extra_markup_percent}
                        onChange={(v) => updateParam('extra_markup_percent', v || 0)}
                        addonAfter="%"
                        style={{ width: '100%' }}
                      />
                    </Col>
                  </Row>
                </div>

                {/* Разделение цены: конструкция и стеклопакет */}
                <div style={{ background: '#ffffff', borderRadius: 8, padding: 10, border: '1px solid #e2e8f0', display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <div style={{ fontSize: 11, fontWeight: 600, color: '#334155' }}>
                    Цена по элементам: конструкция и стеклопакет
                  </div>
                  {(['construction', 'glazing'] as const).map((part) => {
                    const label = part === 'construction' ? 'Конструкция' : 'Стеклопакет'
                    const info = calcResult?.price_split?.[part]
                    const pctKey = part + '_markup_pct'
                    const rubKey = part + '_markup_rub'
                    return (
                      <div key={part} style={{ border: '1px solid #f1f5f9', borderRadius: 6, padding: 8, background: '#f8fafc' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', fontSize: 11, color: '#334155', marginBottom: 4 }}>
                          <span>{label}: <b>{info ? info.base.toLocaleString() + ' ₽' : '—'}</b></span>
                          <span style={{ fontWeight: 700, color: '#0f172a' }}>{info ? info.total.toLocaleString() + ' ₽' : '—'}</span>
                        </div>
                        <Row gutter={8}>
                          <Col span={12}>
                            <InputNumber
                              size="small"
                              value={params[pctKey] ?? 0}
                              onChange={(v) => updateParam(pctKey, v ?? 0)}
                              addonAfter="%"
                              style={{ width: '100%' }}
                            />
                          </Col>
                          <Col span={12}>
                            <InputNumber
                              size="small"
                              value={params[rubKey] ?? 0}
                              onChange={(v) => updateParam(rubKey, v ?? 0)}
                              addonAfter="₽"
                              style={{ width: '100%' }}
                            />
                          </Col>
                        </Row>
                      </div>
                    )
                  })}
                  <div style={{ fontSize: 10, color: '#94a3b8', lineHeight: 1.3 }}>
                    Конструкция — база полотна и все допы, кроме остекления; стеклопакет — стекло и рамки обеих створок.
                    Отрицательное значение — скидка. Итоговая цена — сумма двух элементов.
                  </div>
                </div>

              </Col>

              {/* ПРАВАЯ ПОЛОВИНА ИТОГОВ: СТРУКТУРА СЕБЕСТОИМОСТИ (ВСЕГДА ВИДНА!) */}
              <Col xs={24} lg={13} style={{ display: 'flex', flexDirection: 'column' }}>
                <div style={{
                  background: '#ffffff',
                  borderRadius: 8,
                  border: '1px solid #e2e8f0',
                  display: 'flex',
                  flexDirection: 'column',
                  overflow: 'hidden',
                  minHeight: 380,
                }}>
                  {/* Заголовок блока себестоимости */}
                  <div style={{
                    padding: '8px 12px',
                    background: '#f1f5f9',
                    borderBottom: '1px solid #e2e8f0',
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                  }}>
                    <span style={{ fontSize: 12, fontWeight: 700, color: '#1e293b' }}>
                      📊 Себестоимость изделия
                    </span>
                    <Tag color="blue" style={{ margin: 0, fontWeight: 700, fontSize: 12 }}>
                      {calcResult ? `${calcResult.total_cost.toLocaleString()} ₽` : '0 ₽'}
                    </Tag>
                  </div>

                  {/* Таблица статей себестоимости */}
                  <div style={{ flex: 1, overflowY: 'auto' }}>
                    {calcResult?.articles_list ? (
                      <Table
                        size="small"
                        pagination={false}
                        dataSource={calcResult.articles_list}
                        rowKey="name"
                        columns={[
                          {
                            title: 'Статья затрат',
                            dataIndex: 'name',
                            key: 'name',
                            render: (name: string, row: any) => (
                              <div>
                                <div style={{ fontWeight: 500, fontSize: 11, color: '#1e293b' }}>{name}</div>
                                {row.unit && (
                                  <div style={{ fontSize: 9, color: '#94a3b8', lineHeight: 1.1 }}>{row.unit}</div>
                                )}
                              </div>
                            ),
                          },
                          {
                            title: 'Сумма',
                            dataIndex: 'sum',
                            key: 'sum',
                            width: 85,
                            align: 'right',
                            render: (val: number) => (
                              <span style={{ fontSize: 11, fontWeight: 700, color: '#0f172a' }}>
                                {val ? `${val.toLocaleString()} ₽` : '0 ₽'}
                              </span>
                            ),
                          },
                          {
                            title: '%',
                            dataIndex: 'pct',
                            key: 'pct',
                            width: 50,
                            align: 'center',
                            render: (pct: string) => (
                              <Tag color="blue" style={{ fontSize: 10, padding: '0 4px', margin: 0, fontWeight: 600 }}>
                                {pct}
                              </Tag>
                            ),
                          },
                        ]}
                      />
                    ) : (
                      <div style={{ padding: 20, textAlign: 'center', color: '#94a3b8', fontSize: 12 }}>
                        Расчёт себестоимости выполняется...
                      </div>
                    )}
                  </div>
                </div>
              </Col>

            </Row>
          </div>
        </div>



      </div>

          {/* Модальное окно добавления двери в заказ */}

      <Modal

        title="Добавление двери в заказ"

        open={isAddToOrderOpen}

        onCancel={() => setIsAddToOrderOpen(false)}

        onOk={handleConfirmAddToOrder}

        confirmLoading={addingToOrder}

        okButtonProps={{ disabled: !schema?.can_edit_orders || (!schema?.can_calculate && !queryItemId) }}

        okText="Добавить в заказ"

        cancelText="Отмена"

      >

        <div style={{ display: 'flex', flexDirection: 'column', gap: 12, marginTop: 12 }}>

          <div>

            <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 4 }}>Выберите заказ:</div>

            <Select

              style={{ width: '100%' }}

              value={targetOrderId}

              onChange={setTargetOrderId}

              options={orderList.map((o: any) => ({

                value: o.id,

                label: `#${o.id} ${o.title} (${o.client_display_name || 'Без клиента'})`,

              }))}

            />

          </div>



          <Row gutter={12}>

            <Col span={12}>

              <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 4 }}>Количество, шт:</div>

              <InputNumber

                min={1}

                max={1000}

                value={doorQuantity}

                onChange={(v) => setDoorQuantity(v || 1)}

                style={{ width: '100%' }}

              />

            </Col>

            <Col span={12}>

              <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 4 }}>Цена за шт, ₽:</div>

              <InputNumber

                min={0}

                step={100}

                value={doorCustomPrice}

                onChange={(v) => setDoorCustomPrice(v || 0)}

                style={{ width: '100%' }}

              />

            </Col>

          </Row>



                    <div>
            <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 4 }}>Маркировка / пометка клиента (необязательно):</div>
            <Input
              value={doorClientMarking}
              onChange={(e) => setDoorClientMarking(e.target.value)}
              placeholder="Например: Д-1, Поз. 4 по проекту"
            />
            <div style={{ fontSize: 11, color: '#94a3b8', marginTop: 2 }}>
              Если указана, будет отображаться в отдельном столбце КП и документах
            </div>
          </div>

          <div>

            <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 4 }}>Примечание к позиции:</div>

            <Input.TextArea

              rows={2}

              value={doorItemNotes}

              onChange={(e) => setDoorItemNotes(e.target.value)}

              placeholder="Например: этаж 3, входная группа"

            />

          </div>



          <div style={{ background: '#f8fafc', padding: '10px 12px', borderRadius: 6, fontSize: 12 }}>

            <div>Конфигурация: <b>{schema?.classes?.[params.pp_class]?.label || 'ДПМ'} {params.width}×{params.height} мм</b></div>

            <div>Сумма позиции: <b style={{ color: '#16a34a' }}>{((doorCustomPrice || 0) * doorQuantity).toLocaleString()} ₽</b></div>

          </div>

        </div>

      </Modal>

      <GlazingPositionDialog
        open={glazingDialogOpen}
        title="Положение стекла для наряда"
        items={[{ id: 'current', title: `${params.width || 900}×${params.height || 2100} мм`, params }]}
        onCancel={() => setGlazingDialogOpen(false)}
        onConfirm={confirmNaryadGlazingPosition}
      />

      <LabelPrintModal
        open={isLabelModalOpen}
        onClose={() => setIsLabelModalOpen(false)}
        params={params}
        orderNum={queryOrderId ? `З-${queryOrderId}` : '1'}
        doorNum="1"
        clientMarking={doorClientMarking || ''}
      />

    </div>

  )

}

