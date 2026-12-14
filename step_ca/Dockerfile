FROM smallstep/step-ca:0.30.2

USER root
RUN apk add --no-cache python3 openssl

ARG BUILD_VERSION=0.1.0
ARG BUILD_ARCH
LABEL io.hass.version="${BUILD_VERSION}" \
      io.hass.type="app" \
      io.hass.arch="${BUILD_ARCH}"

COPY runtime.py /opt/step-ca/runtime.py
ENV STEPPATH=/data/step \
    CONFIGPATH=/data/step/config/ca.json \
    PWDPATH=/data/step/secrets/password \
    HOME=/data/step \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /
EXPOSE 9000
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
  CMD ["python3", "/opt/step-ca/runtime.py", "--healthcheck"]
ENTRYPOINT ["python3", "/opt/step-ca/runtime.py"]
CMD []

