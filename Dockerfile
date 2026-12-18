FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    MUJOCO_GL=egl \
    PYOPENGL_PLATFORM=egl \
    SDL_VIDEODRIVER=dummy \
    MPLBACKEND=Agg \
    OMP_NUM_THREADS=2 \
    MKL_NUM_THREADS=2 \
    HF_HOME=/workspace/hf_cache \
    SKYEQL_WORKSPACE_DIR=/workspace/skyeql \
    SKYEQL_SUPERVISOR_PORT=8000 \
    SKYEQL_OR_DATA_COLLECTION=deny \
    SKYEQL_BLOCK_FRONTIER_MODELS=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir psutil mpmath

WORKDIR /app
COPY . /app

RUN chmod +x /app/start_pod.sh

EXPOSE 8000 9100 9105 9110

CMD ["/bin/bash", "/app/start_pod.sh"]
