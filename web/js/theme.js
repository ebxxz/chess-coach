// Runs before first paint so a saved theme never flashes.
try {
  const t = localStorage.getItem('coach.theme');
  if (t === 'light' || t === 'dark') document.documentElement.dataset.theme = t;
} catch { /* storage blocked: follow the system */ }
