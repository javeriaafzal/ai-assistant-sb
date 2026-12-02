(() => {
  const legacy = document.currentScript
  if (!legacy) return
  const loader = document.createElement('script')
  loader.src = new URL('/widget-v1.js', legacy.src).href
  loader.dataset.businessId = legacy.dataset.business ?? ''
  loader.async = true
  document.head.append(loader)
})()
