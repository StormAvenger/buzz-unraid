# syntax=docker/dockerfile:1
# SPDX-License-Identifier: MIT
# Publication supplies an approved dependency image pinned by digest.
ARG DEPS_IMAGE
# Isolated Ubuntu compiler stage. No Cargo registry or compiler in runtime.
FROM ${DEPS_IMAGE} AS native
USER 0:0
RUN add-pkg rustc cargo gcc && rustc --version
COPY scripts/runtime/ /tmp/runtime/
RUN cd /tmp/runtime && cargo fetch --locked --target x86_64-unknown-linux-gnu \
    && cargo test --offline --locked && cargo build --release --offline --locked \
    && mkdir /tmp/crate-notices && cp Cargo.lock /tmp/crate-notices/ \
    && for crate in "${CARGO_HOME:-$HOME/.cargo}"/registry/src/*/*; do \
        dest="/tmp/crate-notices/$(basename "$crate")"; mkdir "$dest" || exit 1; \
        cp "$crate"/LICENSE* "$dest/" || exit 1; \
    done
COPY scripts/native.rs /tmp/native.rs
RUN rustc --edition 2021 --test /tmp/native.rs -o /tmp/native-tests && /tmp/native-tests
RUN rustc --edition 2021 -C opt-level=3 -C strip=symbols -C panic=abort /tmp/native.rs -o /tmp/buzz-native \
    && cp /usr/share/doc/rustc/copyright /tmp/rust-copyright

FROM ${DEPS_IMAGE} AS runtime
ARG IMAGE_VERSION=0.6.0-rc.1
ARG SOURCE_REVISION=unknown
ARG DEPENDENCY_KEY
ARG DEPENDENCY_SOURCES
LABEL org.stormavenger.buzz.dependency-key="${DEPENDENCY_KEY}" \
    org.stormavenger.buzz.dependency-sources="${DEPENDENCY_SOURCES}" \
    org.opencontainers.image.title="Buzz for Unraid" \
    org.opencontainers.image.source="https://github.com/StormAvenger/buzz-unraid" \
    org.opencontainers.image.revision="${SOURCE_REVISION}" \
    org.opencontainers.image.version="${IMAGE_VERSION}" \
    org.opencontainers.image.description="Buzz Early Access with CPU, NVIDIA and experimental Vulkan transcription"
COPY scripts/patch-buzz.py /opt/buzz/patch-buzz.py
RUN PYTHONDONTWRITEBYTECODE=1 /opt/venv/bin/python /opt/buzz/patch-buzz.py /opt/venv/lib/python3.12/site-packages
COPY rootfs/ /
COPY --from=native /tmp/runtime/target/release/buzz-runtime /opt/buzz/buzz-runtime
COPY --from=native /tmp/crate-notices/ /usr/share/buzz-container/licenses/crates/
COPY --from=native /tmp/buzz-native /opt/buzz/buzz-native
COPY --from=native /tmp/rust-copyright /usr/share/buzz-container/licenses/rust-copyright
COPY scripts/patch-web-ui.py /opt/buzz/patch-web-ui.py
RUN /opt/venv/bin/python /opt/buzz/patch-web-ui.py
COPY requirements/cu126/*.lock /usr/share/buzz-container/
COPY LICENSE THIRD_PARTY_NOTICES.md /usr/share/buzz-container/
COPY licenses/ /usr/share/buzz-container/licenses/
RUN test -x /usr/bin/timeout && test -x /usr/bin/vulkaninfo \
    && chmod +x /startapp.sh /etc/cont-init.d/55-buzz-storage.sh /etc/cont-init.d/56-buzz-status.sh \
        /etc/cont-init.d/57-buzz-microphone.sh /opt/buzz/start.sh \
    && printf '%s\n' "${IMAGE_VERSION}" > /usr/share/buzz-container/VERSION \
    && mkdir -p /input /uploads /output \
    && set-cont-env APP_NAME "Buzz" \
    && set-cont-env APP_VERSION "1.4.5" \
    && set-cont-env DOCKER_IMAGE_VERSION "${IMAGE_VERSION}" \
    && printf '%s\n' \
        "Sources, notices and package records for this image:" \
        "https://github.com/StormAvenger/buzz-unraid/releases/tag/v${IMAGE_VERSION}" \
        "Dependency sources: ${DEPENDENCY_SOURCES}" \
        "Application patches and build recipes are in this app release source archive." \
        > /usr/share/buzz-container/SOURCE-LOCATION.txt
# Verify the shipped runtime, without any build-only libraries available.
RUN PYTHONDONTWRITEBYTECODE=1 QT_QPA_PLATFORM=offscreen BUZZ_DISABLE_TELEMETRY=1 \
    HF_HUB_DISABLE_TELEMETRY=1 /opt/venv/bin/python /opt/buzz/check-install.py
ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONPATH=/opt/buzz BUZZ_CONTAINER_READINESS=1 \
    USER_ID=99 GROUP_ID=100 UMASK=0002 \
    KEEP_APP_RUNNING=1 WEB_AUDIO=1 WEB_FILE_MANAGER=1 \
    WEB_FILE_MANAGER_ALLOWED_PATHS=/input,/uploads,/output \
    WEB_TERMINAL=0 VNC_LOCALHOST_ONLY=1 \
    BUZZ_MODEL_ROOT=/config/cache/buzz/models \
    HF_HOME=/config/cache/huggingface TORCH_HOME=/config/cache/torch \
    XDG_STATE_HOME=/config/xdg/state \
    BUZZ_OUTPUT_DIRECTORY=/output \
    BUZZ_DISABLE_UPDATE_CHECK=1 BUZZ_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_TELEMETRY=1 \
    WANDB_MODE=disabled WANDB_DISABLE_GIT=true \
    BUZZ_FORCE_CPU=false BUZZ_REDUCE_GPU_MEMORY=true \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility \
    QT_X11_NO_MITSHM=1 QT_OPENGL=software PYTHONUNBUFFERED=1
EXPOSE 5800 5801
HEALTHCHECK --interval=30s --timeout=10s --start-period=120s --retries=3 \
    CMD ["/opt/buzz/buzz-runtime", "health"]
# Applies BUZZ_MICROPHONE (default on) before the base init (/init) reads its settings.
CMD ["/opt/buzz/start.sh"]
# The GUI base supplies the entrypoint and runs /startapp.sh as USER_ID:GROUP_ID.
