FROM ubuntu:22.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    build-essential openmpi-bin libopenmpi-dev autoconf automake libtool libtool-bin libltdl-dev git cmake ninja-build \
    ca-certificates pkg-config python3-dev python3-pip python3-distutils python3-six \
    libboost-dev libboost-regex-dev zlib1g-dev libprotobuf-dev protobuf-compiler libprotoc-dev \
    libpng-dev libelf-dev libcapstone-dev libunwind-dev \
    m4 file && rm -rf /var/lib/apt/lists/*
RUN python3 -m pip install --no-cache-dir scons==4.8.1
