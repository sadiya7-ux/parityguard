FROM ubuntu:26.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      gnucobol python3 python3-venv python3-pip ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt pytest
ENV PATH="/opt/venv/bin:$PATH"
COPY . .
RUN useradd -m runner && chown -R runner /app
USER runner
CMD ["python3", "run_eval.py", "--module", "CBACT04C", "--arm", "C"]
