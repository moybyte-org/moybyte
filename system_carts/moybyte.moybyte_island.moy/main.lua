-- Moybyte Island, drawn live. tools/island_cart.py writes this file, film.bin
-- and the atlases; the tables below are its, the rest is the same for every film.
local FPS, STATS, AHEAD_MS, HORIZON, SOON, LIVE_PX, LATE_MS = 12, 11, 4, 30, 3, 700000, 250
-- each atlas: its name, its pixels
local ATLAS = {"a00", 49149, "a01", 49149, "a02", 49149, "a03", 49149, "a04", 49149, "a05", 49149, "a06", 49149, "a07", 49149, "a08", 49149, "a09", 49149, "a10", 49149, "a11", 49149, "a12", 49149, "a13", 49149, "a14", 49149, "a15", 49149, "a16", 49149, "a17", 49149, "a18", 49149, "a19", 49149, "a20", 49149, "a21", 49149, "a22", 49149, "a23", 49149, "a24", 49149, "a25", 49149, "a26", 49149, "a27", 49149, "a28", 49149, "a29", 49149, "a30", 49149, "a31", 49149, "a32", 49149, "a33", 49149, "a34", 49149, "a35", 49149, "a36", 49149, "a37", 49149, "a38", 49149, "a39", 49149, "a40", 49149, "a41", 49149, "a42", 49149, "a43", 49149, "a44", 49149, "a45", 49149, "a46", 49149, "a47", 49149, "a48", 49149, "a49", 49149, "a50", 49149, "a51", 49149, "a52", 49149, "a53", 49149, "a54", 49149, "a55", 49149, "a56", 49149, "a57", 49149, "a58", 49149, "a59", 49149, "a60", 49149, "a61", 49149, "a62", 49149, "a63", 49149, "a64", 49149, "a65", 49149, "a66", 49149, "a67", 49149, "a68", 49149, "a69", 49149, "a70", 49149, "a71", 49149, "a72", 49149, "a73", 49149, "a74", 49149, "a75", 49149, "a76", 49149, "a77", 49149, "a78", 49149, "a79", 49149, "a80", 49149, "a81", 49149, "a82", 49149, "a83", 49149, "a84", 49149, "a85", 49149, "a86", 49149, "a87", 49149, "a88", 49149, "a89", 49149, "a90", 49149, "a91", 49149, "a92", 49149, "a93", 49149, "a94", 49149, "a95", 49149, "a96", 49149, "a97", 49149, "a98", 49149, "a99", 49149, "a100", 49149, "a101", 49149, "a102", 49149, "a103", 49149, "a104", 49149, "a105", 49149, "a106", 49149, "a107", 49149, "a108", 49149, "a109", 49149, "a110", 49149, "a111", 49149, "a112", 49149, "a113", 49149, "a114", 49149, "a115", 49149, "a116", 49149, "a117", 49149, "a118", 49149, "a119", 49149, "a120", 49149, "a121", 49149, "a122", 49149, "a123", 49149, "a124", 49149, "a125", 49149, "a126", 49149, "a127", 49149, "a128", 49149, "a129", 49149, "a130", 49149, "a131", 49149, "a132", 49149, "a133", 49149, "a134", 49149, "a135", 49149, "a136", 49149, "a137", 49149, "a138", 49149, "a139", 49149, "a140", 49149, "a141", 49149, "a142", 49149, "a143", 49149, "a144", 49149, "a145", 49149, "a146", 49149, "a147", 49149, "a148", 49149, "a149", 49149, "a150", 49149, "a151", 49149, "a152", 49149, "a153", 49149, "a154", 49149, "a155", 49149, "a156", 49149, "a157", 49149, "a158", 49149, "a159", 49149, "a160", 49149, "a161", 49149, "a162", 49149, "a163", 49149, "a164", 49149, "a165", 49149, "a166", 49149, "a167", 49149, "a168", 49149, "a169", 49149, "a170", 49149, "a171", 49149, "a172", 49149, "a173", 49149, "a174", 49149, "a175", 49149, "a176", 49149, "a177", 49149, "a178", 49149, "a179", 49149, "a180", 49149, "a181", 49149, "a182", 49149, "a183", 49149, "a184", 49149, "a185", 49149, "a186", 49149, "a187", 49149, "a188", 49149, "a189", 49149, "a190", 49149, "a191", 49149, "a192", 49149, "a193", 49149, "a194", 49149, "a195", 49149, "a196", 49149, "a197", 49149, "a198", 49149, "a199", 49149, "a200", 49149, "a201", 49149, "a202", 49149}
-- each shot: its id, its place in film.bin and its head's bytes, its frames
local SHOTS = {
  {"shot01", 0, 386, 96},
  {"shot02", 40960, 218, 54},
  {"shot03", 91011, 110, 27},
  {"shot04", 100004, 142, 36},
  {"shot05", 113707, 142, 36},
  {"shot06", 135591, 178, 51},
  {"shot07", 145635, 50, 12},
  {"shot08", 159052, 138, 36},
  {"shot09", 170528, 122, 30},
  {"shot10", 179607, 162, 42},
  {"shot11", 190887, 146, 39},
  {"shot12", 282160, 194, 48},
  {"shot13", 299625, 310, 81},
  {"shot14", 307557, 182, 48},
  {"shot15", 314026, 238, 60},
  {"shot16", 322121, 134, 33},
}
-- each atlas a shot draws: the film frames of its first draw and its last there, the atlas;
-- in the order of the first
local NEED = {
  0, 87, 8,
  0, 94, 5,
  0, 94, 7,
  0, 95, 1,
  0, 95, 2,
  0, 95, 3,
  0, 95, 4,
  0, 95, 6,
  0, 95, 18,
  1, 95, 9,
  3, 93, 12,
  3, 93, 23,
  6, 6, 40,
  7, 94, 28,
  12, 23, 11,
  12, 87, 10,
  24, 94, 13,
  24, 95, 14,
  31, 31, 39,
  36, 47, 17,
  36, 92, 15,
  36, 94, 16,
  47, 94, 27,
  48, 58, 19,
  49, 59, 20,
  54, 59, 21,
  55, 55, 22,
  60, 70, 25,
  60, 71, 24,
  60, 71, 26,
  72, 83, 31,
  72, 83, 32,
  72, 85, 33,
  73, 83, 34,
  84, 84, 29,
  84, 87, 30,
  84, 95, 35,
  84, 95, 36,
  84, 95, 37,
  84, 95, 38,
  96, 98, 64,
  96, 137, 60,
  96, 141, 53,
  96, 142, 12,
  96, 144, 43,
  96, 144, 61,
  96, 147, 42,
  96, 147, 54,
  96, 147, 55,
  96, 148, 48,
  96, 149, 41,
  96, 149, 49,
  96, 149, 59,
  97, 149, 57,
  98, 98, 10,
  98, 135, 47,
  99, 113, 9,
  99, 143, 50,
  100, 133, 56,
  100, 145, 58,
  102, 146, 51,
  104, 149, 46,
  104, 149, 52,
  108, 134, 45,
  108, 139, 44,
  110, 110, 63,
  129, 133, 62,
  150, 159, 46,
  150, 160, 47,
  150, 162, 12,
  150, 162, 57,
  150, 173, 53,
  150, 174, 54,
  150, 175, 70,
  150, 176, 49,
  150, 176, 55,
  150, 176, 65,
  150, 176, 66,
  150, 176, 68,
  150, 176, 69,
  151, 176, 48,
  153, 153, 58,
  153, 176, 50,
  156, 168, 51,
  158, 171, 52,
  160, 162, 56,
  164, 164, 67,
  177, 177, 69,
  177, 183, 68,
  177, 204, 12,
  177, 206, 48,
  177, 207, 59,
  177, 207, 60,
  177, 210, 53,
  177, 210, 54,
  177, 212, 49,
  177, 212, 55,
  177, 212, 71,
  177, 212, 72,
  178, 212, 75,
  180, 212, 50,
  181, 181, 56,
  183, 206, 51,
  185, 208, 52,
  189, 208, 73,
  202, 210, 74,
  207, 208, 76,
  213, 224, 53,
  213, 230, 69,
  213, 230, 70,
  213, 235, 60,
  213, 248, 12,
  213, 248, 49,
  213, 248, 54,
  213, 248, 55,
  213, 248, 61,
  213, 248, 75,
  213, 248, 77,
  213, 248, 78,
  214, 235, 92,
  216, 218, 50,
  217, 217, 56,
  217, 247, 23,
  217, 248, 57,
  218, 235, 76,
  219, 220, 51,
  221, 223, 52,
  225, 230, 18,
  225, 235, 82,
  225, 248, 79,
  225, 248, 80,
  225, 248, 85,
  226, 235, 84,
  229, 231, 81,
  232, 234, 83,
  232, 248, 86,
  237, 247, 90,
  237, 248, 87,
  237, 248, 88,
  237, 248, 89,
  237, 248, 91,
  249, 262, 62,
  249, 263, 93,
  260, 261, 30,
  261, 261, 29,
  261, 261, 58,
  261, 263, 92,
  261, 284, 94,
  262, 270, 76,
  267, 281, 102,
  267, 291, 101,
  267, 295, 104,
  267, 297, 97,
  267, 297, 98,
  267, 297, 99,
  267, 297, 106,
  267, 298, 27,
  267, 298, 107,
  267, 299, 105,
  270, 299, 28,
  273, 298, 95,
  285, 294, 96,
  286, 299, 100,
  297, 298, 103,
  300, 303, 100,
  300, 310, 99,
  300, 310, 112,
  300, 311, 97,
  300, 311, 98,
  300, 311, 102,
  300, 311, 108,
  300, 311, 109,
  300, 311, 110,
  300, 311, 111,
  308, 311, 101,
  312, 329, 27,
  312, 332, 97,
  312, 332, 98,
  312, 333, 114,
  312, 347, 113,
  312, 347, 115,
  313, 314, 103,
  319, 320, 38,
  319, 321, 37,
  324, 324, 119,
  324, 347, 116,
  325, 325, 120,
  325, 347, 117,
  328, 347, 28,
  336, 347, 118,
  348, 353, 124,
  348, 354, 131,
  348, 358, 128,
  348, 371, 97,
  348, 371, 98,
  348, 371, 121,
  348, 371, 129,
  348, 371, 133,
  348, 371, 135,
  349, 353, 29,
  349, 354, 122,
  349, 357, 125,
  349, 358, 123,
  349, 358, 130,
  349, 358, 134,
  350, 355, 132,
  350, 359, 126,
  352, 371, 127,
  355, 355, 119,
  355, 355, 153,
  360, 370, 139,
  360, 371, 147,
  361, 369, 145,
  361, 370, 137,
  361, 370, 144,
  361, 371, 136,
  361, 371, 142,
  362, 370, 138,
  363, 369, 140,
  363, 370, 141,
  364, 369, 146,
  364, 371, 143,
  372, 377, 148,
  372, 377, 149,
  372, 377, 150,
  372, 377, 151,
  373, 377, 152,
  378, 393, 156,
  378, 394, 154,
  382, 394, 155,
  386, 392, 158,
  386, 394, 157,
  390, 395, 160,
  390, 419, 159,
  392, 392, 56,
  392, 392, 63,
  403, 419, 161,
  414, 418, 162,
  420, 447, 164,
  420, 447, 166,
  420, 447, 168,
  420, 456, 169,
  420, 458, 163,
  428, 456, 165,
  428, 458, 167,
  429, 429, 172,
  433, 448, 170,
  441, 448, 27,
  443, 448, 28,
  444, 456, 171,
  459, 499, 174,
  459, 499, 175,
  459, 506, 173,
  459, 506, 176,
  471, 506, 177,
  488, 492, 178,
  496, 506, 179,
  507, 581, 99,
  507, 581, 100,
  507, 581, 104,
  507, 581, 187,
  507, 583, 105,
  507, 583, 107,
  507, 587, 28,
  507, 587, 97,
  507, 587, 98,
  507, 587, 106,
  513, 521, 180,
  519, 578, 181,
  522, 522, 39,
  531, 570, 182,
  542, 583, 188,
  543, 570, 183,
  555, 563, 111,
  555, 563, 112,
  555, 568, 110,
  555, 568, 184,
  572, 581, 185,
  580, 583, 186,
  588, 606, 97,
  588, 635, 40,
  588, 635, 106,
  588, 635, 189,
  600, 612, 190,
  615, 627, 191,
  624, 633, 192,
  636, 686, 100,
  636, 692, 99,
  636, 692, 107,
  636, 692, 187,
  636, 692, 188,
  636, 694, 193,
  636, 695, 28,
  636, 695, 98,
  636, 695, 106,
  636, 695, 194,
  648, 658, 195,
  654, 692, 101,
  660, 694, 196,
  665, 666, 102,
  665, 685, 30,
  674, 683, 197,
  678, 691, 64,
  686, 692, 198,
  696, 711, 202,
  696, 728, 199,
  696, 728, 200,
  696, 728, 201,
  699, 699, 23,
  702, 728, 102,
  704, 704, 120,
  706, 706, 153,
  708, 728, 203,
  709, 720, 172,
}
-- each sound cue: its film ms, its sound (-1: every channel stopped), its channel
local CUES = {
  20, 0, 0,
  50, 15, 1,
  417, 24, 2,
  417, 40, 3,
  3417, 25, 2,
  3417, 41, 3,
  3500, 1, 0,
  3500, 16, 1,
  4750, 26, 2,
  6750, 27, 2,
  6770, 17, 1,
  7150, 42, 3,
  10000, 28, 2,
  10250, 2, 0,
  10250, 18, 1,
  10917, 43, 3,
  11167, 3, 0,
  13333, 29, 2,
  13500, 19, 1,
  14167, 44, 3,
  15500, 4, 0,
  17000, 20, 1,
  18083, 45, 3,
  18833, 5, 0,
  18833, 30, 2,
  20250, 21, 1,
  20750, -1, -1,
  21333, 46, 3,
  22000, 6, 0,
  22170, 31, 2,
  25100, 22, 1,
  25100, 47, 3,
  25180, 7, 0,
  25340, 32, 2,
  29020, 48, 3,
  29030, 33, 2,
  29220, 8, 0,
  32210, 34, 2,
  32210, 49, 3,
  32410, 9, 0,
  35320, 35, 2,
  35360, 50, 3,
  35950, -1, -1,
  38250, -1, -1,
  38680, 51, 3,
  38950, 36, 2,
  41820, 52, 3,
  43500, 37, 2,
  43520, 10, 0,
  45000, 53, 3,
  46250, 11, 0,
  48500, -1, -1,
  49400, 12, 0,
  49400, 54, 3,
  52150, 38, 2,
  52350, 55, 3,
  54300, 13, 0,
  55250, 56, 3,
  55300, 39, 2,
  57333, 23, 1,
  57583, 14, 0,
  58670, 57, 3,
}

