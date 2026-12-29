// 28-Dec: is the signed-in person staff? App.tsx says it once; small parts deep in a page (a price's label, the Cost
// Estimator's "Price list" button) read it. The server checks every staff call itself.
import { createContext, useContext } from 'react'

export const StaffContext = createContext(false)
export const useStaff = () => useContext(StaffContext)
