- :py:meth:`DataArray.interp` and :py:meth:`Dataset.interp` now return the
  dtype they report for dask arrays. Float32 data could be computed as float64
  depending on the method and the coordinate dtypes, which also made a later
  ``.astype(np.float32)`` a no-op. Interpolating float data now always keeps its
  dtype, also without dask (:issue:`10325`, :pull:`11741`).
