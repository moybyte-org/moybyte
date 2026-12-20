# The C stack pointer, for step_coro.c's coroutines: each runs on a stack of
# its own, which clang's C cannot name.
.globaltype __stack_pointer, i32

.globl moy_rg_get_sp
moy_rg_get_sp:
  .functype moy_rg_get_sp () -> (i32)
  global.get __stack_pointer
  end_function

.globl moy_rg_set_sp
moy_rg_set_sp:
  .functype moy_rg_set_sp (i32) -> ()
  local.get 0
  global.set __stack_pointer
  end_function
