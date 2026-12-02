# terra's clodia-tools image built from clodia-app's gateway/ (clodia-platform#788).
# Build context: the `gateway/` directory of a clodia-app checkout.
#
# It is clodia-tools' Dockerfile with one change: the dependencies come from
# `uv.lock` (clodia-app locks them, #773) instead of a requirements.txt that no
# longer exists. Same base, same system packages, same command.
FROM python:3.12.16-slim

WORKDIR /app

# Node.js + npx: needed to mount stdio MCP servers distributed through npm.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates gnupg restic sqlite3 git \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

# Dependencies before the code, for the layer cache: the locked versions exactly.
ARG UV_VERSION=0.13.10
COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir "uv==${UV_VERSION}" \
    && uv export --frozen --no-dev --no-emit-project --no-hashes -o /tmp/requirements.txt -q \
    && pip install --no-cache-dir -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt

COPY . .

EXPOSE 7849

CMD ["python3", "cli.py", "--http", "--port", "7849"]
