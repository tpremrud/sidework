// Ink can deliver several keys before React has repainted a newly edited value.
export function holdForRead(flag) {
  if (flag.current) return;
  flag.current = true;
  queueMicrotask(() => { flag.current = false; });
}

export function navigationKey(key) {
  return key.home || key.end || key.pageUp || key.pageDown ||
    key.leftArrow || key.rightArrow || key.upArrow || key.downArrow;
}
