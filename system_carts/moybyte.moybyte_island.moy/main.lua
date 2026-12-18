-- Moybyte Island, drawn live. tools/island_cart.py writes this file, film.bin
-- and the atlases; the tables below are its, the rest is the same for every film.
local FPS, STATS, AHEAD_MS, STARVE_MS, HORIZON, SOON, LIVE_PX, LATE_MS = 60, 12, 4, 100, 150, 15, 700000, 250
-- each atlas: its name, its pixels
local ATLAS = {"a00", 49149, "a01", 49149, "a02", 49149, "a03", 49149, "a04", 49149, "a05", 49149, "a06", 49149, "a07", 49149, "a08", 49149, "a09", 49149, "a10", 49149, "a11", 49149, "a12", 49149, "a13", 49149, "a14", 49149, "a15", 49149, "a16", 49149, "a17", 49149, "a18", 49149, "a19", 49149, "a20", 49149, "a21", 49149, "a22", 49149, "a23", 49149, "a24", 49149, "a25", 49149, "a26", 49149, "a27", 49149, "a28", 49149, "a29", 49149, "a30", 49149, "a31", 49149, "a32", 49149, "a33", 49149, "a34", 49149, "a35", 49149, "a36", 49149, "a37", 49149, "a38", 49149, "a39", 49149, "a40", 49149, "a41", 49149, "a42", 49149, "a43", 49149, "a44", 49149, "a45", 49149, "a46", 49149, "a47", 49149, "a48", 49149, "a49", 49149, "a50", 49149, "a51", 49149, "a52", 49149, "a53", 49149, "a54", 49149, "a55", 49149, "a56", 49149, "a57", 49149, "a58", 49149, "a59", 49149, "a60", 49149, "a61", 49149, "a62", 49149, "a63", 49149, "a64", 49149, "a65", 49149, "a66", 49149, "a67", 49149, "a68", 49149, "a69", 49149, "a70", 49149, "a71", 49149, "a72", 49149, "a73", 49149, "a74", 49149, "a75", 49149, "a76", 49149, "a77", 49149, "a78", 49149, "a79", 49149, "a80", 49149, "a81", 49149, "a82", 49149, "a83", 49149, "a84", 49149, "a85", 49149, "a86", 49149, "a87", 49149, "a88", 49149, "a89", 49149, "a90", 49149, "a91", 49149, "a92", 49149, "a93", 49149, "a94", 49149, "a95", 49149, "a96", 49149, "a97", 49149, "a98", 49149, "a99", 49149, "a100", 49149, "a101", 49149, "a102", 49149, "a103", 49149, "a104", 49149, "a105", 49149, "a106", 49149, "a107", 49149, "a108", 49149, "a109", 49149, "a110", 49149, "a111", 49149, "a112", 49149, "a113", 49149, "a114", 49149, "a115", 49149, "a116", 49149, "a117", 49149, "a118", 49149, "a119", 49149, "a120", 49149, "a121", 49149, "a122", 49149, "a123", 49149, "a124", 49149, "a125", 49149, "a126", 49149, "a127", 49149, "a128", 49149, "a129", 49149, "a130", 49149, "a131", 49149, "a132", 49149, "a133", 49149, "a134", 49149, "a135", 49149, "a136", 49149, "a137", 49149, "a138", 49149, "a139", 49149, "a140", 49149, "a141", 49149, "a142", 49149, "a143", 49149, "a144", 49149, "a145", 49149, "a146", 49149, "a147", 49149, "a148", 49149, "a149", 49149, "a150", 49149, "a151", 49149, "a152", 49149, "a153", 49149, "a154", 49149, "a155", 49149, "a156", 49149, "a157", 49149, "a158", 49149, "a159", 49149, "a160", 49149, "a161", 49149, "a162", 49149, "a163", 49149, "a164", 49149, "a165", 49149, "a166", 49149, "a167", 49149, "a168", 49149, "a169", 49149, "a170", 49149, "a171", 49149, "a172", 49149, "a173", 49149, "a174", 49149, "a175", 49149, "a176", 49149, "a177", 49149, "a178", 49149, "a179", 49149, "a180", 49149, "a181", 49149, "a182", 49149, "a183", 49149, "a184", 49149, "a185", 49149, "a186", 49149, "a187", 49149, "a188", 49149, "a189", 49149, "a190", 49149, "a191", 49149, "a192", 49149, "a193", 49149, "a194", 49149, "a195", 49149, "a196", 49149, "a197", 49149, "a198", 49149, "a199", 49149, "a200", 49149, "a201", 49149, "a202", 49149, "a203", 49149, "a204", 49149, "a205", 49149, "a206", 49149, "a207", 49149, "a208", 49149, "a209", 49149, "a210", 49149, "a211", 49149, "a212", 49149, "a213", 49149, "a214", 49149, "a215", 49149, "a216", 49149, "a217", 49149, "a218", 49149, "a219", 49149, "a220", 49149, "a221", 49149, "a222", 49149, "a223", 49149, "a224", 49149, "a225", 49149, "a226", 49149, "a227", 49149, "a228", 49149, "a229", 49149, "a230", 49149, "a231", 49149, "a232", 49149, "a233", 49149, "a234", 49149, "a235", 49149, "a236", 49149, "a237", 49149, "a238", 49149, "a239", 49149, "a240", 49149, "a241", 49149, "a242", 49149, "a243", 49149, "a244", 49149, "a245", 49149}
-- each shot: its id, its place in film.bin and its head's bytes, its frames
local SHOTS = {
  {"shot01", 0, 1922, 480},
  {"shot02", 81207, 274, 270},
  {"shot03", 130462, 134, 135},
  {"shot04", 139497, 178, 180},
  {"shot05", 153369, 438, 180},
  {"shot06", 198843, 598, 255},
  {"shot07", 227667, 242, 60},
  {"shot08", 263098, 606, 180},
  {"shot09", 290742, 122, 150},
  {"shot10", 300053, 578, 210},
  {"shot11", 342268, 286, 195},
  {"shot12", 541730, 962, 240},
  {"shot13", 589904, 562, 405},
  {"shot14", 598414, 526, 240},
  {"shot15", 609088, 630, 300},
  {"shot16", 619854, 546, 165},
}
-- each atlas a shot draws: the film frames of its first draw and its last there, the atlas;
-- in the order of the first
local NEED = {
  0, 208, 8,
  0, 439, 36,
  0, 450, 2,
  0, 477, 1,
  0, 477, 7,
  0, 477, 9,
  0, 478, 3,
  0, 478, 6,
  0, 478, 22,
  0, 479, 4,
  0, 479, 5,
  0, 479, 11,
  1, 427, 62,
  1, 465, 63,
  1, 475, 48,
  1, 478, 12,
  2, 421, 10,
  2, 479, 15,
  4, 469, 34,
  9, 472, 49,
  12, 466, 35,
  35, 477, 45,
  60, 424, 13,
  60, 479, 14,
  80, 80, 64,
  120, 475, 17,
  137, 419, 51,
  155, 351, 46,
  182, 466, 19,
  183, 478, 20,
  185, 456, 18,
  185, 458, 21,
  231, 477, 44,
  240, 298, 24,
  241, 299, 27,
  243, 298, 28,
  245, 299, 26,
  247, 299, 25,
  248, 298, 23,
  250, 291, 31,
  265, 295, 29,
  268, 293, 30,
  274, 290, 32,
  300, 354, 41,
  300, 357, 37,
  300, 358, 38,
  300, 359, 39,
  300, 359, 42,
  300, 359, 43,
  302, 359, 40,
  315, 402, 33,
  360, 420, 52,
  360, 431, 53,
  373, 415, 50,
  376, 396, 16,
  420, 433, 47,
  420, 479, 57,
  420, 479, 60,
  422, 478, 54,
  422, 479, 55,
  422, 479, 58,
  422, 479, 59,
  424, 478, 61,
  425, 479, 56,
  480, 490, 89,
  480, 685, 85,
  480, 710, 15,
  480, 720, 67,
  480, 720, 87,
  480, 735, 66,
  480, 735, 73,
  480, 735, 78,
  480, 735, 79,
  480, 740, 72,
  480, 745, 16,
  480, 745, 65,
  480, 745, 84,
  480, 747, 77,
  485, 720, 83,
  490, 495, 13,
  494, 715, 74,
  500, 560, 86,
  500, 665, 80,
  500, 725, 82,
  500, 747, 70,
  505, 665, 71,
  507, 730, 75,
  520, 745, 76,
  525, 565, 12,
  525, 615, 90,
  530, 745, 81,
  540, 670, 69,
  540, 694, 68,
  645, 665, 88,
  750, 760, 83,
  750, 790, 81,
  750, 800, 71,
  750, 810, 70,
  750, 865, 77,
  750, 870, 15,
  750, 870, 78,
  750, 880, 16,
  750, 880, 73,
  750, 880, 79,
  750, 880, 91,
  750, 880, 92,
  750, 884, 94,
  755, 880, 72,
  764, 880, 74,
  765, 765, 82,
  777, 884, 75,
  790, 855, 76,
  800, 810, 80,
  820, 820, 93,
  870, 880, 95,
  875, 875, 96,
  885, 885, 95,
  885, 915, 94,
  885, 945, 16,
  885, 1010, 84,
  885, 1020, 15,
  885, 1030, 72,
  885, 1035, 85,
  885, 1050, 77,
  885, 1050, 78,
  885, 1060, 73,
  885, 1060, 79,
  885, 1060, 97,
  885, 1060, 98,
  890, 1060, 101,
  899, 1060, 74,
  905, 905, 80,
  912, 1030, 75,
  920, 920, 86,
  925, 1040, 76,
  945, 1040, 99,
  1010, 1020, 103,
  1010, 1059, 100,
  1035, 1040, 102,
  1065, 1120, 77,
  1065, 1238, 85,
  1065, 1242, 79,
  1065, 1243, 15,
  1065, 1243, 73,
  1065, 1243, 78,
  1065, 1243, 101,
  1065, 1243, 105,
  1065, 1244, 104,
  1070, 1175, 120,
  1080, 1090, 74,
  1085, 1179, 80,
  1085, 1238, 16,
  1085, 1238, 34,
  1085, 1238, 81,
  1085, 1240, 87,
  1090, 1175, 102,
  1092, 1100, 75,
  1100, 1110, 95,
  1105, 1105, 96,
  1105, 1115, 76,
  1115, 1115, 33,
  1125, 1179, 109,
  1125, 1240, 107,
  1125, 1240, 112,
  1125, 1243, 22,
  1125, 1244, 106,
  1130, 1179, 111,
  1130, 1243, 108,
  1160, 1170, 110,
  1160, 1243, 113,
  1185, 1238, 118,
  1185, 1243, 114,
  1185, 1243, 115,
  1185, 1243, 117,
  1185, 1243, 119,
  1185, 1244, 116,
  1235, 1238, 83,
  1238, 1238, 82,
  1245, 1316, 36,
  1245, 1318, 88,
  1245, 1318, 121,
  1279, 1316, 35,
  1298, 1305, 47,
  1305, 1305, 16,
  1305, 1305, 82,
  1305, 1316, 120,
  1305, 1420, 122,
  1307, 1355, 102,
  1316, 1316, 46,
  1331, 1408, 130,
  1331, 1473, 132,
  1331, 1481, 125,
  1331, 1481, 126,
  1331, 1485, 127,
  1331, 1485, 134,
  1331, 1486, 135,
  1331, 1489, 44,
  1331, 1495, 133,
  1335, 1466, 129,
  1350, 1491, 45,
  1351, 1484, 136,
  1365, 1486, 123,
  1425, 1470, 124,
  1430, 1495, 128,
  1481, 1494, 131,
  1500, 1519, 128,
  1500, 1550, 127,
  1500, 1550, 141,
  1500, 1554, 140,
  1500, 1559, 125,
  1500, 1559, 126,
  1500, 1559, 130,
  1500, 1559, 137,
  1500, 1559, 138,
  1500, 1559, 139,
  1507, 1507, 51,
  1516, 1516, 34,
  1521, 1555, 33,
  1538, 1543, 49,
  1540, 1559, 129,
  1547, 1553, 48,
  1560, 1572, 131,
  1560, 1644, 44,
  1560, 1662, 125,
  1560, 1662, 126,
  1560, 1689, 143,
  1560, 1732, 142,
  1560, 1735, 144,
  1592, 1605, 57,
  1595, 1604, 58,
  1595, 1604, 61,
  1620, 1620, 153,
  1620, 1695, 151,
  1620, 1732, 148,
  1621, 1626, 154,
  1622, 1737, 149,
  1623, 1678, 147,
  1624, 1738, 145,
  1627, 1725, 146,
  1636, 1658, 150,
  1640, 1735, 45,
  1649, 1733, 16,
  1657, 1657, 62,
  1680, 1735, 152,
  1735, 1735, 83,
  1740, 1765, 158,
  1740, 1770, 165,
  1740, 1790, 162,
  1740, 1855, 125,
  1740, 1855, 126,
  1740, 1855, 155,
  1740, 1855, 163,
  1740, 1855, 167,
  1740, 1855, 169,
  1745, 1765, 63,
  1745, 1770, 156,
  1745, 1785, 159,
  1745, 1790, 157,
  1745, 1790, 164,
  1745, 1790, 168,
  1750, 1775, 166,
  1750, 1795, 160,
  1760, 1855, 161,
  1775, 1775, 153,
  1775, 1775, 187,
  1800, 1850, 173,
  1800, 1855, 181,
  1805, 1845, 179,
  1805, 1850, 171,
  1805, 1850, 178,
  1805, 1855, 170,
  1805, 1855, 176,
  1810, 1850, 172,
  1815, 1845, 174,
  1815, 1850, 175,
  1820, 1845, 180,
  1820, 1855, 177,
  1860, 1885, 182,
  1860, 1885, 183,
  1860, 1885, 184,
  1860, 1885, 185,
  1865, 1885, 186,
  1890, 1962, 193,
  1890, 1965, 188,
  1890, 1973, 190,
  1910, 1964, 192,
  1929, 1957, 194,
  1929, 1969, 189,
  1932, 1973, 191,
  1950, 1969, 198,
  1950, 2005, 196,
  1950, 2096, 195,
  1950, 2096, 197,
  2015, 2095, 199,
  2049, 2091, 201,
  2070, 2090, 200,
  2100, 2238, 205,
  2100, 2238, 208,
  2100, 2280, 202,
  2100, 2280, 206,
  2100, 2290, 203,
  2100, 2290, 207,
  2140, 2280, 204,
  2142, 2148, 211,
  2166, 2256, 209,
  2206, 2240, 44,
  2206, 2240, 45,
  2242, 2276, 210,
  2295, 2493, 213,
  2295, 2493, 214,
  2295, 2534, 212,
  2295, 2534, 215,
  2355, 2534, 216,
  2356, 2361, 219,
  2394, 2394, 64,
  2437, 2457, 217,
  2477, 2533, 218,
  2535, 2901, 127,
  2535, 2901, 128,
  2535, 2901, 132,
  2535, 2901, 227,
  2535, 2915, 133,
  2535, 2915, 135,
  2535, 2932, 126,
  2535, 2935, 45,
  2535, 2935, 125,
  2535, 2935, 134,
  2565, 2605, 220,
  2595, 2890, 221,
  2610, 2610, 46,
  2655, 2850, 222,
  2710, 2915, 228,
  2715, 2850, 223,
  2775, 2811, 140,
  2775, 2811, 141,
  2775, 2840, 139,
  2775, 2840, 224,
  2860, 2901, 225,
  2900, 2915, 226,
  2940, 3030, 125,
  2940, 3172, 62,
  2940, 3172, 134,
  2940, 3172, 229,
  3017, 3059, 230,
  3071, 3135, 231,
  3090, 3090, 16,
  3124, 3124, 233,
  3138, 3165, 232,
  3180, 3434, 128,
  3180, 3458, 127,
  3180, 3458, 135,
  3180, 3458, 227,
  3180, 3458, 233,
  3180, 3460, 228,
  3180, 3470, 234,
  3180, 3475, 45,
  3180, 3475, 126,
  3180, 3475, 134,
  3180, 3475, 235,
  3240, 3298, 236,
  3308, 3470, 237,
  3324, 3326, 130,
  3324, 3421, 47,
  3368, 3383, 238,
  3390, 3459, 89,
  3390, 3460, 129,
  3405, 3412, 136,
  3429, 3458, 239,
  3480, 3491, 103,
  3480, 3552, 243,
  3480, 3643, 240,
  3480, 3643, 242,
  3480, 3644, 241,
  3481, 3481, 16,
  3481, 3491, 245,
  3481, 3643, 244,
  3483, 3492, 90,
  3484, 3484, 80,
  3484, 3484, 86,
  3488, 3488, 201,
  3491, 3491, 34,
  3510, 3643, 130,
  3511, 3524, 154,
  3513, 3643, 219,
  3530, 3530, 187,
  3535, 3642, 211,
  3541, 3644, 246,
}
-- each sound cue: its film ms, its sound (-1: every channel stopped), its channel
local CUES = {
  20, 0, 0,
  50, 16, 1,
  417, 30, 2,
  417, 47, 3,
  3417, 31, 2,
  3500, 1, 0,
  3500, 17, 1,
  3500, 48, 3,
  4750, 32, 2,
  6750, 49, 3,
  6770, 33, 2,
  6917, 18, 1,
  7333, 2, 0,
  10250, 19, 1,
  10250, 34, 2,
  10250, 50, 3,
  10477, 3, 0,
  11167, 4, 0,
  13417, 20, 1,
  13500, 35, 2,
  13500, 51, 3,
  15500, 5, 0,
  16583, 21, 1,
  17000, 36, 2,
  18083, 52, 3,
  18833, 6, 0,
  19667, 37, 2,
  19750, 22, 1,
  20750, -1, -1,
  21917, 53, 3,
  22000, 7, 0,
  23083, 23, 1,
  25020, 54, 3,
  25100, 38, 2,
  25180, 8, 0,
  29020, 39, 2,
  29030, 55, 3,
  29220, 9, 0,
  30620, 24, 1,
  32210, 40, 2,
  32210, 56, 3,
  34150, 25, 1,
  35170, 10, 0,
  35320, 41, 2,
  35360, 57, 3,
  35950, -1, -1,
  37670, 26, 1,
  38250, -1, -1,
  38680, 42, 2,
  38950, 58, 3,
  39680, 11, 0,
  42920, 43, 2,
  43500, 12, 0,
  43520, 59, 3,
  46250, 60, 3,
  47500, 44, 2,
  48500, -1, -1,
  49400, 27, 1,
  50750, 45, 2,
  50750, 61, 3,
  51850, 13, 0,
  54300, 62, 3,
  54800, 14, 0,
  55300, 28, 1,
  56833, 46, 2,
  58500, 29, 1,
  58670, 15, 0,
  59010, 63, 3,
}

