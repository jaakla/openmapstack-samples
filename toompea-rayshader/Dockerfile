FROM rocker/r2u@sha256:7eb011a04b5f3d6d8130cd954fe2f42b648bf7e378de3eb3af9e5487a73ce23f
ENV DEBIAN_FRONTEND=noninteractive RGL_USE_NULL=TRUE
COPY apt-packages.lock /tmp/apt-packages.lock
RUN apt-get update && xargs -r apt-get install -y --no-install-recommends < /tmp/apt-packages.lock \
    && rm -rf /var/lib/apt/lists/*
COPY . /poc
RUN Rscript /poc/install-locked.R /poc/renderer-packages.lock.json /poc/.runtime-packages
WORKDIR /poc
CMD ["Rscript", "render.R"]
