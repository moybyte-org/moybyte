-- An answer in steps, a recipe or how to do something, read by its signs alone: a line that begins
-- with "- " is something needed, one with "1. " a step, and a time in brackets, [10:00], the wait of
-- the step it is in. No word of any language is looked at, so it may be written in any.
--
--   STEPS.FORM           what a language model is asked with every question: that form, or plain words
--   STEPS.read(text)     { title =, needs = { ... }, steps = { { text =, secs = }, ... } }, or nil for
--                        an answer that isn't in steps
--   STEPS.plain(text)    `text` without Markdown's signs
--   STEPS.tall_at, STEPS.kept, STEPS.span    how its words stand on a page

-- And who answers: Home Assistant's built-in agent knows sentences, any other is a language model.
--   Examples(talker)     what somebody may tap to ask it, and in which language

STEPS = {}
STEPS.BUILT_IN = "conversation.home_assistant"
-- Those for the built-in agent need nothing of the home. "What's the weather?" is not among them:
-- Assist sees no weather until the person exposes it.
function Examples(talker)
    if talker == STEPS.BUILT_IN then return { "What time is it?", "What's the date?" }, "en" end
    return { "A recipe for pancakes", "A story about a bear", "Why is the sky blue?" }, "en"
end
STEPS.FORM = "\n\n(How to answer. If this asks for a recipe or for instructions, write only this: a first line with # "
    .. "and the title; a line for each thing needed, starting with \"- \"; a line for each step, starting with \"1. \", "
    .. "\"2. \" and so on. Say how long a step has to wait in words, and end that step with the same time as minutes and "
    .. "seconds in brackets, like [10:00]. Answer anything else shortly in plain sentences, without lists or signs. "
    .. "Always use the language of the words above this, written in Latin letters.)"     -- the only ones the fonts have

local BULLETS = { "%-", "%*", "%+", "\u{2022}", "\u{2023}", "\u{25aa}", "\u{25cf}", "\u{25e6}", "\u{b7}", "\u{2013}", "\u{2014}" }
local MARK = "%[(%d+):(%d%d):?(%d*)[^%]]*%]"

-- One line without Markdown's signs, and whether it was a heading: one of its #, or all of it bold.
local function bare(line)
    line = line:gsub("\u{a0}", " "):gsub("^%s*>%s?", ""):gsub("%s+$", "")
    if line:gsub("%s", ""):match("^[-*_=`~]+$") and #line > 2 or line:match("^%s*```") then return "", false end
    local rest, sharp = line:gsub("^%s*#+%s+", "")
    local said = rest:gsub("^%s*%d%d?[.)]%s+", "")
    local loud = said:match("^%s*%*%*[^*]+%*%*:?$") or said:match("^%s*__[^_]+__:?$")
    rest = rest:gsub("!?%[([^%]]+)%]%([^)]*%)", "%1"):gsub("%*%*", ""):gsub("__", ""):gsub("~~", ""):gsub("`", "")
    for _, sign in ipairs({ "%*", "_" }) do             -- around words, not a bullet or a sum
        rest = (" " .. rest .. " "):gsub("([%s%p])" .. sign .. "([^%s*_][^*_]-)" .. sign .. "([^%w])", "%1%2%3"):sub(2, -2)
    end
    if sharp > 0 then rest = rest:gsub("%s+#+$", "") end
    return rest, sharp > 0 or loud ~= nil, sharp > 0
end

local function lines(text)
    return (text:gsub("\r", ""):gsub("<[bB][rR]%s*/?>", "\n") .. "\n"):gmatch("(.-)\n")
end

local function bullet(line)
    for _, sign in ipairs(BULLETS) do
        local rest = line:match("^%s*" .. sign .. "%s+(.+)")
        if rest then return (rest:gsub("^%[[ xX]%]%s+", "")) end
    end
end

local function numbered(line)
    local gap, rest = line:match("^%s*%d%d?[.)](%s*)(.*)")
    if gap and (gap ~= "" or not rest:match("^%d")) then return rest end        -- (not 1.5)
end

-- A step's words without its marks, and the first of them in seconds.
local function timed(text)
    local secs = 0
    text = text:gsub("%s*" .. MARK, function(a, b, c)
        a, b = tonumber(a), tonumber(b)
        if secs == 0 then secs = c ~= "" and a * 3600 + b * 60 + tonumber(c) or a * 60 + b end
        return ""
    end)
    return { text = text:gsub("%s+", " "):match("^ ?(.-) ?$"), secs = secs }
end

function STEPS.plain(text)
    local out = {}
    for line in lines(text) do
        line = bare(line)
        local item = bullet(line)
        if item then line = "\u{2022} " .. item end
        if line ~= "" or out[#out] ~= "" and #out > 0 then out[#out + 1] = line end
    end
    return (table.concat(out, "\n"):gsub("%[(%d+:%d%d:?%d*)%]", "%1"):gsub("%s+$", ""))
end

function STEPS.read(text)
    local title, headed, needs, steps, named = nil, false, {}, {}, false
    for raw in lines(text) do
        local line, head, sharp = bare(raw)
        local item, step = bullet(line), numbered(line)
        if step then
            steps[#steps + 1], named = step, head
        elseif line:match("^%s*$") then             -- nothing said
        elseif #steps > 0 then                      -- the step goes on; a heading among them is none of theirs
            if not head then
                local last = item and "\u{2022} " .. item or line
                local is = steps[#steps]
                local ends = is == "" or not named or is:match("%p$")
                steps[#steps], named = is .. (is == "" and "" or ends and " " or ". ") .. last, false
            end
        elseif item then
            needs[#needs + 1] = item
        elseif head and not headed and #needs == 0 then
            title, headed = line, true              -- over a sentence before it
            if sharp then headed = "sharp" end
        elseif not title then
            title = line
        elseif not head and not line:match(":%s*$") then
            needs[#needs + 1] = line
        end
    end
    local out, waits = { title = (title or ""):gsub("%s*:%s*$", ""):match("^%s*(.*)"), needs = needs, steps = {} }, false
    for _, step in ipairs(steps) do
        local one = timed(step)
        waits = waits or one.secs > 0
        if one.text ~= "" then out.steps[#out.steps + 1] = one end
    end
    -- a list of facts has steps' numbers too, but none of the form's other signs
    if #out.steps > 1 and (headed == "sharp" or #needs > 0 or waits) then return out end
end

-- How tall `text` stands at display scale `n`, its words wrapped at w pixels: a letter is about 8
-- pixels a scale, a line 20.
function STEPS.tall_at(text, n, w)
    local most, rows, at = math.max(1, w // (8 * n)), 1, 0
    for word in text:gmatch("[^ ]+") do
        local long = select(2, word:gsub("[^\x80-\xbf]", ""))
        if at > 0 and at + 1 + long > most then rows, at = rows + 1, 0 end
        at = at + long + (at > 0 and 1 or 0)
    end
    return rows * 20 * n
end

-- A number stays on its unit's line.
function STEPS.kept(text) return (text:gsub("(%d) ([%a\x80-\xff])", "%1\u{a0}%2")) end

-- Seconds as a clock says them: 1:30:00, 10:00.
function STEPS.span(secs)
    local h, m, sec = secs // 3600, secs // 60 % 60, secs % 60
    return h > 0 and ("%d:%02d:%02d"):format(h, m, sec) or ("%d:%02d"):format(m, sec)
end
