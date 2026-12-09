#!/bin/bash

#
# Copyright (C) 2026 BLS-ISP / ns8-okd Contributors
# SPDX-License-Identifier: GPL-3.0-or-later
#

set -euo pipefail

# Disable BuildKit OCI attestations for NS8 podman/add-module compatibility
export BUILDX_NO_DEFAULT_ATTESTATIONS=1

# Prepare variables
images=()
raw_repobase="${REPOBASE:-ghcr.io/${GITHUB_REPOSITORY_OWNER:-bls-isp}}"
repobase="$(printf '%s' "${raw_repobase}" | tr '[:upper:]' '[:lower:]')"
reponame="okd"
image_ref="${repobase}/${reponame}"

# Select container build engine (docker, podman, or buildah)
engine="${CONTAINER_ENGINE:-}"
if [[ -z "${engine}" ]]; then
    if command -v buildah >/dev/null 2>&1; then
        engine="buildah"
    elif command -v podman >/dev/null 2>&1; then
        engine="podman"
    elif command -v docker >/dev/null 2>&1; then
        engine="docker"
    else
        echo "Error: No supported container engine found (buildah, podman, or docker)." >&2
        exit 1
    fi
fi

# Pinned workload container images (must match Dockerfile, okd.systemd, and 20pull_images)
k3s_image="docker.io/rancher/k3s:v1.37.3-k3s1"
origin_console_image="quay.io/openshift/origin-console:4.22"
dex_image="ghcr.io/dexidp/dex:v2.46.1-distroless"
nfs_ganesha_image="docker.io/izdock/nfs-ganesha:15.12-25"

oci_source="https://github.com/BLS-ISP/ns8-okd"
oci_title="NethServer 8 OKD Module"
oci_description="Lightweight containerized Kubernetes (k3s) with OKD Web Console, OLM, Helm, and 1-click multi-node scaling for NethServer 8"
oci_vendor="BLS-ISP"
oci_licenses="GPL-3.0-or-later"
ns8_authorizations="traefik@any:routeadm node:fwadm cluster:accountconsumer"
ns8_images="${k3s_image} ${origin_console_image} ${dex_image} ${nfs_ganesha_image}"

# Helper to stage imageroot with stripped CRLF, cleaned pycache, and executable bits
stage_imageroot() {
    local dest_dir="$1"
    cp -a "${PWD}/imageroot" "${dest_dir}/imageroot"
    find "${dest_dir}/imageroot" -name "__pycache__" -type d -exec rm -rf {} +
    find "${dest_dir}/imageroot" -name "*.pyc" -delete
    find "${dest_dir}/imageroot" -type f -exec sed -i 's/\r$//' {} +
    chmod +x "${dest_dir}"/imageroot/actions/*/[0-9]*
    chmod +x "${dest_dir}"/imageroot/update-module.d/*
    chmod +x "${dest_dir}"/imageroot/bin/*
}

tmp_dir="$(mktemp -d)"
trap 'rm -rf "${tmp_dir}"' EXIT

case "${engine}" in
    buildah)
        if [[ "${SKIP_UI_BUILD:-0}" != "1" ]]; then
            echo "Building ns8-okd Cockpit UI..."
            podman run --rm \
                -v "${PWD}/ui:/usr/src/ui:Z" \
                -w /usr/src/ui \
                docker.io/library/node:22-alpine \
                sh -eu -c '
                    if [ -f package-lock.json ]; then
                        npm ci
                        npm run build
                    elif [ -f yarn.lock ]; then
                        yarn install --frozen-lockfile
                        yarn build
                    else
                        npm install
                        npm run build
                    fi
                '
        fi

        if [[ ! -d "${PWD}/ui/dist" ]]; then
            echo "Error: ui/dist directory not found. Run UI build first or unset SKIP_UI_BUILD." >&2
            exit 1
        fi

        stage_imageroot "${tmp_dir}"

        container="$(buildah from scratch)"
        buildah add "${container}" "${tmp_dir}/imageroot" /imageroot
        buildah add "${container}" "${PWD}/ui/dist" /ui
        buildah config \
            --entrypoint=/ \
            --label="org.opencontainers.image.source=${oci_source}" \
            --label="org.opencontainers.image.title=${oci_title}" \
            --label="org.opencontainers.image.description=${oci_description}" \
            --label="org.opencontainers.image.vendor=${oci_vendor}" \
            --label="org.opencontainers.image.licenses=${oci_licenses}" \
            --label="org.nethserver.name=${reponame}" \
            --label="org.nethserver.description=${oci_description}" \
            --label="org.nethserver.authorizations=${ns8_authorizations}" \
            --label="org.nethserver.tcp-ports-demand=5" \
            --label="org.nethserver.rootfull=1" \
            --label="org.nethserver.max-per-node=1" \
            --label="org.nethserver.min-core=3.0.0" \
            --label="org.nethserver.images=${ns8_images}" \
            "${container}"

        buildah commit "${container}" "${image_ref}"
        buildah rm "${container}"
        ;;

    docker|podman)
        if [[ "${SKIP_UI_BUILD:-0}" == "1" ]]; then
            if [[ ! -d "${PWD}/ui/dist" ]]; then
                echo "Error: ui/dist directory not found with SKIP_UI_BUILD=1." >&2
                exit 1
            fi
            stage_imageroot "${tmp_dir}"
            cp -a "${PWD}/ui/dist" "${tmp_dir}/ui"
            cat > "${tmp_dir}/Dockerfile" <<EOF
FROM scratch
COPY imageroot /imageroot
COPY ui /ui

LABEL org.opencontainers.image.source="${oci_source}" \
      org.opencontainers.image.title="${oci_title}" \
      org.opencontainers.image.description="${oci_description}" \
      org.opencontainers.image.vendor="${oci_vendor}" \
      org.opencontainers.image.licenses="${oci_licenses}" \
      org.nethserver.name="${reponame}" \
      org.nethserver.description="${oci_description}" \
      org.nethserver.authorizations="${ns8_authorizations}" \
      org.nethserver.tcp-ports-demand="5" \
      org.nethserver.rootfull="1" \
      org.nethserver.max-per-node="1" \
      org.nethserver.min-core="3.0.0" \
      org.nethserver.images="${ns8_images}"

ENTRYPOINT ["/"]
EOF
            "${engine}" build -t "${image_ref}" -f "${tmp_dir}/Dockerfile" "${tmp_dir}"
        else
            "${engine}" build -t "${image_ref}" -f "${PWD}/Dockerfile" "${PWD}"
        fi
        ;;

    *)
        echo "Error: Unsupported CONTAINER_ENGINE='${engine}'. Expected buildah, podman, or docker." >&2
        exit 1
        ;;
esac

images+=("${image_ref}")

# Export built image list for GitHub Actions or print local push instructions
if [[ -n "${CI:-}" ]]; then
    printf "images=%s\n" "${images[*]}" >> "${GITHUB_OUTPUT:-/dev/null}"
else
    printf "Publish the images with:\n\n"
    for image in "${images[@]}"; do
        if [[ "${engine}" == "buildah" ]]; then
            printf "  buildah push %s docker://%s:%s\n" "${image}" "${image}" "${IMAGETAG:-latest}"
        else
            printf "  %s tag %s %s:%s && %s push %s:%s\n" "${engine}" "${image}" "${image}" "${IMAGETAG:-latest}" "${engine}" "${image}" "${IMAGETAG:-latest}"
        fi
    done
    printf "\n"
fi
