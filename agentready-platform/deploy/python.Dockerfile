# One image for every Python service: AgentReady, Cloud reader, CommerceFlow, KnowledgeCore and the gateway.
# Built from the repository root: docker compose build
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements-platform.txt pyproject.toml README.md ./
COPY src ./src
COPY sandbox ./sandbox
COPY agentready-cloud ./agentready-cloud
COPY commerceflow-ai ./commerceflow-ai
COPY knowledgecore-ai ./knowledgecore-ai
COPY gateway ./gateway
COPY deploy ./deploy

# Editable installs keep each module's migrations, corpus and fixtures next to its code.
RUN pip install --no-cache-dir -c requirements-platform.txt \
        -e . -e ./agentready-cloud -e ./commerceflow-ai -e ./knowledgecore-ai -e ./gateway \
    && useradd --create-home --uid 10001 app \
    && mkdir -p /run/platform /data/watch /app/.platform/watch /app/commerceflow-ai/evals/results \
    && chown app:app /run/platform /data/watch /app/.platform/watch /app/commerceflow-ai/evals/results

USER app
