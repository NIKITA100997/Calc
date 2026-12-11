import { EyeOutlined } from '@ant-design/icons'
import { Tag } from 'antd'

export interface BlueprintProps {
  width?: number
  height?: number
  panels?: number
  workingLeafWidth?: number
  opening?: string
  openingSide?: string
  colorRal?: string
  hasGlazing?: boolean
  glazingType?: string
  glassWidth?: number
  glassHeight?: number
  glassPosBottom?: number
  extraHinges?: number
  ventGrilles?: number
  ventWidth?: number
  ventHeight?: number
  ventPosBottom?: number
  ventAnchor?: string
  bumper?: string
  isFramuga?: boolean
  framugaType?: string
  framugaHeight?: number
  framugaGlassWidth?: number
  framugaGlassHeight?: number
  withNalichnik?: boolean
  hasNizhnik?: boolean
  glazing2Type?: string
  glass2Width?: number
  glass2Height?: number
  glass2PosBottom?: number
  g2Same?: boolean
  onSelectSection?: (section: 'dimensions' | 'finishing' | 'glazing' | 'hardware' | 'base_items') => void
  activeTab?: string
  showSectionSelector?: boolean
  displayScale?: number
}

export const RAL_HEX_MAP: Record<string, string> = {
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

export default function DoorBlueprint({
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
  framugaGlassWidth,
  framugaGlassHeight,
  glazing2Type = 'none',
  glass2Width = 300,
  glass2Height = 500,
  glass2PosBottom,
  g2Same = true,
  isFramuga = false,
  onSelectSection,
  activeTab,
  showSectionSelector = true,
  displayScale = 1,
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
          width={(sW + pad * 2) * displayScale}
          height={(sH + pad * 2) * displayScale}
          viewBox={`0 0 ${sW + pad * 2} ${sH + pad * 2}`}
          style={{ maxWidth: '100%', height: 'auto', overflow: 'visible' }}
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

  const maxW = 180
  const maxH = 170
  const scale = Math.min(maxW / Math.max(totalPhysicalW, 600), maxH / Math.max(totalPhysicalH, 1400))
  const boxW = Math.round(width * scale)
  const boxH = Math.round(height * scale)
  const framugaH = hasFramuga ? Math.round((framugaHeight || 300) * scale) : 0
  const upperGlassW = Math.max(1, Math.min(boxW - 8, framugaGlassWidth ? framugaGlassWidth * scale : boxW - 16))
  const upperGlassH = Math.max(1, Math.min(framugaH - 4, framugaGlassHeight ? framugaGlassHeight * scale : framugaH - 8))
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

  // Вент. решётка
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
    vX = isRight ? (leafStartX + 10) : (leafStartX + leafActiveW - vW - 10)
  } else if (ventAnchor === 'hinge_side') {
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
        width={(boxW + pad * 2) * displayScale}
        height={(boxH + framugaH + pad * 2) * displayScale}
        viewBox={`0 0 ${boxW + pad * 2} ${boxH + framugaH + pad * 2}`}
        style={{ maxWidth: '100%', height: 'auto', overflow: 'visible' }}
      >
        {/* Стрелки габаритов */}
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

        {/* Фрамуга над дверью */}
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
                x={pad + (boxW - upperGlassW) / 2}
                y={pad + (framugaH - upperGlassH) / 2}
                width={upperGlassW}
                height={upperGlassH}
                fill="#bae0ff"
                stroke="#0958d9"
                strokeWidth={1}
                rx={1}
              />
            )}
            {framugaType === 'with_vent' && [1, 2, 3, 4].map((slat) => (
              <line key={slat} x1={pad + 6} x2={pad + boxW - 6}
                y1={pad + framugaH * slat / 5} y2={pad + framugaH * slat / 5} stroke="#334155" />
            ))}
            <path d={`M ${pad + boxW + 5} ${pad} h 7 m -3 0 v ${framugaH} m -4 0 h 7`}
              fill="none" stroke="#64748b" />
            <text x={pad + boxW + 17} y={pad + framugaH / 2} fill="#475569" fontSize={8} textAnchor="middle"
              transform={`rotate(-90 ${pad + boxW + 17} ${pad + framugaH / 2})`}>
              {framugaHeight} мм
            </text>
          </g>
        )}

        {/* Коробка двери */}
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

        {/* Створки полотна */}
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

        {/* Отбойник внизу створки */}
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

        {/* Ручка и замок */}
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

        {/* Остекление створки 1 */}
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

        {/* Остекление створки 2 */}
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

        {/* Вент. решётка */}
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

      {/* Интерактивные быстрые вкладки-подсказки */}
      {showSectionSelector && onSelectSection && !isFramuga && (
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
        <span>·</span>
        <span>Тип: <b>{opening === 'inner' ? 'Внутрь' : 'Наружу'}</b></span>
        <span>·</span>
        <span>RAL: <b>{colorRal}</b></span>
      </div>
    </div>
  )
}
