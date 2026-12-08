-- Moybyte Island, drawn live. tools/island_cart.py writes this file, film.bin
-- and the atlases; the tables below are its, the rest is the same for every film.
local FPS, STATS, AHEAD_MS, HORIZON, SOON, LIVE_PX, LATE_MS = 12, 11, 4, 30, 3, 700000, 250
-- each atlas: its name, its pixels
local ATLAS = {"a00", 49149, "a01", 49149, "a02", 49149, "a03", 49149, "a04", 49149, "a05", 49149, "a06", 49149, "a07", 49149, "a08", 49149, "a09", 49149, "a10", 49149, "a11", 49149, "a12", 49149, "a13", 49149, "a14", 49149, "a15", 49149, "a16", 49149, "a17", 49149, "a18", 49149, "a19", 49149, "a20", 49149, "a21", 49149, "a22", 49149, "a23", 49149, "a24", 49149, "a25", 49149, "a26", 49149, "a27", 49149, "a28", 49149, "a29", 49149, "a30", 49149, "a31", 49149, "a32", 49149, "a33", 49149, "a34", 49149, "a35", 49149, "a36", 49149, "a37", 49149, "a38", 49149, "a39", 49149, "a40", 49149, "a41", 49149, "a42", 49149, "a43", 49149, "a44", 49149, "a45", 49149, "a46", 49149, "a47", 49149, "a48", 49149, "a49", 49149, "a50", 49149, "a51", 49149, "a52", 49149, "a53", 49149, "a54", 49149, "a55", 49149, "a56", 49149, "a57", 49149, "a58", 49149, "a59", 49149, "a60", 49149, "a61", 49149, "a62", 49149, "a63", 49149, "a64", 49149, "a65", 49149, "a66", 49149, "a67", 49149, "a68", 49149, "a69", 49149, "a70", 49149, "a71", 49149, "a72", 49149, "a73", 49149, "a74", 49149, "a75", 49149, "a76", 49149, "a77", 49149, "a78", 49149, "a79", 49149, "a80", 49149, "a81", 49149, "a82", 49149, "a83", 49149, "a84", 49149, "a85", 49149, "a86", 49149, "a87", 49149, "a88", 49149, "a89", 49149, "a90", 49149, "a91", 49149, "a92", 49149, "a93", 49149, "a94", 49149, "a95", 49149, "a96", 49149, "a97", 49149, "a98", 49149, "a99", 49149, "a100", 49149, "a101", 49149, "a102", 49149, "a103", 49149, "a104", 49149, "a105", 49149, "a106", 49149, "a107", 49149, "a108", 49149, "a109", 49149, "a110", 49149, "a111", 49149, "a112", 49149, "a113", 49149, "a114", 49149, "a115", 49149, "a116", 49149, "a117", 49149, "a118", 49149, "a119", 49149, "a120", 49149, "a121", 49149, "a122", 49149, "a123", 49149, "a124", 49149, "a125", 49149, "a126", 49149, "a127", 49149, "a128", 49149, "a129", 49149, "a130", 49149, "a131", 49149, "a132", 49149, "a133", 49149, "a134", 49149, "a135", 49149, "a136", 49149, "a137", 49149, "a138", 49149, "a139", 49149, "a140", 49149, "a141", 49149, "a142", 49149, "a143", 49149, "a144", 49149, "a145", 49149, "a146", 49149, "a147", 49149, "a148", 49149, "a149", 49149, "a150", 49149, "a151", 49149, "a152", 49149, "a153", 49149, "a154", 49149, "a155", 49149, "a156", 49149, "a157", 49149, "a158", 49149, "a159", 49149, "a160", 49149, "a161", 49149, "a162", 49149, "a163", 49149, "a164", 49149, "a165", 49149, "a166", 49149, "a167", 49149, "a168", 49149, "a169", 49149, "a170", 49149, "a171", 49149, "a172", 49149, "a173", 49149, "a174", 49149, "a175", 49149, "a176", 49149, "a177", 49149, "a178", 49149, "a179", 49149, "a180", 49149, "a181", 49149, "a182", 49149, "a183", 49149, "a184", 49149, "a185", 49149, "a186", 49149, "a187", 49149, "a188", 49149, "a189", 49149, "a190", 49149, "a191", 49149, "a192", 49149, "a193", 49149, "a194", 49149, "a195", 49149, "a196", 49149}
-- each shot: its id, its place in film.bin and its head's bytes, its frames
local SHOTS = {
  {"shot01", 0, 350, 87},
  {"shot02", 44376, 218, 54},
  {"shot03", 78246, 110, 27},
  {"shot04", 84992, 142, 36},
  {"shot05", 96249, 142, 36},
  {"shot06", 116478, 178, 51},
  {"shot07", 126692, 50, 12},
  {"shot08", 140257, 138, 36},
  {"shot09", 151732, 122, 30},
  {"shot10", 160811, 162, 42},
  {"shot11", 172089, 146, 39},
  {"shot12", 263362, 194, 48},
  {"shot13", 280827, 310, 81},
  {"shot14", 288699, 182, 48},
  {"shot15", 295168, 238, 60},
  {"shot16", 303066, 134, 33},
}
-- each atlas a shot draws: the film frames of its first draw and its last there, the atlas;
-- in the order of the first
local NEED = {
  0, 83, 5,
  0, 85, 1,
  0, 85, 4,
  0, 85, 7,
  0, 85, 8,
  0, 86, 2,
  0, 86, 3,
  0, 86, 6,
  0, 86, 27,
  3, 84, 20,
  3, 85, 16,
  3, 86, 9,
  6, 6, 40,
  6, 82, 28,
  7, 86, 25,
  12, 78, 10,
  12, 79, 11,
  24, 37, 13,
  24, 85, 14,
  24, 86, 15,
  31, 81, 39,
  36, 47, 17,
  36, 47, 18,
  36, 47, 19,
  36, 75, 31,
  38, 86, 24,
  48, 59, 21,
  48, 59, 22,
  48, 59, 23,
  60, 71, 29,
  64, 64, 30,
  65, 65, 12,
  72, 81, 32,
  72, 83, 33,
  73, 83, 34,
  73, 83, 35,
  73, 86, 36,
  74, 83, 37,
  77, 81, 26,
  77, 86, 38,
  87, 89, 58,
  87, 132, 49,
  87, 138, 42,
  87, 138, 46,
  87, 138, 51,
  87, 138, 52,
  87, 140, 41,
  88, 125, 53,
  89, 89, 10,
  89, 136, 56,
  89, 138, 44,
  90, 90, 9,
  90, 121, 57,
  90, 136, 47,
  93, 137, 48,
  95, 140, 50,
  99, 130, 43,
  104, 129, 45,
  105, 122, 12,
  105, 135, 54,
  115, 131, 55,
  141, 150, 44,
  141, 153, 53,
  141, 164, 49,
  141, 165, 51,
  141, 166, 64,
  141, 167, 46,
  141, 167, 52,
  141, 167, 59,
  141, 167, 60,
  141, 167, 61,
  144, 167, 47,
  147, 159, 48,
  149, 162, 50,
  150, 167, 62,
  151, 161, 45,
  153, 153, 63,
  168, 186, 62,
  168, 198, 53,
  168, 199, 61,
  168, 200, 45,
  168, 201, 49,
  168, 201, 51,
  168, 203, 46,
  168, 203, 52,
  168, 203, 65,
  168, 203, 66,
  169, 203, 69,
  171, 203, 47,
  172, 175, 63,
  173, 175, 12,
  173, 201, 54,
  174, 197, 48,
  176, 199, 50,
  187, 197, 67,
  188, 199, 70,
  189, 193, 16,
  193, 201, 68,
  193, 203, 55,
  195, 195, 20,
  204, 215, 49,
  204, 221, 64,
  204, 239, 46,
  204, 239, 51,
  204, 239, 52,
  204, 239, 53,
  204, 239, 55,
  204, 239, 69,
  204, 239, 71,
  204, 239, 72,
  205, 226, 86,
  207, 213, 47,
  208, 215, 63,
  208, 238, 56,
  209, 226, 70,
  210, 211, 48,
  210, 215, 12,
  211, 239, 62,
  212, 214, 50,
  216, 238, 79,
  216, 239, 73,
  216, 239, 74,
  217, 226, 76,
  217, 226, 78,
  217, 239, 80,
  220, 222, 75,
  223, 225, 77,
  223, 239, 24,
  223, 239, 26,
  225, 238, 25,
  228, 238, 82,
  228, 238, 84,
  228, 238, 85,
  228, 239, 81,
  228, 239, 83,
  240, 240, 53,
  240, 252, 27,
  240, 254, 57,
  240, 254, 87,
  240, 261, 70,
  247, 247, 28,
  251, 252, 31,
  252, 254, 86,
  252, 275, 88,
  258, 272, 96,
  258, 282, 95,
  258, 286, 98,
  258, 288, 91,
  258, 288, 92,
  258, 288, 100,
  258, 289, 24,
  258, 289, 101,
  258, 290, 99,
  261, 290, 25,
  264, 289, 89,
  269, 281, 93,
  276, 285, 90,
  277, 290, 94,
  288, 289, 97,
  291, 294, 94,
  291, 301, 106,
  291, 302, 91,
  291, 302, 92,
  291, 302, 96,
  291, 302, 102,
  291, 302, 103,
  291, 302, 104,
  291, 302, 105,
  295, 298, 93,
  299, 302, 95,
  303, 320, 24,
  303, 323, 91,
  303, 323, 92,
  303, 324, 108,
  303, 338, 107,
  303, 338, 109,
  304, 305, 97,
  310, 311, 26,
  310, 312, 38,
  315, 315, 113,
  315, 325, 110,
  316, 316, 114,
  316, 338, 111,
  319, 338, 25,
  327, 338, 112,
  339, 344, 118,
  339, 345, 125,
  339, 349, 122,
  339, 362, 91,
  339, 362, 92,
  339, 362, 115,
  339, 362, 123,
  339, 362, 127,
  339, 362, 129,
  340, 344, 39,
  340, 345, 116,
  340, 348, 119,
  340, 349, 117,
  340, 349, 124,
  340, 349, 128,
  341, 346, 126,
  341, 350, 120,
  343, 362, 121,
  346, 346, 113,
  346, 346, 147,
  351, 361, 133,
  351, 362, 141,
  352, 360, 139,
  352, 361, 131,
  352, 361, 138,
  352, 362, 130,
  352, 362, 136,
  353, 361, 132,
  354, 360, 134,
  354, 361, 135,
  355, 360, 140,
  355, 362, 137,
  363, 368, 142,
  363, 368, 143,
  363, 368, 144,
  363, 368, 145,
  364, 368, 146,
  369, 384, 150,
  369, 385, 148,
  373, 385, 149,
  377, 383, 152,
  377, 385, 151,
  381, 386, 154,
  381, 410, 153,
  383, 383, 63,
  394, 410, 155,
  405, 409, 156,
  411, 438, 158,
  411, 438, 160,
  411, 438, 162,
  411, 447, 163,
  411, 449, 157,
  419, 447, 159,
  419, 449, 161,
  420, 420, 166,
  424, 439, 164,
  432, 439, 24,
  434, 439, 25,
  435, 447, 165,
  450, 490, 168,
  450, 490, 169,
  450, 497, 167,
  450, 497, 170,
  462, 497, 171,
  479, 483, 172,
  487, 497, 173,
  498, 572, 94,
  498, 572, 98,
  498, 572, 181,
  498, 574, 99,
  498, 574, 101,
  498, 578, 25,
  498, 578, 91,
  498, 578, 92,
  498, 578, 100,
  504, 512, 174,
  510, 569, 175,
  522, 561, 176,
  525, 561, 93,
  533, 574, 182,
  534, 561, 177,
  546, 554, 105,
  546, 554, 106,
  546, 559, 104,
  546, 559, 178,
  563, 572, 179,
  571, 574, 180,
  579, 597, 91,
  579, 626, 40,
  579, 626, 100,
  579, 626, 183,
  591, 603, 184,
  606, 618, 185,
  615, 624, 186,
  627, 677, 94,
  627, 683, 101,
  627, 683, 181,
  627, 683, 182,
  627, 685, 187,
  627, 686, 25,
  627, 686, 92,
  627, 686, 100,
  627, 686, 188,
  639, 649, 189,
  645, 683, 95,
  651, 685, 190,
  655, 680, 93,
  656, 657, 31,
  656, 657, 96,
  665, 676, 191,
  669, 682, 58,
  677, 683, 192,
  687, 702, 196,
  687, 719, 193,
  687, 719, 194,
  687, 719, 195,
  690, 690, 20,
  693, 719, 96,
  695, 695, 114,
  697, 697, 147,
  699, 719, 197,
  700, 711, 166,
}
-- each sound cue: its film ms, its sound (-1: every channel stopped), its channel
local CUES = {
  20, 0, 0,
  50, 18, 1,
  417, 31, 2,
  417, 47, 3,
  2750, 1, 0,
  3684, 32, 2,
  4000, 33, 2,
  4204, 48, 3,
  6000, 2, 0,
  6020, 34, 2,
  7917, 49, 3,
  9250, 3, 0,
  9500, 19, 1,
  9500, 35, 2,
  10417, 20, 1,
  12583, 4, 0,
  12583, 50, 3,
  12750, 36, 2,
  15917, 5, 0,
  16250, 37, 2,
  16417, 51, 3,
  18083, 21, 1,
  18917, 52, 3,
  19083, 6, 0,
  19500, 38, 2,
  20000, -1, -1,
  21420, 22, 1,
  23917, 39, 2,
  24350, 7, 0,
  24350, 53, 3,
  24590, 23, 1,
  28270, 8, 0,
  28280, 24, 1,
  28470, 40, 2,
  31460, 9, 0,
  31460, 25, 1,
  31660, 41, 2,
  34570, 26, 1,
  34610, 10, 0,
  35200, -1, -1,
  37500, -1, -1,
  37930, 11, 0,
  38200, 27, 1,
  41070, 12, 0,
  42750, 28, 1,
  42770, 42, 2,
  44250, 13, 0,
  45500, 43, 2,
  47750, -1, -1,
  48650, 14, 0,
  48650, 44, 2,
  51400, 29, 1,
  51600, 15, 0,
  53550, 45, 2,
  54500, 16, 0,
  54550, 30, 1,
  56583, 54, 3,
  56833, 46, 2,
  57920, 17, 0,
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
