FROM python:3.11-slim
RUN python -m pip install --no-cache-dir pytest==8.4.2
COPY src/patchpilot/_pytest_worker.py /opt/patchpilot/worker.py
ENV PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTEST_ADDOPTS="-p no:cacheprovider"
USER 65534:65534
WORKDIR /repo
ENTRYPOINT ["python", "-I", "/opt/patchpilot/worker.py", "--stdout"]
