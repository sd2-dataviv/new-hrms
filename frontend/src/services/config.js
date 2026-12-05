/* Where the backend lives, as seen from the browser.
 *
 * Default: the same origin that served the page. The frontend container
 * (nginx) forwards /api and /mcp to the backend, and `npm run dev` does the
 * same through Vite's proxy — so it works however the app is opened
 * (localhost, LAN IP, machine name, public domain, HTTPS) with no CORS and no
 * need for port 8020 to be reachable from users' machines.
 *
 * Set VITE_API_URL at build time only to call a backend on a different host.
 */
export const API_BASE = import.meta.env.VITE_API_URL || ''
