(() => {
  const script = document.currentScript
  const business = script?.dataset.businessId || script?.dataset.business
  if (!/^[a-z0-9][a-z0-9-]{0,63}$/.test(business || '')) return
  const url = new URL('/', script.src)
  if (!['http:', 'https:'].includes(url.protocol) || url.origin === location.origin) return
  url.searchParams.set('business', business)
  const id = 'assistant-widget-' + business
  function mount() {
    if (document.getElementById(id)) return
    const frame = document.createElement('iframe')
    frame.id = id
    frame.title = 'Customer support assistant'
    frame.src = url.href
    frame.setAttribute('sandbox', 'allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox')
    frame.referrerPolicy = 'no-referrer'
    Object.assign(frame.style, {
      position: 'fixed', right: '12px', bottom: '12px', zIndex: '2147483000',
      border: '0', width: '215px', height: '65px',
    })
    window.addEventListener('message', event => {
      if (event.origin !== url.origin || event.source !== frame.contentWindow) return
      if (event.data?.type === 'assistant:ready') {
        frame.contentWindow.postMessage({ type: 'assistant:initialize' }, url.origin)
      }
      if (event.data?.type === 'assistant:resize' && typeof event.data.open === 'boolean') {
        frame.style.left = event.data.position === 'left' ? '12px' : 'auto'
        frame.style.right = event.data.position === 'left' ? 'auto' : '12px'
        frame.style.width = event.data.open ? 'min(420px, calc(100vw - 24px))' : '215px'
        frame.style.height = event.data.open ? 'min(650px, calc(100dvh - 24px))' : '65px'
      }
    })
    document.body.append(frame)
  }
  if (document.body) mount()
  else document.addEventListener('DOMContentLoaded', mount, { once: true })
})()
