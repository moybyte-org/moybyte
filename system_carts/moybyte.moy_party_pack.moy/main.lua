-- Moy Party Pack: wireless party games over ESP-NOW T_PORT port 42.
-- Speaks the shared "MP" binary protocol with C3/XIAO Zero Button Mode,
-- Moybyte handheld guests, and browser guests.

local W, H = 320, 240
local PORT_CFG = "port=42 from=any"
local MAX_PLAYERS = 8
local COLORS = {12, 8, 11, 10, 14, 9, 13, 15}
local KIND_TAG = { [0] = "HOST", [1] = "C3", [2] = "XIAO", [3] = "CON", [4] = "WEB" }
local LOCAL_MAC = "\0\0\0\0\0\1"
local BCAST_MAC = "\255\255\255\255\255\255"
local CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_ "

-- Global state
local screen = "role"       -- role | lobby | rename | quiz | draw | hurdle | guest
local role_sel = 1          -- 1 = HOST, 2 = GUEST
local now_t = 0.0
local net_h = nil
local net_err = nil
local beacon_t = 0.0
local host_name = "PARTY HOST"

-- Players list (Host side): {mac, hex, name, kind, color, score, seen, flash, last_seq, led}
local players = {}
local by_mac = {}
local saved_names = {}
local lobby_sel = 12        -- 1..8 player card, 9=PING, 10=RENAME, 11=LOCAL, 12=QUIZ, 13=DRAW, 14=HURDLE

-- Rename editor state
local ren_idx = 1
local ren_buf = ""
local ren_cur = 1

-- Quiz Buzzer state
local quiz_queue = {}
local quiz_spot = 1
local quiz_t0 = 0.0
local quiz_armed = true
local quiz_sel = 1

-- Quick-Draw Reaction state
local draw_phase = 0        -- 0=wait, 1=go, 2=result
local draw_timer = 0.0
local draw_go_at = 0.0
local draw_res = {}
local draw_done_at = 0.0
local draw_flash = 0.0

-- Hurdle Sprint state
local hurdle_phase = 0      -- 0=countdown, 1=racing, 2=finish
local hurdle_timer = 0.0
local hurdle_runners = {}
local hurdle_obs = {}
local hurdle_winner = nil
local TRACK_LEN = 250

-- Guest state
local g_host_name = ""
local g_host_seen = -10.0
local g_mode = 0
local g_state = 0
local g_slot = 0
local g_color = 12
local g_led = 0
local g_name = "GUEST"
local g_seq = 0
local g_hello_t = 0.0
local g_pressed = false
local g_flash = 0.0
local g_retry_at = -1.0
local g_retry_body = nil

local confetti = {}

-- Helpers --------------------------------------------------------------------

local function safe_sfx(n)
  if sfx then sfx(n) end
end

local function mac_hex(mac)
  if not mac or #mac < 6 then return "000000000000" end
  local b1, b2, b3, b4, b5, b6 = string.byte(mac, 1, 6)
  return string.format("%02X%02X%02X%02X%02X%02X", b1, b2, b3, b4, b5, b6)
end

local function in_rect(x, y, rx, ry, rw, rh)
  return x >= rx and x < rx + rw and y >= ry and y < ry + rh
end

