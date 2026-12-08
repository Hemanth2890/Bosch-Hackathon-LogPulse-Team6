# LogPulse images. One Dockerfile, two targets:
#
#   dashboard  Streamlit UI over data/published/ (light: streamlit, pandas, pyarrow, altair)
#   pipeline   the agents (Drain3, scikit-learn, ...): runs the Log Analysis Agent and
#              `integration.publish`, which writes data/published/ for the dashboard
#
# Normally built through docker-compose.yml:  docker compose up --build

FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app


# ---------------------------------------------------------------- dashboard
FROM base AS dashboard
COPY dashboard/requirements.txt dashboard/requirements.txt
RUN pip install -r dashboard/requirements.txt
COPY .streamlit .streamlit
COPY dashboard dashboard
# Baked-in copy of the published results, so the image works on its own.
# docker-compose mounts ./data/published over it, so a re-publish shows without a rebuild.
COPY data/published data/published
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')" || exit 1
CMD ["streamlit", "run", "dashboard/streamlit_app.py", \
     "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]


# ---------------------------------------------------------------- pipeline
FROM base AS pipeline
COPY requirements.txt requirements.txt
RUN pip install -r requirements.txt
# Code only. The events parquet files (Git LFS, 22 MB + 111 MB) are not baked in:
# docker-compose mounts the repository at /app, so the agents read ./events*.parquet and
# write data/processed/ and data/published/ on the host.
COPY schema.py openstack_adapter.py ./
COPY configs configs
COPY backend backend
COPY integration integration
COPY data/metadata data/metadata
CMD ["python", "-m", "integration.publish"]
