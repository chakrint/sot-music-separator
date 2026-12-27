FROM runpod/base:0.6.2-cuda12.1.0

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libsndfile1 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir runpod "audio-separator[gpu]" demucs requests

COPY handler.py /handler.py

CMD ["python3", "-u", "/handler.py"]
