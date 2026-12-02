-- Moy Party Pack: wireless party games over ESP-NOW T_PORT port 42.
-- Speaks the shared "MP" binary protocol with C3/XIAO Zero Button Mode,
-- Moybyte handheld guests, and browser guests.

local W, H = 320, 240
local PORT_CFG = "port=42 from=any"
local MAX_PLAYERS = 8
local COLORS = {12, 14, 11, 9, 10, 8, 15, 6}
local SHADE  = { [12]=1, [14]=2, [11]=3, [9]=4, [10]=9, [8]=2, [15]=4, [6]=5, [13]=1 }
local HILITE = { [12]=7, [14]=15, [11]=10, [9]=10, [10]=7, [8]=14, [15]=7, [6]=7, [13]=7 }
local CHEEK  = { [12]=14, [14]=8, [11]=14, [9]=8, [10]=14, [8]=15, [15]=14, [6]=14, [13]=14 }
local KIND_TAG = { [0]="HOST", [1]="C3", [2]="XIAO", [3]="CON", [4]="WEB" }
local LOCAL_MAC = "\0\0\0\0\0\1"
local BCAST_MAC = "\255\255\255\255\255\255"
local CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_ "
local CKEY = 13

-- Why the radio did not open, in words a player can act on: the code name
-- moybyte.dev_open answers (moy_app_err.h), or NO_RADIO / NOT_ALLOWED where
-- this console has no moybyte table or no dev_open (the "Talk to nearby
-- consoles" permission turned off). Each is a title and its hint lines.
local RESTART = {"THE RADIO WOULD NOT START", "RESTART THE CONSOLE,", "THEN TRY AGAIN"}
local RADIO_WHY = {
  NO_RADIO = {"THIS CONSOLE HAS NO PARTY RADIO", "PLAY ON ANOTHER CONSOLE"},
  ABSENT = {"THIS CONSOLE HAS NO PARTY RADIO", "PLAY ON ANOTHER CONSOLE"},
  NOT_ALLOWED = {"PARTY PACK MAY NOT USE THE RADIO", "TURN ON TALK TO NEARBY CONSOLES", "IN SETTINGS > APP PERMISSIONS"},
  DENIED = {"PARTY PACK MAY NOT USE THE RADIO", "TURN ON TALK TO NEARBY CONSOLES", "IN SETTINGS > APP PERMISSIONS"},
  BUSY = {"ANOTHER APP IS USING THE RADIO", "CLOSE IT, THEN TRY AGAIN"},
  FULL = {"OTHER APPS FILL THE RADIO", "CLOSE ONE, THEN TRY AGAIN"},
  IO = RESTART,
  NOMEM = RESTART,
}

-- Compact 5x7 pixel font: 7 bitmask bytes per glyph in ONE flat string (0 subtables!)
local BIG_IDX = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!.-+ "
local BIG_BITS =
  "\14\17\17\31\17\17\17\30\17\17\30\17\17\30\15\16\16\16\16\16\15\30\17\17\17\17\17\30" ..
  "\31\16\16\30\16\16\31\31\16\16\30\16\16\16\15\16\16\23\17\17\14\17\17\17\31\17\17\17" ..
  "\31\4\4\4\4\4\31\7\2\2\2\18\18\12\17\18\20\24\20\18\17\16\16\16\16\16\16\31" ..
  "\17\27\21\21\17\17\17\17\25\21\19\17\17\17\14\17\17\17\17\17\14\30\17\17\30\16\16\16" ..
  "\14\17\17\17\21\18\13\30\17\17\30\20\18\17\15\16\16\14\1\1\30\31\4\4\4\4\4\4" ..
  "\17\17\17\17\17\17\14\17\17\17\17\17\10\4\17\17\17\21\21\27\17\17\17\10\4\10\17\17" ..
  "\17\17\10\4\4\4\4\31\1\2\4\8\16\31\14\19\21\21\25\17\14\4\12\4\4\4\4\14" ..
  "\14\17\1\6\8\16\31\30\1\1\14\1\1\30\2\6\10\18\31\2\2\31\16\30\1\1\17\14" ..
  "\14\16\30\17\17\17\14\31\1\2\4\8\8\8\14\17\17\14\17\17\14\14\17\17\15\1\1\14" ..
  "\4\4\4\4\4\0\4\0\0\0\0\0\12\12\0\0\0\31\0\0\0\0\4\4\31\4\4\0\0\0\0\0\0\0\0"

-- Global state
local screen, role_sel, now_t, beacon_t = "role", 1, 0.0, 0.0
local net_h, net_err, host_name = nil, nil, "PARTY HOST"
local players, by_mac, saved_names, lobby_sel = {}, {}, {}, 12
local ren_idx, ren_buf, ren_cur = 1, "", 1
local quiz_queue, quiz_spot, quiz_t0, quiz_armed, quiz_sel = {}, 1, 0.0, true, 1
local draw_phase, draw_timer, draw_go_at, draw_res, draw_done_at, draw_flash = 0, 0.0, 0.0, {}, 0.0, 0.0
local hurdle_phase, hurdle_timer, hurdle_runners, hurdle_obs, hurdle_winner = 0, 0.0, {}, {}, nil
local TRACK_LEN = 250
local dust, confetti = {}, {}
local g_host_name, g_host_seen, g_mode, g_state, g_slot, g_color, g_led = "", -10.0, 0, 0, 0, 8, 0
local g_name, g_seq, g_hello_t, g_pressed, g_flash, g_retry_at, g_retry_body = "GUEST", 0, 0.0, false, 0.0, -1.0, nil

-- Helpers --------------------------------------------------------------------

local function safe_sfx(n) if sfx then sfx(n) end end

local function mac_hex(mac)
  if not mac or #mac < 6 then return "000000000000" end
  local b1, b2, b3, b4, b5, b6 = string.byte(mac, 1, 6)
  return string.format("%02X%02X%02X%02X%02X%02X", b1, b2, b3, b4, b5, b6)
end

local function in_rect(x, y, rx, ry, rw, rh)
  return x >= rx and x < rx + rw and y >= ry and y < ry + rh
end

local function oprint(s, x, y, fg, sh)
  sh = sh or 0
  print(s, x + 1, y + 1, sh); print(s, x, y + 1, sh); print(s, x, y, fg)
end

local function ocprint(s, cx, y, fg, sh)
  oprint(s, cx - math.floor(#s * 4), y, fg, sh)
end

local function rrect(x, y, w, h, c)
  rect(x + 1, y, w - 2, h, c); rect(x, y + 1, w, h - 2, c)
end

local function rrectb(x, y, w, h, c)
  line(x + 1, y, x + w - 2, y, c)
  line(x + 1, y + h - 1, x + w - 2, y + h - 1, c)
  line(x, y + 1, x, y + h - 2, c)
  line(x + w - 1, y + 1, x + w - 1, y + h - 2, c)
end

local function draw_big_text(text, cx, y, sc, top_c, bot_c, sh_c)
  sh_c = sh_c or 0
  local bw = sc + (sc >= 3 and 1 or 0)
  local step = (sc >= 3) and (6 * sc + 2) or (6 * sc)
  local x0 = cx - math.floor((#text * step - sc) / 2)
  for pass = 1, 2 do
    for i = 1, #text do
      local idx = string.find(BIG_IDX, string.sub(text, i, i), 1, true)
      if idx then
        local off = (idx - 1) * 7
        local gx = x0 + (i - 1) * step
        for r = 1, 7 do
          local bits = string.byte(BIG_BITS, off + r)
          if bits > 0 then
            local py = y + (r - 1) * sc
            local col = (r <= 3) and top_c or bot_c
            local m = 16
            for c = 0, 4 do
              if (bits & m) ~= 0 then
                local px = gx + c * sc
                if pass == 1 then
                  rect(px - 1, py - 1, bw + 2, sc + 2, sh_c)
                  rect(px, py + sc, bw + 1, 2, sh_c)
                else
                  rect(px, py, bw, sc, col)
                end
              end
              m = m >> 1
            end
          end
        end
      end
    end
  end
end

local function draw_arcade_btn(x, y, w, h, label, body_c, hi_c, dark_c, fg, sel, isx, isy)
  rrect(x, y + 2, w, h, 0)
  rrect(x, y, w, h, 0)
  rect(x + 2, y + h - 4, w - 4, 3, dark_c)
  rect(x + 2, y + 2, w - 4, h - 6, body_c)
  rect(x + 3, y + 2, w - 6, 2, hi_c)
  if sel then
    local pulse = (math.floor(now_t * 6) % 2 == 0) and 10 or 7
    rrectb(x - 1, y - 1, w + 2, h + 2, pulse)
    rrectb(x - 2, y - 2, w + 4, h + 4, 10)
    if x >= 14 then
      sspr(64, 56, 8, 8, x - 11 + math.floor(math.sin(now_t * 10) * 2), y + math.floor((h - 8) / 2), 8, 8, CKEY)
    end
  end
  local tw = #label * 8
  local ty = y + math.floor((h - 10) / 2)
  if isx ~= nil then
    local sx = x + math.floor((w - (18 + tw)) / 2)
    sspr(isx, isy, 16, 16, sx, y + math.floor((h - 18) / 2), 16, 16, CKEY)
    oprint(label, sx + 19, ty, fg, 0)
  else
    oprint(label, x + math.floor((w - tw) / 2), ty, fg, 0)
  end
end

local function apply_moy_pal(c)
  pal(12, c); pal(1, SHADE[c] or 1); pal(6, HILITE[c] or 7); pal(15, HILITE[c] or 7); pal(14, CHEEK[c] or 14)
end

local function draw_moy_hero(x, y, size, c, happy, hat, flip)
  apply_moy_pal(c)
  sspr(happy and 24 or 0, 0, 24, 24, x, y, size, size, CKEY, flip or 0)
  pal()
  if hat then
    local hs = math.floor(size * 0.68)
    sspr(72, 0, 16, 16, x + math.floor((size - hs) / 2), y - math.floor(hs * 0.72), hs, hs, CKEY)
  end
end

local function draw_moy_face(x, y, size, c)
  apply_moy_pal(c); sspr(0, 24, 16, 16, x, y, size, size, CKEY); pal()
end

local function draw_moy_duel(x, y, size, c, flip)
  apply_moy_pal(c); sspr(48, 0, 24, 24, x, y, size, size, CKEY, flip or 0); pal()
end

local function draw_moy_runner(x, y, size, c, frame)
  apply_moy_pal(c)
  local sx = (frame == "run2") and 32 or ((frame == "jump") and 48 or ((frame == "bonk") and 64 or 16))
  sspr(sx, 24, 16, 16, x, y, size, size, CKEY)
  pal()
end

-- Prefs & Networking ---------------------------------------------------------

local function load_prefs()
  if not prefs then return end
  local n = prefs.get("names", nil)
  saved_names = (type(n) == "table") and n or {}
  local gn = prefs.get("guest_name", nil)
  if type(gn) == "string" and #gn > 0 then g_name = string.sub(gn, 1, 8) end
end

local function save_names()
  if prefs then prefs.set("names", saved_names) end
end

local function open_port()
  if net_h ~= nil then return true end
  if collectgarbage then collectgarbage("collect") end
  if not moybyte then net_err = RADIO_WHY.NO_RADIO; return false end
  if not moybyte.dev_open then net_err = RADIO_WHY.NOT_ALLOWED; return false end
  local h, err = moybyte.dev_open("net", PORT_CFG)
  if h then net_h = h; net_err = nil; return true end
  net_err = RADIO_WHY[tostring(err)] or RESTART
  return false
end

local function close_port()
  if net_h ~= nil and moybyte and moybyte.dev_close then moybyte.dev_close(net_h) end
  net_h = nil
end

local function send_mp(body)
  if net_h ~= nil and moybyte and moybyte.dev_write then moybyte.dev_write(net_h, body) end
end

local function send_host_beacon(mode, st)
  send_mp("MPH" .. string.char(mode, st) .. string.sub(host_name, 1, 16))
end

local function send_player_cmd(p, led_mode)
  if not p or p.mac == LOCAL_MAC then return end
  p.led = led_mode
  local slot = 0
  for i = 1, #players do if players[i] == p then slot = i - 1 break end end
  send_mp("MPC" .. p.mac .. string.char(slot, p.color, led_mode) .. string.sub(p.name or "", 1, 12))
end

local function clear_all_leds()
  for i = 1, #players do players[i].led = 0 end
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
    nm = (raw_name and #raw_name > 0) and string.sub(raw_name, 1, 8) or ("P" .. (#players + 1) .. "-" .. string.sub(hx, 9, 12))
  end
  local idx = #players + 1
  p = { mac=mac, hex=hx, name=nm, kind=kind or 1, color=COLORS[((idx - 1) % #COLORS) + 1], score=0, seen=now_t, flash=0.4, last_seq=-1, led=0 }
  players[idx] = p; by_mac[mac] = p
  safe_sfx(0); send_player_cmd(p, 3)
  return p, true
end

local function toggle_local_player()
  local p = by_mac[LOCAL_MAC]
  if p then
    for i = 1, #players do if players[i] == p then table.remove(players, i) break end end
    by_mac[LOCAL_MAC] = nil; safe_sfx(6)
  else
    ensure_player(LOCAL_MAC, 0, "HOST")
  end
end

-- Particles ------------------------------------------------------------------

local function spawn_confetti(n)
  confetti = {}
  for i = 1, n do
    confetti[i] = { x=math.random(0, W-1), y=math.random(-36, H-1), vy=18+math.random(0,32), vx=math.random(-14,14), c=COLORS[((i-1)%#COLORS)+1], w=(i%2==0) and 3 or 2, h=(i%3==0) and 2 or 3 }
  end
end

local function update_confetti(dt)
  for i = 1, #confetti do
    local f = confetti[i]
    f.y = f.y + f.vy * dt; f.x = (f.x + f.vx * dt) % W
    if f.y > H + 4 then f.y = -4; f.x = math.random(0, W - 1) end
  end
end

local function draw_confetti(max_y)
  max_y = max_y or H
  for i = 1, #confetti do
    local f = confetti[i]
    if f.y < max_y then rect(math.floor(f.x), math.floor(f.y), f.w, f.h, f.c) end
  end
end

local function spawn_dust(x, y, n)
  for i = 1, n do
    dust[#dust + 1] = { x=x+math.random(-3,3), y=y+math.random(-2,1), vx=-12-math.random(0,22), vy=-8-math.random(0,16), t=0.35+math.random()*0.2, r=math.random(1,3) }
  end
end

local function update_dust(dt)
  local i = 1
  while i <= #dust do
    local d = dust[i]
    d.t = d.t - dt
    if d.t <= 0 then table.remove(dust, i)
    else d.x = d.x + d.vx * dt; d.y = d.y + d.vy * dt; i = i + 1 end
  end
end

local function draw_dust()
  for i = 1, #dust do
    local d = dust[i]
    circ(math.floor(d.x), math.floor(d.y), math.max(1, math.floor(d.r * (d.t / 0.45))), (d.t > 0.2) and 7 or 6)
  end
end

-- Game Mode Starters & Host Event Routing ------------------------------------

local function start_quiz()
  screen = "quiz"; quiz_queue = {}; quiz_spot = 1; quiz_armed = true; quiz_sel = 1
  clear_all_leds(); send_host_beacon(1, 1); safe_sfx(4)
end

local function start_draw()
  screen = "draw"; draw_phase = 0; draw_timer = 1.8 + math.random() * 2.7
  draw_go_at = 0.0; draw_res = {}; draw_done_at = 0.0; draw_flash = 0.0
  clear_all_leds(); send_host_beacon(2, 0); safe_sfx(0)
end

local function start_hurdle()
  screen = "hurdle"; hurdle_phase = 0; hurdle_timer = 2.0; hurdle_winner = nil
  hurdle_runners = {}; dust = {}
  if #players == 0 then ensure_player(LOCAL_MAC, 0, "HOST") end
  for i = 1, #players do
    hurdle_runners[i] = { p=players[i], x=26.0, y=0.0, vy=0.0, stun=0.0, combo=0, done=false }
  end
  hurdle_obs = {84, 134, 184, 230}
  clear_all_leds(); send_host_beacon(3, 0); safe_sfx(0)
end

local function on_player_press(p)
  if not p then return end
  p.flash = 0.35
  if screen == "lobby" then safe_sfx(1); return end
  if screen == "quiz" then
    if not quiz_armed then return end
    for i = 1, #quiz_queue do if quiz_queue[i].mac == p.mac then return end end
    local ms = 0
    if #quiz_queue == 0 then
      quiz_t0 = now_t; quiz_spot = 1; safe_sfx(1); send_player_cmd(p, 2); send_host_beacon(1, 2)
    else
      ms = math.floor((now_t - quiz_t0) * 1000 + 0.5)
    end
    quiz_queue[#quiz_queue + 1] = { mac=p.mac, p=p, ms=ms }
  elseif screen == "draw" then
    if draw_phase == 2 then return end
    for i = 1, #draw_res do if draw_res[i].mac == p.mac then return end end
    if draw_phase == 0 then
      p.score = p.score - 1
      draw_res[#draw_res + 1] = { mac=p.mac, p=p, ms=-1, foul=true }
      safe_sfx(3); send_player_cmd(p, 1)
    elseif draw_phase == 1 then
      local ms = math.floor((now_t - draw_go_at) * 1000 + 0.5)
      local first_ok = true
      for i = 1, #draw_res do if not draw_res[i].foul then first_ok = false break end end
      draw_res[#draw_res + 1] = { mac=p.mac, p=p, ms=ms, foul=false }
      if first_ok then
        p.score = p.score + 1; draw_done_at = now_t + 1.8
        safe_sfx(2); send_player_cmd(p, 2); spawn_confetti(42)
      else safe_sfx(1) end
    end
  elseif screen == "hurdle" and hurdle_phase == 1 then
    local lane_h = math.min(52, math.floor((H - 80) / math.max(3, #hurdle_runners)))
    for i = 1, #hurdle_runners do
      local r = hurdle_runners[i]
      if r.p == p and r.y <= 0.5 and r.stun <= 0.0 and not r.done then
        r.vy = 96.0
        spawn_dust(r.x, 78 + (i - 1) * lane_h + lane_h - 6, 5)
        safe_sfx(5); break
      end
    end
  end
end

-- Radio Polling --------------------------------------------------------------

local function poll_radio_host()
  if net_h == nil then return end
  local raw = moybyte.dev_read(net_h, 2048)
  if not raw or #raw < 10 then return end
  local pos, n = 1, #raw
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
        local p, added = ensure_player(mac, string.byte(body, 4), (#body > 4) and string.sub(body, 5, 16) or "")
        if p and not added then send_player_cmd(p, p.led) end
      elseif tag == 66 and #body >= 6 then
        local seq, down = string.byte(body, 4), string.byte(body, 6)
        local p = ensure_player(mac, 1, "")
        if p and down == 1 and seq ~= p.last_seq then p.last_seq = seq; on_player_press(p) end
      end
    end
  end
end

local function poll_radio_guest()
  if net_h == nil then return end
  local raw = moybyte.dev_read(net_h, 2048)
  if not raw or #raw < 10 then return end
  local pos, n = 1, #raw
  while pos + 9 <= n do
    local port = string.byte(raw, pos + 6) + string.byte(raw, pos + 7) * 256
    local len = string.byte(raw, pos + 8) + string.byte(raw, pos + 9) * 256
    if pos + 9 + len > n then break end
    local body = string.sub(raw, pos + 10, pos + 9 + len)
    pos = pos + 10 + len
    if port == 42 and #body >= 3 and string.sub(body, 1, 2) == "MP" then
      local tag = string.byte(body, 3)
      if tag == 72 and #body >= 5 then
        g_host_seen = now_t; g_mode = string.byte(body, 4); g_state = string.byte(body, 5)
        if #body > 5 then g_host_name = string.sub(body, 6, 21) end
      elseif tag == 67 and #body >= 12 then
        local target = string.sub(body, 4, 9)
        local slot, col, led = string.byte(body, 10), string.byte(body, 11), string.byte(body, 12)
        local nm = (#body > 12) and string.sub(body, 13, 24) or ""
        if target == BCAST_MAC then g_led = led
        elseif nm == g_name or g_slot == 0 or g_slot == slot + 1 then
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

-- Update Loops ---------------------------------------------------------------

local function update_role(dt, tx, ty, tapped)
  update_confetti(dt)
  if btnp("up") or btnp("left") then role_sel = 1; safe_sfx(5) end
  if btnp("down") or btnp("right") then role_sel = 2; safe_sfx(5) end
  if tapped then
    if in_rect(tx, ty, 38, 126, 244, 42) then role_sel = 1
    elseif in_rect(tx, ty, 38, 174, 244, 42) then role_sel = 2
    else tapped = false end
  end
  if btnp("a") or tapped then
    open_port()
    if role_sel == 1 then
      screen = "lobby"; beacon_t = 0.0; send_host_beacon(0, 0); safe_sfx(2)
    else
      screen = "guest"; g_hello_t = 0.0; g_host_seen = -10.0; g_slot = 0; g_led = 0
      send_mp("MPJ" .. string.char(3) .. string.sub(g_name, 1, 12)); safe_sfx(0)
    end
  end
end

local function enter_rename(idx)
  if not players[idx] then return end
  ren_idx = idx; ren_buf = players[idx].name; ren_cur = 1; screen = "rename"
end

local function update_lobby(dt, tx, ty, tapped)
  poll_radio_host()
  beacon_t = beacon_t - dt
  if beacon_t <= 0.0 then beacon_t = 0.35; send_host_beacon(0, 0) end
  for i = 1, #players do
    if players[i].flash > 0 then players[i].flash = math.max(0, players[i].flash - dt) end
  end
  if tapped then
    if in_rect(tx, ty, 4, 3, 52, 18) then close_port(); screen = "role"; return end
    if in_rect(tx, ty, 240, 3, 74, 18) then toggle_local_player(); return end
    for i = 1, MAX_PLAYERS do
      local cx = 8 + ((i - 1) % 2) * 154
      local cy = 28 + math.floor((i - 1) / 2) * 34
      if in_rect(tx, ty, cx, cy, 150, 31) and players[i] then
        lobby_sel = i
        if tx >= cx + 122 then enter_rename(i)
        else players[i].flash = 0.45; send_player_cmd(players[i], 3); safe_sfx(0) end
        return
      end
    end
    if in_rect(tx, ty, 8, 175, 98, 28) then start_quiz(); return end
    if in_rect(tx, ty, 111, 175, 98, 28) then start_draw(); return end
    if in_rect(tx, ty, 214, 175, 98, 28) then start_hurdle(); return end
    if in_rect(tx, ty, 8, 208, 98, 24) and players[lobby_sel] then
      players[lobby_sel].flash = 0.45; send_player_cmd(players[lobby_sel], 3); safe_sfx(0); return
    end
    if in_rect(tx, ty, 111, 208, 98, 24) and players[lobby_sel] then enter_rename(lobby_sel); return end
    if in_rect(tx, ty, 214, 208, 98, 24) then toggle_local_player(); return end
  end
  if btnp("left") then lobby_sel = (lobby_sel > 1) and (lobby_sel - 1) or 14
  elseif btnp("right") then lobby_sel = (lobby_sel < 14) and (lobby_sel + 1) or 1
  elseif btnp("up") then
    lobby_sel = (lobby_sel >= 12) and 9 or ((lobby_sel >= 9) and math.max(1, #players) or math.max(1, lobby_sel - 2))
  elseif btnp("down") then lobby_sel = 12 end
  if btnp("b") then close_port(); screen = "role"; return end
  if btnp("a") then
    if lobby_sel == 12 then start_quiz()
    elseif lobby_sel == 13 then start_draw()
    elseif lobby_sel == 14 then start_hurdle()
    elseif lobby_sel == 9 and players[1] then send_player_cmd(players[1], 3); safe_sfx(0)
    elseif lobby_sel == 10 and players[1] then enter_rename(1)
    elseif lobby_sel == 11 then toggle_local_player()
    elseif players[lobby_sel] then enter_rename(lobby_sel)
    else start_quiz() end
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
    if in_rect(tx, ty, 4, 3, 56, 18) then screen = "lobby"; return end
    if in_rect(tx, ty, 246, 3, 68, 18) then ren_cur = #CHARS + 2; picked = true end
    for i = 1, total do
      if in_rect(tx, ty, 10 + ((i - 1) % 10) * 30, 74 + math.floor((i - 1) / 10) * 30, 28, 26) then
        ren_cur = i; picked = true; break
      end
    end
  end
  if btnp("b") then screen = "lobby"; return end
  if btnp("a") or picked then
    if ren_cur == #CHARS + 1 then
      if #ren_buf > 0 then ren_buf = string.sub(ren_buf, 1, #ren_buf - 1); safe_sfx(6) end
    elseif ren_cur == #CHARS + 2 then
      local p = players[ren_idx]
      if p and #ren_buf > 0 then
        p.name = ren_buf; saved_names[p.hex] = ren_buf; save_names(); send_player_cmd(p, 3); safe_sfx(2)
      end
      screen = "lobby"
    elseif #ren_buf < 8 then
      ren_buf = ren_buf .. string.sub(CHARS, ren_cur, ren_cur); safe_sfx(5)
    end
  end
end

local function quiz_clear()
  quiz_queue = {}; quiz_spot = 1; quiz_armed = true; clear_all_leds(); send_host_beacon(1, 1)
end

local function quiz_award(delta)
  local entry = quiz_queue[quiz_spot]
  if not entry then return end
  entry.p.score = entry.p.score + delta
  if delta > 0 then safe_sfx(2); quiz_clear()
  else
    safe_sfx(3); send_player_cmd(entry.p, 0); quiz_spot = quiz_spot + 1
    if quiz_queue[quiz_spot] then send_player_cmd(quiz_queue[quiz_spot].p, 2) else quiz_clear() end
  end
end

local function update_quiz(dt, tx, ty, tapped)
  poll_radio_host()
  beacon_t = beacon_t - dt
  if beacon_t <= 0.0 then beacon_t = 0.4; send_host_beacon(1, #quiz_queue > 0 and 2 or 1) end
  local has_spot = (quiz_queue[quiz_spot] ~= nil)
  if tapped then
    if in_rect(tx, ty, 4, 2, 56, 18) then clear_all_leds(); screen = "lobby"; return end
    if has_spot then
      if in_rect(tx, ty, 10, 125, 96, 28) then quiz_award(1); return end
      if in_rect(tx, ty, 112, 125, 96, 28) then quiz_award(-1); return end
    end
    if in_rect(tx, ty, 214, 125, 96, 28) then quiz_clear(); safe_sfx(0); return end
    local compact = (#players > 4)
    for i = 1, #players do
      local sx = 6 + ((i - 1) % 4) * 78
      local sy = compact and (159 + math.floor((i - 1) / 4) * 39) or 159
      local by = compact and (sy + 20) or (sy + 54)
      if in_rect(tx, ty, sx + 4, by, 30, 18) then players[i].score = players[i].score - 1; safe_sfx(6); return
      elseif in_rect(tx, ty, sx + 40, by, 30, 18) then players[i].score = players[i].score + 1; safe_sfx(5); return end
    end
  end
  if has_spot then
    if btnp("a") then quiz_award(1)
    elseif btnp("b") then quiz_award(-1)
    elseif btnp("up") then quiz_clear(); safe_sfx(0) end
  else
    if btnp("a") and by_mac[LOCAL_MAC] then on_player_press(by_mac[LOCAL_MAC])
    elseif btnp("b") then clear_all_leds(); screen = "lobby"
    elseif btnp("left") and #players > 0 then quiz_sel = (quiz_sel > 1) and (quiz_sel - 1) or #players
    elseif btnp("right") and #players > 0 then quiz_sel = (quiz_sel < #players) and (quiz_sel + 1) or 1
    elseif btnp("up") and players[quiz_sel] then players[quiz_sel].score = players[quiz_sel].score + 1; safe_sfx(5)
    elseif btnp("down") and players[quiz_sel] then players[quiz_sel].score = players[quiz_sel].score - 1; safe_sfx(6) end
  end
end

local function update_draw(dt, tx, ty, tapped)
  poll_radio_host()
  beacon_t = beacon_t - dt
  if beacon_t <= 0.0 then beacon_t = 0.35; send_host_beacon(2, draw_phase) end
  if draw_flash > 0 then draw_flash = math.max(0, draw_flash - dt) end
  if tapped and in_rect(tx, ty, 4, 2, 56, 18) then clear_all_leds(); screen = "lobby"; return end
  if draw_phase == 0 then
    draw_timer = draw_timer - dt
    if by_mac[LOCAL_MAC] and (btnp("a") or tapped) then on_player_press(by_mac[LOCAL_MAC]) end
    if draw_timer <= 0.0 then
      draw_phase = 1; draw_go_at = now_t; draw_flash = 0.22; send_host_beacon(2, 1); safe_sfx(4)
    end
  elseif draw_phase == 1 then
    if by_mac[LOCAL_MAC] and (btnp("a") or tapped) then on_player_press(by_mac[LOCAL_MAC]) end
    if (draw_done_at > 0 and now_t >= draw_done_at) or (now_t - draw_go_at > 5.0) or (#players > 0 and #draw_res >= #players) then
      draw_phase = 2; send_host_beacon(2, 2)
    end
  else
    update_confetti(dt)
    if btnp("a") or (tapped and in_rect(tx, ty, 70, 192, 180, 28)) then start_draw()
    elseif btnp("b") then clear_all_leds(); screen = "lobby" end
  end
end

local function update_hurdle(dt, tx, ty, tapped)
  poll_radio_host(); update_dust(dt)
  beacon_t = beacon_t - dt
  if beacon_t <= 0.0 then beacon_t = 0.35; send_host_beacon(3, hurdle_phase) end
  if tapped and in_rect(tx, ty, 4, 2, 56, 16) then clear_all_leds(); screen = "lobby"; return end
  if hurdle_phase == 0 then
    hurdle_timer = hurdle_timer - dt
    if hurdle_timer <= 0.0 then hurdle_phase = 1; send_host_beacon(3, 1); safe_sfx(4) end
  elseif hurdle_phase == 1 then
    if by_mac[LOCAL_MAC] and (btnp("a") or (tapped and ty > 22)) then on_player_press(by_mac[LOCAL_MAC]) end
    for i = 1, #hurdle_runners do
      local r = hurdle_runners[i]
      if not r.done then
        if r.y > 0 or r.vy > 0 then
          r.y = r.y + r.vy * dt; r.vy = r.vy - 290.0 * dt
          if r.y <= 0 then r.y = 0; r.vy = 0 end
        end
        local spd = 34.0 + math.min(r.combo * 3.0, 14.0)
        if r.stun > 0 then r.stun = math.max(0, r.stun - dt); spd = 10.0 end
        local prev_x = r.x; r.x = r.x + spd * dt
        for h = 1, #hurdle_obs do
          local hx = hurdle_obs[h]
          if prev_x < hx and r.x >= hx then
            if r.y < 10.0 then r.stun = 0.55; r.combo = 0; safe_sfx(6)
            else r.combo = r.combo + 1 end
          end
        end
        if r.x >= TRACK_LEN then
          r.x = TRACK_LEN; r.done = true
          if not hurdle_winner then
            hurdle_winner = r.p; r.p.score = r.p.score + 1; hurdle_phase = 2
            send_player_cmd(r.p, 2); send_host_beacon(3, 2); spawn_confetti(45); safe_sfx(2)
          end
        end
      end
    end
  else
    update_confetti(dt)
    if btnp("a") or (tapped and in_rect(tx, ty, 70, 194, 180, 28)) then start_hurdle()
    elseif btnp("b") then clear_all_leds(); screen = "lobby" end
  end
end

local function update_guest(dt, tx, ty, tapped)
  poll_radio_guest()
  g_hello_t = g_hello_t - dt
  if g_hello_t <= 0.0 then g_hello_t = 1.2; send_mp("MPJ" .. string.char(3) .. string.sub(g_name, 1, 12)) end
  if g_flash > 0 then g_flash = math.max(0, g_flash - dt) end
  if g_retry_body and now_t >= g_retry_at then send_mp(g_retry_body); g_retry_body = nil end
  if (tapped and in_rect(tx, ty, 24, 6, 56, 22)) or btnp("b") then close_port(); screen = "role"; return end
  local want = btn("a") or (tapped and ty > 28)
  if btnp("a") or (tapped and ty > 28) then
    g_seq = (g_seq + 1) % 256
    local body = "MPB" .. string.char(g_seq, 1, 1)
    send_mp(body); g_retry_body = body; g_retry_at = now_t + 0.025
    g_flash = 0.25; g_pressed = true; safe_sfx(1)
  elseif g_pressed and not want then
    g_pressed = false; send_mp("MPB" .. string.char(g_seq, 1, 0))
  end
end

-- PICO-8 Drawing Screens -----------------------------------------------------

local function draw_lounge_bg(with_deck)
  cls(1)
  fillp(0xA5A5)
  for y = 24, 168, 16 do
    local off = ((math.floor(y / 16) % 2) == 0) and 0 or 16
    for x = off, W - 1, 32 do rect(x, y, 16, 16, 0) end
  end
  fillp(0)
  rect(0, 0, W, 24, 1); line(0, 0, W - 1, 0, 13); rect(0, 22, W, 2, 0)
  if with_deck then
    rect(0, 168, W, H - 168, 0); rect(2, 170, W - 4, H - 172, 1)
    line(3, 170, W - 4, 170, 13); line(3, 171, W - 4, 171, 6)
  end
end

local function draw_role()
  cls(1)
  fillp(0xA5A5); rect(0, 0, W, 32, 0)
  tri(28, 10, 62, 10, 128, 114, 9); tri(28, 10, 128, 114, 72, 114, 9)
  tri(258, 10, 292, 10, 248, 114, 9); tri(258, 10, 248, 114, 192, 114, 9)
  fillp(0)
  tri(36, 10, 54, 10, 106, 114, 10); tri(36, 10, 106, 114, 86, 114, 10)
  tri(266, 10, 284, 10, 234, 114, 10); tri(266, 10, 234, 114, 214, 114, 10)
  -- Draped curtains
  for side = 0, 1 do
    local sx = (side == 0) and 0 or (W - 26)
    rect(sx, 0, 26, 114, 2)
    for f = 0, 2 do
      local fx = (side == 0) and (4 + f * 8) or (W - 6 - f * 8)
      line(fx, 0, fx, 113, 0); line(fx + (side == 0 and 2 or -2), 0, fx + (side == 0 and 2 or -2), 113, 14)
    end
    local tx = (side == 0) and 0 or (W - 18)
    rect(tx, 68, 18, 5, 10); rectb(tx, 68, 18, 5, 0)
  end
  -- Checkered stage ledge & apron
  rect(0, 112, W, 11, 0)
  for x = 0, W - 8, 8 do
    local alt = (math.floor(x / 8) % 2 == 0)
    rect(x, 113, 8, 4, alt and 6 or 1); rect(x, 117, 8, 4, alt and 1 or 13)
  end
  rect(0, 123, W, H - 123, 1)
  fillp(0xA5A5); rect(0, 123, W, 24, 0); rect(0, 216, W, 24, 0); fillp(0)
  -- Top bunting pennants
  local px, py = 0, 10
  for i = 0, 15 do
    local bx = i * 20
    local by = 6 + math.floor(math.sin((i / 15) * 3.14159) * 8)
    local ny = 6 + math.floor(math.sin(((i + 1) / 15) * 3.14159) * 8)
    local mx, my = bx + 10, math.floor((by + ny) / 2) + 12
    tri(bx + 1, by + 1, bx + 19, ny + 1, mx, my + 1, 0)
    tri(bx + 2, by + 1, bx + 18, ny + 1, mx, my - 1, COLORS[(i % 6) + 1])
    line(px, py, bx, by, 7); px, py = bx, by
  end
  line(px, py, W - 1, 10, 7)
  draw_confetti(112)
  local sp = math.floor(now_t * 5) % 2
  sspr(sp == 0 and 32 or 40, 56, 8, 8, 92, 24, 8, 8, CKEY)
  sspr(sp == 1 and 32 or 40, 56, 8, 8, 220, 22, 8, 8, CKEY)
  sspr(sp == 0 and 40 or 32, 56, 8, 8, 84, 72, 8, 8, CKEY)
  sspr(sp == 1 and 40 or 32, 56, 8, 8, 228, 70, 8, 8, CKEY)
  local bob = math.floor(math.sin(now_t * 3.2) * 1.5)
  draw_big_text("MOY", 160, 21 + bob, 3, 10, 9, 0)
  draw_big_text("PARTY", 160, 46 + bob, 3, 10, 9, 0)
  draw_big_text("PACK", 160, 71 + bob, 3, 10, 9, 0)
  rrect(74, 96, 172, 13, 0); rrectb(74, 96, 172, 13, 12)
  ocprint("QUIZ * DRAW * HURDLE", 160, 99, 7, 0)
  local mbob = math.floor(math.abs(math.sin(now_t * 5.0)) * 3)
  draw_moy_hero(28, 74 - mbob, 38, 12, true, true, 0)
  draw_moy_hero(254, 74 - (3 - mbob), 38, 14, true, true, 1)
  draw_arcade_btn(38, 126, 244, 42, "HOST A PARTY", 3, 11, 1, 7, role_sel == 1, 0, 40)
  draw_arcade_btn(38, 174, 244, 42, "JOIN AS GUEST", 2, 14, 0, 7, role_sel == 2, 16, 40)
  print("UP TO 8 WIRELESS PLAYERS", 64, 228, 6)
end

local function draw_lobby()
  draw_lounge_bg(true)
  draw_arcade_btn(4, 3, 52, 18, "BACK", 5, 6, 0, 7, false)
  sspr(112, 40, 16, 16, 62, 4, 16, 16, CKEY)
  if math.floor(now_t * 4) % 2 == 0 then pix(70, 5, 7) end
  oprint("PARTY LOBBY", 82, 8, 10, 0)
  oprint(#players .. "/" .. MAX_PLAYERS, 176, 8, 7, 0)
  local has_loc = (by_mac[LOCAL_MAC] ~= nil)
  local loc_lbl = has_loc and "-HOST" or "+HOST"
  draw_arcade_btn(240, 3, 74, 18, loc_lbl, has_loc and 8 or 3, has_loc and 14 or 11, 0, 7, lobby_sel == 11)
  for i = 1, MAX_PLAYERS do
    local cx = 8 + ((i - 1) % 2) * 154
    local cy = 28 + math.floor((i - 1) / 2) * 34
    local p, sel = players[i], (lobby_sel == i)
    if p then
      local flash = (p.flash > 0)
      rrect(cx, cy + 1, 150, 31, 0); rrect(cx, cy, 150, 31, flash and 10 or 1)
      rrectb(cx, cy, 150, 31, sel and 10 or p.color)
      if sel then rrectb(cx - 1, cy - 1, 152, 33, 7) end
      draw_moy_face(cx + 5, cy + 5, 21, p.color)
      oprint(string.sub(p.name, 1, 8), cx + 30, cy + 4, flash and 0 or 7, flash and 10 or 0)
      local tag = KIND_TAG[p.kind] or "DEV"
      local tw = #tag * 8 + 4
      rect(cx + 30, cy + 16, tw, 11, 5); print(tag, cx + 32, cy + 18, 7)
      sspr(0, 56, 8, 8, cx + 33 + tw, cy + 17, 8, 8, CKEY)
      oprint(p.score .. "P", cx + 43 + tw, cy + 18, 10, 0)
      local alive = (p.mac == LOCAL_MAC) or ((now_t - p.seen) < 6.0)
      circ(cx + 115, cy + 21, 3, 0); circ(cx + 115, cy + 21, 2, alive and 11 or 8); pix(cx + 114, cy + 20, 7)
      rrect(cx + 125, cy + 6, 20, 19, 5); rrectb(cx + 125, cy + 6, 20, 19, 0)
      line(cx + 127, cy + 7, cx + 143, cy + 7, 6); sspr(8, 56, 8, 8, cx + 131, cy + 11, 8, 8, CKEY)
    else
      rrect(cx, cy, 150, 31, 0)
      fillp(0xA5A5); rrect(cx + 1, cy + 1, 148, 29, 1); fillp(0)
      rrectb(cx, cy, 150, 31, 5)
      print("JOIN SLOT " .. i, cx + 22, cy + 12, 13)
      sspr(24, 56, 8, 8, cx + 132, cy + 12, 8, 8, CKEY)
    end
  end
  if net_err then
    -- over the slots of players who cannot join: nobody hears this console
    rrect(6, 94, 308, 72, 0); rrect(8, 96, 304, 68, 2); rrectb(8, 96, 304, 68, 8)
    ocprint(net_err[1], 160, 106, 10, 0)
    for k = 2, #net_err do ocprint(net_err[k], 160, 108 + (k - 1) * 14, 7, 0) end
  end
  draw_arcade_btn(8, 175, 98, 28, "QUIZ", 12, 7, 1, 0, lobby_sel == 12, 16, 40)
  draw_arcade_btn(111, 175, 98, 28, "DRAW", 9, 10, 4, 0, lobby_sel == 13, 32, 40)
  draw_arcade_btn(214, 175, 98, 28, "HURDLE", 11, 7, 3, 0, lobby_sel == 14, 48, 40)
  draw_arcade_btn(8, 208, 98, 24, "PING LED", 5, 13, 0, 7, lobby_sel == 9)
  draw_arcade_btn(111, 208, 98, 24, "RENAME", 5, 13, 0, 7, lobby_sel == 10)
  draw_arcade_btn(214, 208, 98, 24, loc_lbl, 5, 13, 0, 7, lobby_sel == 11)
end

local function draw_rename()
  draw_lounge_bg(false)
  draw_arcade_btn(4, 3, 56, 18, "BACK", 5, 6, 0, 7, false)
  ocprint("RENAME PLAYER", 154, 8, 10, 0)
  draw_arcade_btn(246, 3, 68, 18, "SAVE", 3, 11, 0, 7, ren_cur == #CHARS + 2)
  rrect(16, 32, 288, 34, 0); rrectb(16, 32, 288, 34, 10)
  if players[ren_idx] then draw_moy_face(24, 38, 22, players[ren_idx].color) end
  draw_big_text(ren_buf, 168, 42, 2, 7, 10, 0)
  if math.floor(now_t * 3) % 2 == 0 then rect(168 + math.floor((#ren_buf * 12) / 2) + 4, 54, 10, 3, 10) end
  local total = #CHARS + 2
  for i = 1, total do
    local lbl = (i <= #CHARS) and string.sub(CHARS, i, i) or ((i == #CHARS + 1) and "<" or "OK")
    if lbl == " " then lbl = "_" end
    local bg = (i == #CHARS + 2) and 3 or ((i == #CHARS + 1) and 8 or 1)
    local hi = (i == #CHARS + 2) and 11 or ((i == #CHARS + 1) and 14 or 13)
    draw_arcade_btn(10 + ((i - 1) % 10) * 30, 74 + math.floor((i - 1) / 10) * 30, 28, 26, lbl, bg, hi, 0, 7, ren_cur == i)
  end
end

local function draw_quiz()
  cls(0); rect(0, 0, W, 22, 1); line(0, 21, W - 1, 21, 0)
  rect(6, 24, 308, 97, 4); rect(6, 24, 308, 94, 9); rectb(6, 24, 308, 97, 0)
  rect(15, 33, 290, 78, 0); rectb(14, 32, 292, 80, 4)
  draw_arcade_btn(4, 2, 56, 18, "LOBBY", 5, 6, 0, 7, false)
  ocprint("QUIZ SHOW!", 136, 7, 10, 0)
  local spot = quiz_queue[quiz_spot]
  rrect(210, 2, 106, 18, spot and 8 or 3); rrectb(210, 2, 106, 18, spot and 14 or 11)
  ocprint(spot and ("LOCKED #" .. quiz_spot) or "ARMED!", 263, 7, 7, 0)
  -- Animated chasing marquee bulbs
  local phase, bidx = math.floor(now_t * 6) % 2, 0
  for bx = 11, 309, 13 do
    local lit = ((bidx + phase) % 2 == 0)
    circ(bx, 28, 2, lit and 7 or 10); circ(bx, 115, 2, (not lit) and 7 or 10); bidx = bidx + 1
  end
  for by = 39, 105, 13 do
    local lit = ((bidx + phase) % 2 == 0)
    circ(10, by, 2, lit and 7 or 10); circ(309, by, 2, (not lit) and 7 or 10); bidx = bidx + 1
  end
  -- Left spotlight stage
  rect(16, 34, 132, 76, 1)
  if spot then
    fillp(0xA5A5); tri(62, 34, 102, 34, 142, 109, 10); tri(62, 34, 142, 109, 22, 109, 10); fillp(0)
    tri(70, 34, 94, 34, 128, 109, 10); tri(70, 34, 128, 109, 36, 109, 10)
    draw_moy_hero(66, 46 - math.floor(math.abs(math.sin(now_t * 7)) * 3), 32, spot.p.color, true, true, 0)
    local sp = math.floor(now_t * 6) % 2
    sspr(sp == 0 and 32 or 40, 56, 8, 8, 48, 44, 8, 8, CKEY)
    sspr(sp == 1 and 32 or 40, 56, 8, 8, 106, 46, 8, 8, CKEY)
    rrect(44, 76, 76, 34, 7); rrectb(44, 76, 76, 34, 0)
    rrect(48, 80, 68, 28, 0); rrectb(48, 80, 68, 28, 1)
    ocprint(string.sub(spot.p.name, 1, 8), 82, 84, 7, 0)
    ocprint(spot.p.score .. " PTS", 82, 96, 10, 0)
  else
    local r1 = 10 + (math.floor(now_t * 22) % 14)
    circb(82, 58, r1, 3); circb(82, 58, 10 + ((r1 + 7) % 14), 11)
    sspr(16, 40, 16, 16, 74, 50, 16, 16, CKEY)
    ocprint("BUZZERS ARMED!", 82, 84, 11, 0); ocprint("PRESS ANY BTN", 82, 96, 6, 0)
  end
  -- Right Buzz Order board
  rrect(152, 34, 152, 76, 1); rrectb(152, 34, 152, 76, 5)
  ocprint("BUZZ ORDER", 228, 38, 7, 0)
  if #quiz_queue == 0 then ocprint("WAITING...", 228, 66, 13, 0)
  else
    for k = 1, math.min(#quiz_queue, 4) do
      local q, qy, cur = quiz_queue[k], 50 + (k - 1) * 15, (k == quiz_spot)
      rrect(156, qy, 144, 13, cur and q.p.color or 0); rrectb(156, qy, 144, 13, cur and 7 or 5)
      local mt = (k == 1) and "1ST" or ("+" .. q.ms)
      print(k .. "." .. string.sub(q.p.name, 1, 7), 160, qy + 3, cur and 0 or 7)
      print(mt, 296 - #mt * 8, qy + 3, cur and 0 or 10)
    end
  end
  draw_arcade_btn(10, 125, 96, 28, "+1 OK", spot and 3 or 5, spot and 11 or 6, 0, 7, false, 64, 40)
  draw_arcade_btn(112, 125, 96, 28, "-1 NXT", spot and 9 or 5, spot and 10 or 6, 4, 7, false, 80, 40)
  draw_arcade_btn(214, 125, 96, 28, "CLEAR", 12, 7, 1, 0, false, 96, 40)
  local compact = (#players > 4)
  for i = 1, #players do
    local p, sx = players[i], 6 + ((i - 1) % 4) * 78
    if not compact then
      local sy = 159
      rrect(sx, sy, 74, 76, 1); rrectb(sx, sy, 74, 76, (i == quiz_sel) and 10 or 5)
      rect(sx + 3, sy + 2, 68, 5, p.color); ocprint(string.sub(p.name, 1, 7), sx + 37, sy + 11, 7, 0)
      rrect(sx + 6, sy + 23, 62, 26, 0); rrectb(sx + 6, sy + 23, 62, 26, 5)
      draw_big_text(tostring(p.score), sx + 37, sy + 29, 2, 10, 9, 0)
      draw_arcade_btn(sx + 5, sy + 54, 30, 18, "-", 8, 14, 2, 7, false)
      draw_arcade_btn(sx + 39, sy + 54, 30, 18, "+", 3, 11, 0, 7, false)
    else
      local sy = 159 + math.floor((i - 1) / 4) * 39
      rrect(sx, sy, 74, 37, 1); rrectb(sx, sy, 74, 37, (i == quiz_sel) and 10 or p.color)
      rect(sx + 2, sy + 2, 70, 3, p.color); print(string.sub(p.name, 1, 5), sx + 4, sy + 8, 7)
      oprint(tostring(p.score), sx + 54, sy + 8, 10, 0)
      draw_arcade_btn(sx + 4, sy + 20, 30, 15, "-", 8, 14, 2, 7, false)
      draw_arcade_btn(sx + 40, sy + 20, 30, 15, "+", 3, 11, 0, 7, false)
    end
  end
end

local function draw_starburst(cx, cy, r_out, r_in, spikes, col)
  local step = 6.28318 / spikes
  for i = 0, spikes - 1 do
    local a0 = i * step - 0.1
    local a1, a2 = a0 + step * 0.5, a0 + step
    local x0, y0 = cx + math.floor(math.cos(a0) * r_in), cy + math.floor(math.sin(a0) * r_in * 0.78)
    local x1, y1 = cx + math.floor(math.cos(a1) * r_out), cy + math.floor(math.sin(a1) * r_out * 0.78)
    local x2, y2 = cx + math.floor(math.cos(a2) * r_in), cy + math.floor(math.sin(a2) * r_in * 0.78)
    tri(cx, cy, x0, y0, x1, y1, col); tri(cx, cy, x1, y1, x2, y2, col)
  end
end

local function draw_cactus(cx, cy, big)
  local w, h = big and 5 or 3, big and 28 or 18
  rect(cx, cy, w, h, 0)
  rect(cx - 5, cy + 7, 5, 3, 0); rect(cx - 5, cy + 3, 3, 6, 0)
  rect(cx + w, cy + 10, 5, 3, 0); rect(cx + w + 2, cy + 5, 3, 7, 0)
end

local function draw_draw()
  if draw_flash > 0 then cls(7)
  else
    cls(1)
    fillp(0xA5A5); rect(0, 40, W, 12, 2); fillp(0); rect(0, 52, W, 18, 2)
    fillp(0xA5A5); rect(0, 66, W, 12, 9); fillp(0); rect(0, 78, W, 22, 9)
    fillp(0xA5A5); rect(0, 96, W, 12, 10); fillp(0); rect(0, 108, W, 42, 10)
    circ(234, 126, 36, 10); fillp(0xA5A5); circ(234, 126, 34, 7); fillp(0); circ(234, 126, 27, 7)
    rect(0, 106, 48, 60, 2); tri(48, 106, 48, 166, 68, 166, 2); rect(58, 126, 18, 40, 2)
    rect(280, 100, 40, 66, 2); tri(280, 100, 260, 166, 280, 166, 2); rect(248, 124, 24, 42, 2)
    rect(0, 152, W, 38, 0); tri(0, 152, 84, 152, 34, 138, 0); tri(224, 152, W, 152, 290, 136, 0)
    draw_cactus(22, 126, true); draw_cactus(78, 138, false); draw_cactus(242, 134, false); draw_cactus(296, 120, true)
    rect(0, 188, W, 4, 7); rect(0, 191, W, 7, 15); rect(0, 198, W, 24, 4)
    fillp(0xA5A5); rect(0, 206, W, 16, 2); fillp(0)
    for x = 8, W - 16, 36 do line(x, 198, x + 5, 204, 2); line(x + 18, 202, x + 14, 212, 0) end
    rect(0, 0, W, 22, 1); line(0, 21, W - 1, 21, 0); rect(0, 222, W, 18, 0); line(0, 222, W - 1, 222, 1)
  end
  draw_arcade_btn(4, 2, 56, 18, "LOBBY", 5, 6, 0, 7, false)
  ocprint("QUICK-DRAW!", 160, 7, 10, 0)
  local c1, c2 = players[1] and players[1].color or 12, players[2] and players[2].color or 14
  local tense = (draw_phase == 0) and math.floor(math.sin(now_t * 14)) or 0
  local dash = (draw_phase == 1) and 8 or 0
  draw_moy_duel(54 + dash + tense, 152, 40, c1, 0)
  draw_moy_duel(226 - dash - tense, 152, 40, c2, 1)
  if draw_phase == 0 then
    rrect(72, 46, 176, 62, 0); rrectb(72, 46, 176, 62, 9); rrectb(74, 48, 172, 58, 4)
    draw_big_text("WAIT...", 160, 56, 2, 10, 9, 0); ocprint("HOLD FOR THE FLASH!", 160, 82, 7, 0)
    local dy = 158 + (math.floor(now_t * 14) % 8)
    rect(96, dy, 2, 4, 12); pix(96, dy, 7); rect(222, dy, 2, 4, 12); pix(222, dy, 7)
    local fy = 114
    for i = 1, #draw_res do
      if draw_res[i].foul then
        rrect(94, fy, 132, 13, 8); ocprint("FOUL: " .. draw_res[i].p.name, 160, fy + 3, 7, 0); fy = fy + 15
      end
    end
  elseif draw_phase == 1 then
    for i = 0, 3 do line(6, 156 + i * 8, 46, 160 + i * 7, 7); line(274, 160 + i * 7, 314, 156 + i * 8, 7) end
    draw_starburst(160, 94, 86, 48, 12, 0); draw_starburst(160, 94, 82, 46, 12, 8)
    draw_starburst(160, 94, 70, 40, 12, 10); draw_starburst(160, 94, 58, 34, 12, 7)
    draw_big_text("BUZZ", 150, 68, 3, 10, 9, 0); sspr(32, 40, 16, 16, 198, 69, 18, 18, CKEY)
    draw_big_text("NOW!!", 160, 96, 3, 10, 9, 0)
    draw_big_text(math.floor((now_t - draw_go_at) * 1000) .. " MS", 160, 164, 2, 7, 6, 0)
  else
    draw_confetti(220)
    rrect(36, 34, 248, 148, 0); rrectb(36, 34, 248, 148, 10); rrectb(38, 36, 244, 144, 9)
    draw_big_text("RESULTS", 160, 44, 2, 10, 9, 0)
    local y, won = 72, false
    for i = 1, math.min(#draw_res, 5) do
      local r = draw_res[i]
      local is_w = (not r.foul and not won)
      if is_w then won = true end
      rrect(48, y - 2, 224, 16, is_w and 1 or 0)
      if is_w then rrectb(48, y - 2, 224, 16, 10); sspr(0, 56, 8, 8, 52, y + 2, 8, 8, CKEY) end
      oprint(string.sub(r.p.name, 1, 8), 64, y + 2, r.p.color, 0)
      local tag = r.foul and "FOUL -1" or (r.ms .. "MS" .. (is_w and " WIN!" or ""))
      oprint(tag, 266 - #tag * 8, y + 2, r.foul and 8 or (is_w and 11 or 7), 0)
      y = y + 20
    end
    if #draw_res == 0 then ocprint("NOBODY BUZZED!", 160, 112, 6, 0) end
    draw_arcade_btn(70, 192, 180, 28, "NEXT ROUND", 3, 11, 0, 7, true)
  end
  local cx = 4
  for i = 1, math.min(#players, 3) do
    local p, nm = players[i], string.sub(players[i].name, 1, 7)
    local w = #nm * 8 + 8
    rrect(cx, 225, w, 13, 1); rrectb(cx, 225, w, 13, p.color); print(nm, cx + 4, 228, 7); cx = cx + w + 4
  end
  print("EARLY=-1 FOUL", 210, 228, 6)
end

local function draw_hurdle()
  local n = math.max(1, #hurdle_runners)
  local vis = math.max(3, n)
  local top_y = 78
  local lane_h = math.min(52, math.floor((H - top_y - 2) / vis))
  -- Header + Stadium sky, clouds, pennants
  rect(0, 0, W, 20, 1); line(0, 19, W - 1, 19, 0)
  rect(0, 20, W, 18, 12)
  for i = 0, 2 do
    local cx, cy = 36 + i * 114, 27 + (i % 2)
    circ(cx, cy, 4, 7); circ(cx - 5, cy + 1, 3, 7); circ(cx + 5, cy + 1, 3, 7); rect(cx - 6, cy + 1, 13, 3, 7)
  end
  for i = 0, 5 do
    local fx = 16 + i * 56
    line(fx, 23, fx, 38, 0)
    tri(fx + 1, 23, fx + 1, 30, fx + 14, 26, COLORS[(i % 6) + 1])
    trib(fx + 1, 23, fx + 1, 30, fx + 14, 26, 0)
  end
  -- Cheering crowd bleachers
  rect(0, 38, W, 24, 5); line(0, 38, W - 1, 38, 0); line(0, 50, W - 1, 50, 0)
  local cheer = (hurdle_phase >= 1) and (math.floor(now_t * 6) % 2) or 0
  for row = 0, 1 do
    local sy = 40 + row * 11
    for cx = 4, W - 8, 12 do
      local seed = cx * 7 + row * 13
      local hop = ((seed + cheer) % 3 == 0) and cheer or 0
      rect(cx, sy + 5 - hop, 8, 5, COLORS[(seed % #COLORS) + 1]); rectb(cx - 1, sy + 4 - hop, 10, 6, 0)
      rect(cx + 1, sy - hop, 6, 5, (seed % 3 == 0) and 4 or 15); rectb(cx, sy - 1 - hop, 8, 6, 0)
      pix(cx + 2, sy + 2 - hop, 0); pix(cx + 5, sy + 2 - hop, 0)
    end
  end
  -- Barrier + grass + red finish pole
  rect(0, 62, W, 5, 6); rect(0, 62, 68, 5, 3); line(0, 62, W - 1, 62, 7); line(0, 67, W - 1, 67, 0)
  rect(0, 68, W, 10, 11); fillp(0xA5A5); rect(0, 74, W, 4, 3); fillp(0)
  rect(TRACK_LEN + 12, 62, 2, 13, 0); rect(TRACK_LEN + 14, 62, 10, 6, 8); rectb(TRACK_LEN + 13, 61, 12, 8, 0)
  -- Terracotta track lanes + finish tape
  rect(0, top_y, W, H - top_y, 4)
  for i = 1, vis do
    local ly = top_y + (i - 1) * lane_h
    if i % 2 == 0 then fillp(0xA5A5); rect(0, ly + 2, W, lane_h - 3, 2); fillp(0) end
    rect(0, ly, W, 2, 7); print(tostring(i), 5, ly + math.floor(lane_h / 2) - 4, 7)
  end
  rect(0, top_y + vis * lane_h, W, 2, 7); rect(18, top_y, 2, vis * lane_h + 2, 7)
  for y = top_y + 2, top_y + vis * lane_h - 1, 6 do
    local h6, alt = math.min(6, top_y + vis * lane_h - y), (math.floor((y - top_y) / 6) % 2 == 0)
    rect(TRACK_LEN + 8, y, 6, h6, alt and 0 or 7); rect(TRACK_LEN + 14, y, 6, h6, alt and 7 or 0)
  end
  draw_arcade_btn(4, 2, 56, 16, "LOBBY", 5, 6, 0, 7, false)
  ocprint("HURDLE SPRINT", 156, 6, 10, 0); sspr(48, 40, 16, 16, 296, 2, 16, 16, CKEY)
  -- Runners & hurdles
  local spr_sz = math.min(26, math.max(16, lane_h - 10))
  local hur_h = math.min(24, math.max(14, lane_h - 10))
  local hur_w = math.floor(hur_h * 0.72)
  for i = 1, #hurdle_runners do
    local r = hurdle_runners[i]
    local ly = top_y + (i - 1) * lane_h
    local ground = ly + lane_h - 5
    local nm = string.sub(r.p.name, 1, 5)
    rrect(22, ly + 4, #nm * 8 + 6, 12, r.p.color); rrectb(22, ly + 4, #nm * 8 + 6, 12, 0); print(nm, 25, ly + 6, 0)
    for h = 1, #hurdle_obs do
      local hx = hurdle_obs[h]
      oval(hx - 5, ground - 2, 12, 4, 2)
      sspr(96, 0, 16, 24, hx - math.floor(hur_w / 2), ground - hur_h + 2, hur_w, hur_h, CKEY)
    end
    local sh_w = math.max(6, math.floor((spr_sz * 0.75) - r.y * 0.14))
    oval(math.floor(r.x - sh_w / 2), ground - 2, sh_w, 4, 1)
    local ry = ground - spr_sz + 2 - math.floor(r.y * 0.55)
    local fr = (r.stun > 0) and "bonk" or ((r.y > 2) and "jump" or ((hurdle_phase == 1 and math.floor(now_t * 10 + i) % 2 == 1) and "run2" or "run1"))
    draw_moy_runner(math.floor(r.x - spr_sz / 2), ry, spr_sz, r.p.color, fr)
    if r.stun > 0 then
      for s = 0, 2 do
        local a = now_t * 9 + s * 2.1
        sspr(48, 56, 8, 8, math.floor(r.x + math.cos(a) * 10) - 4, ry - 6 + math.floor(math.sin(a) * 3), 8, 8, CKEY)
      end
    end
  end
  draw_dust()
  if hurdle_phase == 0 then
    rrect(68, 96, 184, 52, 0); rrectb(68, 96, 184, 52, 10)
    draw_big_text("SET " .. math.ceil(hurdle_timer), 160, 104, 2, 10, 9, 0)
    ocprint("TAP TO JUMP!", 160, 130, 7, 0)
  elseif hurdle_phase == 2 then
    draw_confetti(240)
    rrect(44, 68, 232, 92, 0); rrectb(44, 68, 232, 92, 10); rrectb(46, 70, 228, 88, 9)
    if hurdle_winner then
      draw_moy_hero(58, 92, 42, hurdle_winner.color, true, true, 0)
      draw_big_text("WINNER!", 188, 80, 2, 10, 9, 0)
      oprint(hurdle_winner.name .. " +1", 118, 110, 7, 0)
      sspr(0, 56, 8, 8, 118, 128, 8, 8, CKEY); oprint("PTS: " .. hurdle_winner.score, 130, 128, 11, 0)
    end
    draw_arcade_btn(70, 194, 180, 28, "RACE AGAIN", 3, 11, 0, 7, true)
  end
end

local function draw_guest()
  cls(0)
  rect(3, 3, W - 6, H - 6, 1); rectb(3, 3, W - 6, H - 6, 5); rectb(4, 4, W - 8, H - 8, 13)
  fillp(0xA5A5); rect(6, 170, W - 12, 62, 0); fillp(0)
  rect(24, 6, W - 48, 22, 0); rectb(24, 6, W - 48, 22, 5)
  rect(10, 40, 12, 152, 0); rectb(10, 40, 12, 152, 5)
  rect(W - 22, 40, 12, 152, 0); rectb(W - 22, 40, 12, 152, 5)
  rect(38, 206, W - 76, 24, 0); rectb(38, 206, W - 76, 24, 6); rectb(39, 207, W - 78, 22, 5)
  sspr(56, 56, 8, 8, 6, 6, 8, 8, CKEY); sspr(56, 56, 8, 8, W - 14, 6, 8, 8, CKEY)
  sspr(56, 56, 8, 8, 6, H - 14, 8, 8, CKEY); sspr(56, 56, 8, 8, W - 14, H - 14, 8, 8, CKEY)
  local cx, cy = 160, 118
  circ(cx, cy, 80, 0); circ(cx, cy, 78, 6); circ(cx, cy, 76, 5); circ(cx, cy, 71, 0)
  local strobe = (g_led == 2 and math.floor(now_t * 10) % 2 == 0)
  local linked = (now_t - g_host_seen) < 4.0
  local wave = math.floor(now_t * 8) % 10
  for i = 0, 9 do
    local ly = 44 + i * 15
    rect(12, ly, 8, 11, strobe and 7 or ((i == wave) and 7 or 10))
    rect(W - 20, ly, 8, 11, strobe and 10 or ((9 - i == wave) and 7 or 12))
  end
  draw_arcade_btn(26, 8, 52, 18, "BACK", 5, 6, 0, 7, false)
  apply_moy_pal(g_color); sspr(80, 24, 16, 16, 86, 9, 16, 16, CKEY); pal()
  oprint(string.sub(g_name, 1, 7), 106, 13, g_color, 0)
  sspr(linked and 16 or 24, 56, 8, 8, 224, 13, 8, 8, CKEY)
  rrect(236, 9, 58, 15, 1); rrectb(236, 9, 58, 15, linked and 11 or 9)
  print(linked and "LINKED" or "SCAN..", 241, 13, linked and 11 or 9)
  local dy = (g_flash > 0 or g_pressed) and 5 or 0
  ocprint("PRESS A OR TAP", cx, 50, 6, 0)
  sspr(40, 56, 8, 8, 100, 70, 8, 8, CKEY); sspr(32, 56, 8, 8, 212, 70, 8, 8, CKEY)
  circ(cx, cy + 5, 62, 0); circ(cx, cy + 4, 60, strobe and 10 or 12); circ(cx, cy + 7, 56, 1)
  local dome_c = (g_flash > 0 or strobe) and 10 or g_color
  circ(cx, cy + 3 + dy, 54, 0); circ(cx, cy + 1 + dy, 52, SHADE[dome_c] or 2)
  circ(cx, cy - 3 + dy, 51, 0); circ(cx, cy - 3 + dy, 50, dome_c)
  oval(cx - 34, cy - 42 + dy, 56, 30, HILITE[dome_c] or 15); oval(cx - 26, cy - 36 + dy, 48, 28, dome_c)
  circ(cx - 26, cy - 28 + dy, 6, 7); circ(cx - 18, cy - 34 + dy, 3, 7)
  apply_moy_pal(dome_c); sspr(80, 24, 16, 16, cx - 10, cy - 36 + dy, 20, 20, CKEY); pal()
  local act = (g_mode == 3) and "JUMP!" or ((g_mode == 2 and g_state == 0) and "WAIT" or "BUZZ!")
  draw_big_text(act, cx, cy - 2 + dy, 3, 7, 6, 0)
  if g_led == 2 then ocprint("YOUR TURN #1!!", 160, 214, strobe and 10 or 7, 0)
  elseif net_err then ocprint(net_err[1], 160, 214, 8, 0)
  else
    local mt = (g_mode == 1) and "QUIZ SHOW" or ((g_mode == 2) and "QUICK-DRAW" or ((g_mode == 3) and "HURDLE SPRINT" or "PARTY LOBBY"))
    ocprint(mt .. " * READY!", 160, 214, 11, 0)
  end
end

-- Entry Points ---------------------------------------------------------------

function _init()
  math.randomseed(12345); load_prefs(); spawn_confetti(26)
  if collectgarbage then collectgarbage("collect") end
end

function _update(dt)
  now_t = now_t + dt
  local tx, ty, tapped = 0, 0, false
  if touch then
    local x, y, tap = touch()
    if x and y then tx, ty, tapped = x, y, tap end
  end
  if screen == "role" then update_role(dt, tx, ty, tapped)
  elseif screen == "lobby" then update_lobby(dt, tx, ty, tapped)
  elseif screen == "rename" then update_rename(dt, tx, ty, tapped)
  elseif screen == "quiz" then update_quiz(dt, tx, ty, tapped)
  elseif screen == "draw" then update_draw(dt, tx, ty, tapped)
  elseif screen == "hurdle" then update_hurdle(dt, tx, ty, tapped)
  elseif screen == "guest" then update_guest(dt, tx, ty, tapped) end
end

function _draw()
  if screen == "role" then draw_role()
  elseif screen == "lobby" then draw_lobby()
  elseif screen == "rename" then draw_rename()
  elseif screen == "quiz" then draw_quiz()
  elseif screen == "draw" then draw_draw()
  elseif screen == "hurdle" then draw_hurdle()
  elseif screen == "guest" then draw_guest() end
end
