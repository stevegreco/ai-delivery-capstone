# Runs tests nobody has read. The versions match uv.lock, and a test checks that they still do.
FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
RUN pip install --no-cache-dir pytest==9.2.0 pluggy==1.7.0 iniconfig==2.3.1 packaging==26.3 pygments==2.21.0
COPY pytest.ini promise_labels.py /runner/
ENV PYTHONPATH=/work:/runner PYTHONDONTWRITEBYTECODE=1
WORKDIR /work
