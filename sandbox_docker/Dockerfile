FROM mcr.microsoft.com/playwright/python:v1.51.0-noble

USER root
RUN apt-get update && apt-get install -y --no-install-recommends \
    xvfb fluxbox x11vnc novnc websockify xdotool scrot wmctrl x11-utils \
    curl jq poppler-utils libreoffice x11-apps \
    feh pcmanfm galculator audacious osmo zenity xterm \
    python3-tk pulseaudio alsa-utils ffmpeg espeak-ng xclip && \
    apt-get clean && rm -rf /var/lib/apt/lists/*

RUN useradd -m -d /home/agent -s /bin/bash agent
WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --break-system-packages --ignore-installed -r /app/requirements.txt

COPY . /app
RUN sed -i 's/\r$//' /app/sandbox_docker/entrypoint.sh /app/sandbox_docker/chromium-agent.sh && \
    chmod +x /app/sandbox_docker/entrypoint.sh && \
    cp /app/sandbox_docker/chromium-agent.sh /usr/local/bin/chromium-agent && \
    chmod +x /usr/local/bin/chromium-agent && \
    mkdir -p /app/data /home/agent/Desktop /home/agent/Downloads && \
    chown -R agent:agent /app /home/agent

USER agent
ENV HOME=/home/agent DISPLAY=:99
EXPOSE 8000 5900 6080
ENTRYPOINT ["/app/sandbox_docker/entrypoint.sh"]
