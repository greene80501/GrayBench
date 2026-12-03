FROM graybench-evaluator:qualification-direct AS modern
FROM graybench-native-diagnostic:legacy-sdk-20261201
USER 0:0
COPY --from=modern /usr/local/lib/python3.12/site-packages/antlr4 /opt/graybench-legacy/lib/python3.12/site-packages/antlr4
COPY --from=modern /usr/local/lib/python3.12/site-packages/antlr4_python3_runtime-4.13.2.dist-info /opt/graybench-legacy/lib/python3.12/site-packages/antlr4_python3_runtime-4.13.2.dist-info
COPY --from=modern /usr/local/lib/python3.12/site-packages/openqasm3 /opt/graybench-legacy/lib/python3.12/site-packages/openqasm3
COPY --from=modern /usr/local/lib/python3.12/site-packages/openqasm3-0.5.0.dist-info /opt/graybench-legacy/lib/python3.12/site-packages/openqasm3-0.5.0.dist-info
COPY --from=modern /usr/local/lib/python3.12/site-packages/pylatexenc /opt/graybench-legacy/lib/python3.12/site-packages/pylatexenc
COPY --from=modern /usr/local/lib/python3.12/site-packages/pylatexenc-2.10.dist-info /opt/graybench-legacy/lib/python3.12/site-packages/pylatexenc-2.10.dist-info
COPY --from=modern /usr/local/lib/python3.12/site-packages/qiskit_qasm3_import /opt/graybench-legacy/lib/python3.12/site-packages/qiskit_qasm3_import
COPY --from=modern /usr/local/lib/python3.12/site-packages/qiskit_qasm3_import-0.5.0.dist-info /opt/graybench-legacy/lib/python3.12/site-packages/qiskit_qasm3_import-0.5.0.dist-info
RUN --mount=type=bind,source=wheels,target=/wheelhouse,readonly --mount=type=bind,source=wheels.sha256,target=/lock.sha256,readonly \
    cd /wheelhouse && sha256sum -c /lock.sha256 && python -m pip --disable-pip-version-check install --no-index --no-deps /wheelhouse/*.whl \
    && python -m pip check
USER 65534:65534
