# The interface is built here; Node does not reach the final image.
FROM node:24-slim AS ui
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

FROM python:3.13-slim

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends make && rm -rf /var/lib/apt/lists/*

# CPU-only build of the model runtime, and the small language package that is not on PyPI.
RUN pip install --no-cache-dir torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl

COPY pyproject.toml README.md LICENSE THIRD_PARTY_NOTICES.md Makefile ./
COPY veil ./veil
COPY --from=ui /build/veil/web ./veil/web
COPY evals ./evals
COPY tests ./tests
RUN pip install --no-cache-dir -e ".[dev]"

# The one network use: fetch the pinned model while building the image.
RUN python -m veil.model download
ENV OPENMED_OFFLINE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1

RUN useradd --create-home veil && cp -r /root/.cache /home/veil/ && chown -R veil:veil /home/veil/.cache && rm -rf /root/.cache
USER veil

# The server listens on 127.0.0.1 only, so run with host networking: docker run --rm --network host veil
CMD ["python", "-m", "veil.app"]
