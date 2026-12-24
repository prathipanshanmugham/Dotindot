import * as React from "react"

import { cn } from "@/lib/utils"
import { isHalfTyped, lastDay, wholeYear } from "@/lib/dates"

const DATE_TYPES = ["date", "month", "datetime-local", "week"]

const PlainInput = React.forwardRef(({ className, type, ...props }, ref) => {
  return (
    <input
      type={type}
      className={cn(
        "flex h-9 w-full rounded-md border border-input bg-transparent px-3 py-1 text-base shadow-sm transition-colors file:border-0 file:bg-transparent file:text-sm file:font-medium file:text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-50 md:text-sm",
        className
      )}
      ref={ref}
      {...props} />
  );
})
PlainInput.displayName = "PlainInput"

// Typing 2026 into a date box makes the browser report the years 0002, 0020 and 0202 on the way. Those stay inside the box until the
// year is whole, so no page loads a report over two thousand years and no form keeps a half-typed date. "26" becomes 2026 on leaving the box.
const DateInput = React.forwardRef(({ value, onChange, onBlur, type, max, ...props }, ref) => {
  const [draft, setDraft] = React.useState(null)
  const change = (e) => {
    const v = e.target.value
    if (isHalfTyped(v)) { setDraft(v); return }
    setDraft(null)
    onChange?.(e)
  }
  const leave = (e) => {
    if (draft !== null) {
      const fixed = wholeYear(draft)
      setDraft(null)
      if (fixed && (!props.min || fixed >= props.min) && (!max || fixed <= max)) onChange?.({ ...e, target: { ...e.target, name: props.name, value: fixed }, currentTarget: { value: fixed } })
    }
    onBlur?.(e)
  }
  return <PlainInput {...props} ref={ref} type={type} max={max || lastDay(type)} value={draft ?? value} onChange={change} onBlur={leave} />
})
DateInput.displayName = "DateInput"

const Input = React.forwardRef((props, ref) => (DATE_TYPES.includes(props.type) && "value" in props ? <DateInput {...props} ref={ref} /> : <PlainInput {...props} ref={ref} />))
Input.displayName = "Input"

export { Input }
