export function SearchInput({
  value,
  onChange,
  placeholder,
}: {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
}) {
  return (
    <input
      aria-label={placeholder ?? "Search"}
      value={value}
      placeholder={placeholder}
      onChange={(event) => onChange(event.target.value)}
      className="w-full max-w-md rounded-xl border border-line bg-page px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-brand/30"
    />
  );
}
