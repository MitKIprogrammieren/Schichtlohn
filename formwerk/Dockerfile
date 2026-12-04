# Formwerk – Großformat-Generator
FROM rust:1-slim-bookworm AS build
# Manifold (fester Schnittkern) wird aus dem Quelltext gebaut
RUN apt-get update && apt-get install -y --no-install-recommends cmake make g++ git ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY Cargo.toml Cargo.lock ./
COPY src ./src
COPY static ./static
RUN cargo build --release

FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends libstdc++6 && rm -rf /var/lib/apt/lists/*
COPY --from=build /src/target/release/formwerk /usr/local/bin/formwerk
ENV FORMWERK_DATA=/data PORT=8097
VOLUME /data
EXPOSE 8097
HEALTHCHECK --interval=60s --timeout=5s CMD ["/bin/sh", "-c", "exec 3<>/dev/tcp/127.0.0.1/8097 || exit 1"]
CMD ["formwerk"]
