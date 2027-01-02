-- Asking the home: the question's page, a recipe a step at a time, and its timer.

-- An answer in steps (steps.lua) is a page of its own, a step at a time, what it needs under them.
local recipe = {}

-- The least display scale words are read at: a panel's from the counter, a small console's in the hand.
function least_scale(w, h) return math.min(w, h) * FS >= 500 and 3 or 2 end

-- How tall `text` stands at display scale `n`, its words wrapped in `w`.
function tall_at(text, n, w) return select(2, ui.text_size(text, { face = "display", scale = n, w = w })) end

-- A recipe's gaps and its card's own margin, small on a low screen, and its words' room in w x h over
-- its keys, `heads` of the card's rows apart.
function card_room(w, h, heads)
    local gap, pad = GAP, math.min(2 * GAP, 24 * STEP)
    if h < w then gap, pad = math.min(GAP, 12 * STEP), math.min(GAP, 12 * STEP) end
    return gap, pad, w - 2 * (gap + pad + 12 * STEP), h - (KEY + 3 * gap + 2 * pad + heads * STEP)
end

-- One size for all its steps, at which each has room over what it needs, that smaller, and a timer.
local function recipe_sizes(w, h, low, least)
    local clock = false
    for _, step in ipairs(recipe) do clock = clock or not low and step.secs > 0 end
    for n = 6, least, -1 do
        local room, tall = h - (clock and tall_at("0:00", n, w) + 28 * STEP or 0), 0
        for _, step in ipairs(recipe) do tall = math.max(tall, tall_at(STEPS.kept(step.text), n, w)) end
        for needs = 3, least - 1, -1 do
            if tall + (s.needs == "" and 0 or tall_at(s.needs, needs, w)) <= room then return n, needs end
        end
    end
    return least, least - 1
end

local function show_step(n)
    s.step_no, s.first_step, s.last_step, s.step_at = n, n == 1, n == #recipe, "s" .. (n - 1) % 9 + 1
    s.step, s.step_secs, s.step_wait = STEPS.kept(recipe[n].text), recipe[n].secs, STEPS.span(recipe[n].secs)
    timer_key()
end

asking, waited = 0, 0         -- which question is out, and since when
-- Why no answer came: nil and a `why` of src:say.
local function unanswered(why)
    if why == "no answer" then return "No answer. It may still happen." end
    if why == "lost" or why == "nobody" then     -- it never went out, and nobody sends it again
        local is = (s.link == "wifi" or s.link == "refused" or s.link == "out") and s.link or "lost"
        return (LINKS[is]:gsub(" Trying again%.$", ""))
    end
    if why == "unauthorized" or why == "refused" then return "This screen's account may not do that" end
    return "Home Assistant said no"
end
local function answered(text, why)       -- (its page may lie under another by now)
    if not text then
        s.said, s.answer = "told", unanswered(why)
        return
    end
    local got = STEPS.read(text)
    if not got then
        s.said, s.answer = "told", STEPS.plain(text)
        return
    end
    recipe = got.steps
    s.dish = got.title ~= "" and got.title or s.asked
    s.needs, s.steps, s.said = STEPS.kept(table.concat(got.needs, " \u{b7} ")), #recipe, "ask"
    if not ui.close("ask") then return end      -- nobody waits for it
    show_step(1)
    ui.push("recipe")
end

-- The words of a wait `gone` seconds long, one of its dots standing up in turn.
function thinking(gone)
    local dots = {}
    for i = 1, 3 do dots[i] = gone % 3 == i - 1 and "\u{b7}" or "." end
    return (gone < 8 and "Thinking" or "Still thinking") .. table.concat(dots)
end

local function put_question(q, lang)
    asking, waited = asking + 1, moybyte.clock()
    local mine = asking
    s.asked, s.question, s.waiting, s.said = q, "", thinking(0), "wait"
    ui.focus("ask_close")               -- the keyboard away, the answer takes its room
    src:say(q, function(text, why)
        if mine == asking and s.said == "wait" then answered(text, why) end
    end, lang)
