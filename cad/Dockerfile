# 09-Dec: the STEP reader of the Cost Estimator (the docker-compose service mi-cad): cad/service.py + CadQuery
# (OpenCascade). Its own small image, so the website's image stays without the heavy CAD libraries.
# CadQuery comes as pip wheels (cadquery-ocp 7.9.3 has manylinux x86_64 wheels for python 3.11, checked 09-Dec
# with a pip resolve) - no conda needed. Bookworm: glibc 2.36, enough for those wheels. OpenCascade / VTK
# load a few system libraries (OpenGL, X11 render) even without a screen: those are the apt packages below.
FROM python:3.11-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglu1-mesa libglib2.0-0 libxrender1 libxext6 libsm6 \
       libx11-6 libgomp1 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt \
    && python -c "import cadquery; print('cadquery', cadquery.__version__)"
COPY service.py /app/
RUN useradd --uid 10002 --create-home cad
USER cad
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s --start-period=30s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"
CMD ["python", "service.py", "--host", "0.0.0.0", "--port", "8000"]
