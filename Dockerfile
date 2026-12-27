FROM runpod/pytorch:2.4.0-py3.11-cuda12.4.1-devel-ubuntu22.04

ENV PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libsndfile1 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir runpod "audio-separator[gpu]" demucs requests

COPY handler.py /handler.py

ENTRYPOINT []
CMD ["python", "-u", "/handler.py"]
