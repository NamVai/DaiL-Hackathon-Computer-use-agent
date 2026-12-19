FROM mcr.microsoft.com/playwright/python:v1.51.0-noble

USER root
RUN apt-get update && apt-get install -y --no-install-recommends \
    xvfb fluxbox x11vnc novnc websockify xdotool scrot wmctrl x11-utils \
    curl jq poppler-utils libreoffice x11-apps && \
    apt-get clean && rm -rf /var/lib/apt/lists/*

RUN useradd -m -d /home/agent -s /bin/bash agent
WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY . /app
RUN mkdir -p /app/data /home/agent/Desktop /home/agent/Downloads && \
    chown -R agent:agent /app /home/agent

USER agent
ENV HOME=/home/agent DISPLAY=:99
EXPOSE 8000 5900 6080
ENTRYPOINT ["/app/sandbox_docker/entrypoint.sh"]
