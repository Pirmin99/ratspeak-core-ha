FROM ghcr.io/home-assistant/base-debian:trixie@sha256:f64ce2354b2f73aedf2ee1530034adeb35de738bec88d30693c3c4ce36c7e9a9

ARG BUILD_ARCH
ARG BUILD_VERSION
ARG RATSPEAK_VERSION=1.0.3
# From checksums-headless.txt of the same release.
ARG SHA256_AARCH64=20b5e08c8bb7a19975fbcc0783832fa7f4ca0b0b9eab51f8fe5c1c9b49ef3faf
ARG SHA256_AMD64=c68ca6810e4ed08bb538fbc553174512a0018dca3c29bbba59258e3b26b72a3b

SHELL ["/bin/bash", "-euo", "pipefail", "-c"]

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates curl libasound2t64 libpcsclite1 libudev1 python3 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --user-group --no-create-home --home-dir /data/ratspeak \
        --shell /usr/sbin/nologin ratspeak

# The official headless release; nothing is compiled here.
RUN case "${BUILD_ARCH:-$(dpkg --print-architecture)}" in \
        aarch64|arm64) target=aarch64-unknown-linux-gnu; sum="${SHA256_AARCH64}" ;; \
        amd64|x86_64) target=x86_64-unknown-linux-gnu; sum="${SHA256_AMD64}" ;; \
        *) echo "unsupported architecture ${BUILD_ARCH}" >&2; exit 1 ;; \
    esac \
    && name="ratspeakd-v${RATSPEAK_VERSION}-${target}" \
    && curl -fsSL --retry 3 -o /tmp/ratspeak.tar.gz \
        "https://github.com/ratspeak/ratspeak-core/releases/download/v${RATSPEAK_VERSION}/${name}.tar.gz" \
    && echo "${sum}  /tmp/ratspeak.tar.gz" | sha256sum -c - \
    && mkdir /tmp/ratspeak \
    && tar -xzf /tmp/ratspeak.tar.gz -C /tmp/ratspeak --strip-components=1 --no-same-owner \
    && install -m 0755 /tmp/ratspeak/ratspeakd /tmp/ratspeak/ratspeakctl /usr/local/bin/ \
    && mkdir -p /usr/share/doc/ratspeak-core \
    && cp -R /tmp/ratspeak/LICENSE /tmp/ratspeak/NOTICE /tmp/ratspeak/third-party \
        /usr/share/doc/ratspeak-core/ \
    && rm -rf /tmp/ratspeak /tmp/ratspeak.tar.gz \
    && ratspeakd --version

COPY rootfs /
RUN chmod 0755 /etc/services.d/*/*

# Time for ratspeakd to close its database before s6 kills it.
ENV S6_SERVICES_GRACETIME=30000 PYTHONDONTWRITEBYTECODE=1

LABEL \
    io.hass.version="${BUILD_VERSION}" \
    io.hass.type="app" \
    io.hass.arch="aarch64|amd64"
