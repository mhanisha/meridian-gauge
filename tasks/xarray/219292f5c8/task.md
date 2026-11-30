- :py:meth:`Dataset.diff` and :py:meth:`DataArray.diff` no longer raise a
  ``RecursionError`` for an order ``n`` close to the recursion limit, and are
  faster for ``n > 1``. They also label the result correctly for ``n > 1`` with
  ``label="lower"``, which used the upper labels for all but the first difference
  (:issue:`11702`, :pull:`11704`).
