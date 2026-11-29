- :py:meth:`Dataset.interp` and :py:meth:`DataArray.interp` no longer sort
  coordinates that are already increasing, and reverse strictly decreasing
  ones instead of sorting them. This avoids copying the data before
  interpolating (:issue:`9758`, :pull:`11658`).
