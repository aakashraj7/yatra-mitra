import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts'
import { DAY_COLOURS, rupees } from '../format'

const LABELS = {
  transport: 'Travel there and back',
  stay: 'Stay',
  food: 'Food',
  entry: 'Entry tickets',
  local_transit: 'Local travel',
  misc: 'Other',
}

export default function BudgetChart({ budget }) {
  const rows = Object.entries(budget.breakdown)
    .map(([key, value], i) => ({ name: LABELS[key] ?? key, value, colour: DAY_COLOURS[i] }))

  return (
    <div className="budget">
      <ResponsiveContainer width="100%" height={220}>
        <PieChart>
          <Pie data={rows} dataKey="value" nameKey="name" innerRadius={55} outerRadius={95}>
            {rows.map((row) => (
              <Cell key={row.name} fill={row.colour} />
            ))}
          </Pie>
          <Tooltip formatter={(value) => rupees(value)} />
        </PieChart>
      </ResponsiveContainer>
      <table>
        <tbody>
          {rows.map((row) => (
            <tr key={row.name}>
              <td>
                <span className="dot" style={{ background: row.colour }} /> {row.name}
              </td>
              <td>{rupees(row.value)}</td>
            </tr>
          ))}
          <tr className="total">
            <td>Total ({rupees(budget.per_person)} each)</td>
            <td>{rupees(budget.total)}</td>
          </tr>
        </tbody>
      </table>
    </div>
  )
}
