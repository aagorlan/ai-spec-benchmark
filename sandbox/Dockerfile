# Linux amd64. Only the files under sandbox/ enter this build.
FROM python@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14
ENV LANG=C.UTF-8 PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    OPENSPEC_TELEMETRY=0 DO_NOT_TRACK=1 CI=1 NO_COLOR=1
RUN apt-get update -qq && apt-get install -y --no-install-recommends git ripgrep ca-certificates curl xz-utils && \
    rm -rf /var/lib/apt/lists/*
RUN --mount=type=secret,id=trust \
    ca=/etc/ssl/certs/ca-certificates.crt; if [ -f /run/secrets/trust ]; then ca=/run/secrets/trust; fi; \
    curl --cacert "$ca" -fsSLo /tmp/node.tar.xz https://nodejs.org/dist/v24.12.0/node-v24.12.0-linux-x64.tar.xz && \
    echo 'bdebee276e58d0ef5448f3d5ac12c67daa963dd5e0a9bb621a53d1cefbc852fd  /tmp/node.tar.xz' | sha256sum -c - && \
    tar -xf /tmp/node.tar.xz -C /usr/local --strip-components=1 && rm /tmp/node.tar.xz && \
    NODE_EXTRA_CA_CERTS="$ca" npm install --global --no-fund --no-audit @openai/codex@0.180.0 @fission-ai/openspec@2.4.2 && \
    npm cache clean --force && codex --version && openspec --version
RUN --mount=type=secret,id=trust \
    ca=/etc/ssl/certs/ca-certificates.crt; if [ -f /run/secrets/trust ]; then ca=/run/secrets/trust; fi; \
    pip install --cert "$ca" --no-cache-dir specify-cli==1.5.1 && specify version
COPY --chmod=0555 bridge.py setup.sh /opt/bench/
ENV HOME=/home/bench CODEX_HOME=/home/bench/.codex
WORKDIR /app
USER 1000:1000
CMD ["python", "-I", "/opt/bench/bridge.py"]
