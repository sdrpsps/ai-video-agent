FROM node:22-bookworm-slim

ARG HYPERFRAMES_VERSION=0.9.19
ARG GSAP_VERSION=3.15.0

LABEL org.opencontainers.image.title="AI Video HyperFrames Sandbox" \
      org.opencontainers.image.version="1.0.0" \
      ai.video.hyperframes.version="${HYPERFRAMES_VERSION}" \
      ai.video.gsap.version="${GSAP_VERSION}"

# 后续审核截图与最终渲染共用这一个镜像：
# Chromium 负责逐帧截图，FFmpeg 负责编码与音频混流，Noto 字体保证中文与 emoji 可用。
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        chromium \
        ffmpeg \
        fontconfig \
        fonts-noto-cjk \
        fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/*

# 使用 Debian 提供的 Chromium，禁止 Puppeteer 在 npm 安装阶段重复下载浏览器。
ENV PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium \
    PUPPETEER_SKIP_DOWNLOAD=true

# 构建镜像时联网下载并冻结版本。
RUN npm install --global \
        "hyperframes@${HYPERFRAMES_VERSION}" \
        "gsap@${GSAP_VERSION}" \
    && mkdir -p /opt/course-assets /opt/course/bin /workspace/video-project \
    && cp "$(npm root --global)/gsap/dist/gsap.min.js" \
        /opt/course-assets/gsap.min.js \
    && npm cache clean --force \
    && hyperframes --version \
    && chromium --version \
    && ffmpeg -version | head -n 1

COPY docker/sandbox-probe.mjs /opt/course/bin/sandbox-probe.mjs

RUN chmod 0444 \
        /opt/course-assets/gsap.min.js \
        /opt/course/bin/sandbox-probe.mjs

WORKDIR /workspace/video-project
