import { useEffect, useRef } from 'react'
import { createUniver, defaultTheme, LocaleType, mergeLocales } from '@univerjs/presets'
import { UniverSheetsCorePreset } from '@univerjs/preset-sheets-core'
import UniverPresetSheetsCoreRuRU from '@univerjs/preset-sheets-core/locales/ru-RU'
import { UniverSheetsDrawingPreset } from '@univerjs/preset-sheets-drawing'
import UniverPresetSheetsDrawingRuRU from '@univerjs/preset-sheets-drawing/locales/ru-RU'
import '@univerjs/preset-sheets-core/lib/index.css'
import '@univerjs/preset-sheets-drawing/lib/index.css'

// 2026-10-29 - переход с x-data-spreadsheet на Univer: та библиотека в
// принципе не умела картинки (ни одного следа image-поддержки в её модели
// данных - подтверждено grep по исходникам), а наряд реально вставляет 2
// картинки (схема открывания + схема полотна, naryad_generator.py) - без
// них предпросмотр в редакторе не WYSIWYG. Univer (Apache-2.0 ядро) даёт
// подтверждённый программный Facade API для вставки картинок
// (FWorksheet.insertImage) - см. план в памяти проекта.
export interface GridImage {
  column: number
  row: number
  offsetX: number
  offsetY: number
  width: number
  height: number
  dataUrl: string
}

interface Props {
  // workbook snapshot (IWorkbookData), как отдаёт backend/routers/naryad.py
  // _worksheet_to_univer, плюс список картинок для вставки после загрузки.
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  data: Record<string, any> | null
  images: GridImage[]
  onCellSelected: (row0: number, col0: number) => void
}

export default function NaryadGrid({ data, images, onCellSelected }: Props) {
  const containerRef = useRef<HTMLDivElement>(null)
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const univerRef = useRef<any>(null)
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const univerApiRef = useRef<any>(null)

  useEffect(() => {
    if (!containerRef.current || !data) return
    containerRef.current.innerHTML = ''

    const { univer, univerAPI } = createUniver({
      locale: LocaleType.RU_RU,
      locales: {
        [LocaleType.RU_RU]: mergeLocales(UniverPresetSheetsCoreRuRU, UniverPresetSheetsDrawingRuRU),
      },
      theme: defaultTheme,
      presets: [
        UniverSheetsCorePreset({ container: containerRef.current }),
        UniverSheetsDrawingPreset(),
      ],
    })
    univerRef.current = univer
    univerApiRef.current = univerAPI

    univerAPI.createWorkbook(data)

    let cancelled = false
    const insertTimer = setTimeout(async () => {
      if (cancelled) return
      try {
        const fWorkbook = univerAPI.getActiveWorkbook()
        const fWorksheet = fWorkbook?.getActiveSheet()
        if (!fWorksheet) return

        // ImageSourceType.BASE64 = 1 in Univer
        const base64Type = (univerAPI as any)?.Enum?.ImageSourceType?.BASE64 ?? 1

        for (const img of images) {
          if (!img.dataUrl) continue
          try {
            const builder = fWorksheet.newOverGridImage()
              .setSource(img.dataUrl, base64Type)
              .setColumn(img.column)
              .setRow(img.row)
              .setColumnOffset(Math.round(img.offsetX || 0))
              .setRowOffset(Math.round(img.offsetY || 0))
              .setWidth(Math.round(img.width || 200))
              .setHeight(Math.round(img.height || 200))

            const built = await builder.buildAsync()
            if (built && !cancelled) {
              await fWorksheet.insertImages([built])
            }
          } catch (eImg) {
            console.warn('Failed to insert image with builder, fallback:', eImg)
            try {
              if (!cancelled) {
                await fWorksheet.insertImage(img.dataUrl, img.column, img.row, img.offsetX, img.offsetY)
              }
            } catch (eFallback) {
              console.error('Fallback insertImage error:', eFallback)
            }
          }
        }
      } catch (e) {
        console.error('Error inserting images into sheet:', e)
      }
    }, 350)

    return () => {
      cancelled = true
      clearTimeout(insertTimer)
      univerRef.current?.dispose()
      univerRef.current = null
      univerApiRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, images])

  // 2026-10-29 - Facade-события выбора (CellClicked/SelectionMoveEnd) НЕ
  // срабатывают в этой сборке (проверено вживую: addEvent регистрируется
  // штатно, LifeCycleChanged доходит, но событие клика по ячейке не
  // приходит ни разу ни по одному из вариантов) - причина не выяснена
  // (возможно, особенность конкретной связки preset-пакетов), но
  // надёжная альтернатива нашлась и тоже проверена вживую: после ЛЮБОГО
  // клика внутри контейнера просто читаем текущее выделение через
  // getActiveRange() (0-based row/col, подтверждено: клик в C3 ->
  // {row:2, col:2}) - не зависит от сломанной подписки на события.
  useEffect(() => {
    const container = containerRef.current
    if (!container) return
    const handleClick = () => {
      // небольшая задержка - даём Univer обработать клик и обновить
      // активный range ДО того, как мы его читаем
      setTimeout(() => {
        const fWorksheet = univerApiRef.current?.getActiveWorkbook()?.getActiveSheet()
        const range = fWorksheet?.getActiveRange?.()
        if (!range) return
        onCellSelected(range.getRow(), range.getColumn())
      }, 0)
    }
    container.addEventListener('click', handleClick)
    return () => container.removeEventListener('click', handleClick)
  }, [onCellSelected])

  return <div ref={containerRef} style={{ width: '100%', height: '100%' }} />
}
