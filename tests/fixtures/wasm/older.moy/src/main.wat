;; Older Wasm: a compiled cart built against an older type of a verb. It
;; imports `touch` as format level 1 typed it, touch(out) -> (i32) i32, where
;; every console at level 2 registers touch(i, out) -> (i32 i32) i32 (moy-spec
;; SPEC.md 16.3) -- what Doom's module looked like before its rebuild.
;;
;; This file is the cart's SOURCE; main.wasm is built from it with
;; tools/wasm_cart.py and never committed. Every console refuses it before it
;; loads, under "Needs an update.", never with a load error, an interpreter
;; retry or a trap when the cart calls it.
(module
  (import "moy" "cls" (func $cls (param i32)))
  (import "moy" "touch" (func $touch (param i32) (result i32)))

  (memory (export "memory") 1 1)

  (func (export "_init"))

  (func (export "_update") (param $dt f32))

  (func (export "_draw")
    (call $cls (i32.const 1))
    (if (i32.const 0) (then (drop (call $touch (i32.const 0)))))))