local LZ_MIN, READ = 6, 8192
local sunpack, sbyte, ssub, tconcat = string.unpack, string.byte, string.sub, table.concat
local IMG = {}
local P, Psspr, Prect, Prectb, Pline, Pcirc, Pcls, Pclip, Pfillp, T, Tsspr
local CX, EF, EL, NOFILM = nil, {}, {}, false
local si, N, NE, SF, F, G, shown, work = 0, 0, 0, 0, 0, 0, 0, 0
local T0, LOOP, loops = nil, 0, 0
local drawn, dsum, dmax, psum, pmax, last, seen, lost = 0, 0, 0, 0, 0, nil, -1, 0
local ni, nbase, live, NX, amax, rmax = 1, 0, {}, nil, 0, 0
local ci, cn, clate, cskip, clmax = 1, 0, 0, 0, 0

local function keep(k)
  local b = STATS * k
  pmem(b, drawn) pmem(b + 1, dsum) pmem(b + 2, dmax) pmem(b + 3, psum) pmem(b + 4, pmax)
  pmem(b + 6, amax) pmem(b + 7, rmax) pmem(b + 9, lost) pmem(b + 10, clmax)
end

-- shot k's head read: {each list's first frame, its packed bytes, its ops
-- (unpacked as it comes up), where the next list starts}
local function head(k)
  local s = SHOTS[k]
  local S = read("film.bin", s[2], s[3])
  local x = {F = {}, N = {}, L = {}, at = s[2] + s[3], buf = "", b0 = 0}
  local ne, pos = sunpack("<H", S)
  local f = 0
  for e = 1, ne do
    local hold, n
    hold, n, pos = sunpack("<HH", S, pos)
    x.F[e], x.N[e], f = f, n, f + hold
  end
  return x
