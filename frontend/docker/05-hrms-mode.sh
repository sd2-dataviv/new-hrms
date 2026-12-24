#!/bin/sh
# HRMS (Stage 4): write the mode-dependent nginx pieces before the image's
# 20-envsubst-on-templates.sh renders /etc/nginx/templates/default.conf.template
# (frontend/nginx.conf). Runs at every container start; a bad setting stops the
# container with a clear message instead of starting an unsafe server.
#
# Settings (container environment):
#   TLS_MODE        off (default) | files | proxy
#                     off    plain HTTP on LISTEN_PORT (default 5175): dev / test stacks
#                     files  HTTPS on 443 with /etc/nginx/certs/tls.crt + tls.key (mounted);
#                            port 80 answers /iclock (biometric machines are often HTTP only)
#                            and redirects everything else to HTTPS; HSTS
#                     proxy  plain HTTP on 80; the client's own reverse proxy / load balancer
#                            in front terminates TLS (backend TRUSTED_PROXY_HOPS=2); HSTS
#   LISTEN_PORT     TLS_MODE=off only (default 5175)
#   SERVER_NAME     nginx server_name (default _ = any name)
#   PUBLIC_HTTPS_PORT  files mode: the HTTPS port users reach, if not 443 (for the redirect)
#   HSTS_MAX_AGE    seconds (default 31536000 = 1 year; 0 = no HSTS header; TLS_MODE=off: only when set)
#   HSTS_INCLUDE_SUBDOMAINS  true to add includeSubDomains (default false)
#   CLOUDFLARE_ANALYTICS  on to allow Cloudflare's Web Analytics beacon in the CSP (default off)
#   ICLOCK_ALLOW    who may push biometric punches to /iclock and /api/iclock: "all"
#                   (default) or IPs / CIDRs separated by commas or spaces, e.g.
#                   "10.20.0.0/16, 192.168.1.50". Everyone else gets 403.
#   REAL_IP_FROM    proxy mode: the proxy's IP / CIDR(s). nginx then takes the client's
#                   address from X-Forwarded-For, so ICLOCK_ALLOW sees the machine, not the proxy.
#   FRAME_ANCESTORS CSP frame-ancestors (default 'self'; the Dockerfile sets it)
#   CSP_MODE        enforce (default) or report (the full policy only reported in the console)
set -eu

OUT=/etc/nginx/hrms
CERT=/etc/nginx/certs/tls.crt
KEY=/etc/nginx/certs/tls.key
mkdir -p "$OUT"

fail() { echo "05-hrms-mode.sh: $*" >&2; exit 1; }

TLS_MODE=$(printf '%s' "${TLS_MODE:-off}" | tr 'A-Z' 'a-z')
LISTEN_PORT="${LISTEN_PORT:-5175}"
SERVER_NAME="${SERVER_NAME:-_}"
HSTS_ASKED="${HSTS_MAX_AGE:-0}"
HSTS_MAX_AGE="${HSTS_MAX_AGE:-31536000}"
ICLOCK_ALLOW="${ICLOCK_ALLOW:-all}"
REAL_IP_FROM="${REAL_IP_FROM:-}"
FRAME_ANCESTORS="${FRAME_ANCESTORS:-'self'}"
PUBLIC_HTTPS_PORT="${PUBLIC_HTTPS_PORT:-443}"

# Nothing from the environment may break out of its directive.
case "$FRAME_ANCESTORS" in *'"'*|*';'*|*'{'*|*'}'*) fail "FRAME_ANCESTORS has a forbidden character (\" ; { })";; esac
printf '%s' "$SERVER_NAME" | grep -Eq '^[A-Za-z0-9_.* -]+$' || fail "SERVER_NAME '$SERVER_NAME' is not a host name list"
printf '%s' "$LISTEN_PORT" | grep -Eq '^[0-9]{1,5}$' || fail "LISTEN_PORT must be a number"
printf '%s' "$PUBLIC_HTTPS_PORT" | grep -Eq '^[0-9]{1,5}$' || fail "PUBLIC_HTTPS_PORT must be a number"
printf '%s' "$HSTS_MAX_AGE" | grep -Eq '^[0-9]+$' || fail "HSTS_MAX_AGE must be a number of seconds"
BACKEND_URL="${BACKEND_URL:-http://hr-backend:8020}"
printf '%s' "$BACKEND_URL" | grep -Eq '^https?://[A-Za-z0-9_.-]+(:[0-9]{1,5})?$' || fail "BACKEND_URL must be http(s)://host[:port]"
# the container's DNS (Docker: 127.0.0.11); nginx asks it again, so a recreated backend (new IP) is found
DNS=$(awk '/^nameserver/ {print $2; exit}' /etc/resolv.conf 2>/dev/null || true)
DNS="${DNS:-127.0.0.11}"
case "$DNS" in *:*) DNS="[$DNS]";; esac