local LZ_MIN, READ = 6, 8192
local sunpack, sbyte, ssub, tconcat = string.unpack, string.byte, string.sub, table.concat
local IMG = {}
local P, Psspr, Prect, Prectb, Pline, Pcirc, Pcls, Pclip, Pfillp, T, Tsspr
local CX, EF, EL, NOFILM = nil, {}, {}, false
local si, N, NE, SF, F, G, shown, work = 0, 0, 0, 0, 0, 0, 0, 0
local T0, LOOP, loops = nil, 0, 0
local drawn, dsum, dmax, psum, pmax, last, seen, lost, fresh = 0, 0, 0, 0, 0, nil, -1, 0, 0
local ni, nbase, live, NX, amax, rmax, behind, stepped = 1, 0, {}, nil, 0, 0, 0, 0
local ci, cn, clate, cskip, clmax = 1, 0, 0, 0, 0
local M, EACH = {}, false

-- the clock's cell i set to v, kept until the loop ends
local function cell(i, v) M[i] = v end

local function keep(k)
  local b = STATS * k
  cell(b, drawn) cell(b + 1, dsum) cell(b + 2, dmax) cell(b + 3, psum) cell(b + 4, pmax)
  cell(b + 6, amax) cell(b + 7, rmax) cell(b + 9, lost) cell(b + 10, clmax) cell(b + 11, behind)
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

