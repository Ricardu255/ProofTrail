FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY examples ./examples
COPY docs ./docs
COPY benchmarks ./benchmarks

RUN pip install --no-cache-dir ".[postgres]"

EXPOSE 8787
CMD ["prooftrail", "serve", "--host", "0.0.0.0", "--port", "8787", "--no-open"]
