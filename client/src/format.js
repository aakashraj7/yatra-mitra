export const rupees = (amount) => `₹${Math.round(amount).toLocaleString('en-IN')}`

export const duration = (minutes) => `${Math.floor(minutes / 60)}h ${minutes % 60}m`

export const prettyDate = (iso) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString('en-IN', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
  })

export const DAY_COLOURS = ['#c2410c', '#0f766e', '#6d28d9', '#b91c1c', '#1d4ed8', '#4d7c0f', '#a21caf']
export const dayColour = (number) => DAY_COLOURS[(number - 1) % DAY_COLOURS.length]