-- the film ahead made ready in each tick, until the tick (from t0, its
-- painting too) has spent AHEAD_MS, one step at least in a tick that painted
-- nothing or whose last step was STARVE_MS ago: each atlas drawn within HORIZON frames while the live ones hold
-- under LIVE_PX pixels (within SOON frames whatever they hold), one a step,
-- and the lists of the shot on screen not unpacked yet, then the next shot's
-- head and lists, one a step
local function ahead(t0, painted)
  local t1, t = time(), 0
  if painted and t1 - t0 >= AHEAD_MS and t1 - stepped < STARVE_MS then return end
  stepped = t1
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
  work = work + time() - t1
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
      x, y, w, h, k, pos = sunpack(op == 5 and "<hhhhB" or "<hBhBB", S, pos)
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
    cell(0, loops)
    for i, v in pairs(M) do pmem(i, v) end
    M = {}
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
  cell(1, k) cell(b + 5, t1 - t0)
  cell(b + 8, t0 - T0 - (loops * LOOP + SF) * 1000 // FPS)
  amax, rmax, clmax, shown, behind = 0, 0, 0, 0, 0
  work = work + t1 - t0
end

function _init()
  EACH = cfg("frame_cell", 0) ~= 0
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

-- the sound cues the film has reached: each fired once (those of a loop's
-- end before its cut back to the start), a cue LATE_MS late or more (the film
-- held up) skipped
local function cues(ms)
  while ci <= #CUES and CUES[ci] <= ms do
    local late = ms - CUES[ci]
    if late >= LATE_MS then
      cskip = cskip + 1
      cell(5, cskip)
    elseif CUES[ci + 1] < 0 then
      sound_stop()
    else
      sfx(CUES[ci + 1], CUES[ci + 2])
    end
    cn = cn + 1
    cell(3, cn)
    if late > clmax then clmax = late end
    if late > clate then
      clate = late
      cell(4, clate)
    end
    ci = ci + 3
  end
end

-- the film follows the clock: each tick shows the frame time() has reached,
-- its draw lists painted once, as the film comes to them (a late tick paints
-- every list it passed and shows only the last), then makes the film ahead
-- ready
function _update()
  if NOFILM then return end
  if not T0 then
    T0 = time()
    cut(1)
  end
  local now = time() - T0
  G = now * FPS // 1000
  local f = G - loops * LOOP - SF
  cues(now - loops * LOOP * 1000 // FPS)
  if f >= N then
    cut(si + 1)
    f = G - loops * LOOP - SF
    cues(now - loops * LOOP * 1000 // FPS)
  end
  F = f
  local tn = time()
  while NEED[ni] + nbase <= G do
    need()
    behind = behind + 1
  end
  work = work + time() - tn
  local t0, painted = time(), shown < NE and EF[shown + 1] <= f
  if painted then
    repeat
      shown = shown + 1
      while #EL < shown do list(CX, #EL + 1) end
      paint(shown)
      fresh = fresh + 1
    until shown >= NE or EF[shown + 1] > f
    work = work + time() - t0
  end
  ahead(t0, painted)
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
  if fresh > 1 then lost = lost + fresh - 1 end
  fresh = 0
  if F ~= seen then
    seen = F
    if EACH then pmem(2, SF + F) end
  end
end
