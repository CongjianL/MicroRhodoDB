import { useEffect, useId, useState } from "react";

export function PercentFilter({ label, visibleLabel, value, allowEmpty = false, onChange, testId }: {
  label: string;
  visibleLabel?: string;
  value: string;
  allowEmpty?: boolean;
  onChange: (value: string) => void;
  testId?: string;
}) {
  const id = useId();
  const [draft, setDraft] = useState(value);
  const [invalid, setInvalid] = useState(false);
  useEffect(() => {
    setDraft(value);
    setInvalid(false);
  }, [value]);

  return <div className={visibleLabel ? "text-sm" : "grid gap-1 text-sm font-medium"}>
    <label htmlFor={id}>
      {visibleLabel ? <><span className="sr-only">{label}</span><span aria-hidden="true">{visibleLabel}</span></> : label}
    </label>
    <input id={id} className={visibleLabel ? "field ml-1 inline-block w-20" : "field"} data-testid={testId}
      type="number" min={0} max={100} step="any" required={!allowEmpty} placeholder={allowEmpty ? "Any" : undefined}
      value={draft} aria-invalid={invalid || undefined} aria-describedby={invalid ? `${id}-error` : undefined}
      onChange={({ currentTarget }) => {
        const { value, validity } = currentTarget;
        setDraft(value);
        setInvalid(!validity.valid);
        if (validity.valid) onChange(value);
      }} />
    <p id={`${id}-error`} aria-live="polite" className={invalid ? "text-xs text-ink-2" : "sr-only"}>
      {invalid ? "Enter a number from 0 to 100." : ""}
    </p>
  </div>;
}
