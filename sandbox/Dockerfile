# Sandbox image for xarray tasks (part 1). Build with: python -m sandbox build
# The packages each task's tests need, pinned so every run uses the same versions.
FROM python:3.13-slim
# git: models use it to look around (git diff, git log). Nothing here reaches the network at run time.
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/* \
 && git config --system --add safe.directory '*'
RUN pip install --no-cache-dir "numpy==2.3.5" "pandas==2.3.3" "packaging==26.3" \
      "pytest==9.1.1" "pytest-mypy-plugins==3.3.0" "mypy==1.18.1" "hypothesis==6.170.16" \
      "pytest-env==1.8.7" "pytest-timeout==2.4.0" "pytest-asyncio==1.5.0" "pytest-xdist==3.8.0" \
      "pytest-cov==7.1.0" "dask[array]==2026.8.0" "scipy==1.18.1" "bottleneck==1.6.1"
# xarray finds dask through an entry point that installing xarray would register. The repo copy
# is not installed, so register just that entry point.
RUN D="$(python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')/xarray_chunkmanager_entrypoints-1.0.dist-info" \
 && mkdir -p "$D" \
 && printf 'Metadata-Version: 2.1\nName: xarray-chunkmanager-entrypoints\nVersion: 1.0\n' > "$D/METADATA" \
 && printf '[xarray.chunkmanagers]\ndask = xarray.namedarray.daskmanager:DaskManager\n' > "$D/entry_points.txt" \
 && : > "$D/RECORD"
WORKDIR /work