# "a, b c" -> "a b c", every entry checked (in this shell, so a bad one stops the start)
addresses() {
    list=$(printf '%s' "$1" | tr ',' ' ')
    for a in $list; do
        printf '%s' "$a" | grep -Eq '^[0-9A-Fa-f:.]+(/[0-9]{1,3})?$' || fail "'$a' is not an IP address or CIDR ($2)"
    done
    [ -n "$(printf '%s' "$list" | tr -d ' ')" ] || fail "$2 is empty"
}

[ -z "$REAL_IP_FROM" ] || addresses "$REAL_IP_FROM" REAL_IP_FROM
[ "$(printf '%s' "$ICLOCK_ALLOW" | tr 'A-Z' 'a-z')" = "all" ] || addresses "$ICLOCK_ALLOW" ICLOCK_ALLOW

# ── listen / TLS ───────────────────────────────────────────────────────────────
HSTS=""
case "$TLS_MODE" in
  off)
    printf 'listen %s;\nserver_name %s;\n' "$LISTEN_PORT" "$SERVER_NAME" > "$OUT/listen.conf"
    # behind a tunnel that ends HTTPS (Cloudflare): only when HSTS_MAX_AGE is set; browsers ignore it on plain HTTP
    if [ "$HSTS_ASKED" -gt 0 ]; then HSTS=yes; fi
    ;;
  proxy)
    {
      printf 'listen 80;\nserver_name %s;\n' "$SERVER_NAME"
      if [ -n "$REAL_IP_FROM" ]; then
        for a in $(printf '%s' "$REAL_IP_FROM" | tr ',' ' '); do echo "set_real_ip_from $a;"; done
        echo 'real_ip_header X-Forwarded-For;'
      fi
    } > "$OUT/listen.conf"
    if [ "$HSTS_MAX_AGE" -gt 0 ]; then HSTS=yes; fi
    ;;
  files)
    [ -s "$CERT" ] || fail "TLS_MODE=files needs the certificate at $CERT (mount TLS_CERT_PATH there)"
    [ -s "$KEY" ]  || fail "TLS_MODE=files needs the private key at $KEY (mount TLS_KEY_PATH there)"
    cat > "$OUT/listen.conf" <<EOF
listen 443 ssl;
http2 on;
server_name $SERVER_NAME;
ssl_certificate     $CERT;
ssl_certificate_key $KEY;
ssl_protocols TLSv1.2 TLSv1.3;
ssl_prefer_server_ciphers off;
ssl_session_cache shared:hrms_tls:10m;
ssl_session_timeout 1d;
ssl_session_tickets off;
EOF
    if [ "$HSTS_MAX_AGE" -gt 0 ]; then HSTS=yes; fi
    ;;
  *)
    fail "TLS_MODE must be off, files or proxy (got '$TLS_MODE')"
    ;;
esac

