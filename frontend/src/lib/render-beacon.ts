import { apiRequestHeaders } from '@/api/client'

let signaled = false

export function signalShellRendered(): void {
  if (signaled) return
  signaled = true
  const send = () => {
    // Raw fetch, not axios: this fires at SPA mount — before the desktop
    // exchange has run. The beacon route is public and needs no shell
    // proof; it still sends the §10 CSRF echo whenever a cookie jar from
    // a previous session exists. The desktop CSP variant is driven by the
    // server-set HttpOnly marker cookie, never a URL or storage token.
    void (async () => {
      await fetch('/api/v1/shell/rendered', {
        method: 'POST',
        headers: await apiRequestHeaders('/api/v1/shell/rendered', 'POST'),
      })
    })()
  }
  requestAnimationFrame(() => requestAnimationFrame(send))
}
