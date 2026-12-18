/* The frame's hot code, first in the S3's flash text (moy_hot.c). Written
 * by tools/hot_code.py from the sampled profile of Brick Siege, Brick
 * Siege Lua, Sakura Lua, Letter Blitz and Star Catcher on the tdeck;
 * `tools/hot_code.py check` holds each build to it. */
.flash.text : {
  *(.literal.__ieee754_fmodf .literal.addstr2buff .literal.app_damage_drop
    .literal.app_of .literal.array_get_buffer .literal.array_subscr
    .literal.asm_xtensa_call_ind_win .literal.b_feed .literal.b_gc
    .literal.b_getc .literal.b_inputs .literal.b_ms .literal.b_pointer
    .literal.b_present .literal.b_services .literal.b_sleep .literal.b_tail
    .literal.b_us .literal.ball_poll .literal.banded_kick
    .literal.banded_wait .literal.bound_meth_call .literal.buf_subscr
    .literal.call_hook .literal.canvas_attr .literal.canvas_point
    .literal.canvas_release .literal.ceilf .literal.closure_call
    .literal.device_row .literal.dict_binary_op .literal.dict_get
    .literal.dispatch .literal.draw_gate_call .literal.draw_row
    .literal.emit_native_pop_top .literal.esp_task_wdt_reset
    .literal.esp_task_wdt_status .literal.ev_status_gen
    .literal.eval_exec_helper .literal.f_call .literal.face_moy_leds_count
    .literal.face_moy_net_wifi_link .literal.float_binary_op .literal.floorf
    .literal.forprep .literal.front_banded_canvas .literal.front_identity
    .literal.front_view .literal.fun_bc_call .literal.fun_builtin_1_call
    .literal.fun_builtin_2_call .literal.fun_builtin_var_call
    .literal.fun_native_call .literal.gc_alloc .literal.gc_free
    .literal.gc_mark_subtree .literal.gestures .literal.glass_kernel_epoch
    .literal.gpio_get_level .literal.gpio_set_level .literal.h_cfg
    .literal.hk_frame_begin .literal.hk_frame_end .literal.index2value
    .literal.input_slots_frame .literal.instance_subscr .literal.l_alloc
    .literal.l_btn .literal.l_cfg .literal.l_mget .literal.l_print
    .literal.l_rect .literal.l_rectb .literal.l_rnd .literal.l_spr
    .literal.l_spr_img .literal.layer_blit .literal.list_it_iternext
    .literal.list_new .literal.list_subscr .literal.live
    .literal.luaB_tonumber .literal.luaC_newobjdt
    .literal.luaD_closeprotected .literal.luaD_pcall
    .literal.luaD_pretailcall .literal.luaH_finishset .literal.luaH_getn
    .literal.luaH_new .literal.luaH_newkey .literal.luaH_next
    .literal.luaH_resize .literal.luaH_setint .literal.luaL_checknumber
    .literal.luaL_getmetafield .literal.luaL_optlstring
    .literal.luaL_tolstring .literal.luaO_ceillog2 .literal.luaO_pushvfstring
    .literal.luaO_str2num .literal.luaS_clearcache
    .literal.luaS_createlngstrobj .literal.luaS_new .literal.luaV_concat
    .literal.luaV_equalobj .literal.luaV_finishget .literal.luaV_finishset
    .literal.luaV_idiv .literal.luaV_objlen .literal.luaV_shiftl
    .literal.luaV_tonumber_ .literal.lua_absindex .literal.lua_compare
    .literal.lua_getfield .literal.lua_getglobal .literal.lua_gettable
    .literal.lua_iscfunction .literal.lua_isinteger .literal.lua_pcallk
    .literal.lua_pushboolean .literal.lua_pushinteger .literal.lua_pushnumber
    .literal.lua_pushstring .literal.lua_pushvalue .literal.lua_rawequal
    .literal.lua_rawget .literal.lua_rotate .literal.lua_settop
    .literal.lua_stringtonumber .literal.lua_toboolean
    .literal.lua_tocfunction .literal.lua_tolstring .literal.lua_tonumberx
    .literal.lua_touserdata .literal.lua_type .literal.luaopen_string
    .literal.m_free .literal.made .literal.mark .literal.math_floor
    .literal.math_max .literal.mg_blit_window .literal.mg_image
    .literal.mg_lr_init .literal.mg_text_raw .literal.mod_launch
    .literal.moy_ball_take .literal.moy_banded_fence .literal.moy_banded_init
    .literal.moy_banded_present .literal.moy_bitmap_sspr
    .literal.moy_chrome_overlay_draw .literal.moy_chrome_overlay_up
    .literal.moy_cls .literal.moy_conline_tick .literal.moy_devch_poll
    .literal.moy_evq_post .literal.moy_evq_timers_run .literal.moy_evq_want
    .literal.moy_evq_wants .literal.moy_flush_drain .literal.moy_flush_kick
    .literal.moy_flush_task_fn .literal.moy_flush_wait .literal.moy_gfx_image
    .literal.moy_gfx_layer_kick .literal.moy_glass_loop_clear
    .literal.moy_glass_loop_cursor .literal.moy_glass_loop_fence
    .literal.moy_glass_loop_idle .literal.moy_glass_loop_present
    .literal.moy_hid_frame .literal.moy_hid_pads .literal.moy_hid_pointer
    .literal.moy_hid_stopped .literal.moy_hidin_frame
    .literal.moy_hidin_pointer .literal.moy_hidin_take_mouse
    .literal.moy_idle_name .literal.moy_idle_tick
    .literal.moy_input_begin_frame .literal.moy_input_board_ball
    .literal.moy_input_board_kick .literal.moy_input_contacts
    .literal.moy_input_keep_edges .literal.moy_input_kernel
    .literal.moy_input_key_event .literal.moy_input_key_press
    .literal.moy_input_loop_inputs .literal.moy_input_loop_point
    .literal.moy_input_loop_pointer .literal.moy_input_loop_tail
    .literal.moy_input_masks .literal.moy_input_point_cancel
    .literal.moy_input_pointer_ahead .literal.moy_input_ptr_apply
    .literal.moy_input_sample .literal.moy_input_sample_contacts
    .literal.moy_input_slots_frame .literal.moy_input_slots_tick
    .literal.moy_input_source .literal.moy_input_text_mode
    .literal.moy_input_tick_edges .literal.moy_input_typed
    .literal.moy_kernel_feed .literal.moy_kernel_vm_failed
    .literal.moy_lcd_kfbn .literal.moy_lcd_kkick .literal.moy_lcd_kwait
    .literal.moy_lease_holder .literal.moy_line .literal.moy_loop_init
    .literal.moy_loop_jobs .literal.moy_loop_meter .literal.moy_loop_pace
    .literal.moy_loop_perf_due .literal.moy_loop_run .literal.moy_loop_step
    .literal.moy_lua_draw .literal.moy_lua_update
    .literal.moy_map_draw_layers .literal.moy_match_kernel
    .literal.moy_match_kernel_poll .literal.moy_mget .literal.moy_mutex_lock
    .literal.moy_mutex_trylock .literal.moy_notes_waiting .literal.moy_now_ms
    .literal.moy_page_find .literal.moy_palt_reset .literal.moy_perf_account
    .literal.moy_play_contacts .literal.moy_play_frame
    .literal.moy_play_front_frame .literal.moy_play_front_live
    .literal.moy_play_interrupt_pending .literal.moy_play_lockstep
    .literal.moy_play_stack_free .literal.moy_print .literal.moy_rect
    .literal.moy_reset_state .literal.moy_rnd .literal.moy_sheet_pset
    .literal.moy_spr .literal.moy_store_lock .literal.moy_store_on_vm
    .literal.moy_store_unlock .literal.moy_text_paint .literal.moy_tick_plan
    .literal.moy_tick_start .literal.moy_touch_contacts
    .literal.moy_touch_set_hold .literal.moy_touch_track
    .literal.moy_touchdev_poll .literal.moy_tpad_front .literal.moy_tty_tail
    .literal.moy_ui_cart_text .literal.moy_usb_console_on
    .literal.moy_usb_hidin .literal.moy_wc_state .literal.moy_web_state
    .literal.moybyte_gc_run_hints_lower .literal.moycore_frame
    .literal.moycore_lua_tick .literal.moycore_mb_serve .literal.moycore_row
    .literal.moycore_run_cfg .literal.moycore_run_use
    .literal.moycore_run_view .literal.moycore_ui_snap
    .literal.mp_arg_check_num_sig .literal.mp_binary_get_size
    .literal.mp_binary_set_val_array
    .literal.mp_binary_set_val_array_from_int .literal.mp_builtin_getattr
    .literal.mp_builtin_isinstance .literal.mp_builtin_min
    .literal.mp_builtin_min_max .literal.mp_call_function_2
    .literal.mp_call_function_n_kw .literal.mp_call_method_n_kw
    .literal.mp_call_method_self_n_kw .literal.mp_convert_member_lookup
    .literal.mp_cstack_check .literal.mp_cstack_usage .literal.mp_get_buffer
    .literal.mp_get_index .literal.mp_getiter .literal.mp_hal_stdout_tx_strn
    .literal.mp_hal_ticks_ms .literal.mp_hal_ticks_us .literal.mp_import_all
    .literal.mp_import_name .literal.mp_lexer_free
    .literal.mp_lexer_new_from_str_len .literal.mp_lexer_to_next
    .literal.mp_load_attr .literal.mp_load_method
    .literal.mp_load_method_maybe .literal.mp_load_method_protected
    .literal.mp_map_rehash .literal.mp_native_call_function_n_kw
    .literal.mp_native_iternext .literal.mp_native_swap_globals
    .literal.mp_native_unwind .literal.mp_obj_class_lookup
    .literal.mp_obj_equal .literal.mp_obj_equal_not_equal
    .literal.mp_obj_float_binary_op .literal.mp_obj_get_array_fixed_n
    .literal.mp_obj_get_float_maybe .literal.mp_obj_get_int_maybe
    .literal.mp_obj_instance_attr .literal.mp_obj_instance_call
    .literal.mp_obj_int_as_float_impl .literal.mp_obj_int_formatted
    .literal.mp_obj_int_make_new .literal.mp_obj_int_print
    .literal.mp_obj_is_callable .literal.mp_obj_is_dict_or_ordereddict
    .literal.mp_obj_is_subclass .literal.mp_obj_is_subclass_fast
    .literal.mp_obj_is_true .literal.mp_obj_len .literal.mp_obj_len_maybe
    .literal.mp_obj_new_bytes .literal.mp_obj_new_int_from_float
    .literal.mp_obj_new_str_type_from_vstr .literal.mp_obj_new_tuple
    .literal.mp_obj_str_equal .literal.mp_obj_str_get_data_no_check
    .literal.mp_obj_str_get_qstr .literal.mp_obj_str_split
    .literal.mp_obj_subscr .literal.mp_obj_tuple_getiter
    .literal.mp_obj_tuple_subscr .literal.mp_parse .literal.mp_raise_msg_varg
    .literal.mp_setup_code_state .literal.mp_setup_code_state_helper
    .literal.mp_setup_code_state_native .literal.mp_store_attr
    .literal.mp_thread_gc_others .literal.mp_thread_get_state
    .literal.mp_thread_mutex_lock .literal.mp_thread_mutex_unlock
    .literal.mp_unary_op .literal.mp_unpack_sequence .literal.name_bit
    .literal.native_base_init_wrapper .literal.next_byte .literal.next_char
    .literal.nlr_pop .literal.nlr_push_tail .literal.now_ms
    .literal.op_contains .literal.pointer_attr .literal.polymorph_it_iternext
    .literal.pool_alloc .literal.prvTaskCreateDynamicPinnedToCoreWithCaps
    .literal.pushstr .literal.pvTaskGetThreadLocalStoragePointer
    .literal.qstr_data .literal.qstr_find_strn .literal.qstr_from_strn_static
    .literal.qstr_hash .literal.qstr_init .literal.ready .literal.run
    .literal.skipcomment .literal.slot_of .literal.spr_gate_call
    .literal.table_any_pressed .literal.table_attr .literal.table_contacts
    .literal.table_reader .literal.time_ticks_diff .literal.time_ticks_ms
    .literal.timers_job .literal.touch_frame
    .literal.tu_fifo_write_n_const_addr_full_words .literal.tuple_it_iternext
    .literal.type_call .literal.ui_cart_text .literal.unichar_isspace
    .literal.up .literal.uxTaskGetStackHighWaterMark .literal.vm_up
    .literal.w_power .literal.xQueueGenericSend .literal.xQueueReceive
    .literal.xQueueSemaphoreTake .literal.xQueueTakeMutexRecursive
    .literal.xTaskGenericNotify .literal.xTaskGetCoreID)
  *(.text.__ieee754_fmodf .text.addstr2buff .text.app_damage_drop
    .text.app_of .text.array_get_buffer .text.array_subscr
    .text.asm_xtensa_call_ind_win .text.b_feed .text.b_gc .text.b_getc
    .text.b_inputs .text.b_ms .text.b_pointer .text.b_present
    .text.b_services .text.b_sleep .text.b_tail .text.b_us .text.ball_poll
    .text.banded_kick .text.banded_wait .text.bound_meth_call
    .text.buf_subscr .text.call_hook .text.canvas_attr .text.canvas_point
    .text.canvas_release .text.ceilf .text.closure_call .text.device_row
    .text.dict_binary_op .text.dict_get .text.dispatch .text.draw_gate_call
    .text.draw_row .text.emit_native_pop_top .text.esp_task_wdt_reset
    .text.esp_task_wdt_status .text.ev_status_gen .text.eval_exec_helper
    .text.f_call .text.face_moy_leds_count .text.face_moy_net_wifi_link
    .text.float_binary_op .text.floorf .text.forprep
    .text.front_banded_canvas .text.front_identity .text.front_view
    .text.fun_bc_call .text.fun_builtin_1_call .text.fun_builtin_2_call
    .text.fun_builtin_var_call .text.fun_native_call .text.gc_alloc
    .text.gc_free .text.gc_mark_subtree .text.gestures
    .text.glass_kernel_epoch .text.gpio_get_level .text.gpio_set_level
    .text.h_cfg .text.hk_frame_begin .text.hk_frame_end .text.index2value
    .text.input_slots_frame .text.instance_subscr .text.l_alloc .text.l_btn
    .text.l_cfg .text.l_mget .text.l_print .text.l_rect .text.l_rectb
    .text.l_rnd .text.l_spr .text.l_spr_img .text.layer_blit
    .text.list_it_iternext .text.list_new .text.list_subscr .text.live
    .text.luaB_tonumber .text.luaC_newobjdt .text.luaD_closeprotected
    .text.luaD_pcall .text.luaD_pretailcall .text.luaH_finishset
    .text.luaH_getn .text.luaH_new .text.luaH_newkey .text.luaH_next
    .text.luaH_resize .text.luaH_setint .text.luaL_checknumber
    .text.luaL_getmetafield .text.luaL_optlstring .text.luaL_tolstring
    .text.luaO_ceillog2 .text.luaO_pushvfstring .text.luaO_str2num
    .text.luaS_clearcache .text.luaS_createlngstrobj .text.luaS_new
    .text.luaV_concat .text.luaV_equalobj .text.luaV_finishget
    .text.luaV_finishset .text.luaV_idiv .text.luaV_objlen .text.luaV_shiftl
    .text.luaV_tonumber_ .text.lua_absindex .text.lua_compare
    .text.lua_getfield .text.lua_getglobal .text.lua_gettable
    .text.lua_iscfunction .text.lua_isinteger .text.lua_pcallk
    .text.lua_pushboolean .text.lua_pushinteger .text.lua_pushnumber
    .text.lua_pushstring .text.lua_pushvalue .text.lua_rawequal
    .text.lua_rawget .text.lua_rotate .text.lua_settop
    .text.lua_stringtonumber .text.lua_toboolean .text.lua_tocfunction
    .text.lua_tolstring .text.lua_tonumberx .text.lua_touserdata
    .text.lua_type .text.luaopen_string .text.m_free .text.made .text.mark
    .text.math_floor .text.math_max .text.mg_blit_window .text.mg_image
    .text.mg_lr_init .text.mg_text_raw .text.mod_launch .text.moy_ball_take
    .text.moy_banded_fence .text.moy_banded_init .text.moy_banded_present
    .text.moy_bitmap_sspr .text.moy_chrome_overlay_draw
    .text.moy_chrome_overlay_up .text.moy_cls .text.moy_conline_tick
    .text.moy_devch_poll .text.moy_evq_post .text.moy_evq_timers_run
    .text.moy_evq_want .text.moy_evq_wants .text.moy_flush_drain
    .text.moy_flush_kick .text.moy_flush_task_fn .text.moy_flush_wait
    .text.moy_gfx_image .text.moy_gfx_layer_kick .text.moy_glass_loop_clear
    .text.moy_glass_loop_cursor .text.moy_glass_loop_fence
    .text.moy_glass_loop_idle .text.moy_glass_loop_present
    .text.moy_hid_frame .text.moy_hid_pads .text.moy_hid_pointer
    .text.moy_hid_stopped .text.moy_hidin_frame .text.moy_hidin_pointer
    .text.moy_hidin_take_mouse .text.moy_idle_name .text.moy_idle_tick
    .text.moy_input_begin_frame .text.moy_input_board_ball
    .text.moy_input_board_kick .text.moy_input_contacts
    .text.moy_input_keep_edges .text.moy_input_kernel
    .text.moy_input_key_event .text.moy_input_key_press
    .text.moy_input_loop_inputs .text.moy_input_loop_point
    .text.moy_input_loop_pointer .text.moy_input_loop_tail
    .text.moy_input_masks .text.moy_input_point_cancel
    .text.moy_input_pointer_ahead .text.moy_input_ptr_apply
    .text.moy_input_sample .text.moy_input_sample_contacts
    .text.moy_input_slots_frame .text.moy_input_slots_tick
    .text.moy_input_source .text.moy_input_text_mode
    .text.moy_input_tick_edges .text.moy_input_typed .text.moy_kernel_feed
    .text.moy_kernel_vm_failed .text.moy_lcd_kfbn .text.moy_lcd_kkick
    .text.moy_lcd_kwait .text.moy_lease_holder .text.moy_line
    .text.moy_loop_init .text.moy_loop_jobs .text.moy_loop_meter
    .text.moy_loop_pace .text.moy_loop_perf_due .text.moy_loop_run
    .text.moy_loop_step .text.moy_lua_draw .text.moy_lua_update
    .text.moy_map_draw_layers .text.moy_match_kernel
    .text.moy_match_kernel_poll .text.moy_mget .text.moy_mutex_lock
    .text.moy_mutex_trylock .text.moy_notes_waiting .text.moy_now_ms
    .text.moy_page_find .text.moy_palt_reset .text.moy_perf_account
    .text.moy_play_contacts .text.moy_play_frame .text.moy_play_front_frame
    .text.moy_play_front_live .text.moy_play_interrupt_pending
    .text.moy_play_lockstep .text.moy_play_stack_free .text.moy_print
    .text.moy_rect .text.moy_reset_state .text.moy_rnd .text.moy_sheet_pset
    .text.moy_spr .text.moy_store_lock .text.moy_store_on_vm
    .text.moy_store_unlock .text.moy_text_paint .text.moy_tick_plan
    .text.moy_tick_start .text.moy_touch_contacts .text.moy_touch_set_hold
    .text.moy_touch_track .text.moy_touchdev_poll .text.moy_tpad_front
    .text.moy_tty_tail .text.moy_ui_cart_text .text.moy_usb_console_on
    .text.moy_usb_hidin .text.moy_wc_state .text.moy_web_state
    .text.moybyte_gc_run_hints_lower .text.moycore_frame
    .text.moycore_lua_tick .text.moycore_mb_serve .text.moycore_row
    .text.moycore_run_cfg .text.moycore_run_use .text.moycore_run_view
    .text.moycore_ui_snap .text.mp_arg_check_num_sig .text.mp_binary_get_size
    .text.mp_binary_set_val_array .text.mp_binary_set_val_array_from_int
    .text.mp_builtin_getattr .text.mp_builtin_isinstance .text.mp_builtin_min
    .text.mp_builtin_min_max .text.mp_call_function_2
    .text.mp_call_function_n_kw .text.mp_call_method_n_kw
    .text.mp_call_method_self_n_kw .text.mp_convert_member_lookup
    .text.mp_cstack_check .text.mp_cstack_usage .text.mp_get_buffer
    .text.mp_get_index .text.mp_getiter .text.mp_hal_stdout_tx_strn
    .text.mp_hal_ticks_ms .text.mp_hal_ticks_us .text.mp_import_all
    .text.mp_import_name .text.mp_lexer_free .text.mp_lexer_new_from_str_len
    .text.mp_lexer_to_next .text.mp_load_attr .text.mp_load_method
    .text.mp_load_method_maybe .text.mp_load_method_protected
    .text.mp_map_rehash .text.mp_native_call_function_n_kw
    .text.mp_native_iternext .text.mp_native_swap_globals
    .text.mp_native_unwind .text.mp_obj_class_lookup .text.mp_obj_equal
    .text.mp_obj_equal_not_equal .text.mp_obj_float_binary_op
    .text.mp_obj_get_array_fixed_n .text.mp_obj_get_float_maybe
    .text.mp_obj_get_int_maybe .text.mp_obj_instance_attr
    .text.mp_obj_instance_call .text.mp_obj_int_as_float_impl
    .text.mp_obj_int_formatted .text.mp_obj_int_make_new
    .text.mp_obj_int_print .text.mp_obj_is_callable
    .text.mp_obj_is_dict_or_ordereddict .text.mp_obj_is_subclass
    .text.mp_obj_is_subclass_fast .text.mp_obj_is_true .text.mp_obj_len
    .text.mp_obj_len_maybe .text.mp_obj_new_bytes
    .text.mp_obj_new_int_from_float .text.mp_obj_new_str_type_from_vstr
    .text.mp_obj_new_tuple .text.mp_obj_str_equal
    .text.mp_obj_str_get_data_no_check .text.mp_obj_str_get_qstr
    .text.mp_obj_str_split .text.mp_obj_subscr .text.mp_obj_tuple_getiter
    .text.mp_obj_tuple_subscr .text.mp_parse .text.mp_raise_msg_varg
    .text.mp_setup_code_state .text.mp_setup_code_state_helper
    .text.mp_setup_code_state_native .text.mp_store_attr
    .text.mp_thread_gc_others .text.mp_thread_get_state
    .text.mp_thread_mutex_lock .text.mp_thread_mutex_unlock .text.mp_unary_op
    .text.mp_unpack_sequence .text.name_bit .text.native_base_init_wrapper
    .text.next_byte .text.next_char .text.nlr_pop .text.nlr_push_tail
    .text.now_ms .text.op_contains .text.pointer_attr
    .text.polymorph_it_iternext .text.pool_alloc
    .text.prvTaskCreateDynamicPinnedToCoreWithCaps .text.pushstr
    .text.pvTaskGetThreadLocalStoragePointer .text.qstr_data
    .text.qstr_find_strn .text.qstr_from_strn_static .text.qstr_hash
    .text.qstr_init .text.ready .text.run .text.skipcomment .text.slot_of
    .text.spr_gate_call .text.table_any_pressed .text.table_attr
    .text.table_contacts .text.table_reader .text.time_ticks_diff
    .text.time_ticks_ms .text.timers_job .text.touch_frame
    .text.tu_fifo_write_n_const_addr_full_words .text.tuple_it_iternext
    .text.type_call .text.ui_cart_text .text.unichar_isspace .text.up
    .text.uxTaskGetStackHighWaterMark .text.vm_up .text.w_power
    .text.xQueueGenericSend .text.xQueueReceive .text.xQueueSemaphoreTake
    .text.xQueueTakeMutexRecursive .text.xTaskGenericNotify
    .text.xTaskGetCoreID)
  _moy_hot_text_end = ABSOLUTE(.);
}
.flash.rodata : {
  *(.rodata.mp_type_*
    .rodata.*_locals_dict_table
    .rodata.*_locals_dict
    .rodata.*_globals_table
    .rodata.*_globals
    .rodata.mp_qstr_*
    .rodata.entry_table*
    .rodata.moy_theme_*
    .rodata.moy_ui_*
    .rodata.moy_font_*
    .rodata.font_*
    .rodata.PF_*)
  _moy_hot_rodata_end = ABSOLUTE(.);
}
