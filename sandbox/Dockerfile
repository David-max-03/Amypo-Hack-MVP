# AmyPO answer sandbox. Generated code runs ONLY in containers made from this image,
# started by the backend with: no network, read-only filesystem (a 16 MB /tmp only),
# memory / CPU / process limits, all capabilities dropped, no-new-privileges, an
# unprivileged user, an empty environment and nothing from the host mounted.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
RUN pip install "sympy==1.14.0" && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin sandbox
COPY runner.py /sandbox/runner.py
USER 10001
WORKDIR /tmp
ENTRYPOINT ["python3", "-I", "/sandbox/runner.py"]
