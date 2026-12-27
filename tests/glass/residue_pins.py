"""Each board's residue sites: the functions whose PSRAM census grows from a
suite's start probe to its end probe (test_perf_drift_residue_sites_only_shrink;
the Zeros', test_zy_the_kernel_region_and_the_runs_keep_nothing), pinned by
hand from a whole suite's log, the landing pass's (native/moy_kernel/memory_lifetimes_2026-12.md,
THE GUARDS): a `-k` run's session is another session, with another residue.

A site not on its board's list fails: a block a session makes and keeps,
fixed where it is made rather than pinned. A listed site a session does not
find warns, naming itself; its pin is removed by hand, so a list only ever
shrinks by an edit (owner's rule, 2026-12-20). A board absent here records
its list and skips. A site whose growth another rule holds is no residue
(tools/perf_pass.py, RESIDUE_RULED: the gc heap's areas) and has no pin.
"""

# From the full pass of 856e0c4b3 (2026-12-20, #456).
PINS = {
    # `mem_buf`: the drawing contexts of the pages a session opened, one a page
    "tdeck": {"mem_buf", "moy_kernel_vm_down", "moy_net_alloc", "raw_alloc", "ring_new"},
    # `raw_alloc`: the store's saver (native/moy_store/moy_save.c), its record
    # slots and the two buffers a file's text waits in, kept from the first
    # save on and as large as the longest file saved
    "cores3": {"mem_buf", "moy_kernel_vm_down", "moy_net_alloc", "raw_alloc", "ring_new"},
    "guition_s3": {"mem_buf", "moy_kernel_vm_down", "moy_net_alloc",
                   "raw_alloc", "ring_new"},
    "elecrow_p4": {"ensure", "grow", "mem_buf", "mem_cache", "moy_buf_cache", "moy_buf_new",
                   "moy_font_load", "ring_new", "uit_malloc"},
}
