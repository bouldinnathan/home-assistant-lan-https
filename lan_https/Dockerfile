FROM caddy:2.11.9-alpine

USER root
RUN apk add --no-cache python3 openssl ca-certificates

ARG BUILD_VERSION=0.1.0
ARG BUILD_ARCH
LABEL io.hass.version="${BUILD_VERSION}" \
      io.hass.type="app" \
      io.hass.arch="${BUILD_ARCH}"

COPY runtime.py /opt/lan-https/runtime.py
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /
EXPOSE 8080 8443
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=10s --start-period=120s --retries=3 \
  CMD ["python3", "/opt/lan-https/runtime.py", "--healthcheck"]
ENTRYPOINT ["python3", "/opt/lan-https/runtime.py"]
CMD []

