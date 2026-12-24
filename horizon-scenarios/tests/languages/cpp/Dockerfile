FROM debian:stable-slim
RUN apt-get update && apt-get install -y --no-install-recommends g++
COPY strategy.cpp /build/
RUN g++ -O2 -std=c++17 -o /usr/local/bin/strategy /build/strategy.cpp
