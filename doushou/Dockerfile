# 赛安馆吉祥堂 · 择日系统 —— 通用运行环境镜像
# 一次构建，导出为 .tar，可在任何装了 Docker 的环境离线安装运行。
# 基础镜像自带 Python 3.11；所有依赖（含 sxtwl 天文历 C 扩展）在构建时装好，
# 用户机器不需要装 Python、不需要联网装依赖、不受操作系统差异影响。
FROM python:3.11-slim

LABEL org.opencontainers.image.title="赛安馆吉祥堂 择日系统"
LABEL org.opencontainers.image.description="大六壬 / 炉传斗首 / 八字 / 神煞 择日系统"
LABEL org.opencontainers.image.version="2026-11-13"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=Asia/Shanghai \
    PORT=8600

WORKDIR /app

# 先装依赖（利用 Docker 层缓存，改代码不必重装依赖）
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# 拷入运行体（后端代码 + data 数据 + static 前端）
COPY . /app

# 数据卷：把整套系统源码/数据固化在镜像内；运行时只读即可，无需外部挂载
EXPOSE 8600

# 健康检查：供 docker / 编排工具判定服务是否正常
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8600/health', timeout=4)" || exit 1

# 直接以 uvicorn 起服务（前端 BASE="" 同源，/app/ 与 /api/ 同端口）
CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8600", "--log-level", "warning"]
