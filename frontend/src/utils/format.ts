/** Renders template items, evidence and references that may be strings or objects without leaking `[object Object]`. */
export function formatItem(item: unknown): string {
  if (item == null) return '–';
  if (typeof item === 'string' || typeof item === 'number' || typeof item === 'boolean') return String(item);
  if (Array.isArray(item)) return item.map(formatItem).join(', ');
  const o = item as Record<string, unknown>;
  const head = o.name ?? o.title ?? o.label ?? o.id ?? o.element_id ?? o.reference;
  if (o.source && o.target) return `${formatItem(o.source)} → ${formatItem(o.target)}${o.protocol ? ` (${formatItem(o.protocol)})` : ''}`;
  const rest = Object.entries(o)
    .filter(([k, v]) => !['name', 'title', 'label', 'id'].includes(k) && v != null && v !== '' && !(Array.isArray(v) && !v.length))
    .map(([k, v]) => `${k.replace(/_/g, ' ')}: ${formatItem(v)}`);
  return [head != null ? formatItem(head) : null, rest.length ? `(${rest.join('; ')})` : null].filter(Boolean).join(' ');
}
