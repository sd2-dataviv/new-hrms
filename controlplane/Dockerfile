# The HRMS control plane: a small FastAPI service that runs `docker compose` for each client stack.
FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
# the docker CLI and its compose plugin (it drives the host's Docker through the mounted socket)
COPY --from=docker:27-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker:27-cli /usr/local/libexec/docker/cli-plugins/docker-compose /usr/local/libexec/docker/cli-plugins/docker-compose
WORKDIR /cp
COPY requirements.txt .
RUN pip install --only-binary=:all: -r requirements.txt
COPY cp ./cp
EXPOSE 7100
CMD ["uvicorn", "cp.main:app", "--host", "0.0.0.0", "--port", "7100", "--proxy-headers"]
