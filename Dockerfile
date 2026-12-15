FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends \
    xvfb openbox xdotool wmctrl x11-utils imagemagick ffmpeg fonts-dejavu-core \
    libgtk-3-0 libasound2 libgl1 libgl1-mesa-dri libcurl4 libpulse0 libjack-jackd2-0 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY pyproject.toml README.md LICENSE NOTICE ./
COPY src ./src
RUN pip install --no-cache-dir . && useradd --create-home runner
USER runner
RUN mkdir -p /home/runner/.cache
WORKDIR /work
# Download the pinned binaries into the user's volume, never into image layers.
ENTRYPOINT ["reaper-sandbox-quick"]
CMD ["doctor"]
