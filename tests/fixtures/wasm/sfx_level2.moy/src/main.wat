;; Level 2 Sfx: a compiled cart built before sfx_part, playing a sound. It
;; imports sfx at the one type level 2 had, sfx(n, chan) -> (i32 i32), and
;; nothing of level 3 -- what every compiled cart that plays a sound looked
;; like before moy-spec's format level 3. It loads and its sound plays whole:
;; sfx(0, -1) reaches the session as sfx(0, -1, 0, 0).
;;
;; This file is the cart's SOURCE; main.wasm is built from it with
;; tools/wasm_cart.py and never committed.
(module
  (import "moy" "cls" (func $cls (param i32)))
  (import "moy" "sfx" (func $sfx (param i32 i32)))

  (memory (export "memory") 1 1)

  (func (export "_init")
    (call $sfx (i32.const 0) (i32.const -1)))

  (func (export "_update") (param $dt f32))

  (func (export "_draw")
    (call $cls (i32.const 1))))
