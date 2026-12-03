import dayjs from 'dayjs'
import utc from 'dayjs/plugin/utc'
import timezone from 'dayjs/plugin/timezone'

dayjs.extend(utc)
dayjs.extend(timezone)

/** Format API timestamps consistently in China Standard Time (UTC+08:00). */
export function formatBeijingTime(value?: string | null, format = 'YYYY-MM-DD HH:mm') {
  if (!value) return '--'
  const hasOffset = /(?:Z|[+-]\d{2}:?\d{2})$/.test(value)
  const parsed = hasOffset ? dayjs.utc(value) : dayjs.tz(value, 'Asia/Shanghai')
  return parsed.tz('Asia/Shanghai').format(format)
}
