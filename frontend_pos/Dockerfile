FROM node:24-alpine AS build

WORKDIR /app
COPY package.json yarn.lock ./
RUN yarn install --frozen-lockfile
COPY . .
RUN yarn build --configuration=production

FROM nginx:alpine
ARG HTTPS_LOCAL_IP=192.168.0.24
RUN apk add --no-cache openssl \
    && mkdir -p /etc/nginx/certs \
    && openssl req -x509 -nodes -days 3650 -newkey rsa:2048 \
      -keyout /etc/nginx/certs/local.key \
      -out /etc/nginx/certs/local.crt \
      -subj "/CN=localhost" \
      -addext "subjectAltName=DNS:localhost,IP:127.0.0.1,IP:${HTTPS_LOCAL_IP}"
COPY --from=build /app/dist/frontend_pos/browser /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
ARG API_UPSTREAM
COPY configure-nginx-upstream.sh /tmp/configure-nginx-upstream.sh
RUN sh /tmp/configure-nginx-upstream.sh "$API_UPSTREAM" && rm /tmp/configure-nginx-upstream.sh
COPY security-headers.conf /etc/nginx/snippets/security-headers.conf
EXPOSE 80
EXPOSE 443
CMD ["nginx", "-g", "daemon off;"]
