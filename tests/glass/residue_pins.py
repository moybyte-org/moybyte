"""Each board's residue sites: the functions whose PSRAM census grows from a
suite's start probe to its end probe (test_perf_drift_residue_sites_only_shrink;
the Zeros', test_zy_the_kernel_region_and_the_runs_keep_nothing), pinned by
hand from a whole suite's log, the landing pass's (docs/memory_lifetimes_2026-12.md,
THE GUARDS): a `-k` run's session is another session, with another residue.

The list only shrinks: a fix that stops a site's growth removes its pin in
the same commit, and a new site is a block a session makes and keeps, fixed
where it is made rather than pinned. A board absent here records its list
and skips.
"""

PINS = {
}