end

ui.action("ask", "Ask helper", function()
    s.question, s.asked, s.answer, s.said = "", "", "", "ask"
    ui.push("ask")
    -- the keyboard at once where the examples have room over it
    if select(4, content_rect()) // FS >= 340 * STEP then ui.focus("question") end
end, { icon = "spark" })
ui.action("ask_close", "Close", function()
    asking = asking + 1
    ui.close("ask")
end)
ui.action("ask_go", "Ask", function()
    if s.question ~= "" then put_question(s.question) end
end, { icon = "enter", when = "said!=wait", off = "grey" })
ui.action("ask_try", "Ask this", function(i)
    local try, lang = Examples(prefs.get("talker"))
    put_question(try[i], lang)
end, { takes = "arg" })
ui.action("step_next", "Next", function() show_step(s.step_no + 1) end, { icon = "next", when = "!last_step", off = "grey" })
ui.action("step_prev", "Back", function() show_step(s.step_no - 1) end, { icon = "prev", when = "!first_step", off = "grey" })
ui.action("recipe_done", "Close", function() ui.close("recipe") end)

-- Asking: the words at the head, and under them, in one place, what to try,
-- the waiting and the answer.
local function asked_page(sizes, body, low)
    table.insert(sizes, 1, KEY + 20)
    table.insert(sizes, low and 2 or #sizes + 1, BAR)       -- on a low screen the keyboard is over the foot
    local function both()
        keys(2, function()
            ui.button("ask_close")
            ui.button("ask_go", { kind = "primary" })
        end)
    end
    ui.split({ dir = "col", sizes = sizes, gap = air(GAP), pad = air(GAP) }, function()
        ui.group("", { look = "card", size = "large", pad = air(4), align = "center" }, function()
            ui.field("question", { label = "", max = 160, hint = "Ask your home something", edit = "open", on = "ask_go" })
        end)
        if low then both() end
        body()
        if not low then both() end
    end)
end

function told(body)
    return function()
        asked_page({ "1*" }, function()
            local small = select(4, content_rect()) // FS < 240         -- the answer needs all of it
            ui.group("", { look = "card", size = "large", pad = air(small and 4 or 2 * GAP), gap = air(8), align = "center" }, function()
                if not small then ui.label("{asked}", { align = "center", tone = "dim" }) end
                body()
            end)
        end)
    end
end

sheet("ask", function(w, h)
    local across, tall = w >= 640, h >= 300 and 56 or 40
    local try = Examples(prefs.get("talker"))
    local n = #try
    local function tries(cols, rows)
        keys(cols, function()
            for i, q in ipairs(try) do ui.button("ask_try", { arg = i, label = q }) end
        end, rows)
    end
    ui.switch("said", {
        ask = function()
            if not across and h < KEY + 20 + BAR + n * (tall + GAP) + 2 * GAP then
                return asked_page({ "1*" }, function() ui.group("", { size = "large", pad = 0, gap = air(GAP) }, function()
                    for i, q in ipairs(try) do ui.button("ask_try", { arg = i, label = q }) end
                end) end, true)
            end
            asked_page({ across and tall or (tall + GAP) * n - GAP, "1*" }, function()
                tries(across and n or 1, across and 1 or n)
                ui.group("", function() ui.label("") end)
            end, h < 340 * STEP)
        end,
        wait = told(function()
            ui.label("{waiting}", { face = "display", scale = 2 * FS, align = "center", tone = "value" })
        end),
        told = told(function()
            local n, small = 3 * FS, h < 240        -- a small glass has a line or two of room
            while n > (small and 1 or 2) and tall_at(s.answer, n, w - 6 * GAP) > h - (small and 150 or 200) do n = n - 1 end
            ui.label("{answer}", { face = "display", scale = n, wrap = "word", lines = 8, align = "center" })
        end),
    })
end, { title = "Ask", stay = "said=wait || question", reads = { "made", "answer" } })
sheet("recipe", function(w, h)
    local function heading(shown)       -- a title is small on a desk, whose words are seldom read from afar
        return { face = STEP == 2 and "display" or "title", scale = STEP == 2 and 2 or nil, tone = "value", caps = true, shown = shown }
    end
    local low, least = h < w, least_scale(w, h)
    local gap, pad, room_w, room_h = card_room(w, h, 86)
    local size, needs_size = recipe_sizes(room_w, room_h, low, least)
    local needed = low and "needed_low" or "needed"
    local function card()
        ui.group("", { look = "card", size = "large", pad = air(pad), gap = air(8), align = "center" }, function()
            ui.label("Step {step_no} of {steps}", heading())
            ui.label("{step}", { face = "display", scale = size, wrap = "word", lines = 8 })
            ui.label("Timer of step {timer_step}", heading("timed_apart"))
            ui.label("{timer}", { face = "display", icon = "timer", scale = size, tone = "value", shown = "timing" })
            ui.label("You need", heading(needed))
            ui.label("{needs}", { face = "display", scale = needs_size, wrap = "word", lines = 5, tone = "dim",
                                  shown = needed })
        end)
    end
    local each = { _ = card }       -- a step starts at its head, however far down the last one stood
    for i = 1, math.min(#recipe, 8) do each["s" .. i] = card end
    ui.split({ dir = "col", sizes = { "1*", KEY }, gap = air(gap), pad = air(gap) }, function()
        ui.switch("step_at", each)
        keys(4, function()
            local plain = w < 400 and "" or nil       -- the words alone where it is narrow
            ui.button("recipe_done")
            ui.button("timer_key", { label = "{timer_does}", icon = plain or "timer", kind = "tonal" })
            ui.button("step_prev", { icon = plain })
            ui.button("step_next", { icon = plain, kind = "primary" })
        end)
    end)
end, { title = "{dish}", stay = true, reads = { "made", "needs" } })

-- -- a timer --------------------------------------------------------------------

-- It is kept from its start to its end: where no page of ours is left to ring it, the service tells of it.
ends = 0
function keep_timer()
    prefs.set("timer", { at = ends, what = s.timer_for, text = s.timer_text, step = s.timer_step })
    src.timer()
end
function drop_timer()
    if prefs.get("timer") == nil then return end
    prefs.clear("timer")
    src.timer()
end
function timer_kept()                   -- one that ran as the app was closed goes on
    local t = prefs.get("timer")
    if type(t) ~= "table" or type(t.at) ~= "number" or moybyte.clock() - t.at > 3600 then return drop_timer() end
    ends, s.timer_for, s.timer_text = t.at, tostring(t.what or ""), tostring(t.text or "")
    s.timer_step, s.timing = math.tointeger(t.step) or 0, true
    timer_key()
end
-- A step's key: it starts the step's wait, and stops the one that runs, whichever step it is of.
function timer_key()
    s.timer_does = s.timing and "Stop" or s.step_wait
    s.timed_apart = s.timing and s.timer_step ~= s.step_no
    s.bar_is = s.timing and "timer" or "dots"
end
ui.action("timer_key", "Start a timer", function()
    if s.timing then
        s.timing = false
        drop_timer()
    else
        ends = moybyte.clock() + s.step_secs
        s.timer, s.timer_for, s.timer_step, s.timing = s.step_wait, s.dish, s.step_no, true
        s.timer_text = s.step
        keep_timer()
    end
    timer_key()
end, { when = "step_secs || timing", off = "hide" })
ui.action("timer_stop", "Stop", function()
    s.timing = false
    drop_timer()
    timer_key()
    ui.close("rung")
end, { icon = "timer" })
