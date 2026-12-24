FROM debian:stable-slim
RUN apt-get update && apt-get install -y --no-install-recommends rustc
COPY strategy.rs /build/
RUN rustc -O -o /usr/local/bin/strategy /build/strategy.rs