end

-- a varint of S at pos, and the place after it
local function uv(S, pos)
  local v, sh, b = 0, 0, 128
  while b > 127 do
    b = sbyte(S, pos)
    v, sh, pos = v | (b & 127) << sh, sh + 7, pos + 1
  end
  return v, pos
end

-- list e of the read head x unpacked from its packed bytes, each run a
-- literal's bytes, then a copy from one of the shot's lists before it; the
-- bytes read READ at a time (x.buf, from film.bin's byte x.b0), so a read
-- serves the lists after it too
local function list(x, e)
  local at, n = x.at, x.N[e]
  if at + n > x.b0 + #x.buf then
    x.buf, x.b0 = read("film.bin", at, n > READ and n or READ), at
  end
  x.at = at + n
  local S, L, out, k = x.buf, x.L, {}, 0
  local pos = at - x.b0 + 1
  local stop = pos + n
  while true do
    local n, j, off
    n, pos = uv(S, pos)
    if n > 0 then
      k = k + 1
      out[k] = ssub(S, pos, pos + n - 1)
      pos = pos + n
    end
    if pos >= stop then break end
    n, pos = uv(S, pos)
    j, pos = uv(S, pos)
    off, pos = uv(S, pos)
    k = k + 1
    out[k] = ssub(L[e - 1 - j], off + 1, off + n + LZ_MIN)
  end
  L[e] = tconcat(out)
end

-- atlas a decoded (the run's images are a cache: one not drawn lately may
-- have given its pixels back) and marked drawn this tick, by a pixel copied
-- into T
local function ready(a)
  local im = IMG[a]
  if not im then
    im = image(ATLAS[2 * a - 1])
    IMG[a] = im
  end
  Tsspr(T, im, 0, 0, 1, 1, 0, 0, 1, 1, -1, 0)
end

-- the atlases made ready whose last draw is still ahead (live: atlas, last
-- frame, ...), and their pixels
local function prune()
  local j, px = 1, 0
  for i = 1, #live, 2 do
    if live[i + 1] >= G then
      live[j], live[j + 1] = live[i], live[i + 1]
      px = px + ATLAS[2 * live[i]]
      j = j + 2
    end
  end
  for i = #live, j, -1 do live[i] = nil end
  return px
end

-- the next atlas NEED holds made ready: the live ones drawn first, so its
-- decode gives back only pixels no frame ahead draws
local function need()
  prune()
  for i = 1, #live, 2 do ready(live[i]) end
  ready(NEED[ni + 2])
  live[#live + 1], live[#live + 2] = NEED[ni + 2], NEED[ni + 1] + nbase
  ni = ni + 3
  if ni > #NEED then ni, nbase = 1, nbase + LOOP end
end

-- the film ahead made ready in ticks that paint nothing, until a tick has
-- spent AHEAD_MS (one step at least): each atlas drawn within HORIZON frames
-- while the live ones hold under LIVE_PX pixels (within SOON frames whatever
-- they hold), one a step, and the lists of the shot on screen not unpacked
-- yet, then the next shot's head and lists, one a step
local function ahead()
  local t0, t = time(), 0
  repeat
    local s = time()
    local at = NEED[ni] + nbase
    if at <= G + SOON or (at <= G + HORIZON and prune() < LIVE_PX) then
      need()
      t = time()
      if t - s > amax then amax = t - s end
    else
      if #CX.L < #CX.N then
        list(CX, #CX.L + 1)
      elseif not NX then
        NX = head(si % #SHOTS + 1)
      elseif #NX.L < #NX.N then
        list(NX, #NX.L + 1)
      else
        break
      end
      t = time()
      if t - s > rmax then rmax = t - s end
    end
  until t - t0 >= AHEAD_MS
  work = work + time() - t0
end

-- draw list e of the shot painted into the picture P, an op at a time
local function paint(e)
  local S, pos, cp = EL[e], 1, 0
  local stop = #S + 1
  local op, a, x, y, w, h, k, p
  Pclip(P)
  Pfillp(P)
  while pos < stop do
    op = sbyte(S, pos)
    pos = pos + 1
    if op >= 64 then
      if op >= 128 then
        x, y, w, h, pos = sunpack("<HBHB", S, pos)
        Pclip(P, x, y, w, h)
        op = op - 128
      else
        Pclip(P)
        op = op - 64
      end
    end
    if op >= 7 then
      local sx, sy, sw, sh
      if op < 9 then
        a, sx, sy, sw, sh, x, y, pos = sunpack("<BhhHBhh", S, pos)
        Psspr(P, IMG[a], sx, sy, sw, sh, x, y, sw, sh, -1, op - 7)
      else
        a, sx, sy, sw, sh, x, y, w, h, pos = sunpack("<BhhHBhhHH", S, pos)
        Psspr(P, IMG[a], sx, sy, sw, sh, x, y, w, h, -1, op - 9)
      end
    elseif op == 2 or op == 3 or op == 6 then
      if op == 6 then
        x, y, w, k, p, pos = sunpack("<hBBBH", S, pos)
      elseif op == 2 then
        x, y, w, h, k, pos = sunpack("<hBhBB", S, pos)
        p = 0
      else
        x, y, w, h, k, p, pos = sunpack("<hBhBBH", S, pos)
      end
      if p ~= cp then
        if p == 0 then Pfillp(P) else Pfillp(P, p) end
        cp = p
      end
      if op == 6 then Pcirc(P, x, y, w, k) else Prect(P, x, y, w, h, k) end
    elseif op == 4 or op == 5 then
      x, y, w, h, k, pos = sunpack("<hBhBB", S, pos)
      if cp ~= 0 then Pfillp(P) cp = 0 end
      if op == 5 then Pline(P, x, y, w, h, k) else Prectb(P, x, y, w, h, k) end
    else
      k = sbyte(S, pos)
      pos = pos + 1
      Pcls(P, k)
    end
  end
end

-- the cut: shot k's head and the lists read ahead kept as they are, and its
-- first list unpacked when it was not (the rest are unpacked ahead of their
-- frames, or by the tick that paints them)
local function cut(k)
  local t0 = time()
  if si > 0 then keep(si) end
  drawn, dsum, dmax, psum, pmax, last, seen, lost = 0, 0, 0, 0, 0, nil, -1, 0
  if k > #SHOTS then
    k, SF, ci = 1, 0, 1
    loops = loops + 1
    pmem(0, loops)
  elseif si > 0 then
    SF = SF + N
  end
  si = k
  local x = NX or head(k)
  if #x.L == 0 then list(x, 1) end
  CX, EF, EL, NE, NX = x, x.F, x.L, #x.N, nil
  N = SHOTS[k][4]
  local t1 = time()
  local b = STATS * k
  pmem(1, k) pmem(b + 5, t1 - t0)
  pmem(b + 8, t0 - T0 - (loops * LOOP + SF) * 1000 // FPS)
  amax, rmax, clmax, shown = 0, 0, 0, 0
  work = work + t1 - t0
end

function _init()
  if read("film.bin", 0, 1) == "" then
    NOFILM = true
    return
  end
  P = make_layer(W, H)
  Psspr, Prect, Prectb, Pline, Pcirc, Pcls, Pclip, Pfillp = P.sspr, P.rect, P.rectb, P.line, P.circ, P.cls, P.clip, P.fillp
  T = make_layer(1, 1)
  Tsspr = T.sspr
  for k = 1, #SHOTS do LOOP = LOOP + SHOTS[k][4] end
  repeat need() until nbase > 0 or NEED[ni] > HORIZON
end

-- the sound cues the film has reached: each fired once, a cue LATE_MS late
-- or more (the film held up) skipped
local function cues(ms)
  while ci <= #CUES and CUES[ci] <= ms do
    local late = ms - CUES[ci]
    if late >= LATE_MS then
      cskip = cskip + 1
      pmem(5, cskip)
    elseif CUES[ci + 1] < 0 then
      sound_stop()
    else
      sfx(CUES[ci + 1], CUES[ci + 2])
    end
    cn = cn + 1
    pmem(3, cn)
    if late > clmax then clmax = late end
    if late > clate then
      clate = late
      pmem(4, clate)
    end
    ci = ci + 3
  end
end

-- the film follows the clock: each tick shows the frame time() has reached,
-- its draw lists painted once, as the film comes to them (a late tick paints
-- every list it passed and shows only the last)
function _update()
  if NOFILM then return end
  if not T0 then
    T0 = time()
    cut(1)
  end
  local now = time() - T0
  G = now * FPS // 1000
  local f = G - loops * LOOP - SF
  if f >= N then
    cut(si + 1)
    f = G - loops * LOOP - SF
  end
  cues(now - loops * LOOP * 1000 // FPS)
  F = f
  while NEED[ni] + nbase <= G do need() end
  if shown < NE and EF[shown + 1] <= f then
    local t0 = time()
    repeat
      shown = shown + 1
      while #EL < shown do list(CX, #EL + 1) end
      paint(shown)
    until shown >= NE or EF[shown + 1] > f
    work = work + time() - t0
  else
    ahead()
  end
end

-- a draw is the picture's copy, and its ms the work since the last one too
function _draw()
  if NOFILM then
    cls(0)
    print("the film did not reach", 72, 108, 7)
    print("this console", 112, 120, 7)
    return
  end
  local t0 = time()
  draw_layer(P)
  local d = time() - t0 + work
  work = 0
  drawn, dsum = drawn + 1, dsum + d
  if d > dmax then dmax = d end
  if last then
    local p = t0 - last
    psum = psum + p
    if p > pmax then pmax = p end
  end
  last = t0
  if F ~= seen then
    if F > seen + 1 then lost = lost + F - seen - 1 end
    seen = F
    pmem(2, SF + F)
  end
end
