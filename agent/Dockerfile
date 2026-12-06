ARG NODE_IMAGE=node:24-bookworm-slim
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.12.18
ARG KALI_IMAGE=kalilinux/kali-rolling:latest
FROM ${NODE_IMAGE} AS web
WORKDIR /build
COPY web/package*.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM ${UV_IMAGE} AS uv

FROM ${KALI_IMAGE}
ARG BASE_PACKAGES="python3 python3-venv ca-certificates curl dnsutils jq file git ripgrep openssh-client"
ARG PENTEST_PACKAGES="nmap whois whatweb nikto sqlmap gobuster ffuf hydra john binutils radare2 gdb binwalk checksec wordlists dirb python3-pwntools python3-ropgadget python3-unicorn python3-capstone python3-requests python3-flask patchelf"
ARG EXTRA_PACKAGES=""
ARG PWN_EXTRA=""
ARG KALI_MIRROR=http://http.kali.org/kali
ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    KALI_DATA_DIR=/data \
    KALI_WORKSPACE_DIR=/workspace \
    KALI_WEB_DIR=/app/web/dist
# 基础环境 + 渗透 / CTF 工具链。EXTRA_PACKAGES 用于追加软件包（如 seclists）。
# 代理不稳时 apt 下载容易中断，所以先只下载（-d）并最多重试三次，缓存齐了再统一安装。
RUN printf 'Types: deb\nURIs: %s\nSuites: kali-rolling\nComponents: main contrib non-free non-free-firmware\nSigned-By: /usr/share/keyrings/kali-archive-keyring.gpg\n' "$KALI_MIRROR" > /etc/apt/sources.list.d/kali.sources \
    && apt-get -o Acquire::Retries=5 -o Acquire::http::Timeout=30 update \
    && for attempt in 1 2 3; do \
        apt-get -o Acquire::Retries=5 -o Acquire::http::Timeout=30 install -y --no-install-recommends -d \
            ${BASE_PACKAGES} ${PENTEST_PACKAGES} ${EXTRA_PACKAGES} && break; \
        echo "apt 下载中断，第 $attempt 次重试"; sleep 15; \
    done \
    && apt-get -o Acquire::Retries=5 -o Acquire::http::Timeout=30 install -y --no-install-recommends \
        ${BASE_PACKAGES} ${PENTEST_PACKAGES} ${EXTRA_PACKAGES} \
    && rm -rf /var/lib/apt/lists/* \
    && if [ -f /usr/share/wordlists/rockyou.txt.gz ]; then \
        gunzip -c /usr/share/wordlists/rockyou.txt.gz > /usr/share/wordlists/rockyou.txt; \
    fi \
    && useradd --uid 1000 --create-home toolbox \
    && mkdir /data /workspace && chown toolbox:toolbox /data /workspace
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
# 追加 Python 库到容器系统 Python，例如 PWN_EXTRA=angr。
RUN if [ -n "$PWN_EXTRA" ]; then \
        uv pip install --python /usr/bin/python3 --break-system-packages $PWN_EXTRA; \
    fi
COPY config/runtime-packages.json ./config/runtime-packages.json
COPY scripts/install_toolchain.py ./scripts/install_toolchain.py
COPY server/apt_packages.py ./server/apt_packages.py
RUN /usr/bin/python3 scripts/install_toolchain.py config/runtime-packages.json
COPY server/ ./server/
COPY tools/ ./tools/
COPY scripts/ ./scripts/
COPY config/ ./config/
COPY --from=web /build/dist ./web/dist
ENV PATH="/app/.venv/bin:$PATH"
USER toolbox
RUN python /app/scripts/check_tools.py
ENTRYPOINT ["python", "/app/scripts/container_entrypoint.py"]
EXPOSE 8765
HEALTHCHECK --interval=20s --timeout=3s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8765/health',timeout=2)"
CMD ["python", "-m", "server"]
