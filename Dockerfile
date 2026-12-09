# syntax=docker/dockerfile:1

#
# Copyright (C) 2026 BLS-ISP / ns8-okd Contributors
# SPDX-License-Identifier: GPL-3.0-or-later
#

# Stage 1: Build NS8 Cockpit Vue/Carbon UI
FROM docker.io/library/node:22-alpine AS ui-builder
WORKDIR /usr/src/ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci
COPY ui/index.html ui/vite.config.js ./
COPY ui/public ./public
COPY ui/src ./src
RUN npm run build

# Stage 2: Normalize imageroot (strip CRLF, clean pycache, enforce chmod +x)
FROM docker.io/library/alpine:3.21 AS imageroot-prep
COPY imageroot /imageroot
RUN find /imageroot -name "__pycache__" -type d -exec rm -rf {} + && \
    find /imageroot -name "*.pyc" -delete && \
    find /imageroot -type f -exec sed -i 's/\r$//' {} + && \
    chmod +x /imageroot/actions/*/[0-9]* /imageroot/update-module.d/* /imageroot/bin/*

# Stage 3: Final NS8 scratch module image
FROM scratch
COPY --from=imageroot-prep /imageroot /imageroot
COPY --from=ui-builder /usr/src/ui/dist /ui

LABEL org.opencontainers.image.source="https://github.com/BLS-ISP/ns8-okd" \
      org.opencontainers.image.title="NethServer 8 OKD Module" \
      org.opencontainers.image.description="Lightweight containerized Kubernetes (k3s) with OKD Web Console, OLM, Helm, and 1-click multi-node scaling for NethServer 8" \
      org.opencontainers.image.vendor="BLS-ISP" \
      org.opencontainers.image.licenses="GPL-3.0-or-later" \
      org.nethserver.name="okd" \
      org.nethserver.description="Lightweight containerized Kubernetes (k3s) with OKD Web Console, OLM, Helm, and 1-click multi-node scaling for NethServer 8" \
      org.nethserver.authorizations="traefik@any:routeadm node:fwadm cluster:accountconsumer" \
      org.nethserver.tcp-ports-demand="5" \
      org.nethserver.rootfull="1" \
      org.nethserver.max-per-node="1" \
      org.nethserver.min-core="3.0.0" \
      org.nethserver.images="docker.io/rancher/k3s:v1.37.3-k3s1 quay.io/openshift/origin-console:4.22 ghcr.io/dexidp/dex:v2.46.1-distroless docker.io/izdock/nfs-ganesha:15.12-25"

ENTRYPOINT ["/"]
