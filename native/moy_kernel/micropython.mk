# moy_kernel for the unix and webassembly ports: the portable half only -- the
# frame loop, the idle ladder, PERF, the dev channel's reader and words, and
# the trace tier the host drives them with (the module `moy_loop`), the OS
# log (the module `moy_log`), the scheduler's callback guard (the module
# `moy_guard`, where the build defines MICROPY_ENABLE_VM_ABORT), the lease
# table with its host stand-in (the module `moy_lease`) and a compiled
# program's device handles over it (moy_dev.c, its device APIs
# moy_dev_kinds.c, its buses' host twin
# moy_devbus.c), the writer lock moy_app's
# seqlock takes (moy_lock.c), the process table
# (moy_proc.c), the service model's queues and supervisor (the module
# `moy_evq`), a process's screen slot (moy_screen_slot.c), the bar's
# status items (moy_status.c), the queue in front of the notifications and
# the achievements process (moy_notes.c), the items handed to processes
# (moy_items.c), the PSRAM ledger over the C library's heap (moy_mem.c,
# moy_mem_host.c, the module `moy_mem`), the gc walk (moy_gcwalk.c, the
# module `moy_gcwalk`; none in a browser), and the
# VM-side stages a staged console's frames run through (moy_loop_board.c). The
# boot animation is the board kernel's and, in a browser, the page's
# (firmware/web_runner/boot_anim.js). The entry,
# the crash record, the floor and the bus are the esp32 port's
# (micropython.cmake).

MOY_KERNEL_DIR := $(USERMOD_DIR)

SRC_USERMOD_C += $(MOY_KERNEL_DIR)/modmoy_loop.c $(MOY_KERNEL_DIR)/modmoy_log.c \
    $(MOY_KERNEL_DIR)/modmoy_guard.c $(MOY_KERNEL_DIR)/modmoy_lease.c \
    $(MOY_KERNEL_DIR)/modmoy_evq.c $(MOY_KERNEL_DIR)/modmoy_mem.c \
    $(MOY_KERNEL_DIR)/moy_gcwalk.c
SRC_USERMOD_LIB_C += $(MOY_KERNEL_DIR)/moy_loop.c $(MOY_KERNEL_DIR)/moy_idle.c \
    $(MOY_KERNEL_DIR)/moy_perf.c $(MOY_KERNEL_DIR)/moy_devch.c $(MOY_KERNEL_DIR)/moy_log.c \
    $(MOY_KERNEL_DIR)/moy_loop_host.c $(MOY_KERNEL_DIR)/moy_loop_board.c \
    $(MOY_KERNEL_DIR)/moy_lease.c $(MOY_KERNEL_DIR)/moy_dev.c $(MOY_KERNEL_DIR)/moy_dev_kinds.c \
    $(MOY_KERNEL_DIR)/moy_devbus.c $(MOY_KERNEL_DIR)/moy_ledc.c \
    $(MOY_KERNEL_DIR)/moy_lock.c $(MOY_KERNEL_DIR)/moy_proc.c \
    $(MOY_KERNEL_DIR)/moy_evq.c $(MOY_KERNEL_DIR)/moy_super.c $(MOY_KERNEL_DIR)/moy_vmq.c \
    $(MOY_KERNEL_DIR)/moy_screen_slot.c $(MOY_KERNEL_DIR)/moy_status.c \
    $(MOY_KERNEL_DIR)/moy_notes.c \
    $(MOY_KERNEL_DIR)/moy_items.c \
    $(MOY_KERNEL_DIR)/moy_mem.c $(MOY_KERNEL_DIR)/moy_mem_host.c
CFLAGS_USERMOD += -I$(MOY_KERNEL_DIR)
# The float functions every tier computes alike (README.md, THE FLOAT
# FUNCTIONS): MicroPython's lib/libm in place of the C library's, without
# fused multiply-adds. micropython.cmake names the same files.
MOY_LIBM := math.c atan2f.c atanf.c asinfacosf.c log1pf.c asinhf.c acoshf.c atanhf.c \
    sf_sin.c sf_cos.c sf_tan.c kf_sin.c kf_cos.c kf_tan.c ef_rem_pio2.c kf_rem_pio2.c \
    sf_erf.c erf_lgamma.c wf_lgamma.c wf_tgamma.c
SRC_USERMOD_LIB_C += $(addprefix lib/libm/,$(MOY_LIBM))
MOY_LIBM_O := $(addprefix $(BUILD)/lib/libm/,$(MOY_LIBM:.c=.o))
$(MOY_LIBM_O): CFLAGS += -ffp-contract=off -include $(MOY_KERNEL_DIR)/moy_libm.h \
    -Wno-sign-compare -Wno-double-promotion -Wno-typedef-redefinition -Wno-unknown-warning-option
# log2 is the math module's own, log(x) times 1/ln 2, and not the C library's.
CFLAGS_USERMOD += -DMP_NEED_LOG2=1
# A build tree made before these flags compiles its objects again.
$(MOY_LIBM_O) $(BUILD)/py/modmath.o: $(MOY_KERNEL_DIR)/micropython.mk
# A generated face (gen_os, *_face.h) holds names only its includer uses, and
# the qstr pass re-scans a source only when that source changed: a face that
# changes alone re-scans every source, as a QSTR_GLOBAL_DEPENDENCIES entry.
QSTR_GLOBAL_DEPENDENCIES += $(wildcard $(MOY_KERNEL_DIR)/*_face.h)
