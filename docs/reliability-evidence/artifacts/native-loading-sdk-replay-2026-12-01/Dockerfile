FROM graybench-evaluator:qualification-direct
USER 0:0
RUN --mount=type=bind,source=wheels,target=/wheelhouse,readonly --mount=type=bind,source=wheels.sha256,target=/lock.sha256,readonly \
    cd /wheelhouse && sha256sum -c /lock.sha256 && python -m venv /opt/graybench-legacy \
    && /opt/graybench-legacy/bin/python -m pip --disable-pip-version-check install --no-index --no-deps /wheelhouse/*.whl \
    && /opt/graybench-legacy/bin/python -m pip check
ENV PATH=/opt/graybench-legacy/bin:$PATH
USER 65534:65534
