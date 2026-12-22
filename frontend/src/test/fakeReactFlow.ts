// 22-Dec: what React Flow needs from a browser that jsdom does not have (the React Flow docs' own testing stand-ins):
// ResizeObserver, DOMMatrixReadOnly, element sizes and SVG boxes. Call useFakeReactFlow() at the top of a test file.
import { afterAll, beforeAll } from 'vitest'

class FakeResizeObserver {
  private callback: ResizeObserverCallback
  constructor(callback: ResizeObserverCallback) { this.callback = callback }
  observe(target: Element) { this.callback([{ target } as ResizeObserverEntry], this as unknown as ResizeObserver) }
  unobserve() {}
  disconnect() {}
}

class FakeDOMMatrixReadOnly {
  m22: number
  constructor(transform?: string) {
    const scale = transform?.match(/scale\(([0-9.]+)\)/)?.[1]
    this.m22 = scale !== undefined ? Number(scale) : 1
  }
}

export function useFakeReactFlow() {
  const saved: Record<string, PropertyDescriptor | undefined> = {}
  let hadRO: unknown
  let hadMatrix: unknown
  let hadBBox: unknown
  beforeAll(() => {
    hadRO = globalThis.ResizeObserver
    hadMatrix = (globalThis as { DOMMatrixReadOnly?: unknown }).DOMMatrixReadOnly
    globalThis.ResizeObserver = FakeResizeObserver as unknown as typeof ResizeObserver
    ;(globalThis as { DOMMatrixReadOnly?: unknown }).DOMMatrixReadOnly = FakeDOMMatrixReadOnly
    for (const key of ['offsetHeight', 'offsetWidth'] as const) {
      saved[key] = Object.getOwnPropertyDescriptor(HTMLElement.prototype, key)
      Object.defineProperty(HTMLElement.prototype, key, {
        configurable: true,
        get(this: HTMLElement) { return parseFloat(key === 'offsetHeight' ? this.style.height : this.style.width) || 100 },
      })
    }
    hadBBox = (SVGElement.prototype as { getBBox?: unknown }).getBBox
    ;(SVGElement.prototype as { getBBox?: unknown }).getBBox = () => ({ x: 0, y: 0, width: 0, height: 0 })
  })
  afterAll(() => {
    globalThis.ResizeObserver = hadRO as typeof ResizeObserver
    ;(globalThis as { DOMMatrixReadOnly?: unknown }).DOMMatrixReadOnly = hadMatrix
    for (const [key, d] of Object.entries(saved)) if (d) Object.defineProperty(HTMLElement.prototype, key, d)
    ;(SVGElement.prototype as { getBBox?: unknown }).getBBox = hadBBox
  })
}
