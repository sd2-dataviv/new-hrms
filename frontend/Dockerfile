
FROM node:22-alpine AS build

WORKDIR /app


COPY package.json package-lock.json ./
# Retry flaky registry downloads instead of failing the whole build.
RUN npm ci --no-audit --no-fund --fetch-retries=5 --fetch-retry-mintimeout=20000 --fetch-retry-maxtimeout=120000

COPY . .


# Empty = the browser calls the same origin that served the page (nginx forwards
# /api; see src/services/config.js). Set it only to point at a different host.
ARG VITE_API_URL=
ENV VITE_API_URL=$VITE_API_URL

RUN npm run build


# Serve the build with nginx, which also forwards /api, /mcp and /iclock to the
# backend (see nginx.conf). The browser then only talks to this container, so
# no CORS and no need for port 8020 to be reachable from users' machines.
# 35 B6: a supported Alpine, patched at build
FROM nginx:stable-alpine
RUN apk upgrade --no-cache

ENV BACKEND_URL=http://hr-backend:8020
# Who may show the app in a frame (CSP frame-ancestors; clickjacking).
# 'self' = nobody else. To embed it in another site, list that origin too, e.g.
# FRAME_ANCESTORS="'self' https://portal.example.com".
ENV FRAME_ANCESTORS="'self'"
# Stage 4: off = plain HTTP on 5175 (dev / test stacks, unchanged); files = HTTPS on 443 with
# the certificate mounted at /etc/nginx/certs/tls.crt + tls.key; proxy = HTTP on 80 behind the
# client's own TLS proxy. ICLOCK_ALLOW limits /iclock to the factory network. All settings:
# docker/05-hrms-mode.sh.
ENV TLS_MODE=off     ICLOCK_ALLOW=all

# At start: 05-hrms-mode.sh writes the mode's pieces, then the image's own
# 05-hrms-mode.sh turns BACKEND_URL into $hrms_backend (looked up again at run time); the template uses it.
COPY docker/05-hrms-mode.sh /docker-entrypoint.d/05-hrms-mode.sh
RUN chmod +x /docker-entrypoint.d/05-hrms-mode.sh && mkdir -p /etc/nginx/hrms /etc/nginx/certs
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html

# 35 B6: nginx runs as the nginx user (Docker lets it bind 80 / 443); it writes only its config, cache and pid
RUN sed -i -e '/^user /d' -e 's#^pid .*#pid /tmp/nginx.pid;#' /etc/nginx/nginx.conf  && chown -R nginx:nginx /etc/nginx/conf.d /etc/nginx/hrms /var/cache/nginx
USER nginx

EXPOSE 5175 80 443
