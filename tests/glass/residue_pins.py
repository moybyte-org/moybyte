"""Each board's residue sites: the functions whose PSRAM census grows from a
suite's start probe to its end probe (test_perf_drift_residue_sites_only_shrink;
the Zeros', test_zy_the_kernel_region_and_the_runs_keep_nothing), pinned by
hand from a whole suite's log, the landing pass's (native/moy_kernel/memory_lifetimes_2026-12.md,
THE GUARDS): a `-k` run's session is another session, with another residue.

A site not on its board's list fails: a block a session makes and keeps,
fixed where it is made rather than pinned. A listed site a session does not
find warns, naming itself; its pin is removed by hand, so a list only ever
shrinks by an edit (owner's rule, 2026-12-20). A board absent here records
its list and skips.
"""

# From the full pass of 856e0c4b3 (2026-12-20, #456). `uit_malloc` on the S3s
# is Settings' rows engine's slot table (71 slots of 72 B, one 5 KiB block),
# which the Settings layer keeps from its first open, the session's tree pages,
# for the board's life (uitree_c.CEngine: a closed store keeps its lowered
# page); from the full pass of 6dedd6004 (2026-12-21).
PINS = {
    "tdeck": {"gc_try_add_heap", "moy_kernel_vm_down", "moy_net_alloc", "px_alloc",
              "raw_alloc", "ring_new", "spine_alloc", "uit_malloc"},
    "cores3": {"gc_try_add_heap", "mem_buf", "moy_kernel_vm_down", "moy_net_alloc", "px_alloc",
               "ring_new", "spine_alloc", "uit_malloc"},
    "guition_s3": {"gc_try_add_heap", "mem_buf", "moy_kernel_vm_down", "moy_net_alloc",
                   "px_alloc", "raw_alloc", "ring_new", "spine_alloc", "uit_malloc"},
    "elecrow_p4": {"ensure", "grow", "mem_buf", "mem_cache", "moy_buf_cache", "moy_buf_new",
                   "moy_font_load", "ring_new", "uit_malloc"},
}
