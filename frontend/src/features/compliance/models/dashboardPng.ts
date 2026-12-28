import type { InjectionKey } from 'vue'

export type DashboardCard = 'status' | 'cat' | 'burndown' | 'release'
export interface CardCapture {
  card: DashboardCard
  height: number
  scale: 2 | 3
}
export const openPngDialog: InjectionKey<
  (card: DashboardCard | 'all', title: string, element: HTMLElement) => void
> = Symbol('dashboardPng')

export function fitsPng(width: number, height: number, scale: number) {
  const w = Math.ceil(width * scale)
  const h = Math.ceil(height * scale)
  return w > 0 && h > 0 && w <= 16384 && h <= 16384 && w * h <= 32000000
}

// Copy only the visual styles used by the dashboard. In particular, never embed
// external stylesheets, links or image URLs from the live application.
const visualStyles = [
  'display',
  'position',
  'top',
  'left',
  'box-sizing',
  'width',
  'height',
  'margin',
  'padding',
  'border',
  'border-top',
  'border-radius',
  'box-shadow',
  'background-color',
  'color',
  'opacity',
  'visibility',
  'overflow',
  'text-overflow',
  'font-family',
  'font-size',
  'font-weight',
  'font-style',
  'font-variant-numeric',
  'line-height',
  'letter-spacing',
  'white-space',
  'text-align',
  'vertical-align',
  'text-decoration',
  'overflow-wrap',
  'word-break',
  'flex-direction',
  'flex-wrap',
  'flex',
  'gap',
  'align-items',
  'align-self',
  'justify-content',
  'grid-template-columns',
  'grid-column',
  'transform',
  'transform-origin',
  'z-index'
]
const svgStyles = [
  'color',
  'fill',
  'stroke',
  'stroke-width',
  'font-family',
  'font-weight',
  'font-size',
  'visibility',
  'opacity',
  'display'
]

function visualCopy(node: Element): Element {
  const style = getComputedStyle(node)
  const copy =
    node instanceof HTMLCanvasElement
      ? document.createElement('img')
      : (node.cloneNode(false) as HTMLElement | SVGElement)
  for (const attribute of Array.from(copy.attributes)) {
    if (/^(?:on|href|src|xlink:|style|class|id|data-)/i.test(attribute.name))
      copy.removeAttribute(attribute.name)
  }
  const properties =
    node instanceof SVGElement && !(node instanceof SVGSVGElement) ? svgStyles : visualStyles
  for (const key of properties) {
    const value = style.getPropertyValue(key)
    if (value && !value.includes('url(')) copy.style.setProperty(key, value)
  }
  if (style.backgroundImage.includes('gradient(') && !style.backgroundImage.includes('url(')) {
    copy.style.backgroundImage = style.backgroundImage
  }
  if (node instanceof HTMLCanvasElement) {
    copy.setAttribute('src', node.toDataURL('image/png'))
  } else {
    for (const child of Array.from(node.childNodes)) {
      if (child.nodeType === Node.TEXT_NODE) copy.append(child.cloneNode())
      else if (
        child instanceof Element &&
        !child.matches('button,script,style,iframe,object,embed,link,img')
      ) {
        copy.append(visualCopy(child))
      }
    }
  }
  return copy
}

/** Render the measured, isolated card including its HTML, inline SVG and high-DPI chart. */
export async function cardPng(
  card: HTMLElement,
  scale: number,
  transparent: boolean
): Promise<Blob> {
  const { width, height } = card.getBoundingClientRect()
  if (!fitsPng(width, height, scale)) throw new Error('Invalid PNG dimensions')
  const copy = visualCopy(card) as HTMLElement
  if (transparent) copy.style.background = 'transparent'
  const w = Math.ceil(width * scale)
  const h = Math.ceil(height * scale)
  const body = new XMLSerializer().serializeToString(copy)
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${width} ${height}"><foreignObject width="100%" height="100%">${body}</foreignObject></svg>`
  const image = new Image()
  image.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg)
  await image.decode()
  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error('Canvas unavailable')
  ctx.drawImage(image, 0, 0)
  return new Promise<Blob>((resolve, reject) => {
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error('PNG encoding failed'))),
      'image/png'
    )
  })
}
