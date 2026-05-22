# syntax=docker/dockerfile:1.7
FROM debian:bookworm

ENV PATH="/usr/lib/ccache:${PATH}" \
    CCACHE_DIR=/root/.cache/ccache

COPY ./conf/modules.conf /modules.conf

RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update && \
    DEBIAN_FRONTEND=noninteractive apt-get -y install \
      autoconf \
      automake \
      build-essential \
      ca-certificates \
      ccache \
      cmake \
      git \
      iproute2 \
      libavformat-dev \
      libcurl4-openssl-dev \
      libedit-dev \
      libevent-dev \
      libjpeg-dev \
      libldns-dev \
      liblua5.2-0 \
      liblua5.2-dev \
      libopus-dev \
      libpcre3-dev \
      libsndfile1-dev \
      libspeex-dev \
      libspeexdsp-dev \
      libsqlite3-dev \
      libssl-dev \
      libswresample-dev \
      libswscale-dev \
      libtiff5-dev \
      libxml2-dev \
      libxml2-utils \
      nano \
      net-tools \
      ntpdate \
      patch \
      pkg-config \
      sngrep \
      tcpdump \
      unixodbc-dev \
      unzip \
      uuid-dev \
      yasm \
      zlib1g-dev

RUN --mount=type=cache,target=/root/.cache/ccache,sharing=locked \
    cd /usr/src/ && \
    git clone --depth 100 --branch v2.0.7 https://github.com/signalwire/libks.git && \
    cd libks && \
    cmake . && cmake --build . --parallel "$(nproc)" && cmake --install . && \
    cd /usr/src/ && \
    git clone --depth 100 --branch v2.0.2 https://github.com/signalwire/signalwire-c.git && \
    cd signalwire-c && \
    cmake . && cmake --build . --parallel "$(nproc)" && cmake --install . && \
    cd /usr/src/ && \
    git clone --depth 1 --branch v1.13.17 https://github.com/freeswitch/sofia-sip.git && \
    cd sofia-sip && \
    ./bootstrap.sh && ./configure && make -j"$(nproc)" && make install && \
    cd /usr/src/ && \
    git clone https://github.com/freeswitch/spandsp.git && \
    cd spandsp && git checkout 0d2e6ac65e && \
    ./bootstrap.sh && ./configure && make -j"$(nproc)" && make install && \
    ldconfig

RUN --mount=type=cache,target=/root/.cache/ccache,sharing=locked \
    cd /usr/src/ && \
    git clone --depth 1 --branch v1.10.12 https://github.com/signalwire/freeswitch.git freeswitch && \
    cd freeswitch && \
    git config pull.rebase true && \
    cp /modules.conf /usr/src/freeswitch/modules.conf && \
    cd /usr/src/freeswitch && \
    ./bootstrap.sh -j && ./configure && make -j"$(nproc)" && make install && \
    ldconfig

RUN rm -rf /usr/local/freeswitch/conf/*
COPY conf /usr/local/freeswitch/conf.template

COPY freeswitch-entrypoint.sh /usr/local/bin/freeswitch-entrypoint.sh
RUN chmod +x /usr/local/bin/freeswitch-entrypoint.sh

ENTRYPOINT ["/usr/local/bin/freeswitch-entrypoint.sh"]
