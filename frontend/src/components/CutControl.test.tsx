// 28-Dec: the cut view's buttons: off shows only the button; on: the depth, the three directions, the other side.
import { fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import type { CutMiddles, CutState } from '../charts/cutState'
import { CutButton, CutControl } from './CutControl'

const OFF: CutState = { on: false, direction: 'front', position: 40, flip: false }

function show(start: CutState, middles?: CutMiddles) {
  const changed = vi.fn()
  function Parent() {
    const [cut, setCut] = useState(start)
    const change = (next: CutState) => { changed(next); setCut(next) }
    return <><CutButton cut={cut} onChange={change} /><CutControl cut={cut} middles={middles} onChange={change} /></>
  }
  render(<Parent />)
  return changed
}
const button = (name: string) => screen.getByRole('button', { name })

describe('CutControl', () => {
  it('is one button until it is switched on, and again after', () => {
    show(OFF)
    expect(screen.getAllByRole('button')).toHaveLength(1)
    expect(screen.queryByRole('slider')).toBeNull()
    fireEvent.click(button('Cut view'))
    expect(button('Cut view').getAttribute('aria-pressed')).toBe('true')
    expect((screen.getByRole('slider', { name: 'Cut depth' }) as HTMLInputElement).value).toBe('40')
    fireEvent.click(button('Cut view'))
    expect(screen.queryByRole('slider')).toBeNull()
  })

  it('moves the cut and says where it is', () => {
    const changed = show({ ...OFF, on: true })
    fireEvent.change(screen.getByRole('slider'), { target: { value: '65' } })
    expect(changed).toHaveBeenLastCalledWith({ ...OFF, on: true, position: 65 })
    expect(screen.getByRole('slider').getAttribute('aria-valuetext')).toBe('65 percent')
    expect(screen.getByText('65%')).toBeTruthy()
  })

  it('changes the direction (from its own middle) and the side', () => {
    const changed = show({ ...OFF, on: true }, { front: 40, side: 50, top: 62 })
    fireEvent.click(button('Front cut')) // already chosen
    expect(changed).not.toHaveBeenCalled()
    fireEvent.click(button('Top cut'))
    expect(changed).toHaveBeenLastCalledWith({ on: true, direction: 'top', position: 62, flip: false })
    expect(button('Top cut').getAttribute('aria-pressed')).toBe('true')
    fireEvent.click(button('Other side'))
    expect(changed).toHaveBeenLastCalledWith({ on: true, direction: 'top', position: 62, flip: true })
    expect(button('Other side').getAttribute('aria-pressed')).toBe('true')
  })
})
