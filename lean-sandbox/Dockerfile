FROM ubuntu:22.04

RUN apt-get update && apt-get install -y \
    curl git bash ca-certificates zstd \
    && rm -rf /var/lib/apt/lists/*
ENV ELAN_HOME=/root/.elan
ENV PATH=/root/.elan/bin:$PATH

RUN curl https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh -sSf | sh -s -- -y

WORKDIR /opt/proof-workspace

COPY projects/ /opt/proof-workspace/
RUN lake exe cache get

COPY run_lean.sh /usr/local/bin/run_lean.sh
RUN chmod +x /usr/local/bin/run_lean.sh


CMD ["bash"]