local function cprint(s, cx, y, c)
  print(s, cx - math.floor(#s * 4), y, c)
end

local function load_prefs()
  if not prefs then return end
  local n = prefs.get("names", nil)
  if type(n) == "table" then
    saved_names = n
  else
    saved_names = {}
  end
  local gn = prefs.get("guest_name", nil)
  if type(gn) == "string" and #gn > 0 then
    g_name = string.sub(gn, 1, 8)
  end
end

local function save_names()
  if prefs then
    prefs.set("names", saved_names)
  end
end

local function open_port()
  if net_h ~= nil then return true end
  if not moybyte or not moybyte.dev_open then
    net_err = "NO RADIO"
    return false
  end
  local h, err = moybyte.dev_open("net", PORT_CFG)
  if h then
    net_h = h
    net_err = nil
    return true
  end
  net_err = tostring(err or "RADIO OFF")
  return false
end

local function close_port()
  if net_h ~= nil and moybyte and moybyte.dev_close then
    moybyte.dev_close(net_h)
  end
  net_h = nil
end

local function send_mp(body)
  if net_h ~= nil and moybyte and moybyte.dev_write then
    moybyte.dev_write(net_h, body)
  end
end

local function send_host_beacon(mode, st)
  send_mp("MPH" .. string.char(mode, st) .. string.sub(host_name, 1, 16))
end

local function send_player_cmd(p, led_mode)
  if not p or p.mac == LOCAL_MAC then return end
  p.led = led_mode
  local nm = string.sub(p.name or "", 1, 12)
  local slot = 0
  for i = 1, #players do
    if players[i] == p then slot = i - 1 break end
  end
  send_mp("MPC" .. p.mac .. string.char(slot, p.color, led_mode) .. nm)
end

local function clear_all_leds()
  for i = 1, #players do
    players[i].led = 0
  end
  send_mp("MPC" .. BCAST_MAC .. string.char(0, 12, 0))
end

local function ensure_player(mac, kind, raw_name)
  local p = by_mac[mac]
  if p then
    p.seen = now_t
    if kind and kind > 0 then p.kind = kind end
    return p, false
  end
  if #players >= MAX_PLAYERS then return nil, false end
  local hx = mac_hex(mac)
  local nm = saved_names[hx]
  if not nm or #nm == 0 then
    if raw_name and #raw_name > 0 then
      nm = string.sub(raw_name, 1, 8)
    else
      nm = "P" .. tostring(#players + 1) .. "-" .. string.sub(hx, 9, 12)
    end
  end
  local idx = #players + 1
  p = {
    mac = mac,
    hex = hx,
    name = nm,
    kind = kind or 1,
    color = COLORS[((idx - 1) % #COLORS) + 1],
    score = 0,
    seen = now_t,
    flash = 0.4,
    last_seq = -1,
    led = 0,
  }
  players[idx] = p
  by_mac[mac] = p
  safe_sfx(0)
  send_player_cmd(p, 3)
  return p, true
end

local function toggle_local_player()
  local p = by_mac[LOCAL_MAC]
  if p then
    for i = 1, #players do
      if players[i] == p then
        table.remove(players, i)
        break
      end
    end
    by_mac[LOCAL_MAC] = nil
    safe_sfx(6)
  else
    ensure_player(LOCAL_MAC, 0, "HOST")
  end
end

local function spawn_confetti(n)
  confetti = {}
  for i = 1, n do
    confetti[i] = {
      x = math.random(0, W - 1),
      y = math.random(-40, H - 1),
      vy = 18 + math.random(0, 32),
      vx = math.random(-12, 12),
      c = COLORS[((i - 1) % #COLORS) + 1],
      s = (i % 2) + 2,
    }
  end
end

local function update_confetti(dt)
  for i = 1, #confetti do
    local f = confetti[i]
    f.y = f.y + f.vy * dt
    f.x = (f.x + f.vx * dt) % W
    if f.y > H + 4 then
      f.y = -4
      f.x = math.random(0, W - 1)
    end
  end
end

local function draw_confetti()
  for i = 1, #confetti do
    local f = confetti[i]
    rect(math.floor(f.x), math.floor(f.y), f.s, f.s, f.c)
  end
end

local function draw_moy(cx, cy, c, happy, hat)
  rect(cx - 7, cy - 6, 15, 12, c)
  rectb(cx - 8, cy - 5, 17, 10, 0)
  rect(cx - 6, cy - 8, 5, 2, c)
  rect(cx + 2, cy - 8, 5, 2, c)
  if hat then
    line(cx, cy - 15, cx - 4, cy - 8, 14)
    line(cx, cy - 15, cx + 4, cy - 8, 12)
    rect(cx - 2, cy - 11, 5, 3, 10)
    circ(cx, cy - 15, 1, 10)
  end
  rect(cx - 4, cy - 3, 3, 4, 7)
  rect(cx + 2, cy - 3, 3, 4, 7)
  rect(cx - 3, cy - 1, 1, 1, 0)
  rect(cx + 3, cy - 1, 1, 1, 0)
  if happy then
    line(cx - 3, cy + 2, cx + 3, cy + 2, 0)
    rect(cx - 4, cy + 1, 1, 1, 0)
    rect(cx + 4, cy + 1, 1, 1, 0)
  else
    line(cx - 2, cy + 2, cx + 2, cy + 2, 0)
  end
end

local function draw_btn(x, y, w, h, label, bg, fg, sel)
  rect(x, y, w, h, bg)
  rectb(x, y, w, h, sel and 10 or 7)
  if sel then
    rectb(x - 1, y - 1, w + 2, h + 2, 10)
  end
  local tw = #label * 8
  print(label, x + math.floor((w - tw) / 2), y + math.floor((h - 8) / 2), fg)
end

-- Game Mode Starters ---------------------------------------------------------

local function start_quiz()
  screen = "quiz"
  quiz_queue = {}
  quiz_spot = 1
  quiz_armed = true
  quiz_sel = 1
  clear_all_leds()
  send_host_beacon(1, 1)
  safe_sfx(4)
end

local function start_draw()
  screen = "draw"
  draw_phase = 0
  draw_timer = 1.8 + math.random() * 2.7
  draw_go_at = 0.0
  draw_res = {}
  draw_done_at = 0.0
  draw_flash = 0.0
  clear_all_leds()
  send_host_beacon(2, 0)
  safe_sfx(0)
end

local function start_hurdle()
  screen = "hurdle"
  hurdle_phase = 0
  hurdle_timer = 2.0
  hurdle_winner = nil
  hurdle_runners = {}
  if #players == 0 then
    ensure_player(LOCAL_MAC, 0, "HOST")
  end
  for i = 1, #players do
    hurdle_runners[i] = {
      p = players[i],
      x = 18.0,
      y = 0.0,
      vy = 0.0,
      stun = 0.0,
      combo = 0,
      done = false,
    }
  end
  hurdle_obs = {68, 114, 160, 206, 242}
  clear_all_leds()
  send_host_beacon(3, 0)
  safe_sfx(0)
end

-- Host Event Routing ---------------------------------------------------------

local function on_player_press(p)
  if not p then return end
  p.flash = 0.35

  if screen == "lobby" then
    safe_sfx(1)
    return
  end

  if screen == "quiz" then
    if not quiz_armed then return end
    for i = 1, #quiz_queue do
      if quiz_queue[i].mac == p.mac then return end
    end
    local ms = 0
    if #quiz_queue == 0 then
      quiz_t0 = now_t
      quiz_spot = 1
      safe_sfx(1)
      send_player_cmd(p, 2)
      send_host_beacon(1, 2)
    else
      ms = math.floor((now_t - quiz_t0) * 1000 + 0.5)
    end
    quiz_queue[#quiz_queue + 1] = { mac = p.mac, p = p, ms = ms }
    return
  end

  if screen == "draw" then
    if draw_phase == 2 then return end
    for i = 1, #draw_res do
      if draw_res[i].mac == p.mac then return end
    end
    if draw_phase == 0 then
      p.score = p.score - 1
      draw_res[#draw_res + 1] = { mac = p.mac, p = p, ms = -1, foul = true }
      safe_sfx(3)
      send_player_cmd(p, 1)
    elseif draw_phase == 1 then
      local ms = math.floor((now_t - draw_go_at) * 1000 + 0.5)
      local first_valid = true
      for i = 1, #draw_res do
        if not draw_res[i].foul then first_valid = false break end
      end
      draw_res[#draw_res + 1] = { mac = p.mac, p = p, ms = ms, foul = false }
      if first_valid then
        p.score = p.score + 1
        draw_done_at = now_t + 1.8
        safe_sfx(2)
        send_player_cmd(p, 2)
        spawn_confetti(40)
      else
        safe_sfx(1)
      end
    end
    return
  end

  if screen == "hurdle" then
    if hurdle_phase ~= 1 then return end
    for i = 1, #hurdle_runners do
      local r = hurdle_runners[i]
      if r.p == p and r.y <= 0.5 and r.stun <= 0.0 and not r.done then
        r.vy = 92.0
        safe_sfx(5)
        break
      end
    end
  end
end

-- Radio Polling --------------------------------------------------------------

local function poll_radio_host()
  if net_h == nil then return end
  local raw = moybyte.dev_read(net_h, 2048)
  if not raw or #raw < 10 then return end
  local pos = 1
  local n = #raw
  while pos + 9 <= n do
    local mac = string.sub(raw, pos, pos + 5)
    local port = string.byte(raw, pos + 6) + string.byte(raw, pos + 7) * 256
    local len = string.byte(raw, pos + 8) + string.byte(raw, pos + 9) * 256
    if pos + 9 + len > n then break end
    local body = string.sub(raw, pos + 10, pos + 9 + len)
    pos = pos + 10 + len
    if port == 42 and #body >= 3 and string.sub(body, 1, 2) == "MP" then
      local tag = string.byte(body, 3)
      if tag == 74 and #body >= 4 then
        local kind = string.byte(body, 4)
        local rname = (#body > 4) and string.sub(body, 5, 16) or ""
        local p, added = ensure_player(mac, kind, rname)
        if p and not added then
          send_player_cmd(p, p.led)
        end
      elseif tag == 66 and #body >= 6 then
        local seq = string.byte(body, 4)
        local down = string.byte(body, 6)
        local p = ensure_player(mac, 1, "")
        if p and down == 1 and seq ~= p.last_seq then
          p.last_seq = seq
          on_player_press(p)
        end
      end
    end
  end
end

local function poll_radio_guest()
  if net_h == nil then return end
  local raw = moybyte.dev_read(net_h, 2048)
  if not raw or #raw < 10 then return end
  local pos = 1
  local n = #raw
  while pos + 9 <= n do
    local port = string.byte(raw, pos + 6) + string.byte(raw, pos + 7) * 256
    local len = string.byte(raw, pos + 8) + string.byte(raw, pos + 9) * 256
    if pos + 9 + len > n then break end
    local body = string.sub(raw, pos + 10, pos + 9 + len)
    pos = pos + 10 + len
    if port == 42 and #body >= 3 and string.sub(body, 1, 2) == "MP" then
      local tag = string.byte(body, 3)
      if tag == 72 and #body >= 5 then
        g_host_seen = now_t
        g_mode = string.byte(body, 4)
        g_state = string.byte(body, 5)
        if #body > 5 then
          g_host_name = string.sub(body, 6, 21)
        end
      elseif tag == 67 and #body >= 12 then
        local target = string.sub(body, 4, 9)
        local slot = string.byte(body, 10)
        local col = string.byte(body, 11)
        local led = string.byte(body, 12)
        local nm = (#body > 12) and string.sub(body, 13, 24) or ""
        if target == BCAST_MAC then
          g_led = led
        else
          if nm == g_name or g_slot == 0 or g_slot == slot + 1 then
            g_slot = slot + 1
            if col >= 1 and col <= 15 then g_color = col end
            g_led = led
            if #nm > 0 then g_name = nm end
            if led == 3 then safe_sfx(0) end
          end
        end
      end
    end
  end
end

-- Update Loops ---------------------------------------------------------------

local function update_role(dt, tx, ty, tapped)
  update_confetti(dt)
  if btnp("up") or btnp("left") then role_sel = 1; safe_sfx(5) end
  if btnp("down") or btnp("right") then role_sel = 2; safe_sfx(5) end
  if tapped then
    if in_rect(tx, ty, 20, 116, 280, 46) then
      role_sel = 1
    elseif in_rect(tx, ty, 20, 172, 280, 46) then
      role_sel = 2
    else
      tapped = false
    end
  end
  if btnp("a") or tapped then
    open_port()
    if role_sel == 1 then
      screen = "lobby"
      beacon_t = 0.0
      send_host_beacon(0, 0)
      safe_sfx(2)
    else
      screen = "guest"
      g_hello_t = 0.0
      g_host_seen = -10.0
      g_slot = 0
      g_led = 0
      send_mp("MPJ" .. string.char(3) .. string.sub(g_name, 1, 12))
      safe_sfx(0)
    end
  end
end

local function enter_rename(idx)
  if not players[idx] then return end
  ren_idx = idx
  ren_buf = players[idx].name
  ren_cur = 1
  screen = "rename"
end

local function update_lobby(dt, tx, ty, tapped)
  poll_radio_host()
  beacon_t = beacon_t - dt
  if beacon_t <= 0.0 then
    beacon_t = 0.35
    send_host_beacon(0, 0)
  end
  for i = 1, #players do
    if players[i].flash > 0 then
      players[i].flash = math.max(0, players[i].flash - dt)
    end
  end

  if tapped then
    if in_rect(tx, ty, 4, 3, 52, 16) then
      close_port()
      screen = "role"
      return
    end
    if in_rect(tx, ty, 240, 3, 76, 16) then
      toggle_local_player()
      return
    end
    for i = 1, MAX_PLAYERS do
      local col = (i - 1) % 2
      local row = math.floor((i - 1) / 2)
      local cx = 8 + col * 154
      local cy = 28 + row * 36
      if in_rect(tx, ty, cx, cy, 150, 32) and players[i] then
        lobby_sel = i
        if tx >= cx + 112 then
          enter_rename(i)
        else
          players[i].flash = 0.45
          send_player_cmd(players[i], 3)
          safe_sfx(0)
        end
        return
      end
    end
    if in_rect(tx, ty, 8, 178, 98, 24) then start_quiz(); return end
    if in_rect(tx, ty, 111, 178, 98, 24) then start_draw(); return end
    if in_rect(tx, ty, 214, 178, 98, 24) then start_hurdle(); return end
    if in_rect(tx, ty, 8, 208, 98, 22) and players[lobby_sel] then
      players[lobby_sel].flash = 0.45
      send_player_cmd(players[lobby_sel], 3)
      safe_sfx(0)
      return
    end
    if in_rect(tx, ty, 111, 208, 98, 22) and players[lobby_sel] then
      enter_rename(lobby_sel)
      return
    end
    if in_rect(tx, ty, 214, 208, 98, 22) then
      toggle_local_player()
      return
    end
  end

  if btnp("left") then
    lobby_sel = (lobby_sel > 1) and (lobby_sel - 1) or 14
  elseif btnp("right") then
    lobby_sel = (lobby_sel < 14) and (lobby_sel + 1) or 1
  elseif btnp("up") then
    if lobby_sel >= 12 then lobby_sel = 9
    elseif lobby_sel >= 9 then lobby_sel = math.max(1, #players)
    else lobby_sel = math.max(1, lobby_sel - 2) end
  elseif btnp("down") then
    lobby_sel = 12
  end

  if btnp("b") then
    close_port()
    screen = "role"
    return
  end
  if btnp("a") then
    if lobby_sel == 12 then start_quiz()
    elseif lobby_sel == 13 then start_draw()
    elseif lobby_sel == 14 then start_hurdle()
    elseif lobby_sel == 9 and players[1] then
      send_player_cmd(players[1], 3); safe_sfx(0)
    elseif lobby_sel == 10 and players[1] then
      enter_rename(1)
    elseif lobby_sel == 11 then
      toggle_local_player()
    elseif players[lobby_sel] then
      enter_rename(lobby_sel)
    else
      start_quiz()
    end
  end
end

local function update_rename(dt, tx, ty, tapped)
  poll_radio_host()
  local total = #CHARS + 2
  if btnp("left") then ren_cur = (ren_cur > 1) and (ren_cur - 1) or total end
  if btnp("right") then ren_cur = (ren_cur < total) and (ren_cur + 1) or 1 end
  if btnp("up") then ren_cur = math.max(1, ren_cur - 10) end
  if btnp("down") then ren_cur = math.min(total, ren_cur + 10) end

  local picked = false
  if tapped then
    if in_rect(tx, ty, 8, 8, 60, 18) then screen = "lobby"; return end
    if in_rect(tx, ty, 240, 8, 72, 18) then ren_cur = #CHARS + 2; picked = true end
    for i = 1, total do
      local col = (i - 1) % 10
      local row = math.floor((i - 1) / 10)
      local gx = 10 + col * 30
      local gy = 74 + row * 30
      if in_rect(tx, ty, gx, gy, 28, 26) then
        ren_cur = i
        picked = true
        break
      end
    end
  end

  if btnp("b") then
    screen = "lobby"
    return
  end
  if btnp("a") or picked then
    if ren_cur == #CHARS + 1 then
      if #ren_buf > 0 then
        ren_buf = string.sub(ren_buf, 1, #ren_buf - 1)
        safe_sfx(6)
      end
    elseif ren_cur == #CHARS + 2 then
      local p = players[ren_idx]
      if p and #ren_buf > 0 then
        p.name = ren_buf
        saved_names[p.hex] = ren_buf
        save_names()
        send_player_cmd(p, 3)
        safe_sfx(2)
      end
      screen = "lobby"
    else
      if #ren_buf < 8 then
        ren_buf = ren_buf .. string.sub(CHARS, ren_cur, ren_cur)
        safe_sfx(5)
      end
    end
  end
end

local function quiz_clear()
  quiz_queue = {}
  quiz_spot = 1
  quiz_armed = true
  clear_all_leds()
  send_host_beacon(1, 1)
end

local function quiz_award(delta)
  local entry = quiz_queue[quiz_spot]
  if not entry then return end
  entry.p.score = entry.p.score + delta
  if delta > 0 then
    safe_sfx(2)
    quiz_clear()
  else
    safe_sfx(3)
    send_player_cmd(entry.p, 0)
    quiz_spot = quiz_spot + 1
    if quiz_queue[quiz_spot] then
      send_player_cmd(quiz_queue[quiz_spot].p, 2)
    else
      quiz_clear()
    end
  end
end

local function update_quiz(dt, tx, ty, tapped)
  poll_radio_host()
  beacon_t = beacon_t - dt
  if beacon_t <= 0.0 then
    beacon_t = 0.4
    send_host_beacon(1, #quiz_queue > 0 and 2 or 1)
  end

  local has_spot = quiz_queue[quiz_spot] ~= nil
  if tapped then
    if in_rect(tx, ty, 4, 3, 56, 16) then clear_all_leds(); screen = "lobby"; return end
    if has_spot then
      if in_rect(tx, ty, 10, 126, 98, 28) then quiz_award(1); return end
      if in_rect(tx, ty, 112, 126, 98, 28) then quiz_award(-1); return end
      if in_rect(tx, ty, 214, 126, 96, 28) then quiz_clear(); safe_sfx(0); return end
    else
      if in_rect(tx, ty, 214, 126, 96, 28) then quiz_clear(); safe_sfx(0); return end
    end
    for i = 1, #players do
      local col = (i - 1) % 4
      local row = math.floor((i - 1) / 4)
      local sx = 6 + col * 78
      local sy = 162 + row * 38
      if in_rect(tx, ty, sx, sy + 18, 26, 16) then
        players[i].score = players[i].score - 1
        safe_sfx(6)
        return
      elseif in_rect(tx, ty, sx + 48, sy + 18, 26, 16) then
        players[i].score = players[i].score + 1
        safe_sfx(5)
        return
      end
    end
  end

  if has_spot then
    if btnp("a") then quiz_award(1)
    elseif btnp("b") then quiz_award(-1)
    elseif btnp("up") then quiz_clear(); safe_sfx(0)
    end
  else
    if btnp("a") and by_mac[LOCAL_MAC] then
      on_player_press(by_mac[LOCAL_MAC])
    elseif btnp("b") then
      clear_all_leds()
      screen = "lobby"
    elseif btnp("left") and #players > 0 then
      quiz_sel = (quiz_sel > 1) and (quiz_sel - 1) or #players
    elseif btnp("right") and #players > 0 then
      quiz_sel = (quiz_sel < #players) and (quiz_sel + 1) or 1
    elseif btnp("up") and players[quiz_sel] then
      players[quiz_sel].score = players[quiz_sel].score + 1; safe_sfx(5)
    elseif btnp("down") and players[quiz_sel] then
      players[quiz_sel].score = players[quiz_sel].score - 1; safe_sfx(6)
    end
  end
end

local function update_draw(dt, tx, ty, tapped)
  poll_radio_host()
  beacon_t = beacon_t - dt
  if beacon_t <= 0.0 then
    beacon_t = 0.35
    send_host_beacon(2, draw_phase)
  end
  if draw_flash > 0 then draw_flash = math.max(0, draw_flash - dt) end

  if tapped and in_rect(tx, ty, 4, 3, 56, 16) then
    clear_all_leds()
    screen = "lobby"
    return
  end

  if draw_phase == 0 then
    draw_timer = draw_timer - dt
    if by_mac[LOCAL_MAC] and (btnp("a") or tapped) then
      on_player_press(by_mac[LOCAL_MAC])
    end
    if draw_timer <= 0.0 then
      draw_phase = 1
      draw_go_at = now_t
      draw_flash = 0.25
      send_host_beacon(2, 1)
      safe_sfx(4)
    end
  elseif draw_phase == 1 then
    if by_mac[LOCAL_MAC] and (btnp("a") or tapped) then
      on_player_press(by_mac[LOCAL_MAC])
    end
    if (draw_done_at > 0 and now_t >= draw_done_at)
       or (now_t - draw_go_at > 5.0)
       or (#players > 0 and #draw_res >= #players) then
      draw_phase = 2
      send_host_beacon(2, 2)
    end
  else
    update_confetti(dt)
    if btnp("a") or (tapped and in_rect(tx, ty, 70, 200, 180, 28)) then
      start_draw()
    elseif btnp("b") then
      clear_all_leds()
      screen = "lobby"
    end
  end
end

local function update_hurdle(dt, tx, ty, tapped)
  poll_radio_host()
  beacon_t = beacon_t - dt
  if beacon_t <= 0.0 then
    beacon_t = 0.35
    send_host_beacon(3, hurdle_phase)
  end
  if tapped and in_rect(tx, ty, 4, 3, 56, 16) then
    clear_all_leds()
    screen = "lobby"
    return
  end

  if hurdle_phase == 0 then
    hurdle_timer = hurdle_timer - dt
    if hurdle_timer <= 0.0 then
      hurdle_phase = 1
      send_host_beacon(3, 1)
      safe_sfx(4)
    end
  elseif hurdle_phase == 1 then
    if by_mac[LOCAL_MAC] and (btnp("a") or (tapped and ty > 24)) then
      on_player_press(by_mac[LOCAL_MAC])
    end
    for i = 1, #hurdle_runners do
      local r = hurdle_runners[i]
      if not r.done then
        if r.y > 0 or r.vy > 0 then
          r.y = r.y + r.vy * dt
          r.vy = r.vy - 280.0 * dt
          if r.y <= 0 then
            r.y = 0
            r.vy = 0
          end
        end
        local spd = 34.0 + math.min(r.combo * 3.0, 14.0)
        if r.stun > 0 then
          r.stun = math.max(0, r.stun - dt)
          spd = 10.0
        end
        local prev_x = r.x
        r.x = r.x + spd * dt
        for h = 1, #hurdle_obs do
          local hx = hurdle_obs[h]
          if prev_x < hx and r.x >= hx then
            if r.y < 10.0 then
              r.stun = 0.55
              r.combo = 0
              safe_sfx(6)
            else
              r.combo = r.combo + 1
            end
          end
        end
        if r.x >= TRACK_LEN then
          r.x = TRACK_LEN
          r.done = true
          if not hurdle_winner then
            hurdle_winner = r.p
            r.p.score = r.p.score + 1
            hurdle_phase = 2
            send_player_cmd(r.p, 2)
            send_host_beacon(3, 2)
            spawn_confetti(45)
            safe_sfx(2)
          end
        end
      end
    end
  else
    update_confetti(dt)
    if btnp("a") or (tapped and in_rect(tx, ty, 70, 200, 180, 28)) then
      start_hurdle()
    elseif btnp("b") then
      clear_all_leds()
      screen = "lobby"
    end
  end
end

local function update_guest(dt, tx, ty, tapped)
  poll_radio_guest()
  g_hello_t = g_hello_t - dt
  if g_hello_t <= 0.0 then
    g_hello_t = 1.2
    send_mp("MPJ" .. string.char(3) .. string.sub(g_name, 1, 12))
  end
  if g_flash > 0 then g_flash = math.max(0, g_flash - dt) end
  if g_retry_body and now_t >= g_retry_at then
    send_mp(g_retry_body)
    g_retry_body = nil
  end

  if tapped and in_rect(tx, ty, 4, 3, 56, 16) then
    close_port()
    screen = "role"
    return
  end
  if btnp("b") then
    close_port()
    screen = "role"
    return
  end

  local want = btn("a") or (tapped and ty > 24)
  if btnp("a") or (tapped and ty > 24) then
    g_seq = (g_seq + 1) % 256
    local body = "MPB" .. string.char(g_seq, 1, 1)
    send_mp(body)
    g_retry_body = body
    g_retry_at = now_t + 0.025
    g_flash = 0.25
    g_pressed = true
    safe_sfx(1)
  elseif g_pressed and not want then
    g_pressed = false
    send_mp("MPB" .. string.char(g_seq, 1, 0))
  end
end

-- Drawing --------------------------------------------------------------------

local function draw_role()
  cls(1)
  draw_confetti()
  rect(16, 12, 288, 88, 0)
  rectb(16, 12, 288, 88, 10)
  rectb(18, 14, 284, 84, 14)
  draw_moy(46, 56, 12, true, true)
  draw_moy(274, 56, 14, true, true)
  cprint("MOY PARTY PACK", 160, 26, 10)
  cprint("QUIZ * DRAW * HURDLE", 160, 48, 7)
  cprint("UP TO 8 WIRELESS PLAYERS", 160, 68, 11)

  draw_btn(20, 116, 280, 46, "HOST A PARTY", 3, 7, role_sel == 1)
  draw_btn(20, 172, 280, 46, "JOIN AS GUEST", 2, 7, role_sel == 2)
end

local function draw_lobby()
  cls(1)
  rect(0, 0, W, 22, 0)
  draw_btn(4, 3, 52, 16, "BACK", 5, 7, false)
  print("LOBBY " .. #players .. "/" .. MAX_PLAYERS, 70, 7, 10)
  local loc_lbl = by_mac[LOCAL_MAC] and "-HOST" or "+HOST"
  draw_btn(240, 3, 76, 16, loc_lbl, by_mac[LOCAL_MAC] and 8 or 3, 7, lobby_sel == 11)

  if net_err then
    print(net_err, 158, 7, 8)
  end

  for i = 1, MAX_PLAYERS do
    local col = (i - 1) % 2
    local row = math.floor((i - 1) / 2)
    local cx = 8 + col * 154
    local cy = 28 + row * 36
    local p = players[i]
    local sel = (lobby_sel == i)
    if p then
      local bg = (p.flash > 0) and 10 or 0
      rect(cx, cy, 150, 32, bg)
      rectb(cx, cy, 150, 32, sel and 10 or p.color)
      draw_moy(cx + 16, cy + 16, p.color, p.flash > 0, false)
      local fg = (p.flash > 0) and 0 or 7
      print(string.sub(p.name, 1, 8), cx + 30, cy + 5, fg)
      local tag = KIND_TAG[p.kind] or "DEV"
      print(tag .. " " .. p.score .. "P", cx + 30, cy + 18, (p.flash > 0) and 0 or 6)
      local alive = (p.mac == LOCAL_MAC) or ((now_t - p.seen) < 6.0)
      circ(cx + 102, cy + 9, 2, alive and 11 or 8)
      rect(cx + 112, cy + 6, 34, 20, 5)
      print("REN", cx + 117, cy + 12, 7)
    else
      rect(cx, cy, 150, 32, 0)
      rectb(cx, cy, 150, 32, 5)
      print("SLOT " .. i .. " OPEN", cx + 22, cy + 12, 5)
    end
  end

  draw_btn(8, 178, 98, 24, "1 QUIZ", 12, 7, lobby_sel == 12)
  draw_btn(111, 178, 98, 24, "2 DRAW", 9, 7, lobby_sel == 13)
  draw_btn(214, 178, 98, 24, "3 HURDLE", 11, 0, lobby_sel == 14)

  draw_btn(8, 208, 98, 22, "PING", 5, 7, lobby_sel == 9)
  draw_btn(111, 208, 98, 22, "RENAME", 5, 7, lobby_sel == 10)
  draw_btn(214, 208, 98, 22, loc_lbl, 5, 7, lobby_sel == 11)
end

local function draw_rename()
  cls(1)
  draw_btn(8, 8, 60, 18, "BACK", 5, 7, false)
  cprint("RENAME", 160, 13, 10)
  draw_btn(240, 8, 72, 18, "SAVE", 3, 7, ren_cur == #CHARS + 2)

  rect(20, 34, 280, 28, 0)
  rectb(20, 34, 280, 28, 10)
  local blink = ((math.floor(now_t * 3) % 2) == 0) and "_" or " "
  print(ren_buf .. blink, 32, 44, 7)

  local total = #CHARS + 2
  for i = 1, total do
    local col = (i - 1) % 10
    local row = math.floor((i - 1) / 10)
    local gx = 10 + col * 30
    local gy = 74 + row * 30
    local lbl = (i <= #CHARS) and string.sub(CHARS, i, i) or ((i == #CHARS + 1) and "<" or "OK")
    if lbl == " " then lbl = "_" end
    local bg = (i == #CHARS + 2) and 3 or ((i == #CHARS + 1) and 8 or 0)
    draw_btn(gx, gy, 28, 26, lbl, bg, 7, ren_cur == i)
  end
end

local function draw_quiz()
  cls(1)
  rect(0, 0, W, 22, 0)
  draw_btn(4, 3, 56, 16, "LOBBY", 5, 7, false)
  print("QUIZ BUZZER", 68, 7, 10)

  local spot = quiz_queue[quiz_spot]
  if spot then
    rect(210, 3, 106, 16, 8)
    print("LOCKED #" .. quiz_spot, 220, 7, 7)
  else
    rect(210, 3, 106, 16, 3)
    print("ARMED!", 236, 7, 7)
  end

  rect(8, 26, 304, 94, 0)
  rectb(8, 26, 304, 94, spot and spot.p.color or 11)
  if spot then
    draw_moy(56, 64, spot.p.color, true, true)
    cprint(string.sub(spot.p.name, 1, 8), 56, 88, 10)
    cprint(spot.p.score .. " PTS", 56, 102, 7)
    print("ORDER:", 116, 32, 6)
    for k = 1, math.min(#quiz_queue, 5) do
      local q = quiz_queue[k]
      local qy = 44 + (k - 1) * 14
      local is_cur = (k == quiz_spot)
      if is_cur then
        rect(114, qy - 2, 192, 12, q.p.color)
      end
      local ms_txt = (k == 1) and "1ST" or ("+" .. q.ms)
      print(k .. "." .. string.sub(q.p.name, 1, 7), 118, qy, is_cur and 0 or 7)
      print(ms_txt, 246, qy, is_cur and 0 or 10)
    end
  else
    cprint("WAITING FOR BUZZ...", 160, 62, 11)
    cprint("PRESS ANY BUTTON!", 160, 80, 6)
  end

  draw_btn(10, 126, 98, 28, "+1 OK", spot and 3 or 5, 7, false)
  draw_btn(112, 126, 98, 28, "-1 NEXT", spot and 9 or 5, 7, false)
  draw_btn(214, 126, 96, 28, "CLEAR", 12, 7, false)

  for i = 1, #players do
    local p = players[i]
    local col = (i - 1) % 4
    local row = math.floor((i - 1) / 4)
    local sx = 6 + col * 78
    local sy = 162 + row * 38
    rect(sx, sy, 74, 34, 0)
    rectb(sx, sy, 74, 34, (i == quiz_sel) and 10 or p.color)
    print(string.sub(p.name, 1, 5), sx + 4, sy + 4, p.color)
    print(tostring(p.score), sx + 52, sy + 4, 7)
    rect(sx + 2, sy + 18, 24, 14, 8)
    print("-", sx + 10, sy + 21, 7)
    rect(sx + 48, sy + 18, 24, 14, 3)
    print("+", sx + 56, sy + 21, 7)
  end
end

local function draw_draw()
  cls((draw_flash > 0) and 10 or 1)
  rect(0, 0, W, 22, 0)
  draw_btn(4, 3, 56, 16, "LOBBY", 5, 7, false)
  print("QUICK-DRAW", 112, 7, 10)

  if draw_phase == 0 then
    rect(24, 48, 272, 120, 0)
    rectb(24, 48, 272, 120, 8)
    cprint("HANDS READY...", 160, 80, 9)
    cprint("WAIT FOR FLASH!", 160, 104, 7)
    cprint("EARLY = -1 FOUL", 160, 128, 8)
    local fy = 178
    for i = 1, #draw_res do
      local r = draw_res[i]
      if r.foul then
        cprint("FOUL: " .. r.p.name, 160, fy, 8)
        fy = fy + 12
      end
    end
  elseif draw_phase == 1 then
    rect(16, 40, 288, 140, 10)
    rectb(16, 40, 288, 140, 7)
    cprint("BUZZ NOW!!", 160, 94, 0)
    local elapsed = math.floor((now_t - draw_go_at) * 1000)
    cprint(elapsed .. " MS", 160, 120, 8)
  else
    draw_confetti()
    rect(20, 32, 280, 158, 0)
    rectb(20, 32, 280, 158, 10)
    cprint("ROUND RESULTS", 160, 42, 10)
    local y = 62
    local found_winner = false
    for i = 1, math.min(#draw_res, 6) do
      local r = draw_res[i]
      local tag = r.foul and "FOUL -1" or (r.ms .. "MS")
      local col = r.foul and 8 or ((not found_winner) and 11 or 7)
      if not r.foul and not found_winner then
        found_winner = true
        tag = tag .. " WIN!"
      end
      print(string.sub(r.p.name, 1, 8), 32, y, r.p.color)
      print(tag, 148, y, col)
      y = y + 18
    end
    if #draw_res == 0 then
      cprint("NOBODY BUZZED!", 160, 100, 6)
    end
    draw_btn(70, 200, 180, 28, "NEXT ROUND", 3, 7, true)
  end
end

local function draw_hurdle()
  cls(1)
  rect(0, 0, W, 22, 0)
  draw_btn(4, 3, 56, 16, "LOBBY", 5, 7, false)
  print("HURDLE SPRINT", 104, 7, 10)

  local n = math.max(1, #hurdle_runners)
  local lane_h = math.min(44, math.floor(172 / n))
  local top_y = 26

  for i = 1, #hurdle_runners do
    local r = hurdle_runners[i]
    local ly = top_y + (i - 1) * lane_h
    local ground = ly + lane_h - 6
    rect(4, ly, W - 8, lane_h - 6, (i % 2 == 0) and 2 or 1)
    line(4, ground, W - 5, ground, 6)
    print(string.sub(r.p.name, 1, 6), 6, ly + 3, r.p.color)
    for h = 1, #hurdle_obs do
      local hx = hurdle_obs[h]
      rect(hx - 1, ground - 9, 3, 9, 7)
      rect(hx - 2, ground - 9, 5, 3, 8)
    end
  end

  -- Checkered finish line across all lanes
  for y = top_y, top_y + n * lane_h - 4, 4 do
    local alt = (math.floor(y / 4) % 2)
    rect(TRACK_LEN + 8, y, 4, 4, alt == 0 and 7 or 0)
    rect(TRACK_LEN + 12, y, 4, 4, alt == 0 and 0 or 7)
  end

  -- Draw runners on top of lanes and finish line
  for i = 1, #hurdle_runners do
    local r = hurdle_runners[i]
    local ly = top_y + (i - 1) * lane_h
    local ground = ly + lane_h - 6
    local ry = ground - 5 - math.floor(r.y * 0.45)
    local col = (r.stun > 0 and (math.floor(now_t * 16) % 2 == 0)) and 8 or r.p.color
    draw_moy(math.floor(r.x), ry, col, r.y > 2, false)
  end

  if hurdle_phase == 0 then
    rect(64, 92, 192, 42, 0)
    rectb(64, 92, 192, 42, 10)
    cprint("GET SET... " .. math.ceil(hurdle_timer), 160, 102, 10)
    cprint("TAP TO JUMP!", 160, 118, 7)
  elseif hurdle_phase == 2 then
    draw_confetti()
    rect(40, 72, 240, 82, 0)
    rectb(40, 72, 240, 82, 10)
    if hurdle_winner then
      draw_moy(78, 112, hurdle_winner.color, true, true)
      print("WINNER!", 112, 88, 10)
      print(hurdle_winner.name .. " +1", 112, 108, 7)
      print("PTS: " .. hurdle_winner.score, 112, 126, 11)
    end
    draw_btn(70, 200, 180, 28, "RACE AGAIN", 3, 7, true)
  end
end

local function draw_guest()
  local strobe = (g_led == 2 and (math.floor(now_t * 10) % 2 == 0))
  cls(strobe and 10 or 1)
  rect(0, 0, W, 22, 0)
  draw_btn(4, 3, 56, 16, "BACK", 5, 7, false)
  print(string.sub(g_name, 1, 8), 68, 7, g_color)

  local linked = (now_t - g_host_seen) < 4.0
  print(linked and "LINKED" or "SCAN..", 248, 7, linked and 11 or 9)

  local cx, cy = 160, 128
  local r = (g_flash > 0 or g_pressed) and 68 or 74
  circ(cx, cy + 6, 76, 0)
  circ(cx, cy, r, (g_flash > 0) and 10 or g_color)
  circb(cx, cy, r, 7)
  circb(cx, cy, r - 3, 0)
  draw_moy(cx, cy - 16, 7, g_flash > 0 or strobe, strobe)

  local action = "BUZZ!"
  if g_mode == 3 then action = "JUMP!"
  elseif g_mode == 2 and g_state == 0 then action = "WAIT..."
  end
  cprint(action, cx, cy + 14, 0)
  cprint("PRESS A / TAP", cx, cy + 32, 0)

  if g_led == 2 then
    cprint("YOUR TURN #1!", 160, 214, 0)
  elseif net_err then
    cprint(net_err, 160, 214, 8)
  else
    local modes = { [0] = "LOBBY", [1] = "QUIZ", [2] = "QUICK-DRAW", [3] = "HURDLES" }
    cprint(modes[g_mode] or "PARTY", 160, 214, 6)
  end
end

-- Entry Points ---------------------------------------------------------------

function _init()
  math.randomseed(12345)
  load_prefs()
  spawn_confetti(28)
end

function _update(dt)
  now_t = now_t + dt
  local tx, ty, tapped = 0, 0, false
  if touch then
    local x, y, tap = touch()
    if x and y then tx, ty, tapped = x, y, tap end
  end

  if screen == "role" then
    update_role(dt, tx, ty, tapped)
  elseif screen == "lobby" then
    update_lobby(dt, tx, ty, tapped)
  elseif screen == "rename" then
    update_rename(dt, tx, ty, tapped)
  elseif screen == "quiz" then
    update_quiz(dt, tx, ty, tapped)
  elseif screen == "draw" then
    update_draw(dt, tx, ty, tapped)
  elseif screen == "hurdle" then
    update_hurdle(dt, tx, ty, tapped)
  elseif screen == "guest" then
    update_guest(dt, tx, ty, tapped)
  end
end

function _draw()
  if screen == "role" then
    draw_role()
  elseif screen == "lobby" then
    draw_lobby()
  elseif screen == "rename" then
    draw_rename()
  elseif screen == "quiz" then
    draw_quiz()
  elseif screen == "draw" then
    draw_draw()
  elseif screen == "hurdle" then
    draw_hurdle()
  elseif screen == "guest" then
    draw_guest()
  end
end
