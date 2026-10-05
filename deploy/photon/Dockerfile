FROM eclipse-temurin:21-jre-jammy
ARG PHOTON_VERSION=1.3.0
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && curl --fail --location --retry 3 "https://github.com/komoot/photon/releases/download/${PHOTON_VERSION}/photon-${PHOTON_VERSION}.jar" -o /opt/photon.jar \
    && useradd --uid 10001 --create-home photon \
    && mkdir /data && chown photon:photon /data
USER photon
WORKDIR /data
ENV JAVA_TOOL_OPTIONS="-Xms256m -Xmx1g"
EXPOSE 2322
CMD ["java", "-jar", "/opt/photon.jar", "serve", "-listen-ip", "0.0.0.0"]