# ── security headers (server level, and again in locations with their own add_header) ──
{
  echo 'add_header X-Content-Type-Options "nosniff" always;'
  echo 'add_header Referrer-Policy "strict-origin-when-cross-origin" always;'
  echo 'add_header Cross-Origin-Opener-Policy "same-origin" always;'
  echo 'add_header Cross-Origin-Resource-Policy "same-origin" always;'
  echo 'add_header Permissions-Policy "camera=(self), geolocation=(self), microphone=(), payment=(), usb=()" always;'
  # 35 B7: the full policy is enforced; CSP_MODE=report only reports it (a quick way back)
  # CLOUDFLARE_ANALYTICS=on: allow the Web Analytics beacon Cloudflare adds to pages it serves
  CF_SCRIPT=""; CF_CONNECT=""
  case "$(printf '%s' "${CLOUDFLARE_ANALYTICS:-off}" | tr 'A-Z' 'a-z')" in
    on|true|1|yes) CF_SCRIPT=" https://static.cloudflareinsights.com"; CF_CONNECT=" https://cloudflareinsights.com" ;;
  esac
  FULL="default-src 'self'; script-src 'self'$CF_SCRIPT; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://tile.openstreetmap.org; font-src 'self' data:; connect-src 'self' wss://\$http_host ws://\$http_host$CF_CONNECT; media-src 'self' blob:; worker-src 'self'; frame-src 'self' blob: https://www.youtube-nocookie.com; form-action 'self'; frame-ancestors $FRAME_ANCESTORS; object-src 'none'; base-uri 'self'"
  case "$(printf '%s' "${CSP_MODE:-enforce}" | tr 'A-Z' 'a-z')" in
    report) echo "add_header Content-Security-Policy \"frame-ancestors $FRAME_ANCESTORS; object-src 'none'; base-uri 'self'\" always;"
            echo "add_header Content-Security-Policy-Report-Only \"$FULL\" always;" ;;
    *)      echo "add_header Content-Security-Policy \"$FULL\" always;" ;;
  esac
  if [ -n "$HSTS" ]; then
    case "$(printf '%s' "${HSTS_INCLUDE_SUBDOMAINS:-false}" | tr 'A-Z' 'a-z')" in
      true|1|yes) echo "add_header Strict-Transport-Security \"max-age=$HSTS_MAX_AGE; includeSubDomains\" always;" ;;
      *)          echo "add_header Strict-Transport-Security \"max-age=$HSTS_MAX_AGE\" always;" ;;
    esac
  fi
} > "$OUT/security-headers.conf"

# ── /iclock allow-list ──────────────────────────────────────────────────────────
if [ "$(printf '%s' "$ICLOCK_ALLOW" | tr 'A-Z' 'a-z')" = "all" ]; then
  echo '# ICLOCK_ALLOW=all: any address may push biometric punches (set it to the factory network)' > "$OUT/iclock-allow.conf"
else
  { for a in $(printf '%s' "$ICLOCK_ALLOW" | tr ',' ' '); do echo "allow $a;"; done; echo 'deny all;'; } > "$OUT/iclock-allow.conf"
fi

# ── http level: X-Forwarded-Proto for the backend, and files mode's port 80 ──────
{
  printf 'resolver %s valid=10s ipv6=off;\nmap $host $hrms_backend {\n    default %s;\n}\n' "$DNS" "$BACKEND_URL"
  if [ "$TLS_MODE" = "proxy" ]; then
    # the TLS proxy in front says whether the user came in over https
    printf 'map $http_x_forwarded_proto $hrms_forwarded_proto {\n    default $http_x_forwarded_proto;\n    "" $scheme;\n}\n'
  else
    printf 'map $scheme $hrms_forwarded_proto {\n    default $scheme;\n}\n'
  fi
  if [ "$TLS_MODE" = "files" ]; then
    if [ "$PUBLIC_HTTPS_PORT" = "443" ]; then target='https://$host$request_uri'; else target="https://\$host:$PUBLIC_HTTPS_PORT\$request_uri"; fi
    cat <<EOF
# TLS_MODE=files: port 80 sends people to HTTPS. Biometric machines (ADMS) often speak
# plain HTTP only, so /iclock keeps working here (still limited by ICLOCK_ALLOW).
server {
    listen 80;
    server_name $SERVER_NAME;
    server_tokens off;
    location /iclock/ {
        include $OUT/iclock-allow.conf;
        proxy_pass \$hrms_backend;
        proxy_http_version 1.1;
        proxy_set_header Host            \$host;
        proxy_set_header X-Real-IP       \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
    }
    location ^~ /api/iclock/ {
        include $OUT/iclock-allow.conf;
        proxy_pass \$hrms_backend;
        proxy_http_version 1.1;
        proxy_set_header Host            \$host;
        proxy_set_header X-Real-IP       \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
    }
    location / {
        return 301 $target;
    }
}
EOF
  fi
} > /etc/nginx/conf.d/00-hrms-mode.conf

echo "05-hrms-mode.sh: TLS_MODE=$TLS_MODE, /iclock allow: $ICLOCK_ALLOW, HSTS: ${HSTS:-no}"
